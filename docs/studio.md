# MemoFerry Studio 0.29

[本机部署、自动接续和恢复点](verification-0.29.md) · [项目授权和本地 Mem0](verification-0.28.md) · [早期图解和验证记录](verification-0.27.md) · Memory Doctor、可回退迁移与跨 Agent 交接。

在一个本地界面管理记忆引擎。已有引擎先选卡片，新服务先试字段映射。演示可以全程离线。

## 启动

从[公开仓库](https://github.com/haichangcharles/MemoFerry)取得源码。在 macOS 上可打开仓库根目录的 `Start.command`。也可以在仓库根目录执行以下命令。

```bash
python3 start_studio.py
```

也可直接在工作项目目录运行 `pip install memoferry`、`memoferry studio`，基础客户端与工作台依赖已包含。新入口自动识别 Git 根目录，按项目隔离数据，并使用可用的本地端口。旧工作区显式指定 `--root ~/.opencma`。原入口默认路径与端口保持不变。

建议使用 Python 3.12。首次启动会在仓库下创建 .venv-studio，使用 uv 或 pip 安装当前版本及客户端依赖。首次获取依赖需要可用的包索引或缓存。再次启动会检查代码摘要。命令行参数透传给 `cma-provider studio`。标准 Python 安装方式为 `python -m pip install '.[studio]'`，随后运行 `cma-provider studio`。使用已经安装的 SDK 时请确认插件与 Studio 位于同一环境。

工作台默认只监听 127.0.0.1:8767。浏览器通过一次启动链接取得进程级随机令牌，随后清除地址栏片段。保护本机账户和浏览器，避免分享启动链接。无图形环境可通过进程环境安全注入长随机 OPENCMA_STUDIO_TOKEN，并运行 `cma-provider studio --no-browser`。锁定页面清空页面状态。终止进程才会关闭所有客户端。非密钥配置和本机数据默认位于 ~/.opencma，可通过 --root 更换。

## 在一个窗口连接多个来源

1. 首次体验可直接点击 Otter 的“启用”。打开“写入当前引擎”保存一条记录，再检索。Otter 使用本机 SQLite，不需要模型。
2. 打开“批量接入”，勾选引擎并填入地址。可一次开启 CMA 混合。验证通过后才整体切换，第一项为默认引擎。已有连接保留。失败会保留原有配置，已经发出的测试查询及其服务端影响无法撤回。
3. 在“我的引擎”点击名称使用原生模式。使用“CMA 混合”开关切换检索视图。两种模式共用同一份底层数据，写入只发给当前原生引擎一次。
4. 在检索结果下查看实际路由、耗时和计数。切换引擎不会搬迁数据。断开连接会清除该来源的本地配置和评分，原始数据由对应引擎保留。

| 入口 | 需要准备 | 可用操作 |
|---|---|---|
| CMA | 无 | 本机存储、检索、归档 |
| Otter | 无 | 原生、混合、写入 |
| Hindsight | 本机部署，或填写 Hindsight API 地址和可选密钥 | retain、recall、混合 |
| EverMemOS | 本机部署，或填写 EverOS v2 地址和可选密钥 | add、flush、关键词检索、混合 |
| MemCog | macOS 或 Linux、Git、Python 3.12+、官方固定版本。可在卡片授权下载，也可预先传 --memcog 目录 | 本机文件检索。写入和问答依赖本机 OpenAI 兼容模型，需填写地址与名称。工作台仅提供写入和检索 |
| OpenCMA 服务 | 地址、对端路由、与当前用户及线程绑定的令牌 | 按对端能力开放 |
| JSON API | POST 地址、字段名、可选写入路径 | 表单适配，无需 Python SDK |

同一工作台支持每张卡片一个连接。服务按用户和线程隔离。连接外部部署时使用 `--allow-host memory.example.org` 明确允许 HTTPS 主机，可重复设置。普通 HTTP 只允许本机。MemCog 模型地址限定本机 HTTP。不要把凭证写入 URL 或普通字段。专用密钥字段不会写入配置文件，重启后需要重连。此版本没有托管上游服务器、自动同步旧数据库或赠送推理额度。官方服务的准备说明见[三家后端说明](providers-native.md)。

## 哪些服务可以填表接入

兼容 Router API 1 的服务使用 OpenCMA 服务卡片。普通 JSON 服务可以使用如下范例。检索和可选写入都使用 POST。打开“调整字段映射”可覆盖默认名称。

```json
{"q":"Atlas","principal":"alice","space":"poster","n":5}
```
```json
{"data":{"hits":[{"uid":"a1","entry":{"note":"Atlas black"},"owner":"alice","room":"poster"}]}}
```

| 表单 | 示例值 |
|---|---|
| 请求查询、数量、用户、线程 | q、n、principal、space |
| 结果列表 | data.hits |
| 记录 ID、内容、用户、线程 | uid、entry.note、owner、room |
| 写入路径、内容、回执 ID | /notes、line、receipt.value |

写入返回示例为 `{"receipt":{"value":"a1"},"owner":"alice","room":"poster"}`。回执需能按相同的用户和线程字段验证身份。缺省关闭写入。写入路径只允许同源的简单绝对路径，服务端需遵守授权范围。出现不确定的写入时请先核查原库，HTTP 适配器的参考号由本机生成。原生服务的抽取和索引可能延迟，接受请求并不保证马上可见。

字段映射支持平面请求、嵌套对象读取、稳定字符串 ID 及可选 Bearer 令牌。没有标识用户和线程的返回值会被拒绝。复杂签名、多阶段异步状态机、二进制协议和专有 SDK 需要提供方一次性实现适配器。[独立服务及浏览器测试](../examples/verify_json_form.py) 演示完全不依赖 OpenCMAmemory 的服务。

## 插件发布与市场

[公开目录](../src/cma/catalog.json) 随版本一同发布，首个离线样例为 Otter。Studio 从随包分发的已审核 wheel 读取代码，选择引擎时才核对摘要并加载。发布者可维护自己的插件包或独立目录。第三方无需修改主仓库。将插件纳入官方目录仍需提交审核。公共 PyPI、远程账户和自动审核服务不属于该目录。

- 已安装的 `opencma.providers` 入口点自动成为卡片。启动时仅读元数据。重名、保留名或非法名称不会被自动启用。该入口默认使用无参工厂，重启后重新发现版本。若需要持久数据库路径或表单，使用下面的目录。
- 信任边界由本机管理员控制。选择 Python 插件相当于在本机运行该包的代码。确认发布者与来源，独立核对摘要并审查代码，避免以管理员权限运行。哈希只确认包内容的一致性。
- 轻量目录接受生成器结构的单模块纯 Python wheel，模块名为 opencma_NAME，导出 PROVIDER。额外依赖需提前安装。复杂包通过标准安装或独立 HTTP 服务接入。

在安装好 SDK 的环境中，可在主仓库之外按以下步骤尝试。

```bash
cma-provider init kiwi ./kiwi
python -m pip install build
python -m build ./kiwi --wheel -o dist
cma-provider publish dist/opencma_kiwi-0.1.0-py3-none-any.whl --registry ./shelf
# 在审查独立源码、wheel 及摘要后，将 REVIEWED_SHA256 设为可信值
cma-provider approve --registry ./shelf --sha256 "$REVIEWED_SHA256" --database path
cma-provider studio --registry ./shelf
```

--database path 表示由宿主为该插件提供 path 参数。第三方若需声明界面字段，可在 approve 阶段追加 --form form.json。下面的示例假定工厂接受 api_key 参数。只有 secret 字段会从持久化配置中排除。自定义表单项以字符串关键字传给工厂。

```json
{
  "title": "My Notes",
  "summary": "Connect a team notes store",
  "fields": [
    {"name":"api_key","label":"API key","required":true,"secret":true,"default":""}
  ]
}
```

## 反馈和自动路由

“有帮助”或“没帮助”绑定一次成功检索的回执。回执在当前进程内一小时有效，每个句柄最多保留 1,024 个未评分回执，每条只能使用一次。工作台只保存聚合计数。重新配置引擎会重置该来源的计数。自动选择默认关闭，开启后，每次检索只选当前来源的原生或混合视图之一。切换来源会关闭自动选择。工作台对两种视图的质量先验均为 0.5，先验权重为 4，平分按路由名排序。候选质量为 (4 × 先验质量 + 有帮助次数) / (4 + 总评分数)。默认扣除近期失败率。单次评分只改变选择依据，不训练底层模型。

应用端可在原有 auto 策略中添加 `"learn":true` 和 `"prior_weight":4`，调用 `app.feedback(hit["routing"]["id"], True)`。SDK 的评分默认在句柄内存中保存，界面额外按用户和线程持久化。可显式配置多个可比较的来源，费用及质量约束仍会生效。普通客户端若需跟随界面选择，启动时另设 OPENCMA_CLIENT_TOKEN，使用 RouterClient 连接同一地址并省略 engine。该令牌授予当前工作区已连接引擎的读写能力，不具备配置权限。只授予可信应用，后续连接也会对它可见。

## 迁移

- 工作台选择原生引擎，填入查询，展开“迁移与备份”。导出会重新执行一次检索，最多选择 64 条当前事实。在 CMA 卡片导入文件，按来源实例与记录 ID 去重。不要将外部不带 TTL 或删除标记的文本当成完整生命周期记录。
- 本地 CMA 卡片支持现有用户与线程的完整归档。恢复只接受新的空库。浏览器导入上限 32 MiB。归档是包含旧值的明文文件，仅用于受信任的存储迁移。摘要用来发现文件损坏，不证明发布者身份。
- SDK 可一次迁移多个用户和线程。历史、依赖、失活、过期时间、向量缓存、审计及写权限上限一起迁移。目标宿主必须显式设置匹配的授权，凭证、模型、外部账户和服务端权限不会自动复制。只在受信任的进程执行恢复，目标运行时仍需应用这些权限。过期记录按恢复时间清除。

```python
from cma import Access, Memory, export_workspace, restore_workspace

grants = [Access("alice", ("poster", "research"), True)]
with Memory("old.sqlite3") as old, Memory("new.sqlite3") as new:
    archive = export_workspace(old, grants=grants)
    print(restore_workspace(new, archive, grants=grants))
```

可将任意一侧改成 Memory(PostgresStorage(dsn))。SQLite 的向量以 float32 表示。跨数据库迁移时按目标格式转换，启用检索需使用相同模型和索引标识。厂商私有历史、图或向量需要厂商提供相应读写能力。
