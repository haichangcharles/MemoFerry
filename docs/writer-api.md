# Writer API 1

独立写入插件只生成提案。应用认证用户、指定线程并显式选择插件。原有 add、upsert 和默认读取行为保持兼容。

```bash
python -m pip install .
python -m pip install ./examples/writer_plugin
```

```python
from cma import Memory, load_writer

writer = load_writer("example", distribution="opencma-example-writer",
                     version="0.1.0", revision="example.1")
with Memory(":memory:", writers=[writer]) as m:
    scope = dict(user_id="alice", thread_id="poster", writer=writer.name)
    print(m.write("color=red", dry_run=True, **scope))
    m.write("color=red", **scope)
    m.write("color=black", **scope)
    print(m.search("color", key="color", user_id="alice", thread_id="poster"))
```

WriterSpec 声明名称、修订、同步 propose 函数、api_version=1、requires。WriteRequest 提供输入文本和本线程当前有效记录，最近优先，默认 64 条，上限 128。读取顺序或范围有特殊需要时另行适配。插件以元组返回至多 64 个 WriteOp。空元组表示忽略，多个操作可拆分或合并事实。一个键只能出现一次。put 提案用 expected_revision=0 创建，更新须使用实际修订号。仅允许业务用户键，拒绝角色变更和保留前缀。看不到的既有键会触发冲突。插件决定需要保存的内容，原始输入不会另行归档。

dry_run 会执行插件并验证提案。实际提交会重新规划，适用于自动运行，不承诺重复规划相同。插件在事务外执行，建议保持无副作用。进入事务后框架复核整个输入快照和各键版本。发生冲突时整批失败，调用方应重新读取再决策。注册和加载仅面向可信包，插件具有 Python 进程权限。出错时显式报错，写入不会静默切回其他策略。

更换插件需固定包名、包版本、策略修订、API 版本和包摘要。停用插件不会逆转已提交的数据，切换前要备份并在副本上回放。示例仅解析 key=value，供集成验收。
