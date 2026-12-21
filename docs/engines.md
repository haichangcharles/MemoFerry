# 组合与替换算法

OpenCMAmemory 从 0.21 开始支持 Engine API 1。每个 Memory 实例单独注册插件，默认使用 CMA 和 r33。变更检索配置无需重写 SQLite 数据。插件在宿主进程中运行，只加载可信代码。用户和线程权限由调用方绑定，禁止从模型输出中加载 Python 包或授予权限。

## 从源码安装与验证

```bash
python -m pip install '.[ranking]' ./examples/engine_plugin
python examples/verify_engine.py
```

```python
from cma import EngineSpec, Memory
from cma.components import bm25_retriever, fuzzy_reranker, ordered_compiler

hybrid = EngineSpec("local", "1", retriever=bm25_retriever(),
                    reranker=fuzzy_reranker(), compiler=ordered_compiler())
s = dict(user_id="alice", thread_id="poster")
with Memory(":memory:", engines=[hybrid]) as m:
    m.upsert("poster red", key="color", **s)
    m.upsert("poster black", key="color", **s)
    runs = m.compare_engines("poster", engines=["cma", "local"], **s)
    print(runs["local"]["result"]["context"])
    print(m.search("poster", engine="cma", **s))
```

也可以直接传入 `Memory(retriever=..., compiler=...)`。通过 `set_engine` 切换实例默认算法，单次请求用 `engine=` 覆盖。切换回 `cma` 使用实例的默认 policy。只替换召回器时，r33 仍可能重排或压缩。要保持外部顺序可明确指定 `ordered_compiler()`，它只装入预算内的完整消息，返回的分数是名次倒数。

## 八个扩展点

| 阶段 | 输入 | 输出 |
| --- | --- | --- |
| thread_manager | TurnRequest，限定可用线程 | ThreadRoute，包含明确目标和建线程、暂停、恢复操作 |
| extractor | WriteRequest | 至多 64 条文本组成的 tuple，空 tuple 表示跳过 |
| writer | 每条事实的 WriteRequest | WriterSpec 提交 WriteOp 的 tuple，共享同一初始快照，重复键整批拒绝 |
| graph_manager | 目标线程、当前边和拟议 ContextPlan | LINK、UNLINK、INVALIDATE_DEPENDENTS、DEACTIVATE 或 EXPIRE_AT 操作组成的 tuple |
| retriever | RankRequest，当前用户、线程及授权候选 | 有序的 (id, score) 对组成的 tuple |
| reranker | RankRequest，上一步的记录和排名 | 只能删减或重排输入，分数必须有限 |
| compiler | ReaderSpec 的 ReadRequest | ReadResult，校验来源与上下文预算 |
| reflector | 单线程 TurnRequest，包含事件和反馈 | 与图管理相同的受限操作，需单独确认 |

除 WriterSpec 和 ReaderSpec，均使用 `Component(kind, name, revision, run)` 的同步回调。可用 `AsyncMemory` 异步调用。整套引擎通过 `opencma.engines` 注册，组件通过 `opencma.<kind>` 注册，读写协议沿用 [Reader](reader-api.md) 和 [Writer](writer-api.md)。[独立安装包](../examples/engine_plugin/pyproject.toml) 与 [校验示例](../examples/verify_engine.py) 展示按发行包名、版本、入口名称和修订号加载。生产复现还应锁定依赖和文件哈希。

## 执行与审计

原始 `add` 维持原有写入语义。`write` 只使用提取和写入组件，可用 `dry_run=True`。完整轮次用 `plan_turn`，反思用 `reflect`。两者都返回预览，空计划的 token 是 None。执行时必须提交同一授权集合和预览 token。令牌用于检测状态变化，权限仍由应用验证。反馈变化也会使计划失效。

```python
scope = dict(user_id="alice", allowed_threads=["poster"])
preview = m.plan_turn(text, **scope)  # 需已注册写入器或管理器
if preview["token"] and approved(preview):
    m.apply_plan(preview["plan"], token=preview["token"], **scope)
```

路由器可看到各授权线程的当前记录，休眠线程在明确恢复前隐藏内容。图管理与写入只读取选中线程。各操作有明确线程和版本边界，提交前重新验证。可安装示例写入插件后运行 [八阶段演示](../examples/managed_turn.py)。命令为 `python -m pip install ./examples/writer_plugin` 和 `python examples/managed_turn.py`。该示例使用显式线程标签，展示如何把两个独立发行包与应用提供的组件组合。更多异常路径见 [端到端测试](../tests/test_turns.py)。

`compare_engines` 对同一次读取的快照分别运行多个配置，无记忆写入或默认配置切换。内置检索可用全文索引，外部召回器使用已选版本、已过滤的最近 pool_size 条记录，默认 128，最大 2048。混合示例调用 rank-bm25 的 BM25Plus 和 RapidFuzz 的 WRatio。候选范围、预算与实际计算量需要在实验中另行报告。该接口只比较托管读取链路。完整系统评测需独立存储、逐轮重放、统计写入成本和生成成本。

## 原生调用与混合调用

| 模式 | 记忆存在哪里 | 排序来自哪里 |
| --- | --- | --- |
| `open_engine("cma", storage=...)` | OpenCMAmemory | 注册的读取配置 |
| `open_engine("mem0", client=client)` | 调用方提供的 Mem0 | 官方同步客户端 search |
| `open_engine("langgraph", client=store)` | 调用方提供的 LangGraph Store | Store.search，语义检索需配置索引 |
| `Memory(retriever=mem0_retriever(client))` | 受控导入的本地副本和外部 Mem0 | 官方实时命中与本地可见版本的交集，再由本地编译器选取 |

原生适配器统一 add、search、get_all 三项同步操作，返回 results 列表。原生分支保留各自的 ID 和评分，不提供 CMA 上下文、事务、版本或撤销保证。应用负责客户端创建、授权、付费、数据保留和关闭。Mem0 默认传 `infer=False` 写入已有事实，只有显式指定 `infer=True` 才请求模型抽取。原生 search 仍可能使用外部嵌入服务。这里的 LangGraph 适配范围是 Store。

```bash
python -m pip install '.[mem0,langgraph,local]' qdrant-client==1.20.1
python examples/verify_mem0.py
python -m unittest discover -s tests -p test_native.py -v
```

[离线示例](../examples/verify_mem0.py) 使用官方 mem0ai 2.2.1、本机 Qdrant、回环地址上的字符特征嵌入。示例验证接入和隔离，未启用模型抽取、可选 spaCy 和 FastEmbed 功能。

```python
from cma import Memory, open_engine, mem0_retriever
from cma.components import ordered_compiler

# client 是应用预先配置的同步 mem0.Memory
native = open_engine("mem0", client=client)
s = dict(user_id="alice", thread_id="poster")
native.add("poster color is black", **s)
print(native.search("poster color", **s))
with Memory(":memory:", retriever=mem0_retriever(client),
            compiler=ordered_compiler()) as m:
    m.import_mem0(native.get_all(**s), run_id=s["thread_id"], **s)
    print(m.search("poster color", **s)["context"])
```

映射固定为 user_id 与 run_id，run_id 等于本地 thread_id。只接收未设置 agent_id 的记录。混合检索向 Mem0 发送查询和当前范围，按源 ID、原文、用户和线程核对，再映射回本地 ID。仅导入的一页与第一批实时命中参与交集，默认分别最多 64 条，最多可指定 128 条，可能不足 K 条。历史查询应使用独立本地引擎。上游变更、删除、到期和权限变化需要应用显式同步。外部服务随时可能变化，同快照比较只冻结本地部分。请在论文中分别标明原生、导入、混合三种条件。

```python
from cma import open_engine
from cma.providers import embedding_model
from langgraph.store.memory import InMemoryStore

store = InMemoryStore(index={"dims": 128, "embed": embedding_model("local", dimensions=128),
                             "fields": ["memory"]})
native = open_engine("langgraph", client=store)
native.add("poster is black", user_id="alice")
print(native.search("poster", user_id="alice"))
```
