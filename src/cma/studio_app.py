"""Personal, loopback-only configuration application with distinct admin access."""

import hmac
import os
import secrets
import socket
import webbrowser

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from .gateway import create_gateway
from .studio import Studio


class ImportRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    archive: str = Field(max_length=32 * 1024 * 1024)


class PMMRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    raw: str | None = Field(None, max_length=32 * 1024 * 1024)
    instance: str | None = Field(None, min_length=1, max_length=512)
    bank: str | None = Field(None, min_length=1, max_length=512)
    accept_flatten: bool | None = None
    review_id: str | None = Field(None, min_length=64, max_length=64)


class Submission(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    engine: str = Field(min_length=1, max_length=127)
    text: str = Field(min_length=1, max_length=64000)
    review_id: str | None = Field(None, min_length=64, max_length=64)


class Repair(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    file: str | None = Field(None, max_length=64)
    review_id: str | None = Field(None, min_length=64, max_length=64)


class Recipient(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    agent: str = Field(min_length=1, max_length=64)


class Handoff(Recipient):
    source: str | None = Field(None, min_length=1, max_length=127)
    query: str | None = Field(None, max_length=8192)
    review_id: str | None = Field(None, min_length=64, max_length=64)
    selected: list[str] | None = Field(None, min_length=1, max_length=64)


class Transfer(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    source: str = Field(min_length=1, max_length=127)
    target: str | None = Field(None, min_length=1, max_length=127)
    query: str | None = Field(None, max_length=8192)
    review_id: str | None = Field(None, min_length=64, max_length=64)
    selected: list[str] | None = Field(None, min_length=1, max_length=64)
    approve: bool | None = None
    delta: bool | None = None


class VaultRequest(BaseModel):
    native: bool | None = None
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    item: str | None = Field(None, min_length=32, max_length=32)
    source: str | None = Field(None, max_length=128)
    target: str | None = Field(None, max_length=32)
    label: str | None = Field(None, max_length=72)
    review_id: str | None = Field(None, min_length=64, max_length=64)


class LinkRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    source: str | None = Field(None, min_length=1, max_length=128)
    client: str | None = Field(None, min_length=1, max_length=16)
    keys: list[str] | None = Field(None, min_length=1, max_length=64)
    hours: int | None = Field(None, ge=1, le=168)
    review_id: str | None = Field(None, min_length=64, max_length=64)
    item: str | None = Field(None, min_length=32, max_length=32)


class BranchRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    source: str = Field(min_length=1, max_length=128)
    key: str | None = Field(None, min_length=1, max_length=128)
    value: str | None = Field(None, min_length=1, max_length=8192)
    label: str | None = Field(None, min_length=1, max_length=72)
    review_id: str | None = Field(None, min_length=64, max_length=64)
    against: str | None = Field(None, min_length=1, max_length=128)
    decisions: dict[str, str] | None = Field(None, max_length=4096)


class StudioRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    name: str = Field(min_length=1, max_length=127)
    values: dict[str, str] = Field(default_factory=dict, max_length=24)
    hybrid: bool = False
    sources: dict[str, dict[str, str]] = Field(default_factory=dict, max_length=12)


def create_studio(studio, admin_token, *, client_token=None):
    grants = {admin_token: studio}
    if client_token is not None:
        if admin_token == client_token:
            raise ValueError("Use separate operator and client credentials")
        grants[client_token] = studio
    app = create_gateway(grants, console="studio.html")
    auth = HTTPBearer(auto_error=False)

    @app.middleware("http")
    async def protect(request, call_next):
        from fastapi.responses import Response

        host = request.headers.get("host", "")
        if (
            request.url.hostname not in ("localhost", "127.0.0.1", "::1")
            or request.headers.get("origin") not in (None, "http://" + host)
            or request.headers.get("sec-fetch-site") == "cross-site"
        ):
            return Response(status_code=403)
        response = await call_next(request)
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def admin(credentials: HTTPAuthorizationCredentials | None = Depends(auth)):
        if (
            not credentials
            or not credentials.credentials.isascii()
            or not hmac.compare_digest(credentials.credentials, admin_token)
        ):
            raise HTTPException(403, "Operator access required")

    @app.get("/studio", dependencies=[Depends(admin)])
    def state():
        return studio.state()

    @app.post("/studio/restore", dependencies=[Depends(admin)])
    def restore(body: ImportRequest):
        try:
            return studio.upload(body.archive)
        except Exception:
            raise HTTPException(
                422, "恢复失败。请核对文件、用户、线程和权限，整库恢复需要空白目标。"
            ) from None

    @app.post("/studio/pmm/{action}", dependencies=[Depends(admin)])
    def interchange(action: str, body: PMMRequest):
        if action not in {"preview", "apply", "export"}:
            raise HTTPException(404, "Unknown operation")
        try:
            return studio.pmm(action, **body.model_dump(exclude_none=True))
        except PermissionError:
            raise HTTPException(
                403, "请切换到本地 CMA，核对来源并确认所有记录均可合并至当前线程。"
            ) from None
        except (ValueError, TypeError, RecursionError):
            raise HTTPException(
                422,
                "请核对单库 PMM v1、稳定 ID 和元数据。文件或目标记录变化后请重新预览。",
            ) from None

    @app.post("/studio/submit", dependencies=[Depends(admin)])
    def submit(body: Submission):
        from .backends import WriteUnconfirmed

        try:
            return studio.submit(**body.model_dump())
        except WriteUnconfirmed as exc:
            from fastapi.responses import JSONResponse

            return JSONResponse(
                {"error": "write_unconfirmed", "session_id": exc.session_id},
                status_code=502,
            )
        except Exception:
            raise HTTPException(
                409, "未确认写入，请核对当前引擎与已有记录再重试。"
            ) from None

    @app.post("/studio/doctor/pick", dependencies=[Depends(admin)])
    def project():
        try:
            return studio.choose_project()
        except (OSError, ValueError):
            raise HTTPException(
                409, "未选择目录或没有桌面选择器。也可以用 --project 指定目录启动。"
            ) from None

    @app.post("/studio/doctor/{action}", dependencies=[Depends(admin)])
    def doctor(action: str, body: Repair):
        try:
            return studio.diagnose(action, **body.model_dump())
        except (ValueError, OSError, RecursionError):
            raise HTTPException(
                409, "配置已变化、无法安全写入或撤销已过期。请重新检查。"
            ) from None

    @app.post("/studio/handoff/{action}", dependencies=[Depends(admin)])
    def handoff(action: str, body: Handoff):
        if action not in ("preview", "issue", "revoke"):
            raise HTTPException(404, "Unknown operation")
        try:
            return studio.handoff(action, **body.model_dump(exclude_none=True))
        except Exception:
            raise HTTPException(
                409, "无法创建交接。请核对本地引擎、接收方和检索范围后重新预览。"
            ) from None

    @app.post("/v1/handoff")
    def claim(
        body: Recipient,
        credentials: HTTPAuthorizationCredentials | None = Depends(auth),
    ):
        try:
            if credentials and len(credentials.credentials) == 43:
                return studio.handoff(
                    "claim", agent=body.agent, token=credentials.credentials
                )
        except Exception:
            pass
        raise HTTPException(403, "Handoff unavailable")

    @app.post("/studio/vault/{action}", dependencies=[Depends(admin)])
    def vault_action(action: str, body: VaultRequest):
        from .vault import run

        try:
            return run(studio, action, **body.model_dump(exclude_none=True))
        except Exception:
            raise HTTPException(
                409, "历史操作未完成。请检查来源、未确认写入、可索引内容和副本校验。"
            ) from None

    @app.post("/studio/links/{action}", dependencies=[Depends(admin)])
    def link(action: str, body: LinkRequest):
        from .links import run

        try:
            return run(studio, action, **body.model_dump(exclude_none=True))
        except Exception:
            raise HTTPException(
                409,
                "请检查项目目录、当前 Git 分支、现有订阅和配置文件，重新预览后再试。",
            ) from None

    @app.post("/studio/branch/{action}", dependencies=[Depends(admin)])
    def branch(action: str, body: BranchRequest):
        from .branches import run

        try:
            return run(studio, action, **body.model_dump(exclude_none=True))
        except Exception:
            raise HTTPException(
                409, "未提交更改。请重新查看版本，检查记忆键、快照及冲突选择。"
            ) from None

    @app.post("/studio/migrate/{action}", dependencies=[Depends(admin)])
    def migrate(action: str, body: Transfer):
        try:
            return studio.migrate(action, **body.model_dump(exclude_none=True))
        except (ValueError, KeyError, TypeError, PermissionError):
            raise HTTPException(
                409,
                "无法确认这次迁移。请检查连接、查询范围和冲突选择，再重新预览。已有副本可在迁移记录中查看。",
            ) from None
        except Exception:
            raise HTTPException(
                502, "读取或验证失败。请检查引擎状态并刷新迁移记录，原库未被改写。"
            ) from None

    @app.post("/studio/{action}", dependencies=[Depends(admin)])
    def change(action: str, body: StudioRequest):
        try:
            if action == "deploy":
                try:
                    return studio.deploy(body.name, **body.values)
                except Exception:
                    raise HTTPException(
                        409,
                        "本机启动失败，请确认 Python 3.12+、Git、软件源和本机 /v1/models 中的模型名。服务日志位于工作区 managed 下。",
                    ) from None
            if action == "uninstall":
                try:
                    return studio.uninstall(body.name)
                except Exception:
                    raise HTTPException(
                        409,
                        "请先断开全部连接。若安装目录有手动修改，请核对文件，工作台将保留它们。",
                    ) from None
            if action == "install":
                return studio.fetch_official(body.name)
            if action == "export":
                return {"archive": studio.download(body.name, body.values.get("query"))}
            if action == "batch":
                return studio.connect_many(body.sources, body.hybrid)
            if action == "connect":
                return studio.configure(body.name, body.values, body.hybrid)
            if action == "select":
                return studio.select(body.name)
            if action == "disconnect":
                return studio.disconnect(body.name)
        except ImportError:
            raise HTTPException(422, "安装对应引擎的可选依赖后重试。") from None
        except (KeyError, ValueError, TypeError):
            raise HTTPException(
                422, "请核对表单、源码版本、返回字段和允许连接的主机。"
            ) from None
        except PermissionError:
            raise HTTPException(403, "授权范围与当前用户或线程不匹配。") from None
        except Exception:
            if action == "install" and body.name == "mem0":
                raise HTTPException(
                    502,
                    "Mem0 安装或临时读写验证失败。请检查磁盘空间、网络和可用的 Python 二进制包。原库仍可用。",
                ) from None
            raise HTTPException(
                502, "连接失败。请核对服务是否启动、地址、授权和服务日志。"
            ) from None
        raise HTTPException(404, "Unknown operation")

    return app


def _own_lifetime(app, studio):
    """Uvicorn can re-raise SIGTERM before the outer context manager exits."""
    from contextlib import asynccontextmanager

    previous = app.router.lifespan_context

    @asynccontextmanager
    async def lifetime(app):
        try:
            async with previous(app) as state:
                yield state
        finally:
            studio.close()

    app.router.lifespan_context = lifetime


def launch(args):
    import uvicorn

    secret = os.environ.get("OPENCMA_STUDIO_TOKEN")
    if args.no_browser and not secret:
        raise ValueError("Set OPENCMA_STUDIO_TOKEN in headless mode")
    secret = secret or secrets.token_urlsafe(32)
    with (
        Studio(
            args.root,
            user_id=args.user,
            thread_id=args.thread,
            memcog=args.memcog,
            registry=args.registry,
            allowed_hosts=args.allow_host,
            project=args.project,
        ) as studio,
        socket.socket() as sock,
    ):
        app = create_studio(
            studio, secret, client_token=os.environ.get("OPENCMA_CLIENT_TOKEN")
        )
        _own_lifetime(app, studio)
        sock.bind(("127.0.0.1", args.port))
        port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}/"
        print("OpenCMAmemory Studio", url, flush=True)
        server = uvicorn.Server(
            uvicorn.Config(app, access_log=False, log_level="warning")
        )
        if not args.no_browser:
            import threading
            import time
            from urllib.parse import quote

            def show():
                for _ in range(100):
                    if server.started:
                        if not webbrowser.open(url + "#" + quote(secret, safe="")):
                            print(
                                "No browser. Restart with --no-browser and OPENCMA_STUDIO_TOKEN.",
                                flush=True,
                            )
                        break
                    time.sleep(0.05)

            threading.Thread(target=show, daemon=True).start()
        server.run(sockets=[sock])
