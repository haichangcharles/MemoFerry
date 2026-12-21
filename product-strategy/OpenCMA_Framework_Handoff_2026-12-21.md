# OpenCMA 框架｜开源竞品、产品决策与开发交接

2026-12-21 · 框架基线 v0.23.0 · [仓库快照](https://github.com/haichangcharles/OpenCMAmemory/blob/464e737361c04f017312e73ffe5f27ac659a5854/README.md) · 仅讨论框架。CMA 是可选引擎，算法研发与论文跑分由其他会话负责。

## 复制给开发 Session

> 请先读本文，核对当前分支、未提交改动和 v0.23.0 之后的变更，保留其他会话的工作。优先复现 OpenMem 的安装与切换、MemFork 的跨客户端交接、Hermes 的外部插件接入。按第 3 节逐项标记已有、部分、缺失、未验证，附代码路径和运行证据。先用第 5 节的两个场景找出最影响使用的缺口，再按实际缺口迭代。新增引擎走仓库外 Adapter，通用框架改动单独审查。每轮保留版本、命令、日志、失败、回退方法和下轮状态。只在隔离环境中测试，勿改真实客户端、读取真实密钥或清理用户原有数据。本文不授权付费调用、发布或删除。

## 1｜产品决策

**让用户敢试一个新引擎，试完能比较、能切回、能干净退出。** 首发优先服务正在同时使用多个 Coding Agent、且已有记忆插件的开发者。最有辨识度的体验是打开一个项目就能看清谁在读、谁在写、数据存在哪里，切换前知道会保留和丢失什么。

- 跨 Session 是状态延续。跨 Agent 还要解决授权、写入归属、采集与注入。两个客户端能连同一数据库，只证明传输可达。
- 切换默认只改变后续路由。历史重建、迁移、停用和卸载各有独立操作。原始记录按用户授权保留，删除与到期约束随派生副本执行。
- 每个引擎默认原生运行。一次写入明确一个目标，用户主动开启并行试验后才分发数据。读时筛选不回写原始记录。比较模式隔离副作用，先展示外发范围与费用。
- 版本管理分清事实修订、可见性、项目快照、共同祖先和合并。历史查询不能替代工作状态恢复。可视化调配应能预览变更、确认、撤销并追溯来源。
- 获客假设是跨 Agent 续接与冲突诊断。留存假设是能随时更换引擎并保留工作。用首次成功时间、第二次主动使用、成功回退率、独立插件贡献验证。Stars 只记录传播结果。
- 延后 Rust 重写。早期 0.21 的合成测试包含默认检索引擎，无法说明 Router 本身开销。用相同请求比较直连与经过网关的配对延迟、并发吞吐及资源占用。

## 2｜GitHub 对照清单

点击项目名打开固定提交。17 项含自身基线、直接竞品、架构参考和待接入供应商。表内记录公开说明、源码观察或对照方向，最后一列均为待执行任务。固定提交用于复查，不代表本轮已运行该提交。优先对比同一用户任务，未查到的能力记为未知。

| 仓库及提交 | 角色 | 参考点 | 开发时核查 |
|---|---|---|---|
| [MemFork](https://github.com/memforkdb/memfork/tree/dfc0fd0907b94fa2bfd5a2c5c989e556085ba7d5) · `dfc0fd0` | 直接竞品 | 多客户端共享本地服务，handoff、分支、冲突合并 | 用两个独立客户端交接未完成任务，制造同键冲突，检查能否拒绝静默覆盖。 |
| [Memoria](https://github.com/matrixorigin/memoria/tree/4dd41c8a77d18c0a6457b1c91be9d3d80094bb63) · `4dd41c8` | 版本存储 | 数据库快照、写时复制分支、时间点恢复 | 验证恢复后能否继续写。记录哪些操作依赖原生数据库，不能直接承诺给所有引擎。 |
| [agmem](https://github.com/vivek-tiwari-vt/agmem/tree/473becb938a9f800ea632aa3ee8584876fd5e471) · `473becb` | 直接竞品 | 按记忆类型合并，Web 历史、Diff 和图谱 | 对比事件追加与事实冲突，区分只读查看和可执行的合并预览。 |
| [ContextGraph](https://github.com/AllenMaxi/ContextGraph/tree/b955088d7d5f2433db8106098abbd05d143f2d1e) · `b955088` | 共享运行时 | 权限、订阅、共享范围、Dashboard | 用两个身份检查撤权后查询、事件订阅和缓存是否仍泄露内容。 |
| [OpenCMAmemory](https://github.com/haichangcharles/OpenCMAmemory/tree/464e737361c04f017312e73ffe5f27ac659a5854) · `464e737` | 自身基线 | 0.23.0 插件、网关、路由、管理界面 | 先比对开发分支与本快照的差异，已通过的功能补回归用例即可。 |
| [CC Switch](https://github.com/farion1231/cc-switch/tree/411687cdb2cf0fac17e9c4f87b6d44414a3b55d1) · `411687c` | 交互参考 | 供应商表单、应用配置、切换和会话管理 | 录制从首次启动到切换的全流程，检查配置变更预览、旧设置保留及恢复。 |
| [OpenMem](https://github.com/bcmyguest/openmem/tree/c6a90b3b72f38fbe4230876742ea640ddace4666) · `c6a90b3` | 首要直接竞品 | 统一向导、索引器、可替换 Provider。切换命令明确不迁移数据 | 对比从空环境安装、切换、重索引和回退的总步骤。[切换源码](https://github.com/bcmyguest/openmem/blob/c6a90b3b72f38fbe4230876742ea640ddace4666/cli/switch-memory-provider.mjs) |
| [Hermes Agent](https://github.com/NousResearch/hermes-agent/tree/db230aed6d41b1bd3e48133980a7b491474c0bee) · `db230ae` | 协议参考 | 内置记忆可与一个外部 Provider 并存，统一生命周期 | 对照 [Provider](https://github.com/NousResearch/hermes-agent/blob/db230aed6d41b1bd3e48133980a7b491474c0bee/agent/memory_provider.py) 和 [Manager](https://github.com/NousResearch/hermes-agent/blob/db230aed6d41b1bd3e48133980a7b491474c0bee/agent/memory_manager.py) 检查后台写入、超时、关闭和插件工作量。 |
| [Letta](https://github.com/letta-ai/letta/tree/8816d3a8516893bfdc0fa14bfb1235226012e295) · `8816d3a` | 平台参考 | 共享记忆块、权限与可编辑状态 | 分别验证同一宿主内共享和跨独立客户端共享，分清文件版本与运行时状态。 |
| [Mem0](https://github.com/mem0ai/mem0/tree/01e71093f862b7a76d83384433f7be3a955da06e) · `01e7109` | 首发适配 | SDK 的 add、search 与过滤条件 | 本地与托管分开验证。检查双用户隔离、提取后文本变化、删除与重复写入。 |
| [Hindsight](https://github.com/hindsightai/hindsight/tree/2d0bbd5099bc9e232d76b88bd86351c4b228d0c1) · `2d0bbd5` | 首发适配 | retain、recall、bank 与标签 | 映射项目和用户权限，测试写后可见性、召回预算及不同 bank 的数据隔离。 |
| [EverOS](https://github.com/EverMind-AI/EverOS/tree/69e4c906ab9f8f5033996ba835260ec57103837d) · `69e4c90` | 首发适配 | API、MCP 与客户端插件 | 验证 add、flush、检索，检查原有 Hook 与框架重复采集。按版本核对 EverMemOS 名称。 |
| [MemCog](https://github.com/WeAgentAI/MemCog/tree/fff97b2d419039f083a0f27802e62e650d3b0fdc) · `fff97b2` | 研究源码适配 | 独立进程处理会话与读取记忆页 | 固定上游版本、运行目录和依赖。验证 Worker 重启和数据隔离，标注离线限制。 |
| [Cognee](https://github.com/topoteretes/cognee/tree/b5036bdf3873f182bfbb19baadd50cc7b30c78c8) · `b5036bd` | 候选适配 | OpenMem 列出的另一种后端 | 作为跨框架接入对照，实测图谱索引和导出能保留哪些关系。 |
| [LangGraph Store](https://github.com/langchain-ai/langgraph/tree/88bcebd3ffcc98d1ddc0ec80ce65283b8f43e99e) · `88bcebd` | 轻量接口对照 | 按 namespace 组织读写 | 分开测试内存和持久化实现，验证重启行为。 |
| [LiteLLM](https://github.com/BerriAI/litellm/tree/985e8504153499d75cd1471405c24eb947c64166) · `985e850` | 路由参考 | 统一请求与供应商差异处理 | 研究能力声明、错误映射与成本记录。写入超时不可盲目换引擎重试。 |
| [VS Code](https://github.com/microsoft/vscode/tree/5752945b2d8eb4caadb1b01aa3dfd02858643701) · `5752945` | 生态参考 | 插件清单、发现、安装、禁用与卸载 | 借鉴贡献点和生命周期，分离插件文件、用户设置、运行数据。 |

**关键判断**　OpenMem 已把多引擎配置和切换做成产品。MemFork 已覆盖跨客户端与版本操作。agmem 已有历史可视化。最值得验证的组合是跨引擎切换时保留可追溯状态，同时让用户知道哪些旧插件仍在写入。当前调研不足以宣称市场独有。

## 3｜OpenCMA 差距表

“有记录”指仓库已有测试报告。“已提供”指接口或文档可见。“待验”可能已由其他会话实现。优先级为产品建议。

| 任务 | 当前证据与边界 | 对照项目 | 下一步验收 |
|---|---|---|---|
| P0 独立插件 | 有记录。Otter 在仓库外生成、打包、安装与发现，示例未发布公共 PyPI | Hermes、VS Code | 新引擎仅增加独立包，核心文件、锁文件、全局 Python 均无改动 |
| P0 安装与配置 | 已提供 CLI 目录、版本与哈希固定。路由控制台可浏览、查询，文档注明只读 | OpenMem、CC Switch | 从空环境完成安装或连接已有服务，按表单配置、测试、启用，失败恢复旧设置 |
| P0 运行隔离 | 进程内插件继承宿主权限。独立包解决代码组织，权限隔离待验 | Hermes | 强制只读核心，独立依赖、数据和凭据范围。越界测试应被系统拒绝 |
| P0 引擎适配 | 0.23 有 Mem0、LangGraph 记录。三个其他引擎见下方边界 | OpenMem | 每个发布组合记录上游版本、系统、启动前提和失败恢复。声明可连接或可托管 |
| P0 跨客户端接续 | REST、MCP 与按范围授权已提供，真实双客户端自动交接待验 | MemFork | 新客户端无需复制摘要即可恢复决策、未完成项及证据，陌生项目读不到 |
| P0 环境诊断 | 历史 Hook、重复写入、接管与卸载闭环待验 | CC Switch、OpenMem | 发现重复写入，区分资源归属，卸载只撤回受管改动 |
| P0 数据连续性 | facts.v1 每页最多 128 条当前事实。跨原生库文本复制有损 | OpenMem、Memoria | 超过一页时显式标明覆盖率，预览丢失项，失败可恢复，源库保持可用 |
| P1 版本调配 | 事实修订、时间点查询、计划预览和节点操作已提供。完整分支继承与项目恢复待验 | agmem、MemFork | 从共同祖先分叉，同键冲突人工选择，恢复后可继续写，保留来源 |
| P1 算法选型 | 已提供固定问题集、必含与禁含文本、延迟及失败统计 | OpenMem、LiteLLM | 相同输入、预算、授权和索引完成条件下对比；输出证据、成本和失败，未知费用单列 |
| P1 社区发布 | 示例目录、独立分发和远端安装有记录 | VS Code | 第三方独立发布、用户固定版本、升级失败回退，禁用后无残留进程 |

### 复核入口

- [Provider 协议及迁移限制](https://github.com/haichangcharles/OpenCMAmemory/blob/464e737361c04f017312e73ffe5f27ac659a5854/docs/provider-guide.md) · [HTTP 示例](https://github.com/haichangcharles/OpenCMAmemory/blob/464e737361c04f017312e73ffe5f27ac659a5854/examples/http_provider.mjs) · [配置示例](https://github.com/haichangcharles/OpenCMAmemory/blob/464e737361c04f017312e73ffe5f27ac659a5854/examples/engine_config.json) · [路由协议](https://github.com/haichangcharles/OpenCMAmemory/blob/464e737361c04f017312e73ffe5f27ac659a5854/docs/router.md)
- [REST、MCP 和控制台](https://github.com/haichangcharles/OpenCMAmemory/blob/464e737361c04f017312e73ffe5f27ac659a5854/docs/service.md) · [计划执行与权限](https://github.com/haichangcharles/OpenCMAmemory/blob/464e737361c04f017312e73ffe5f27ac659a5854/docs/context-plan.md) · [可视化页面](https://github.com/haichangcharles/OpenCMAmemory/blob/464e737361c04f017312e73ffe5f27ac659a5854/src/cma/map.html)
- [0.23 测试记录](https://github.com/haichangcharles/OpenCMAmemory/blob/464e737361c04f017312e73ffe5f27ac659a5854/docs/verification-0.23.md) · [0.22 上游测试记录](https://github.com/haichangcharles/OpenCMAmemory/blob/464e737361c04f017312e73ffe5f27ac659a5854/docs/verification-0.22.md) · [实际版本及运行前提](https://github.com/haichangcharles/OpenCMAmemory/blob/464e737361c04f017312e73ffe5f27ac659a5854/docs/providers-native.md)
- 0.22 的 Hindsight、EverOS、MemCog 记录包含预置数据和独立上游检查。0.23 没有对三者重新完成模型驱动全链路验证。Otter 的两道修订题依赖显式关系。两类结果都不能推出任意用户一键安装成功，或算法质量领先。

## 4｜接入架构与首发边界

**首发由框架团队维护适配。** 用户不必等上游作者响应。推荐先交付 Mem0 和 Hindsight 两种不同部署路径，加上本地无密钥体验。随后回归 EverOS、MemCog、LangGraph Store，并接入 MemFork 验证 MCP 路径。名单是候选目标，每个通过验收的版本独立标注。

| 接入方式 | 用户需要做什么 | 框架承担什么 | 失败时的退路 |
|---|---|---|---|
| 预置 Provider | 选择连接已有实例或新建，填写必要参数 | 版本检测、依赖计划、配置表单、健康检查、卸载清单 | 保留原有配置 |
| HTTP | 选择模板或映射请求与返回字段 | 验证认证、分页、稳定 ID、权限和错误 | 复杂鉴权或异步流程交独立 Adapter |
| MCP | 导入服务，确认工具与权限 | 发现工具、映射读写、测试隔离和删除语义 | 只开放验证通过的操作 |
| SDK | 选择适配包 | 固定官方 SDK 版本、隔离依赖、转换数据与错误 | 独立 Worker |
| 只有研究源码 | 提供仓库和版本 | 由 Coding Agent 在专用工作区封装入口，固定源码并保留复现命令 | 缺持久化或在线接口时仅标为可评测 |

**插件开发契约**　现有 ProviderSpec 需要 search，可选 add、get_all、answer。建议新增配置字段类型、敏感值引用、运行方式、支持平台、同步或异步、数据权限、导出范围、卸载归属等声明。区分原生、框架代管、近似模拟、不支持、未验证。异步提取分别记录已接受、已入库、可检索。现有一次性同步检查不能覆盖所有引擎。

**Coding Agent 边界**　框架开发任务和新增适配任务分开。适配时提供只读 SDK、只读上游快照、独立可写目录、临时数据和最小凭据。限制由受控进程或沙箱执行。普通虚拟环境、文件哈希及提示词都无法单独限制写权限。接入新 Provider 遇到协议缺口时，输出最小复现和独立框架变更提案。禁止由安装过程直接打补丁。外部 Agent 若保留完整主机权限，界面应提示未隔离。

**管理与卸载**　登记每项配置、Hook、服务、路径和原值。区分本工具创建、显式接管、只读发现、归属未知。先做诊断与差异预览，默认保留数据库。用户后续改过的配置需要逐字段合并或交由用户处理。只认领自身修改，禁止用历史配置整文件覆盖。写入超时先核实回执，避免自动重试导致双写。

## 5｜开发 Session 首轮复现任务

### A．接续一次真实工作，检验共享是否有效

1. 在隔离项目 Alpha 中由客户端 A 保存三条记录。初始方案是 SQLite，随后提出 Rust 试验，最终决定继续 Python 并保留 SQLite。待办是测试引擎切换。项目 Beta 保存冲突决策作为隔离对照。
2. 关闭 A，在客户端 B 新 Session 里只问“现在用什么方案，为什么，下一步做什么”。核对当前决策、试验状态、证据引用与待办，个人资料、其他项目和凭据均不应进入上下文。
3. 再开全新 Session，追问旧方案与决策来源。检查是否能解释变化、是否出现重复注入。分别标记手动调用、宿主自动采集与自动恢复。两个模拟 HTTP 客户端只算协议验证。
4. 将本次产品讨论作为第二个样例。期望自动恢复本框架会话的范围、已核验竞品、首发缺口和测试边界，无需用户重新手写交接文档。

### B．安装、试用、切回、清理，检验能否放心试新引擎

1. 在临时环境预置独立安装的旧 Hook、无关配置及测试数据，记录初始进程、配置和依赖清单。模拟冲突，不扫描真实私人目录。
2. 分别用 OpenMem 和本框架安装或连接两个相同版本的引擎。记录步骤、手填字段、命令数、依赖、冷启动、首次成功读写及重启结果。分开报告已有服务和全新部署。
3. 准备 130 条带稳定标识的事实、修订、过期记录及两个用户范围。先只切路由，再单独测试迁移。核对漏项、越权、重复、旧版本复活、来源丢失。只有一页时必须明确提示剩余项未知或未迁移。
4. 模拟服务超时、迁移中断和依赖冲突。切回源引擎，验证原始记录和既有配置。新写入如何处理需明确展示。禁用与卸载后检查进程、端口、Hook、凭据引用和受管文件差异。
5. 在框架外由独立 Coding Agent 新建一个无预置名称的插件。只允许它修改适配工作区。测试越界写入被拒、无核心变更、安装后可发现、卸载后不可见。保留负结果。

### 每轮只交付一张可复核的差距表

| 任务 | 上游及本地 SHA | 真实环境与命令 | 观察结果与证据路径 | 影响 | 借鉴或保留理由 | 修改与回归 | 遗留 |
|---|---|---|---|---|---|---|---|
| 每个任务单独一行 | 固定版本 | 标注模拟或真实客户端 | 通过、失败、阻塞、未测 | 数据安全、首次使用或效率 | 优先复用当前接口 | 补丁和回退方法 | 下轮入口 |

发布前优先处理越权、数据丢失、双写、框架被改写、回退失效。其次处理安装失败与接续遗漏。对于只靠文档推断的差距，先补复现。保留上游优于本框架、本框架已有优势、双方均失败的案例。日志脱敏，不记录用户令牌。

## 6｜仍需验证的产品判断

1. 用户首次使用时更愿意为跨 Agent 工作续接、冲突清理还是引擎选型安装产品？分别记录首次成功和一周内复用。
2. 切换时用户需要迁移全部历史，还是只想用一份可丢弃副本比较效果？先提供可撤销试用，避免默认多写与重复费用。
3. 哪些引擎能只填表单，哪些必须由开发者维护？以真实接入耗时、失败原因和升级后修复量决定支持级别。
4. 首发演示仅展示已验证路径。可用一条短流程串起发现旧插件、接入引擎、另一个客户端续接、预览切换影响、恢复原设置。完整 Git 式合并、自动无损迁移和全面兼容须等对应验收通过。

