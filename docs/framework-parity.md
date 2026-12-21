# 开源记忆框架的接口对照与复用

范围为 OpenCMAmemory 0.21.0 的本地 Python SDK。下表比对公开文档、数据结构与本仓库测试，未在其他系统上跑模型或质量评测。

| 参考实现 | 复用或适配 | 仍有的差距 |
|---|---|---|
| [Mem0 异步接口](https://docs.mem0.ai/open-source/features/async-memory) 与 [元数据过滤](https://docs.mem0.ai/open-source/features/metadata-filtering) | AsyncMemory 与同步接口共用存储和读取规则。where 在取前 K 条、嵌入、投影之前生效。 | 单句柄串行。仅支持顶层标量等值且全部满足。需要范围、集合、嵌套逻辑时应专门扩展。 |
| [Mem0 Python 源码](https://github.com/mem0ai/mem0/blob/main/mem0/memory/main.py) 的 get_all | 支持离线逐页导入可核验用户范围的文本事实。保留来源、标识和时间，重复导入相同内容无新增。 | 仅处理明确的记录子集。缺少实时同步、上游删除同步、代理独占记忆和完整事件历史。 |
| [Hindsight 文档标识和更新](https://hindsight.ai/oss/developer/api/retain) | 借鉴稳定来源标识。upsert 用用户、线程和 key 定位同一项，保留历史修订，支持预期修订号。 | 本地以一项事实为单位。未实现整份文档重提取及多个派生事实的联动更新。 |
| [LangGraph 持久化](https://docs.langchain.com/oss/python/langgraph/persistence) 与 [长期记忆命名空间](https://docs.langchain.com/oss/python/langchain/long-term-memory) | 保留外部运行状态与长期记忆的分工。直接使用 LangChain Core 的 BaseRetriever、Document 和 InMemoryVectorStore，支持线程内按元数据和策略读取。 | 提供 LangGraph 读取节点及 sqlite-vec、pgvector 持久化。尚未提供 LangGraph BaseStore 或检查点后端。 |

## 实际依赖

运行时直接使用 Python sqlite3 事务、[asyncio.to_thread](https://docs.python.org/3/library/asyncio-task.html#asyncio.to_thread) 和 [PyPA entry points](https://packaging.python.org/en/latest/guides/creating-and-discovering-plugins/)。继续复用 PyStemmer 和可选 LangChain Core，不增加必装库。[原生适配与混合模式](engines.md) 支持调用官方 Mem0 与 LangGraph Store。Mem0 的实时排序会复核已导入记录，应用仍负责同步和删除。Hindsight 仅为标识设计参考。

## 迁移 Mem0 事实

只接收可信来源的一页列表或带 results 的对象。每行必须包含 id、user_id、memory。agent_id 和 run_id 必须与本次声明一致，源记录若有 thread_id 也必须匹配。不同来源范围应映射到不同目标线程。源 agent_id 和 run_id 是导入检查条件，导入后访问边界由目标用户与线程控制。应用负责身份验证和授权。

```python
from cma import Memory

page = {"results": [{"id": "m1", "user_id": "alice", "agent_id": "writer",
                     "memory": "Prefers short summaries."}]}
scope = dict(user_id="alice", thread_id="writer")
with Memory(":memory:") as m:
    m.import_mem0(page, agent_id="writer", **scope)
    again = m.import_mem0(page, agent_id="writer", **scope)
    assert again["results"][0]["event"] == "UNCHANGED"
    print(m.get_all(where={"source": "mem0"}, **scope))
```

每页一个事务。调用方负责分页。源记录按 tool 写入，避免充当原始用户指令。源时间保存在 metadata.mem0 下，as_of 使用本地写入序号。保留 mem0: 键前缀给导入器。已知记录内容变更默认报错，人工确认来源顺序后可用 on_conflict="replace" 追加修订。导出前需先核实来源保留策略。默认拒绝带期限、删除标记或重复 ID 的页面。传 preserve_expiry=True 或 CLI --preserve-expiry 可选择导入有期限的事实。须提供未来的 UNIX 秒或带时区的绝对时间。发现多个期限时保留最早时间。已到期、缺少时区的日期和删除事件仍整页拒绝。上游若已去掉生存期或删除信息，框架无法推断。后续导入缺少某行也不会自动删除已导入内容。

## 当前交付范围

参阅[框架清单](framework-roadmap.md)、[计划执行](context-plan.md)、[存储](storage.md)和[部署](deployment.md)。未覆盖的场景包括上游持续同步、无人访问时的定时物理销毁、自动全库向量索引和托管账号系统。
