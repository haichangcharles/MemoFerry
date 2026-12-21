# 2026-12-21 竞品复核与 OpenCMAmemory 0.28 工程交付

**判断**　五项方向均有代码依据。比较基线应为[动手前的 0.27.0](https://github.com/haichangcharles/OpenCMAmemory/commit/f804bc0646fee83a09e179aa93fde00248ec305c)。旧评审低估了已有的迁移试用、单次交接、项目诊断和配置清理能力。下面用能够完成的操作区分部分覆盖、同类实现及仍缺失的能力。没有做跨产品速度或质量排名。

## 上游证据和选择

| 项目及固定版本 | 实际机制 | 独立验证与边界 | 0.28 的取舍 |
|---|---|---|---|
| OpenMem [向导](https://github.com/bcmyguest/openmem/blob/c6a90b3b72f38fbe4230876742ea640ddace4666/wizard/lib/run-wizard.mjs) · [Compose](https://github.com/bcmyguest/openmem/blob/c6a90b3b72f38fbe4230876742ea640ddace4666/wizard/lib/compose.mjs) · [向导用例](https://github.com/bcmyguest/openmem/blob/c6a90b3b72f38fbe4230876742ea640ddace4666/scripts/tests/test_mem0_wizard.mjs) | 按不同提供方配置、编排栈、检查服务。切换与 PMM 数据交换相互独立。 | Node 24.24.0 运行原始脚本，Compose 配置 8 个检查、Mem0 向导 224 个检查通过。上游用例以临时 HOME、模拟 Docker 和 HTTP 桩验证向导。未部署其生产容器。 | 本地真实 Mem0 SDK 按需安装、临时库验证、停用、卸载、重装。仍缺多家 Docker 编排。 |
| MemFork [交接](https://github.com/memforkdb/memfork/blob/dfc0fd0907b94fa2bfd5a2c5c989e556085ba7d5/crates/memfork/src/tools/handoff.rs) · [跟随 Git](https://github.com/memforkdb/memfork/blob/dfc0fd0907b94fa2bfd5a2c5c989e556085ba7d5/crates/memfork/src/autopilot/follow.rs) | 结构化交接，结合 Git 观察与自动化流程。 | 上游源码复核，未编译 Rust 服务。 | 在普通 Git 仓库实测 main → design → main → detached。两个显式绑定自动跟随，缺授权或分离头拒读。仍缺自动采集、自动补建分支及合并 Git 事件。 |
| agmem [Diff](https://github.com/vivek-tiwari-vt/agmem/blob/473becb938a9f800ea632aa3ee8584876fd5e471/memvcs/core/diff.py) · [合并](https://github.com/vivek-tiwari-vt/agmem/blob/473becb938a9f800ea632aa3ee8584876fd5e471/memvcs/core/merge.py#L169-L220) | 文件、树及提交差异，支持多种合并策略。 | 用官方 Repository.init 新建空库，调用 MergeEngine.merge_semantic。共同基线 red，双方 navy 与 black，无时间戳时得到 navy 和无冲突。对调两侧得到 black 和无冲突。结论仅限默认策略和这组输入。 | 对应分歧要求选择；删除重建或涉及复杂关系时禁止自动合入。仅做直接来源与分支的三方比较，未实现通用提交图。 |
| ContextGraph [授权](https://github.com/AllenMaxi/ContextGraph/blob/b955088d7d5f2433db8106098abbd05d143f2d1e/contextgraph/permissions.py) · [订阅](https://github.com/AllenMaxi/ContextGraph/blob/b955088d7d5f2433db8106098abbd05d143f2d1e/tests/test_subscription_repo.py) · [投递](https://github.com/AllenMaxi/ContextGraph/blob/b955088d7d5f2433db8106098abbd05d143f2d1e/contextgraph/delivery.py) | 来源 Agent、组织、指定共享与公开可见性，以及通知投递。 | 核对两个测试文件与固定提交的 Git 对象一致。原始权限和内存订阅仓库共 17 项测试通过。未测试远端通知投递。 | 在本机项目绑定只读、限时、可撤销的键订阅。缺跨组织身份和事件推送。 |
| Memoria [快照、回退与分支入口](https://github.com/matrixorigin/memoria/blob/4dd41c8a77d18c0a6457b1c91be9d3d80094bb63/memoria/crates/memoria-api/src/routes/snapshots.rs#L633-L1070) · [分支服务](https://github.com/matrixorigin/memoria/blob/4dd41c8a77d18c0a6457b1c91be9d3d80094bb63/memoria/crates/memoria-git/src/service.rs) | 具备数据库支持的快照、回退、分支和选择性应用路径。 | 源码复核，未在 MatrixOne 上测量恢复时间或磁盘成本。 | 使用已有工作区归档和 SQLite 全量副本，覆盖指定线程的恢复。空间成本随历史量增加，尚无数据库级写时复制与任意时间点恢复。 |

## 按原 D1–D7 跟踪

| 编号 | 这轮可复核的结果 | 剩余风险 |
|---|---|---|
| D1 | [Mem0 安装管理](../src/cma/managed_mem0.py)与[浏览器复测](../examples/verify_managed_mem0.py)覆盖临时读写、启动、两种路线、停用和重装。Linux 上独立依赖目录约 150 MiB。 | 二进制 wheel 可用性与平台相关。未在 macOS 真机计时，外部服务的生命周期仍由用户管理。 |
| D2 | [独立 stdio 客户端](../examples/verify_subscriptions.py)按权限跨进程读到更新值并验证撤权。 | 宿主仍需决定调用工具的时机。没有测量自动接续成功率。 |
| D3 | [项目配置](../src/cma/links.py)支持 Codex、Claude Code、Cursor 与 VS Code，命令中没有令牌或记忆正文。实际用隔离 CODEX_HOME 的 Codex CLI 验证注册、清理。沿用 Linux 受限桥接路径。 | 配置作用域不提供同一系统用户下的强权限隔离。未验证其余三个宿主真实自动加载。 |
| D4 | Mem0 → CMA 试用，保留两库，按冲突选择复制当前事实并切回。CMA 工作区另有完整快照通道。 | 单页事实快照不保证厂商完整历史。 |
| D5 | [测试](../tests/test_links.py)验证手工修改、同名键重建、过期、撤权和共享配置清理。[运行包测试](../tests/test_managed_mem0.py)拒绝清理忙碌或改动过的目录。 | 仅追踪自有进程。无全机服务扫描或第三方计费估算。 |
| D6 | [三方合并](../src/cma/branches.py)和[测试](../tests/test_branches.py)验证历史、保护依赖、失效审阅、恢复、失败清理。 | 每次合并创建新副本。复杂关系需要独立的审阅与传播策略。 |
| D7 | [浏览器测试](../examples/verify_branches.py)在同一问题下对比主线和分支的结果，显示证据与耗时。 | 用于诊断。不同引擎的索引新鲜度、成本和预算尚未标准化。 |

## 代码来源与许可记录

按上表提交核对上游仓库根目录 LICENSE。OpenMem、MemFork、Memoria 为 Apache-2.0，agmem、ContextGraph 为 MIT。审阅限行为、接口和测试，未向本轮发布包复制五个竞品的源码、测试、文案、图标或界面资源。分支、冲突选择与回退基于 OpenCMAmemory 现有归档、路由和试用实现。项目配置和诊断逻辑由本项目实现。通过 Python MCP SDK 和官方 Mem0 SDK 的接口集成。浏览器测试在隔离临时目录使用上游独立安装，运行包未内嵌这些 SDK 或第三方服务。依赖许可证以实际安装版本为准。未来若分发包含上游实现的镜像或安装包，需要重新核查其依赖、版权声明和 NOTICE。该记录不构成专利检索或法律意见。

[操作与测试说明](../docs/verification-0.28.md) · [初始工程验收标准](delivery-2026-12-21.md) · [前次源码审计](source-audit-2026-12-21.md)
