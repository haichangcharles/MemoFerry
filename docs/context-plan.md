# Context Plan 1 执行边界

[运行示例](../examples/context_plan.py)使用固定操作序列验证海报改色和新话题并行执行。调用方认证身份，显式传入 user_id 和 allowed_threads。CMA 通过 propose_plan(text, planner=fn, ...) 获取按已授权线程区分的活动记录和线程状态，返回带 operations 列表的 JSON 对象。框架不推断话题、关系、过期时间或合并策略。调用方也能用 preview_plan 预览同一协议的外部计划。

- 预览在保存点内执行并回滚。apply_plan 复核原计划、授权范围、actor 和记录快照的指纹，再原子执行。token 是并发校验值，不能充当访问凭据或一次性审批票。多次相同且无状态变化的操作可能生成多份回执。人工干预使用 actor="human"，不可复用 agent 预览。运行时会自动清理已到期的数据，包括预览前的常规读取。
- 首条操作须显式指定 thread 或创建 topic，后续缺省沿用最近目标。CREATE_THREAD、RESUME_THREAD 和 DEACTIVATE_THREAD 管理对检索的可见性。暂停的线程可通过显式历史、导出和 graph 做审计。线程是逻辑隔离范围，应用负责授权。
- PUT 仅新建，SUPERSEDE 仅更新。传 key 和字符串 value，可传 expected_revision。更换内容时生成新修订。LINK 和 UNLINK 指定 source、target 与 kind。引用格式为 key.vN 或含 id 和 revision 的对象。depends 是有向强依赖，从前提指向派生项。reference 仅作关联。图边限同一线程。
- INVALIDATE_DEPENDENTS 沿已声明的依赖执行停用，只停用仍为最新修订的派生项，不会自行推断关系。DEACTIVATE、REACTIVATE、EXPIRE_AT 指定当前 source。过期用 expires_at 传带时区的 ISO 字符串或 UNIX 秒。Writer API 的 retire 也支持停用已有键，text 传空串，必须指定当前修订号。
- add 和 upsert 接受正数 ttl 秒。有效期覆盖同一逻辑项的全部修订。到期后按作用域访问时清理，也可显式 purge_expired。它不提供无人访问时的后台销毁保证。物理删除和过期会连带清除强依赖项的全部版本，包括后续修订。独立保留的数据请使用 reference 或在删除前 UNLINK。备份和第三方服务的数据需另行处理。
- graph 返回节点、关联、显式状态和当前可见性。events 保存操作回执和时间，feedback 支持 -1、0、1。日志保留引用编号和原因码，不保存原文。删除单项后保留操作回执，delete_all 清除整个线程的回执。不要在原因码里放置敏感数据。

## 升级与回滚

关闭所有旧写入进程，先执行 backup，在副本上运行回放。普通 SQLite 数据保持 schema 3。使用持久化的生命周期、图、回执或向量能力将启用 schema 4，防止旧包重新打开后绕过新规则。已打开的旧进程不受版本检查保护。新包可直接切回 R33。降级旧包必须恢复升级前备份并单独处理增量。

有线程状态、生命周期或图的作用域导出为 cma.history.v2，空白目标库可 restore。普通历史仍为 v1。回执和派生向量不在作用域导出内，整库恢复使用备份。开发测试使用 examples/verify_reader.py、examples/verify_writer.py、examples/verify_upgrade.py 和 examples/context_plan.py。示例仅检查接口和迁移语义。
