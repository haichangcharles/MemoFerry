# 五个直接竞品｜现有增量、对方优势与下一步

2026-12-21 · [入口](./README.md) · [定位](./positioning-2026-12-21.md) · [能力证据与验收编号](./delivery-2026-12-21.md)

**最先对比 OpenMem。** 它与我们的用户任务最接近。MemFork 和 agmem 争夺版本协作场景，ContextGraph 争夺共享和权限场景，Memoria 争夺状态恢复场景。最有价值的验证是让用户在已有工具上试用第二个引擎，清楚看见写入目标与信息损失，最后可以切回。

仓库名链接到本次采用的固定快照。对方能力依据公开仓库与文档，未完成统一环境横评。“已有增量”指 OpenCMA 已提供、相对于对照工作流可额外演示的能力，未断言对方缺少等价实现。未知项先测再排期。目标项不得用作现成功能宣传。

## 一览

| 用户任务 | OpenMem | MemFork | agmem | ContextGraph | Memoria | OpenCMA 0.24 |
|---|---|---|---|---|---|---|
| 跨客户端或多 Agent | 多宿主 | 共享服务与交接 | 多仓协作 | 共享总线 | 多客户端 | REST、MCP，真机自动接续待验 |
| 选择外部 Memory Engine | 单活切换 | 待核 | 待核 | 待核 | 待核 | 多连接，逐请求选择 |
| 安装与配置 | 终端向导 | 客户端配置 | CLI、SDK | API 与管理面板 | 服务及宿主配置 | 图形表单，部分需预部署 |
| Git 分支和合并 | 待核 | 支持 | 支持 | 待核 | 数据库级 | 仅确认修订、线程和计划 |
| 查看与干预 | 诊断命令 | 终端观察 | 历史、Diff、图谱 | Dashboard | 审计 | Studio 与本地 Context Map 分开 |
| 迁移与恢复 | 切换需另迁移 | 自身历史 | Clone、Pull | 跨厂商待核 | 快照恢复 | 受管归档与有限事实导出 |
| 权限重点 | 待核 | 本地服务访问 | 待核 | 权限与订阅 | 待核 | 授权范围校验，外部撤权待测 |
| 自定义服务接入 | Provider | MCP 客户端 | SDK、MCP | HTTP、SDK、MCP | MCP | Provider 包、HTTP 协议、JSON 字段映射 |
| 多引擎统一评测 | 待核 | 待核 | 待核 | 待核 | 待核 | 只读题集和路由统计，完整选型待补 |
| 受限 Agent 自动适配与跨产品清理 | 待核 | 待核 | 待核 | 待核 | 待核 | 仅插件脚手架，隔离和清理待验 |

协议能连接客户端，并不说明能加载任意外部引擎。能切换数据库也不能直接推出可以切换记忆算法。

## 01　[OpenMem](https://github.com/bcmyguest/openmem/tree/c6a90b3b72f38fbe4230876742ea640ddace4666) · 整体替代风险最高

**对方先行**　向导面向 Claude Code、Codex、Cursor、OpenCode，包含 Hindsight、Mem0、Cognee，以及数据源索引、服务启停和诊断。[切换实现](https://github.com/bcmyguest/openmem/blob/c6a90b3b72f38fbe4230876742ea640ddace4666/cli/switch-memory-provider.mjs)区分了更换活跃 Provider 与数据迁移。优先学习首次安装和服务管理。

**我们已有的增量**　Studio 同时保留多张来源卡片，可批量连接、逐请求切换、检查路由，用表单接入非标准嵌套 JSON 服务。独立插件可以声明表单。现有只读题集可比较不同路由。多连接尚不表示并行融合。

**需要补齐**　D1 从零安装或接管，D4 切换前预览迁移覆盖、成本和损失，D5 处理重复 Hook 与旧服务，D7 按项目和 Agent 选择引擎。两边使用同样的空环境和同一批历史，从安装到切回记录每次人工步骤。若对方更快，定位阻力来自上游依赖还是我们的配置。

## 02　[MemFork](https://github.com/memforkdb/memfork/tree/dfc0fd0907b94fa2bfd5a2c5c989e556085ba7d5) · 工作交接和 Git 语义

**对方先行**　共享本地服务、多客户端配置、交接、分支比较与合并、同键冲突提示、跟随代码分支。用户只想在两个编程助手间接力时，它是首要对照。

**我们已有的增量**　同一工作台连接不同厂商服务，按来源检查检索与路由。受管记录能用图查看修订和依赖，通过预览计划暂停或修订节点。尚未证明这套可视化可直接操作 MemFork 私有分支。

**需要补齐**　D2 用真实客户端重做接续，D6 验证共同祖先、工作树隔离、无静默覆盖。先评估将 MemFork 自身封装为原生 Provider，避免重复实现其分支存储。比较新会话是否知道“已确认、仅试验、已废弃”三种状态。

## 03　[agmem](https://github.com/vivek-tiwari-vt/agmem/tree/473becb938a9f800ea632aa3ee8584876fd5e471) · 多人协作与可视化

**对方先行**　Clone、Pull、Commit、Diff 与 Merge；事件追加、事实冲突标记、过程性记忆择新。Web 能浏览历史和差异，提供图谱入口。继续核对哪些写操作可在浏览器完成。

**我们已有的增量**　跨引擎连接、非标准 API 表单、可独立分发的插件、受管节点的预览与提交。对相同问题可比较不同来源的输出。现有可视化编辑限授权范围。

**需要补齐**　D6 同时展示修改前后、受影响依赖和冲突决策。D7 对比同一任务的最终交付内容。用两条矛盾事实和一条依赖它们的建议测试，防止旧建议随合并重新生效。

## 04　[ContextGraph](https://github.com/AllenMaxi/ContextGraph/tree/b955088d7d5f2433db8106098abbd05d143f2d1e) · 共享总线与权限

**对方先行**　多 Agent 权限、订阅和 Dashboard，支持自托管后端、HTTP、MCP 与 SDK。优先看注册身份、关注关系和更新传播。

**我们已有的增量**　统一入口保留不同厂商的原生存储，支持显式路由、插件与字段映射，可将受管工作区跨 SQLite 和 PostgreSQL 恢复。此项能力不代表任意第三方库互通。

**需要补齐**　D2 建立按客户端、项目、来源的权限矩阵，撤权后检查搜索、事件、缓存、导出和已生成副本。D5 展示能核实的写入和外发范围。上游无法撤销的副本明确提示。

## 05　[Memoria](https://github.com/matrixorigin/memoria/tree/4dd41c8a77d18c0a6457b1c91be9d3d80094bb63) · 数据库级版本恢复

**对方先行**　基于 MatrixOne 的写时复制、快照、分支、合并、时间点恢复及审计。数据库原生恢复是重点学习对象。

**我们已有的增量**　用户可选不同服务与本地插件，受管工作区支持两种数据库间的归档恢复。可在不替换原有服务的条件下接入满足约束的 JSON API。

**需要补齐**　D4 和 D6 对每项功能标出原生、框架代管、近似模拟或不可用。用带过期、依赖和权限的快照验证恢复后继续写，核对失效项。接入时优先调用原生快照，资料不足时不承诺全量恢复。

## 间接竞品和供应商

| 项目 | 要借鉴或核查 | 框架的增量方向 |
|---|---|---|
| [Hermes Agent](https://github.com/NousResearch/hermes-agent/tree/db230aed6d41b1bd3e48133980a7b491474c0bee) | [插件契约](https://github.com/NousResearch/hermes-agent/blob/db230aed6d41b1bd3e48133980a7b491474c0bee/agent/memory_provider.py)与[生命周期](https://github.com/NousResearch/hermes-agent/blob/db230aed6d41b1bd3e48133980a7b491474c0bee/agent/memory_manager.py)。内置能力与单个外部 Provider 协作 | 让不同宿主独立连接多个来源，验证关闭、异步任务和权限边界 |
| [Letta](https://github.com/letta-ai/letta/tree/8816d3a8516893bfdc0fa14bfb1235226012e295) | 共享块、可编辑状态与文件版本。区分宿主内部共享与任意客户端接续 | 跨厂商选型、迁移和独立运行 |
| [CC Switch](https://github.com/farion1231/cc-switch/tree/411687cdb2cf0fac17e9c4f87b6d44414a3b55d1) | 表单、供应商配置、会话与切换流程 | 增加记忆实际读写、重复采集、迁移预览和证据检查 |

优先兼容 [Mem0](https://github.com/mem0ai/mem0/tree/01e71093f862b7a76d83384433f7be3a955da06e)、[Hindsight](https://github.com/hindsightai/hindsight/tree/2d0bbd5099bc9e232d76b88bd86351c4b228d0c1)、[EverOS](https://github.com/EverMind-AI/EverOS/tree/69e4c906ab9f8f5033996ba835260ec57103837d)、[MemCog](https://github.com/WeAgentAI/MemCog/tree/fff97b2d419039f083a0f27802e62e650d3b0fdc)、[LangGraph Store](https://github.com/langchain-ai/langgraph/tree/88bcebd3ffcc98d1ddc0ec80ce65283b8f43e99e)。以 [Cognee](https://github.com/topoteretes/cognee/tree/b5036bdf3873f182bfbb19baadd50cc7b30c78c8) 检验图结构导出边界。[LiteLLM](https://github.com/BerriAI/litellm/tree/985e8504153499d75cd1471405c24eb947c64166) 用于研究路由与错误映射，[VS Code](https://github.com/microsoft/vscode/tree/5752945b2d8eb4caadb1b01aa3dfd02858643701) 用于研究插件分发与退出。下一轮先冻结双方版本并记录定制配置，复现方法见[旧版交接的场景 A/B](./OpenCMA_Framework_Handoff_2026-12-21.md)。
