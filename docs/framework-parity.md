# 开源记忆框架的接口对照与复用

范围为 OpenCMAmemory 0.23.0。下表比对工程能力。[原生服务实测](verification-0.22.md)和[插件实测](verification-0.23.md) 单列实际运行的后端、模型与限制。

| 参考实现 | 复用或适配 | 仍有的差距 |
|---|---|---|
| [Mem0 异步接口](https://docs.mem0.ai/open-source/features/async-memory) 与 [元数据过滤](https://docs.mem0.ai/open-source/features/metadata-filtering) | AsyncMemory 与同步接口共用存储和读取规则。where 在取前 K 条、嵌入、投影之前生效。 | 单句柄串行。已支持数值范围、集合、存在性和嵌套逻辑。仍限顶层字段，未实现数组包含、字符串匹配和 Mem0 过滤表达式的完整互译。 |
| [Mem0 Python 源码](https://github.com/mem0ai/mem0/blob/main/mem0/memory/main.py) 的 get_all | 支持离线逐页导入可核验用户范围的文本事实。保留来源、标识和时间，重复导入相同内容无新增。 | 仅处理明确的记录子集。缺少实时同步、上游删除同步、代理独占记忆和完整事件历史。 |
| [Hindsight 文档标识和更新](https://hindsight.ai/oss/developer/api/retain) | 借鉴稳定来源标识。upsert 用用户、线程和 key 定位同一项，保留历史修订，支持预期修订号。 | 本地以一项事实为单位。未实现整份文档重提取及多个派生事实的联动更新。 |
| [LangGraph 持久化](https://docs.langchain.com/oss/python/langgraph/persistence) 与 [长期记忆命名空间](https://docs.langchain.com/oss/python/langchain/long-term-memory) | 保留外部运行状态与长期记忆的分工。直接使用 LangChain Core 的 BaseRetriever、Document 和 InMemoryVectorStore，支持线程内按元数据和策略读取。 | 提供 LangGraph 读取节点及 sqlite-vec、pgvector 持久化。尚未提供 LangGraph BaseStore 或检查点后端。 |

## 对标后的工程改动

- 检索前过滤已覆盖 SQLite 与 PostgreSQL。缺失字段、空值、布尔值、数值及回复父记录各自有回归测试。对不支持过滤的原生路由，包含该路由的回退链也会被拒绝。
- 原生查询保留后端语义。统一 API 可绑定用户、线程与允许的引擎，分别计量。托管路径支持来源、版本、失活、期限与预算控制。外部后端的权限、密钥和存储由部署者管理。
- 仍需补齐的工程能力包括持久化跨进程用量核算、可靠的跨库变更及删除同步、更多向量存储后端与非 Python SDK。现有 API 按宿主配置的质量先验、价格和实测延迟与失败率选择引擎。商业托管和统一账单仍由部署者负责。

## 实际依赖

运行时直接使用 Python sqlite3 事务、[asyncio.to_thread](https://docs.python.org/3/library/asyncio-task.html#asyncio.to_thread) 和 [PyPA entry points](https://packaging.python.org/en/latest/guides/creating-and-discovering-plugins/)。继续复用 PyStemmer 和可选 LangChain Core，不增加必装库。[原生适配与混合模式](engines.md) 支持调用官方 Mem0 与 LangGraph Store。Mem0 的实时排序会复核已导入记录，应用仍负责同步和删除。[Hindsight、EverOS 和 MemCog](providers-native.md) 已有原生与 CMA 混合接入。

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
