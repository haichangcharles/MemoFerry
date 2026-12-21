# OpenCMAmemory 工程交付范围

CMA 提供智能决策。框架只执行得到授权的操作，管理状态、存储、索引和交付。算法以同一份独立发行包实现，SDK、REST、MCP 和界面共用它的接口。保留 R33 为 Memory 的稳定默认值。新算法独立评测后按版本接入。

| 优先级 | 保留的工程项 | 追加的工程项 |
|---|---|---|
| P0 | Writer API、生命周期与 TTL、删除传播、版本兼容自动验收 | 统一 Context Plan、线程创建与恢复、状态变更、人工核准、模型 Provider |
| P1 | PostgreSQL 与本地存储、持久化向量检索、本地及云端嵌入、LangChain、LangGraph、MCP、依赖图 | OpenAI 与 Ollama、执行授权、图查询和显式失效、REST |
| P2 | Docker、部署、PyPI 打包、CI、文档、可观测性 | 反馈回执、Context Map 可视化及人工干预 |

研究端提供语义演化、冲突检测、自动线程选择、图关系推断、依赖失效范围、推荐与压缩、反思与策略更新。框架端负责验证操作、版本前提、原子性和访问边界。示例插件仅供验证接口。

## 0.21.0 工程验收

- SDK 可单换组件或整套 EngineSpec。安装外部发行包后按版本选择，旧的 Reader 和 Writer API 保留。默认读取器仍为 R33。
- [八阶段示例](../examples/managed_turn.py) 使用显式指令。写入、路由、依赖与反思插件输出提案，框架执行作用域校验、版本校验和事务。REST 和 MCP 的规划入口由宿主选择开启。
- [原生适配](engines.md) 覆盖 Mem0 和 LangGraph Store。外部数据保留与删除同步、Hindsight 原生接入和自动语义质量评测不在本次验收内。
