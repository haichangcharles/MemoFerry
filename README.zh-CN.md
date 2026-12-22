<img align="right" src="website/ferry.svg" alt="MemoFerry" width="32%">

# MemoFerry

**MemoFerry 是跨 Agent、跨会话的 Git 式上下文运行时（Agent Context Runtime），支持多种记忆引擎。** 你可以为同一项目开辟不同分支，查看上下文差异，合并选定的决策，或回到之前的检查点。

[官网](https://memoferry.charlesli2002.chatgpt.site/?lang=zh) · [English](README.md) · [工作台](docs/studio.md) · [Python SDK](docs/sdk.md) · [插件开发](docs/provider-guide.md) · [版本说明](docs/zh.md)

- **跨 Agent、跨会话接续** · 把指定的项目事实授权给 Claude Code 和 Codex，在新会话中继续工作。
- **Git 式版本管理** · 在[工作台](docs/studio.md)对比本地工作区的分支，逐项处理冲突，再执行三方合并。
- **多引擎支持** · 接入 Mem0、Hindsight、EverMemOS 或[第三方插件](docs/provider-guide.md)，选择原生检索或 CMA 混合模式。切换引擎时保留源数据。

## 快速开始

在 macOS 或 Linux 上准备带 SQLite 的 Python 3.10+。本地示例无需模型、API 密钥或数据库服务。

在新的虚拟环境中从 [PyPI](https://pypi.org/project/memoferry/) 安装 MemoFerry。

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install memoferry
memoferry --version
```

如果要从源码启动工作台或运行插件示例，可以单独克隆仓库。

```bash
git clone https://github.com/haichangcharles/MemoFerry.git MemoFerry
cd MemoFerry
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
python examples/quickstart.py
```

## 读取指定版本

海报最初定为红色，后来改成黑色。在同一线程下用同一个键写入两次，当前任务可以只看到黑色，回顾最初方案时仍能查到红色。

```python
from memoferry import Memory

scope = dict(user_id="alice", thread_id="poster", key="color")
with Memory(":memory:") as m:
    m.add("Use red for the poster.", **scope)
    m.add("Use black for the poster.", **scope)

    current = m.search("Poster color?", version="current", **scope)["context"]
    original = m.search("Poster color?", version="original", **scope)["context"]
    assert "black" in current and "red" not in current
    assert "red" in original and "black" not in original
```

把 `":memory:"` 换成 `"project.sqlite3"` 即可跨会话保存。不同草稿可以分别设置 `thread_id`。

## 试用第二个引擎

在同一环境中运行 `python -m pip install ./examples/otter` 安装 [Otter 示例插件](examples/otter)。用同一条记忆分别查看原生检索结果和 CMA 整理的上下文。

```python
from memoferry import Client

with Client(engine="otter", user_id="alice") as m:
    m.add("The Atlas poster is black.")
    print(m.search("Atlas")["results"])
    print(m.search("Atlas", engine="otter/cma")["context"])
```

切换路由会保留原有数据。`/cma` 只处理引擎返回的一页结果。如果需要一份独立副本，请先[预览迁移范围与恢复方式](docs/verification-0.29.md)。源引擎没有开放的历史和元数据无法从接口恢复。

## 用自己的聊天记录评测

在同一环境安装 [Personal Memory Benchmark](https://github.com/haichangcharles/Personal-Memory-Benchmark)，用同一组题比较 MemoFerry、最近消息和关键词检索。默认在本地运行。[评测说明与示例结果](docs/pmb.md)

```bash
python -m pip install git+https://github.com/haichangcharles/Personal-Memory-Benchmark.git
memoferry benchmark -i conversations.json -d runs/personal --budget 1024
```

## 打开工作台

在需要共享上下文的项目目录启动工作台，无需克隆仓库或额外安装 Studio。

```bash
pip install memoferry
cd /path/to/your/project
memoferry studio
```

保存带键事实后点击「连接 Agent」，审阅并确认 Claude Code 或 Codex 配置。首个客户端连接后，使用接续快捷按钮向另一客户端授权相同事实。自动接续需单独批准，并信任项目 Hook。新会话读取已授权的最新事实及符合条件的上一轮回复。工作台切换引擎时，已有订阅固定在原来源。

启动器自动识别 Git 根目录并隔离项目数据；老工作区可通过 `--root ~/.opencma` 打开。[实际验证记录](docs/verification-0.33.md)。

选择 **Otter**，写入一条记忆并搜索。打开 **CMA 混合** 后重复搜索。进入 **引擎对比** 比较结果，或在 **历史迁移与恢复点** 检查切换后能保留哪些内容。

| 任务 | 文档 |
| --- | --- |
| 在本机运行 Mem0 或接入 LangGraph | [Mem0 安装](docs/verification-0.28.md) · [客户端适配](docs/engines.md) |
| 接入 Hindsight、EverMemOS、MemCog | [环境要求](docs/providers-native.md) · [本机部署](docs/verification-0.29.md) |
| 开发独立插件或映射 JSON 接口 | [插件指南](docs/provider-guide.md) · [工作台](docs/studio.md) |
| 将选定记忆交给其他 Agent | [权限隔离](docs/bridges.md) · [自动接续](docs/verification-0.29.md) |
| 更换检索或写入算法 | [Reader API](docs/reader-api.md) · [Writer API](docs/writer-api.md) |
| 部署 HTTP 网关、MCP 或容器 | [路由](docs/router.md) · [服务](docs/service.md) · [部署](docs/deployment.md) |

托管 Hindsight 或 EverMemOS 需要 Python 3.12、Git 和已运行的本地模型。只安装可信插件，妥善保存令牌、归档与服务日志。[升级前请备份](docs/upgrade.md)。

## 开发与验证

安装后运行 `python -m unittest discover -s tests`。可选集成需要额外依赖，详见[兼容性测试](.github/workflows/compatibility.yml)。[报告问题](https://github.com/haichangcharles/MemoFerry/issues)时请附上 Python 版本、引擎版本和脱敏后的最小示例。

[PyPI 安装包与校验值](https://pypi.org/project/memoferry/#files) · [GitHub 构建](packages/) · [官网源码](website/) · [更新记录](CHANGELOG.md)

本项目采用 [Apache License 2.0](LICENSE)，© 2026 Haichang Li。官网字体保留各自的 [SIL Open Font License](website/fonts/)。参见[组件来源](docs/sdk.md#components-and-attribution)与[发布清单](docs/release.md)。
