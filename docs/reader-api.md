# 把独立算法接到 OpenCMAmemory

适用于 SDK 0.19–0.20，Reader API 1。普通历史使用 SQLite schema 3、导出格式 cma.history.v1。启用新能力前阅读[托管数据兼容规则](context-plan.md)。四者分别版本化。算法版本由提供方声明。升级 SDK 不会自动启用新算法。SDK 的 Memory 默认策略仍是 r33。

## 先跑独立插件

在仓库根目录和同一个虚拟环境运行。示例插件只选择首条放得下的记录，用来验证安装和切换，无需模型。

```bash
python -m pip install .
python -m pip install ./examples/reader_plugin
python -m cma.info --require-builtin r33
python examples/verify_reader.py
```

[示例发行包](../examples/reader_plugin/pyproject.toml) 与 [示例实现](../examples/reader_plugin/opencma_example.py) 独立于 cma 包。研究端可在自己的发行包内声明同一 entry point 组，替换名称、依赖、版本和 project 函数，保留私有代码。建议给同时运行的两个策略分配不同名称，避免加载冲突。同一 Python 环境无法通过常规安装同时加载同一发行包的两个版本。

```python
from cma import Memory, load_reader

reader = load_reader("example", distribution="opencma-example-reader",
                     version="0.1.0", revision="example.1")
scope = dict(user_id="user", thread_id="poster")
with Memory(":memory:", readers=[reader]) as m:
    m.upsert("poster red", key="color", **scope)
    m.upsert("poster black", key="color", **scope)
    pair = m.compare("poster", baseline="r33", candidate=reader.name, **scope)
    print(pair["diagnostics"]["candidate"])
    print(pair["context_changed"], pair["ranking_changed"], pair["token_delta"])
    trial = m.search("poster", policy=reader.name, fallback_policy="r33", **scope)
    print(m.explain())
    m.set_policy(reader.name)
    m.set_policy("r33")
```

- 安装不会自动导入插件。加载时固定发行包名、包版本、入口名和策略修订号。只用可信来源，在部署端锁定 wheel 的 SHA-256 和依赖。插件在当前 Python 进程执行，可以访问进程权限内的资源。名称和版本检查无法隔离恶意代码。禁止把用户消息或数据库内容当作插件配置。
- 注册时核对 API、必需字段、同步调用签名、名称冲突。可以直接传入可信的 ReaderSpec。旧版 policies 和 register_policy 仍可用。
- 同一 SQLite 快照只生成一次候选集，随后释放事务并依次调用两个阅读器。compare 不切换默认值，返回两份结果和诊断。嵌入步骤共享，但插件自身的推理可能执行两次。token_delta 为候选减基线，单位取 diagnostics 下各自的 unit，默认是 UTF-8 字节。它不统计整条模型请求的费用。
- 单次试用用 search 的 policy。默认传播错误。显式指定 fallback_policy 才允许自定义阅读器出错时在同一份候选上回退至内置策略。explain 记录失败策略和异常类别。未知策略、范围错误、存储或检索失败直接抛出。compare 禁止自动降级，以免掩盖失败。set_policy 只作用于当前对象，服务重启需从显式配置重新加载。

## 输入和输出

| 接口 | 约束 |
|---|---|
| ReaderSpec | name、revision、project、api_version=1、requires。必需字段检查字段名可用性。key、source_seq 可能为空，任意自定义元数据须自行检查。 |
| ReadRequest | query、records、version、as_of、budget、unit、count_tokens。按给定顺序传入记录。没有候选时直接返回空结果。 |
| ReadRecord | id、revision、seq、role、text、key、created_at、source_seq、metadata。时间为本地写入时间。元数据每次返回独立副本。 |
| ReadResult | context、ranking、route、可选 decisions。ranking 是由唯一候选 ID 和有限数值组成的有序二元组序列。非空输出需要来源，超预算或未知 ID 会触发错误。框架不能判定生成事实是否忠于来源。 |
| ReadDecision | 只记录本次选择的 id、include 或 exclude、最长 64 字符的原因码。理由只进入 explain 或 compare 诊断。框架附上修订号，界面可用该 ID 和修订号定位来源。不要放入隐私文本。该选择不会改写记忆。 |

调用方确定用户与线程。记录先按范围、版本、时点、依赖和 where 筛选，再做候选截取。默认 ranked 使用词法排名和可选向量融合。recent 跳过词法和向量，按写入时间倒序取候选，适合自带排序的阅读器。limit 默认 5，上限 128。key 精确查询优先。一个查询只提供每项的一版，策略无法通过该接口取回已隐藏的其他版本。调整检索和策略时分开对照。

## 接入验收

研究端交付精确提交、可安装包和依赖锁、发行包名及版本、策略名及修订号、所需字段和索引、预算单位、脱敏回归样例、已知失败与允许公开的范围。保留旧包和旧配置。验收脚本使用临时数据库，第三方插件本身可能调用外部服务。

```bash
python examples/verify_reader.py --name example --distribution opencma-example-reader --version 0.1.0 --revision example.1
python -m unittest discover -s tests
```

脚本检查当前版本、上一版、历史时点、极小预算、跨用户和跨线程隔离、删除、回切、备份与卸载后可读性。要求直接查询在正常预算下有结果。若算法需要嵌入、密钥或特殊领域数据，应增加该算法自己的验收样例。该测试仅覆盖接口和数据语义。实际效果与最终默认值由独立研究评测和部署审批决定。

### 用两个真实安装版本验证数据库

从完整仓库运行。以下命令使用两个临时虚拟环境。Windows 需将 bin/python 改成 Scripts/python.exe。

```bash
python -m venv .venv-old
.venv-old/bin/python -m pip install packages/0.19.0/*.whl
python -m venv .venv-new
.venv-new/bin/python -m pip install packages/0.20.0/*.whl
.venv-new/bin/python examples/verify_upgrade.py .venv-old/bin/python
```

脚本用隔离解释器建立测试库。先由旧包写入，逐项核对新包导出与查询结果。新包追加修订与导入事实后，再用旧包复核。两个用户各两个线程，六种内置策略，每次八个查询，每个方向 192 项。只承诺该版本组合已测的范围。部署还需对脱敏副本重放业务用例。

| 变化 | 迁移路径 |
|---|---|
| 只改候选重排、压缩、上下文选择 | 安装插件，核对回执，按请求试用。切换或切回只改策略。 |
| 更换持久化向量格式、切分或索引结构 | 单独管理索引版本。在副本上从源记录重建，保留旧索引。内置 rebuild_index 只重建内置全文索引。 |
| 修改写入策略、自动分线程、跨线程授权、多版同时推理、需要超过 128 条候选或新增原始字段 | 需要扩展接口或存储，先验证迁移和回滚。缺失的原始事件不能由摘要可靠恢复，须显式标明缺失或重新采集。 |
| 变更数据库 schema 或导出格式 | 切换前停写并备份，在副本上演练。回滚时单独处理切换后新增写入。 |
