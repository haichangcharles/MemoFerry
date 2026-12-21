# MemoFerry 版本与使用说明

[快速开始](../README.zh-CN.md) · [工作台](studio.md) · [SDK](sdk.md)

MemoFerry（原 OpenCMAmemory）是一个可自托管的记忆与上下文路由框架。应用使用一套接口，在多个提供方之间切换。CMA 是内置的自研引擎，用户也可以独立使用第三方引擎。

## 0.29.0 本机引擎、自动接续与历史库

[打开 0.29 操作指南与验证记录](verification-0.29.md)。使用本机模型部署 Hindsight 与 EverMemOS，按恢复点试用另一引擎。Claude Code 和 Codex 可在批准项目 Hook 后共享指定记忆和最近工作。建议在个人设备和临时项目中先验证一遍。

## 0.28.0 项目接入与版本管理

从引擎市场启动本地 Mem0 OSS，在「版本、分支与合并」中审阅差异。连接编程客户端后，用只读 MCP 工具按 Git 分支读取授权的最新值。参见[使用与验证](verification-0.28.md)。

## 0.27.0 多引擎工作台

通过 **Memory Doctor** 排查重复提交与 Hook，在 **跨引擎迁移与回退** 中选择事实、创建副本、恢复原路由。需要让其他 Agent 接手时，使用 **交接给其他 Agent** 授予单次读取权限。详见[图解、实测及限制](verification-0.27.md)。

## 0.26.0 与 OpenMem 交换记忆

进入 **CMA → 迁移与备份 → 与 OpenMem 交换记忆**。选择单个库的 PMM v1 JSON 或 JSONL 文件，填写稳定的来源实例名，预览新增、已有、重复和冲突数量。核实所有记录均可放入同一个目标线程后再确认。建议用独立的试用线程。来源库名无法证明原始线程归属，特别是 Mem0 同一用户下的不同 run_id。

只迁移文本并在本地保留来源标识。文件上限 32 MiB、10,000 条。提交时重新检查相关记录，发现冲突就整批拒绝。支持导出单库 JSON 并在下载前核对省略数量。完整历史备份仍应使用受管归档。[操作与限制](verification-0.26.md)

## 0.25.0 源码桥接与冲突提示

启动工作台后，可按本机试用、已有服务、本地源码与桥接、已连接筛选。首次体验可选 Otter。已有服务优先选同名连接器，其次尝试 JSON API 表单。具备 Linux 用户命名空间、Git、bubblewrap 等条件时，agmem 可从市场确认下载、验证并启用。新库与原有仓库分开保存。

需要检查项目中重复的记忆 Hook 和 MCP 配置时，运行 `python3 start_studio.py --project /项目目录`。只读取指定目录中的六个已知配置位置，显示数量和待核对文件。不会接管已有服务。命令行可运行 `cma-provider doctor --project /项目目录`。

给 Coding Agent 的任务限定在提交候选适配文件。Linux 隔离模式下，受控编辑脚本看不到 SDK 工作区和用户数据。仍需由可信操作者核对并启用。请勿把全盘写权限与审批权一并交给外部 Agent。Mac 可以直接用现有表单和工作台，离线隔离桥接需要受支持的 Linux 主机。

[桥接命令与范围](bridges.md) · [实测与已知限制](verification-0.25.md)

## 0.24.0 图形工作台

Mac 用户可打开仓库中的 Start.command，或在仓库根目录运行 `python3 start_studio.py`。首次体验直接启用 Otter。使用“批量接入”一次连接多个来源，再用“CMA 混合”切换检索视图。

[操作、插件发布及迁移](studio.md) · [三家实测及局限](verification-0.24.md)

## 0.23.0 按名称接入

先阅读[使用和发布第三方引擎](provider-guide.md)与[独立实测](verification-0.23.md)。在仓库中执行以下命令即可体验独立引擎、CMA 组合与自动选路。

```bash
python -m pip install '.[server,router]'
python -m pip install ./examples/otter
python examples/verify_switch.py
```

```python
from cma import OpenCMAMemory

with OpenCMAMemory(engine="otter", user_id="alice") as m:
    m.add("海报使用黑色")
    print(m.search("海报", engine="otter/cma")["context"])
```

自定义提供方在框架外单独发布。应用可按名称加载已安装插件，或通过指定地址和令牌连接兼容的远程服务。切换不自动搬迁数据。

## 0.22.0 路由与混用

- 在仓库中运行 `python examples/router.py` 验证进程内调用。运行 `python -m pip install '.[server,router]'` 和 `python examples/gateway_demo.py` 即可在本地启动临时 HTTP 网关并完成写入、检索和授权验证。
- 用 `client.catalog()` 查看授权引擎和支持的操作，用 `client.search("Atlas", engine="hindsight/native")` 选择已配置的引擎。切换到 `hindsight/cma` 后，框架复核导入记录的来源和当前版本，再编译上下文。路由名称由宿主指定。[六条真实路由示例](../examples/verify_router.py)
- [Hindsight、EverOS、MemCog](providers-native.md) 与 [Mem0、LangGraph Store](engines.md) 按需安装。切换路由不会自动搬迁记忆。托管混合查询需显式导入。应用负责跨库更新和删除。
- [路由协议](router.md) 包含按用户和线程授权、操作限制、显式查询回退、用量和高级过滤。计数随进程重启清零。第三方未报告的 token 用量保持未知。网关需自行部署和管理凭据。
- [实测记录](verification-0.22.md) 包含固定源码版本、测试环境、异常和适用范围。第三方检索与 CMA 共享数据的方式会影响测量口径。

## 本地快速接入

在仓库目录执行 `python -m pip install .`，再运行 `python examples/quickstart.py`。默认无需模型和密钥。

```python
from cma import Memory

with Memory(":memory:") as m:
    s = {"user_id": "alice", "thread_id": "poster"}
    m.add("我想要一个红色的海报", **s)
    m.add("还是黑色更好", **s)
    print(m.search("现在海报是什么颜色？", **s)["context"])
    print(m.explain())
    print(m.search("最初的海报是什么颜色？", **s)["context"])
```

把 `:memory:` 换成文件路径即可持久化。也可以直接用 `Memory()`，默认位置为 `~/.cma/memory.sqlite3`。请保护包含明文的数据库及导出文件。调用方负责认证和线程分配，省略线程只会查询 default。

- 需要确定性更新时，给前后两条消息传入相同的 `key="poster.color"`。自然语言自动识别只支持部分中英文表达。可用 `auto_update=False` 关闭。
- 用户的带键记录之后紧跟的无键助手回复会绑定这条记录的版本。更新时旧回复从当前检索中退出。删除原记录会连带删除这些回复。若后续消息可能独立，可用 `link_replies=False` 关闭。
- 交给模型的是 `context` 或 `messages()`。用 `history(id, **s)` 审计历史，用 `version="previous"` 取前一版，用 `as_of=seq` 查看指定写入时点。
- `Memory` 默认使用 R33。切换策略只影响当前实例。升级包前先执行 `m.backup("before.db")`，在副本上验证。新策略通过[独立插件接入](reader-api.md)。默认版本只代表此 SDK 的内置选择。
- 默认用 448 个 UTF-8 字节限制上下文。传入真实分词函数后按 token 计。可选 LangChain 集成使用 `python -m pip install '.[langchain]'`。接入外部嵌入服务时须核对隐私和费用。

## 0.19.0 常用操作

- 用 `python -m cma.info` 查看本地安装版本、代码指纹、读取接口版本和 SQLite 目标版本。
- 用 `m.upsert("海报用黑色", key="poster.color", metadata={"project": "海报"}, **s)` 写入状态。重复写入同一内容和元数据会返回 UNCHANGED。并发更新可指定 expected_revision。
- 用 `m.compare("海报颜色", candidate="r26", where={"project": "海报"}, **s)` 对同一批候选运行两种策略。用 `m.search("海报颜色", policy="r26", **s)` 单次试用。两者都保持默认策略不变。
- 在异步应用中使用 `async with AsyncMemory(...) as m`，对读写调用加 await，m.explain() 直接读取当前任务的诊断。取消等待后写入仍可能完成。
- 从 Mem0 迁移时先核对[支持范围与保留策略](framework-parity.md)。0.20.0 可选保留明确的绝对过期时间。

## 0.21.0 算法接入

默认 CMA 和 R33 保持不变，八个阶段可以按需替换。[接入文档](engines.md) 包含 Mem0 原生调用、实时交集检索、LangGraph Store 和独立插件。运行下面的命令可在本地比较两种读法，并演示线程恢复、版本更新、依赖失效、人工审核和切回 CMA。

```bash
python -m pip install '.[ranking]' ./examples/engine_plugin ./examples/writer_plugin
python examples/verify_engine.py
python examples/managed_turn.py
```

示例采用显式指令演示插件编排。实际语义判断和自动化决策取决于接入的算法。

## 0.20.0 工程入口

先备份数据库并退出旧进程。普通历史沿用 schema 3。启用生命周期、计划、向量持久化、反馈或读取回执后会进入 schema 4，降级旧包须恢复备份。算法切换可直接回到 r33。

- [写入插件](writer-api.md) 和 [读取插件](reader-api.md) 独立安装、显式选择，避免 SDK 与研究版本绑定。
- [Context Plan](context-plan.md) 将授权线程内的多个操作原子提交。运行 python examples/context_plan.py 查看固定案例。
- [服务与可视化](service.md) 包含本地 Web 界面、REST 权限、MCP 工具和回执。首次使用先按说明创建独立令牌文件。
- [存储](storage.md) 包含 PostgreSQL、pgvector 与 sqlite-vec。[模型适配](providers.md) 提供按需加载的 OpenAI、Ollama 和本地向量接口。
- [部署](deployment.md) 包含 Docker、跨版本测试和制品核验。默认安装无需模型密钥。
