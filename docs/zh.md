# 本地快速接入

在仓库目录执行 `python -m pip install .`，再运行 `python examples/quickstart.py`。默认无需模型和密钥。

```python
from cma import Memory

with Memory(":memory:") as m:
    s = {"user_id": "alice", "thread_id": "poster"}
    m.add("我想要一个红色的海报", **s)
    m.add("还是黑色更好", **s)
    print(m.search("现在海报是什么颜色？", **s)["context"])
    print(m.explain())
    print(m.search("最初的海报是什么颜色？", **s)["context"])
```

把 `:memory:` 换成文件路径即可持久化。也可以直接用 `Memory()`，默认位置为 `~/.cma/memory.sqlite3`。请保护包含明文的数据库及导出文件。调用方负责认证和线程分配，省略线程只会查询 default。

- 需要确定性更新时，给前后两条消息传入相同的 `key="poster.color"`。自然语言自动识别只支持部分中英文表达。可用 `auto_update=False` 关闭。
- 用户的带键记录之后紧跟的无键助手回复会绑定这条记录的版本。更新时旧回复从当前检索中退出。删除原记录会连带删除这些回复。若后续消息可能独立，可用 `link_replies=False` 关闭。
- 交给模型的是 `context` 或 `messages()`。用 `history(id, **s)` 审计历史，用 `version="previous"` 取前一版，用 `as_of=seq` 查看指定写入时点。
- `Memory` 默认使用 R33。切换策略只影响当前实例。升级包前先执行 `m.backup("before.db")`，在副本上验证。R59 需要未来实现并注册，详见[升级说明](upgrade.md)。
- 默认用 448 个 UTF-8 字节限制上下文。传入真实分词函数后按 token 计。可选 LangChain 集成使用 `python -m pip install '.[langchain]'`。接入外部嵌入服务时须核对隐私和费用。
