"""Local operator workspace. Configuration is never exposed on the ordinary gateway."""

import json
import os
import tempfile
from contextlib import ExitStack
from pathlib import Path
from threading import RLock
from types import MappingProxyType

from . import links, managed_mem0, trials, services
from .backends import namespace
from .bridge import Bridge, available
from .catalog import Catalog, field
from .http_form import JsonSearch, endpoint
from .native import _scope, open_engine
from .provider_api import (
    BUILTINS,
    HybridEngine,
    checked_page,
    discover_providers,
    provider_name,
)
from .provision import AGMEM_PIN, install_agmem, install_memcog, memcog_path
from .router import BoundRouter, Route
from .selection import AutoPolicy


def _cards(packages, memcog):
    def card(name, title, summary, fields=(), kind="官方适配"):
        return dict(
            name=name, title=title, summary=summary, fields=list(fields), kind=kind
        )

    def address(port):
        return field("url", "服务地址", f"http://127.0.0.1:{port}", required=True)

    token = field("token", "访问密钥（可选，仅本次运行）", secret=True)
    cards = [
        card("cma", "CMA", "本地版本管理、依赖关系与上下文编译。", "", "本地"),
        *[
            card(k, v["title"], v["summary"], v["fields"], "插件 · " + v["version"])
            for k, v in packages.items()
        ],
        card(
            "hindsight",
            "Hindsight",
            "连接 Hindsight API，按用户与线程隔离记忆库。",
            [address(8888), token],
        ),
        card(
            "everos",
            "EverMemOS",
            "连接 EverOS v2 服务，使用关键词检索。",
            [address(8000), token],
        ),
        card(
            "memcog",
            "MemCog",
            "读取本机 MemCog 文件库。填写本地模型地址和名称后可写入。",
            [field("url", "本机模型地址（选填）"), field("model", "模型名称（选填）")],
        ),
        card(
            "remote",
            "OpenCMA 服务",
            "连接其他语言或团队部署的兼容服务。",
            [
                address(8766),
                field("engine", "对端引擎", "cma/local", required=True),
                field("token", "网关令牌（仅本次运行）", secret=True, required=True),
            ],
            "跨语言",
        ),
        card(
            "http",
            "JSON API",
            "映射 POST 搜索接口。默认只读，填写同源写入路径可开启写入。",
            [
                field("url", "完整搜索地址", required=True),
                token,
                field("write_path", "写入路径（选填，例如 /api/add）"),
                *[
                    field(key, label, default, required=True)
                    for key, label, default in [
                        ("query", "请求 · 查询", "query"),
                        ("count", "请求 · 数量", "limit"),
                        ("user", "请求 · 用户", "user_id"),
                        ("thread", "请求 · 线程", "thread_id"),
                        ("results", "响应 · 列表", "results"),
                        ("key", "记录 · ID", "id"),
                        ("text", "记录 · 内容", "memory"),
                        ("result_user", "记录 · 用户", "user_id"),
                        ("result_thread", "记录 · 线程", "thread_id"),
                        ("content", "写入 · 内容字段", "text"),
                        ("receipt", "写入 · 回执 ID", "id"),
                    ]
                ],
            ],
            "字段映射",
        ),
    ]
    if not memcog:
        next(c for c in cards if c["name"] == "memcog")["disabled"] = (
            "首次使用需 Git 和 Python 3.12+（macOS 或 Linux）。"
        )
    return {c["name"]: c for c in cards}


class Studio(BoundRouter):
    """One personal workspace. Reconfiguration and reads use a single lock."""

    def __init__(
        self,
        root,
        *,
        user_id="local",
        thread_id="default",
        memcog=None,
        registry=None,
        allowed_hosts=(),
        project=None,
    ):
        from .doctor import Doctor

        self._doctor = Doctor(project)
        self._project_check = self._doctor.scan()
        self._guard = RLock()
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.packages = Catalog(registry)
        self.hosts = tuple(allowed_hosts)
        fetched = memcog_path(self.root)
        if memcog is None and fetched.is_dir() and not fetched.is_symlink():
            memcog = fetched
        self.memcog = memcog
        self.cards = _cards(self.packages.items, memcog)
        if os.name == "posix":
            local = dict(
                name="mem0",
                title="Mem0 OSS",
                kind="本机托管",
                fields=[],
                summary="Mem0 SDK + 本地 Qdrant。离线字符检索，直接保存原文，关闭模型提取。",
            )
            if not managed_mem0.installed(self.root):
                local.update(
                    fetch=True, disabled="首次安装需要下载独立的 Python 依赖。"
                )
            self.cards["mem0"] = local
        if not memcog:
            import shutil
            import sys

            self.cards["memcog"]["fetch"] = bool(
                os.name == "posix"
                and sys.version_info >= (3, 12)
                and shutil.which("git")
            )
        self._installed = {}
        installed = discover_providers()
        for entry in installed:
            name = entry["name"]
            if (
                name in self.cards
                or name in BUILTINS
                or sum(e["name"] == name for e in installed) != 1
            ):
                continue
            try:
                provider_name(name)
            except ValueError:
                continue
            self._installed[name] = {k: entry[k] for k in ("distribution", "version")}
            self.cards[name] = dict(
                name=name,
                title=name,
                summary=entry["distribution"] + " · 使用插件默认配置。",
                kind="已安装 · " + entry["version"],
                fields=[],
            )
        self._bridges = {}
        self._conflicts = []
        for marker in sorted((self.root / "bridges").glob("*/active")):
            name = marker.parent.name
            try:
                bridge = Bridge(self.root, name)
                pin = bridge.active()
                if (
                    name in self.cards
                    or any(e["name"] == name for e in installed)
                    or not pin
                ):
                    raise ValueError("Conflicting provider")
                self._add_bridge(bridge, pin)
            except (ValueError, OSError):
                self._conflicts.append(name)
        if (
            "agmem" not in self.cards
            and "agmem" not in self._conflicts
            and not any(e["name"] == "agmem" for e in installed)
        ):
            import shutil

            can_install = available() and bool(shutil.which("git"))
            self.cards["agmem"] = dict(
                name="agmem",
                title="agmem",
                kind="离线桥接",
                summary="在独立记忆仓库中提交笔记，用全文索引检索。",
                disabled="首次使用会下载固定版本并在临时库验证。"
                if can_install
                else "需 Linux、用户命名空间、Git、bubblewrap 和系统 Python 3。",
                fetch=can_install,
                fields=[],
            )
        scope = _scope(user_id, thread_id)
        self._file = self.root / (namespace(*scope) + ".json")
        self._stacks = {}
        self._profiles = {}
        self._closed = False
        self._warnings = []
        defaults = {"profiles": {}, "default": "cma/local"}
        saved = (
            json.loads(self._file.read_text("utf8"))
            if self._file.exists()
            else defaults
        )
        from .handoff import Tickets

        self._tickets = Tickets()
        self._seen = saved.get("seen", {})
        self._owned = {}
        self._bindings = saved.get("bindings", {})
        self._trials = saved.get("trials", {})
        self._trial_writes = {}
        self._revision = saved.get("revision")
        super().__init__({}, scope, True, "cma/local")
        try:
            self._connect("cma", {}, False, save=False)
            for name, p in saved["profiles"].items():
                if name == "cma":
                    continue
                try:
                    if p["secret"] or p["pin"] != self._pin(name):
                        raise ValueError("Reauthorization required")
                    self._connect(
                        name, p["values"], False, save=False, managed=p.get("managed")
                    )
                    if "instance" in p:
                        self._profiles[name]["instance"] = p["instance"]
                except Exception:
                    self._profiles[name] = p
                    self._warnings.append(name)
            trials.restore(self)
            # Never silently reroute a saved write to a different store.
            self._default = (
                saved["default"] if saved["default"] in self._routes else None
            )
            for key, counts in saved.get("ratings", {}).items():
                if (
                    key in self._routes
                    and isinstance(counts, list)
                    and len(counts) == 2
                    and all(type(n) is int for n in counts)
                    and 0 <= counts[0] <= counts[1]
                ):
                    self._ratings[key] = tuple(counts)
            self._policy()
        except BaseException:
            self.close()
            raise

    def _add_bridge(self, bridge, pin):
        name = bridge.name
        self._bridges[name] = (bridge, pin)
        self.cards[name] = dict(
            name=name,
            title=name,
            kind="离线桥接 · " + pin[:8],
            summary="独立进程与存储。支持原生检索及 CMA 混合模式。",
            fields=[],
        )

        if name == "agmem" and pin == AGMEM_PIN:
            self.cards[name]["summary"] = (
                "本地提交历史与全文检索。内容相同的笔记在索引中合并。"
            )

    def _pin(self, name):
        if name == "mem0":
            return managed_mem0.PIN
        if name in self._bridges:
            return {"bridge": self._bridges[name][1]}
        if name in self._installed:
            return self._installed[name]
        return self.packages.items.get(name, {}).get("sha256")

    def _policy(self):
        self._tickets.pending.clear()
        # Never recommend a different database from the one the user selected.
        provider = (self._default or "").partition("/")[0]
        self._auto = None
        if provider and provider + "/native" in self._routes:
            self._auto = AutoPolicy(
                offers={
                    provider + "/native": {"quality": 0.5},
                    provider + "/cma": {"quality": 0.5},
                },
                learn=True,
            )

    def _forget_scores(self, name):
        self._doctor.recent = {
            k: v for k, v in self._doctor.recent.items() if k[0] != name
        }
        with self._lock:
            for k in (name + "/native", name + "/cma"):
                self._ratings.pop(k, None)
                self._history.pop(k, None)
                self._totals.pop(k, None)
            self._pending = {
                r: v
                for r, v in self._pending.items()
                if not v[0].startswith(name + "/")
            }

    def feedback(self, receipt, helpful):
        with self._guard:
            if self._closed:
                raise RuntimeError("Closed studio")
            before = dict(self._ratings)
            pending = dict(self._pending)
            data = super().feedback(receipt, helpful)
            try:
                self._save(self._profiles, self._default)
            except Exception:
                self._ratings = before
                self._pending = pending
                raise
            return data

    def _save(
        self, profiles, default, reset=(), *, trials=None, seen=None, bindings=None
    ):
        from uuid import uuid4

        revision = uuid4().hex
        ratings = {
            k: v for k, v in self._ratings.items() if k.partition("/")[0] not in reset
        }
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            path = Path(tmp) / "state"
            path.write_text(
                json.dumps(
                    {
                        "profiles": profiles,
                        "default": default,
                        "ratings": ratings,
                        "trials": self._trials if trials is None else trials,
                        "revision": revision,
                        "bindings": self._bindings if bindings is None else bindings,
                        "seen": self._seen if seen is None else seen,
                    },
                    ensure_ascii=False,
                ),
                "utf8",
            )
            path.chmod(0o600)
            # Avoid losing another Studio's newly created branch on stale saves.
            with self._file.with_suffix(".lock").open("a+b") as lock:
                if os.name == "posix":
                    import fcntl

                    fcntl.flock(lock, fcntl.LOCK_EX)
                current = (
                    json.loads(self._file.read_text("utf8"))
                    if self._file.exists()
                    else {}
                )
                if current.get("revision") != self._revision:
                    raise ValueError("Workspace changed. Reopen Studio.")
                os.replace(path, self._file)
                self._revision = revision

    def _open(self, name, opts):
        if name == "mem0":
            if name in self._stacks:
                raise ValueError("Stop managed Mem0 before reconnecting")
            return managed_mem0.open_local(self.root)
        if name in self._bridges:
            bridge, pin = self._bridges[name]
            return bridge.open(pin)
        if name == "cma":
            return open_engine("cma", storage=self.root / "cma.sqlite3")
        if name in self._installed:
            return open_engine(name, pin=self._installed[name])
        if name in self.packages.items:
            database = self.packages.items[name]["database"]
            if database:
                opts[database] = str(self.root / (name + ".sqlite3"))
            return open_engine(name, registry=self.packages.registry(name), **opts)
        url = opts.pop("url", "")
        if name == "memcog":
            model = opts.pop("model", "")
            if not self.memcog or bool(url) != bool(model):
                raise ValueError(
                    "MemCog requires a trusted checkout and paired model settings"
                )
            return open_engine(
                name,
                checkout=self.memcog,
                storage=self.root / "memcog",
                base_url=endpoint(url) if url else None,
                model=model or None,
                timeout=1200,
            )
        url = endpoint(url, self.hosts)
        token = opts.pop("token", "")
        if name == "remote":
            return open_engine(
                name, remote=dict(base_url=url, token=token, engine=opts["engine"])
            )
        if name == "hindsight":
            return open_engine(
                name, base_url=url, api_key=token or None, timeout=600, max_attempts=1
            )
        if name == "everos":
            return open_engine(
                name,
                base_url=url,
                headers={"Authorization": "Bearer " + token} if token else {},
            )
        if name == "http":
            return JsonSearch(url=url, token=token, allowed_hosts=self.hosts, **opts)
        raise ValueError("Unknown engine")

    def _connect(self, name, values, hybrid, *, save, staged=False, managed=None):
        card = self.cards[name]
        fields = {v["name"]: v for v in card["fields"]}
        if (
            self._closed
            or card.get("disabled")
            or not isinstance(values, dict)
            or set(values) - fields.keys()
            or type(hybrid) is not bool
            or (hybrid and name == "cma")
        ):
            raise ValueError("Invalid settings")
        options = {k: values.get(k, f["default"]) for k, f in fields.items()}
        for k, v in options.items():
            if (
                not isinstance(v, str)
                or len(v) > 4096
                or (fields[k]["required"] and not v.strip())
            ):
                raise ValueError("Missing or invalid value")
        from uuid import uuid4

        profile = {
            "instance": uuid4().hex,
            "values": {k: v for k, v in options.items() if not fields[k]["secret"]},
            "secret": any(fields[k]["secret"] and v for k, v in options.items()),
            "pin": self._pin(name),
        }
        with ExitStack() as pending:
            if name in self._owned:
                raise ValueError("Disconnect managed service first")
            if managed is not None:
                from .services import launch, ORIGINS, PINS

                if (
                    name not in ORIGINS
                    or name in self._stacks
                    or managed.get("pin") != PINS[name]
                ):
                    raise ValueError("Disconnect before deploying")
                if not save and name not in services.installed(self.root):
                    raise ValueError("Reinstall from Studio")
                proc, port = launch(
                    pending, self.root, name, managed["url"], managed["model"]
                )
                profile["managed"] = managed
                profile["values"] = {}
                options = {"url": f"http://127.0.0.1:{port}"}
                self._owned[name] = (proc, port)
                pending.callback(self._owned.pop, name, None)
            native = self._open(name, options.copy())
            if callable(getattr(native, "close", None)):
                pending.callback(native.close)
            if hasattr(native, "validate_scope"):
                native.validate_scope(*self._scope)
            routes = dict(self._routes)
            if name == "cma":
                key = "cma/local"
                routes[key] = Route(native)
            else:
                writable = "add" in getattr(native, "supported_operations", ("add",))
                routes[name + "/native"] = Route(native, writable=writable)
                routes[name + "/cma"] = Route(HybridEngine(native), writable=writable)
                key = name + ("/cma" if hybrid else "/native")
                if save or staged or name == "mem0" or managed is not None:
                    probe = native.search(
                        "OpenCMA connection check",
                        user_id=self._scope[0],
                        thread_id=self._scope[1],
                        limit=1,
                    )
                    checked_page(probe, name, self._scope, 1)
            if staged:
                return (
                    key,
                    profile,
                    {k: v for k, v in routes.items() if k.startswith(name + "/")},
                    pending.pop_all(),
                )
            profiles = {**self._profiles, name: profile}
            if save:
                self._save(profiles, key, (name,))
                self._forget_scores(name)
            previous = self._stacks.get(name)
            self._stacks[name] = pending.pop_all()
            self._routes = MappingProxyType(routes)
            self._profiles = profiles
            self._default = key
            self._warnings = [x for x in self._warnings if x != name]
            if previous:
                previous.close()

    def uninstall(self, name):
        with self._guard:
            if (
                name in services.ORIGINS
                and not self._closed
                and name not in self._profiles
            ):
                services.uninstall(self.root, name)
                return self.state()
            if (
                self._closed
                or name != "mem0"
                or name in self._profiles
                or name not in self.cards
            ):
                raise ValueError("Disconnect managed Mem0 before removal")
            managed_mem0.uninstall(self.root)
            self.cards[name].update(
                fetch=True, disabled="已移除运行包，数据保留在本机。"
            )
            return self.state()

    def fetch_official(self, name):
        import sys

        with self._guard:
            if (
                not self._closed
                and name == "mem0"
                and self.cards.get(name, {}).get("fetch")
            ):
                managed_mem0.setup(self.root)
                self.cards[name].pop("disabled", None)
                self.cards[name].pop("fetch", None)
                return self.state()
            if (
                not self._closed
                and name == "agmem"
                and self.cards.get(name, {}).get("fetch")
            ):
                bridge = install_agmem(self.root)
                self._add_bridge(bridge, AGMEM_PIN)
                return self.state()
            if (
                name != "memcog"
                or self.memcog
                or self._closed
                or sys.version_info < (3, 12)
                or os.name != "posix"
            ):
                raise ValueError(
                    "Only supported for local MemCog on Python 3.12+ and POSIX"
                )
            self.memcog = install_memcog(self.root)
            self.cards["memcog"].pop("disabled", None)
            return self.state()

    def deploy(self, name, url, model):
        from .services import PINS, ORIGINS

        with self._guard:
            if name not in ORIGINS:
                raise ValueError("No local deployment")
            self._connect(
                name,
                {},
                False,
                save=True,
                managed=dict(url=url, model=model, pin=PINS[name]),
            )
            trials.restore(self, target=name)
            self._policy()
            return self.state()

    def configure(self, name, values, hybrid=False):
        with self._guard:
            self._connect(name, values, hybrid, save=True)
            self._policy()
            return self.state()

    def connect_many(self, sources, hybrid=False):
        """Validate new sources together before committing the workspace change."""
        with self._guard, ExitStack() as temp:
            if (
                not isinstance(sources, dict)
                or not 1 <= len(sources) <= 12
                or set(sources) & self._stacks.keys()
            ):
                raise ValueError("Select new providers only")
            routes = dict(self._routes)
            profiles = dict(self._profiles)
            stacks = {}
            default = None
            for name, values in sources.items():
                key, profile, pair, stack = self._connect(
                    name, values, hybrid, save=False, staged=True
                )
                temp.callback(stack.close)
                stacks[name] = stack
                routes.update(pair)
                profiles[name] = profile
                default = default or key
            self._save(profiles, default, stacks)
            temp.pop_all()
            self._stacks.update(stacks)
            self._profiles = profiles
            self._routes = MappingProxyType(routes)
            self._default = default
            self._warnings = [n for n in self._warnings if n not in stacks]
            self._policy()
            return self.state()

    def select(self, key):
        with self._guard:
            if key not in self._routes or self._closed:
                raise ValueError("Unavailable route")
            self._save(self._profiles, key)
            self._default = key
            self._policy()
            return self.state()

    def disconnect(self, name):
        with self._guard:
            if name == "cma" or name not in self._profiles:
                raise ValueError("Cannot detach provider")
            profiles = {k: v for k, v in self._profiles.items() if k != name}
            removed = {name}
            if name in self._owned:
                removed.update(
                    k
                    for k, v in self._trials.items()
                    if v["target"] == name and v.get("checkpoint")
                )
            routes = {
                k: v
                for k, v in self._routes.items()
                if k.partition("/")[0] not in removed
            }
            default = self._default if self._default in routes else None
            self._save(profiles, default, tuple(removed))
            for item in removed:
                self._forget_scores(item)
                if item != name and item in self._stacks:
                    self._stacks.pop(item).close()
            self._profiles = profiles
            self._routes = MappingProxyType(routes)
            self._default = default
            self._warnings = [x for x in self._warnings if x != name]
            if name in self._stacks:
                self._stacks.pop(name).close()
            self._policy()
            return self.state()

    def download(self, engine, query=None):
        """Never flatten provider history into a purported full backup."""
        from .access import Access
        from .archive import export_workspace
        from .interchange import export_facts

        with self._guard:
            if self._closed or engine != self._default or engine not in self._routes:
                raise PermissionError("Select the active engine")
            user, thread = self._scope
            if engine.endswith("/local"):
                return export_workspace(
                    self._routes[engine].client, grants=[Access(user, (thread,), True)]
                )
            name = engine.partition("/")[0]
            client = self._routes[name + "/native"].client
            if not query or not query.strip():
                raise ValueError("Select an explicit export query")
            # A new upstream search is intentional. The operator can inspect the resulting file.
            return export_facts(
                client,
                user_id=user,
                thread_id=thread,
                query=query,
                limit=64,
                instance=name
                if name in self._trials
                else self._profiles[name]["instance"],
            ).dumps()

    def pmm(self, action, **options):
        from .pmm import export_pmm, import_pmm, preview_pmm

        with self._guard:
            if self._closed or self._default != "cma/local":
                raise PermissionError("Select CMA first")
            fn = {"preview": preview_pmm, "apply": import_pmm, "export": export_pmm}[
                action
            ]
            user, thread = self._scope
            return fn(
                self._routes["cma/local"].client,
                user_id=user,
                thread_id=thread,
                **options,
            )

    def upload(self, raw):
        from .access import Access
        from .archive import restore_workspace
        from .interchange import FactPage

        with self._guard:
            if self._closed or self._default != "cma/local":
                raise PermissionError("Select the CMA destination")
            user, thread = self._scope
            store = self._routes["cma/local"].client
            if json.loads(raw).get("format") == "opencma.facts.v1":
                data = FactPage.loads(raw).restore(
                    store, user_id=user, thread_id=thread
                )
                return {"facts": len(data["results"])}
            return restore_workspace(store, raw, grants=[Access(user, (thread,), True)])

    def handoff(self, action, **options):
        from .handoff import preview

        with self._guard:
            if self._closed:
                raise ValueError("Closed studio")
            if action == "revoke":
                return self._tickets.revoke(**options)
            return {
                "preview": preview,
                "issue": self._tickets.issue,
                "claim": self._tickets.claim,
            }[action](self, **options)

    def migrate(self, action, **options):
        with self._guard:
            if self._closed:
                raise ValueError("Closed studio")
            fn = {
                "preview": trials.plan,
                "apply": trials.apply,
                "rollback": trials.rollback,
            }[action]
            return fn(self, **options)

    def choose_project(self):
        from .doctor import choose_folder

        # Let regular clients keep working while the operator chooses.
        with self._guard:
            if self._closed or self._doctor.project is not None:
                raise ValueError("A project is already bound")
        folder = choose_folder()
        with self._guard:
            if self._closed or self._doctor.project is not None:
                raise ValueError("A project is already bound")
            from .doctor import inspect_project

            self._project_check = inspect_project(folder)
            self._doctor.project = folder
            return self.state()

    def submit(self, engine, text, review_id=None):
        with self._guard:
            if engine != self._default or self._closed:
                raise ValueError("Reselect the current route")
            self._resolve(engine, "add")
            check = self._doctor.repeat_review(engine, text)
            if check and check != review_id:
                return {"repeat_review": check}
            return self.add(text, engine=engine)

    def diagnose(self, action="scan", *, file=None, review_id=None):
        with self._guard:
            if self._closed:
                raise ValueError("Closed studio")
            if action != "scan":
                self._doctor.change(action, file, review_id)
            self._project_check = self._doctor.scan()
            return self.state()

    def state(self):
        with self._guard:
            return dict(
                installed_services=services.installed(self.root),
                services={
                    k: dict(
                        pid=proc.pid,
                        port=port,
                        alive=proc.poll() is None,
                        **self._profiles[k]["managed"],
                    )
                    for k, (proc, port) in self._owned.items()
                },
                cards=list(self.cards.values()),
                profiles={
                    k: v["values"]
                    for k, v in self._profiles.items()
                    if k in self.cards and self._pin(k) == v["pin"]
                },
                reconnect=list(self._warnings),
                conflicts=list(self._conflicts),
                project_check=self._project_check,
                health=self._doctor.report(self),
                trials=trials.history(self),
                links=links.status(self),
                targets=trials.local_targets(self),
                handoffs=self._tickets.status(),
                ranking=self.rank_routes() if self._auto else [],
                user=self._scope[0],
                thread=self._scope[1],
                **self.catalog(),
            )

    def catalog(self):
        with self._guard:
            return super().catalog()

    def search(self, query, **kwargs):
        with self._guard:
            return super().search(query, **kwargs)

    def _run(self, *args, **kwargs):
        with self._guard:
            if self._closed:
                raise RuntimeError("Closed studio")
            if args[0] != "add":
                return super()._run(*args, **kwargs)
            from . import vault

            key = self._resolve(args[2], "add")
            provider = key.partition("/")[0]
            ticket = (
                vault.begin(self, provider, args[1])
                if provider in self._owned
                else None
            )
            try:
                result = super()._run(*args, **kwargs)
                if ticket:
                    from .backends import WriteUnconfirmed

                    try:
                        vault.confirm(self, ticket, result)
                    except Exception:
                        raise WriteUnconfirmed(provider, ticket) from None
            except Exception:
                self._doctor.unconfirmed[key] += 1
                raise
            name = key.partition("/")[0]
            if name in self._trials:
                self._trial_writes[name] = self._trial_writes.get(name, 0) + 1
            if self._doctor.record(key, args[1]):
                result["routing"]["repeated_submission"] = True
            return result

    def close(self):
        with self._guard:
            self._closed = True
            self._tickets.pending.clear()
            self._doctor.undo.clear()
            # Finish all independent cleanups even if one service fails to stop.
            with ExitStack() as pending:
                for stack in self._stacks.values():
                    pending.callback(stack.close)
                self._stacks.clear()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
