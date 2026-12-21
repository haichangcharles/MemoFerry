# 从一次换引擎的实际风险判断八个项目的参考价值

审阅日期 2026-12-21。框架基线为 [0.25.0](https://github.com/haichangcharles/OpenCMAmemory/commit/c9d2bb11b4a961b136d66ac72bcae78f4194b79b)。本页补充 [D1–D7 验收](delivery-2026-12-21.md)，保留原有的 0.24 产品判断作为历史记录。本轮实现集中在 D4。各链接固定到审阅提交，项目后续行为可能变化。

## 结论与可替代性

用户如果想把记忆装进多个编码工具并切换供应商，先比较 OpenMem。如果想换一个 Agent 继续手头工作，先比较 MemFork。已有数据库的团队可能把版本化交给 Memoria。对这三种任务做统一功能计数，会高估一个入口的实际替代价值。

建议以一次完整试用为产品验收单位。用户导入一份授权范围明确的资料，看到会丢掉什么，试用新引擎，比较同一组工作问题，能够保留原库并清楚处理试用期间的新写入。只切路由不能解决数据连续性。只导入文本也不能恢复原有的可见范围与工作状态。

| 项目与证据 | 值得吸收的机制 | 取舍与可验证差距 |
|---|---|---|
| **OpenMem** · [切换](https://github.com/bcmyguest/openmem/blob/c6a90b3b72f38fbe4230876742ea640ddace4666/cli/switch-memory-provider.mjs#L223-L314) · [注册表](https://github.com/bcmyguest/openmem/blob/c6a90b3b72f38fbe4230876742ea640ddace4666/wizard/lib/providers/registry.mjs#L49-L91) · [PMM](https://github.com/bcmyguest/openmem/blob/c6a90b3b72f38fbe4230876742ea640ddace4666/cli/mcp/portability.mjs#L91-L156) · 运行上游测试与定向互通 | 切换、服务重启和客户端配置可分开。目录发现 manifest，另有独立 PMM v1 导入导出。 | 修正上轮比较。OpenMem 具备跨引擎文本交换。其 switch 不执行迁移。源码目录发现和开放式第三方包分发需要分别核查。我们兼容其文件，明确列出丢失项、目标冲突与覆盖范围。 |
| **MemFork** · [交接](https://github.com/memforkdb/memfork/blob/dfc0fd0907b94fa2bfd5a2c5c989e556085ba7d5/crates/memfork/src/tools/handoff.rs#L196-L274) · [三方合并](https://github.com/memforkdb/memfork/blob/dfc0fd0907b94fa2bfd5a2c5c989e556085ba7d5/crates/memfork-core/src/merge.rs#L16-L100) · [Git 事件](https://github.com/memforkdb/memfork/blob/dfc0fd0907b94fa2bfd5a2c5c989e556085ba7d5/crates/memfork/src/autopilot/git.rs#L40-L60) · [Brain](https://github.com/memforkdb/memfork/blob/dfc0fd0907b94fa2bfd5a2c5c989e556085ba7d5/crates/memfork/src/brain/mod.rs#L1-L15) · 源码 | Brain 已有本地只读可视化和历史视图。客户端上次看见的提交可用时做差量交接。不可用时返回有预算上限的摘要，明确标记回退和截断。默认合并遇到冲突不修改目标。 | 优先实现按客户端、项目、授权范围维护已读位置，权限收窄后重新过滤。Git 分支只提供候选上下文，禁止仅凭分支名决定权限。真实双客户端自动交接待验。 |
| **agmem** · [合并策略](https://github.com/vivek-tiwari-vt/agmem/blob/473becb938a9f800ea632aa3ee8584876fd5e471/memvcs/core/merge.py#L134-L222) · [流程记忆](https://github.com/vivek-tiwari-vt/agmem/blob/473becb938a9f800ea632aa3ee8584876fd5e471/memvcs/core/merge.py#L287-L337) · 运行原版合并函数 | 按数据类型分别处理日志、语义事实、操作流程。 | 修正“语义记忆默认给冲突标记”。在默认配置、双方都改变且都无时间戳时，语义合并选 ours 并报告无冲突，流程合并产生冲突标记。事件整段拼接可重复共同前缀。应按事件 ID 去重，丢失证据的分歧交给用户。现有 agmem 预设只接了存储和检索。 |
| **ContextGraph** · [访问判定](https://github.com/AllenMaxi/ContextGraph/blob/b955088d7d5f2433db8106098abbd05d143f2d1e/contextgraph/permissions.py#L6-L32) · [请求身份](https://github.com/AllenMaxi/ContextGraph/blob/b955088d7d5f2433db8106098abbd05d143f2d1e/contextgraph/api/routes.py#L344-L374) · 运行权限单测 | 单条声明区分私有、组织、指定共享和公开。请求方身份来自认证上下文。 | 优先继承最严格的可见范围。跨引擎派生物、导出和重放同样要检查。PMM 无法重建此 ACL，现有实现拒绝无法解释的权限元数据。五项访问单测通过不代表部署级隔离已验证。 |
| **Memoria** · [分支与选择性应用](https://github.com/matrixorigin/memoria/blob/4dd41c8a77d18c0a6457b1c91be9d3d80094bb63/memoria/crates/memoria-git/src/service.rs#L1173-L1246) · [能力探测](https://github.com/matrixorigin/memoria/blob/4dd41c8a77d18c0a6457b1c91be9d3d80094bb63/memoria/crates/memoria-storage/src/branch_capability.rs#L1-L48) · 源码 | 在临时表验证真实能力，提交前重新判断用户选中的冲突是否仍成立。 | 本轮引入预览与提交时再检查。保留 MatrixOne 原生分支作为可选能力。不能给只有搜索接口的引擎承诺零拷贝快照或跨库事务。 |
| **Hermes Agent** · [插件契约](https://github.com/NousResearch/hermes-agent/blob/a80ea6e72b5f34aac6d9f9bf8423722dfe5d7909/agent/memory_provider.py#L154-L291) · [注册](https://github.com/NousResearch/hermes-agent/blob/a80ea6e72b5f34aac6d9f9bf8423722dfe5d7909/agent/memory_manager.py#L288-L346) · 源码 | 初始化、预取、压缩前回调、会话切换和关闭各有边界，保留工具名并拒绝冲突。 | 该管理器允许内置项与一个外部 Provider 并存。我们应保留多源连接，同时每个事件只有一个明确的写入责任方。不可盲目广播所有回调。 |
| **Letta** · [仓库指向](https://github.com/letta-ai/letta/blob/8816d3a8516893bfdc0fa14bfb1235226012e295/README.md) · [实际运行时代码](https://github.com/letta-ai/letta-code/blob/18e61fb3017af71b6ba4157391ca0be3d8ae03f0/src/agent/memory-post-turn-sync.ts#L22-L53) · 源码 | 当前入口指向 letta-code。回合结束后的同步有最长等待时间，区分超时与最终结果。 | 后台入库应区分已接收、可检索、超时待核对。把超时直接当作失败并重写会制造重复。本轮未验证旧版共享 Block 模型在当前运行时的完整支持。 |
| **CC Switch** · [配置切换与补偿](https://github.com/farion1231/cc-switch/blob/411687cdb2cf0fac17e9c4f87b6d44414a3b55d1/src-tauri/src/services/provider/mod.rs#L8269-L8359) · 源码 | 在特定应用配置写失败后恢复旧选择。恢复失败也单独反馈。 | 采纳变更前记录旧状态、失败后区分已恢复与需修复。配置回退与数据回退分开。未验证其具备通用记忆迁移能力。 |

## 三个改变设计的实测

1. **分页与完整性**。在 OpenMem [Hindsight 导出器](https://github.com/bcmyguest/openmem/blob/c6a90b3b72f38fbe4230876742ea640ddace4666/cli/mcp/export/hindsight.mjs#L22-L44) 注入 501 条测试记录。返回 total 时收齐 501 条。省略 total 时仅返回 500 条。后者是协议边界用例，未证明真实 Hindsight 服务会省略 total。对照 [Mem0 导出器](https://github.com/bcmyguest/openmem/blob/c6a90b3b72f38fbe4230876742ea640ddace4666/cli/mcp/export/mem0.mjs#L6-L32) 只发一次 top_k=1000 的请求。文件条数只能证明收到多少。
2. **重复与重试**。同一条记录重复两次，启用 skip_duplicates，OpenMem 在 Mem0、Hindsight、Cognee 路径分别调用写入回调 1、2、2 次。计数仅表示上游编排层调用，未统计后端物理重复。OpenCMA 对相同来源实例、提供方、库、ID 的同文记录去重。不同 ID 即使同文也保留。来源变化不能通过内容猜测覆盖。
3. **范围丢失**。OpenMem [工具函数](https://github.com/bcmyguest/openmem/blob/c6a90b3b72f38fbe4230876742ea640ddace4666/cli/mcp/memory-facade.mjs#L383-L411) 通过本地 HTTP 适配层调用官方 Mem0 SDK 2.2.1 与 Qdrant。一个 user 下两个 run_id，导出两条记录，文件中没有 run_id。三个独立测试文本往返 Mem0、OpenMem、CMA 后一致，第二次写回新增 0 条。只能说明这些文本可交换。OpenMem 的 Mem0 写入路径会用 user 角色并修剪空白。不能承诺角色等价或逐字节可逆。

## 证据边界和复核

- 上游 OpenMem 四个脚本分别有 14、14、53、4 个通过的检查点。固定 Node 24.24.0，运行 npm ci --ignore-scripts --omit=dev 后执行 scripts/tests 下的 test_switch_memory_provider.mjs、test_memory_portability.mjs、test_provider_manifests.mjs、test_wiring_report.mjs。上游用临时配置与模拟请求，没有因测试部署完整服务栈。
- 在 agmem 的空白 Repository 上分别调用 MergeEngine.merge_semantic、merge_procedural，输入 base、ours、theirs。再以 A、A 后追加 B、A 后追加 C 调用 merge_episodic，输出中的 A 出现三次。
- ContextGraph 用原版 models、permissions、utils 和 tests/test_permissions.py 的 PermissionsTest，经隔离的 Python 包命名空间加载，跳过服务启动。五项通过。未验证跨租户通知或完整服务。
- 其余五个项目做了固定版本源码核查。没有实际部署五个完整应用。不得由本表推出综合实力排名。测试程序、往返条件和操作限制见 [PMM 验证说明](../docs/verification-0.26.md)。
- 市场定位仍需验证。优先比较同一项目中换引擎后能否找回相同的有效证据、避免过期信息、避免越权、减少重复写入。只有运行轨迹才可以作为结果依据。
