# OpenCMAmemory 0.23 · 使用和发布第三方引擎

框架提供两个入口。应用开发者可在进程内按名称加载已安装插件，也可以向一个网关发送统一请求，由网关连接本地引擎和远程服务。第三方无须向 OpenCMAmemory 主仓库提交代码。

## 三分钟体验

从仓库根目录在独立的 Python 3.10+ 虚拟环境中执行以下命令。Otter 是演示插件，默认使用内存数据库，无需模型、API 密钥或云端账户。

```bash
python -m pip install '.[server,router]'
python -m pip install ./examples/otter
cma-provider list
cma-provider check otter --disposable
python examples/verify_switch.py
```

```python
from cma import OpenCMAMemory

with OpenCMAMemory(engine="otter", user_id="alice") as m:
    m.add("Atlas 海报使用黑色")
    print(m.search("Atlas")["results"])
    print(m.search("Atlas", engine="otter/cma")["context"])
    print(m.catalog())
```

`otter` 是 `otter/native` 的简写。两条路由共用同一插件实例。混合模式的写入也只发送给原生引擎一次。按名称打开独立实例可用 `open_engine("otter", path="facts.db")`。对于默认只在内存中保存的插件，分开构造两个实例会有不同的存储。

## 从一个地址切换引擎

[配置文件](../examples/engine_config.json) 指定默认引擎、存储位置、插件版本、候选数量和自动选择策略。命令按当前工作目录解析相对路径。示例中的质量和费用是演示参数。运行前用自己的配置替换。仅加载管理员维护的可信配置。

```bash
export OPENCMA_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
cma-provider serve examples/engine_config.json --user alice --thread poster --registry examples/marketplace --write
```

控制台位于 http://127.0.0.1:8766/ 。在私有终端中取得同一令牌后登录。控制台可选择引擎、提交查询、检查路由、查看用量和浏览插件，仅提供读取操作。浏览器不会持久保存令牌。服务默认拒绝写入，示例使用 --write 供 SDK 写入。省略 --registry 可关闭插件目录。原来的 cma-serve 仍提供 Context Map 界面。

客户端可在只有 router 扩展的独立环境中运行。给客户端进程安全注入同一 OPENCMA_TOKEN。

```python
import os
from cma import RouterClient

with RouterClient("http://127.0.0.1:8766", token=os.environ["OPENCMA_TOKEN"],
                  engine="otter/native") as app:
    app.add("Atlas poster black")
    print(app.search("Atlas", engine="otter/cma")["context"])
    print(app.search("Atlas", engine="auto")["routing"])
```

使用 [Router API 1](router.md) 可将多份独立授权传给 create_gateway。单个 serve 进程的示例绑定一名用户及一个线程。网关请求无法安装插件、指定任意网络地址或切换到未经授权的用户。只把允许客户端调用的引擎放入该授权中。HTTP 客户端仅允许 HTTPS 或本机 HTTP。

## 第三方发布

在框架源码目录以外运行。虚拟环境中应已安装 SDK。

```bash
cma-provider init robin ./robin
python -m pip install build
python -m build ./robin --wheel --outdir ./wheels
cma-provider publish ./wheels/opencma_robin-0.1.0-py3-none-any.whl --registry ./catalog
cma-provider search robin --registry ./catalog
```

生成的独立 Python 项目采用标准 wheel 和 opencma.providers 入口点，包含一个可运行的 SQLite 示例。替换插件算法并调整版本后可以自行分发 wheel、发布到自己的 Python 包索引，或将上述目录挂到网关。项目保留对 SDK 的版本依赖，当前 SDK 从 GitHub 安装。示例插件未发布到公共 PyPI。

- 第三方只需导出 `ProviderSpec(name, factory, revision, operations)`。factory 按关键字接收配置并返回同步客户端。可执行 `search(query, *, user_id, thread_id, limit)`，按能力声明 add、get_all、answer。可选 close 由宿主调用。
- 搜索和列表返回含 results 的字典。每行必须含非空字符串 id、memory、user_id 和 thread_id，ID 在该范围内稳定且一页不重复。由提供方先完成隔离，框架再次校验。写入返回 results 和稳定的回执 id。可选择返回 usage。
- 通过 `cma-provider list` 仅读取已安装包的元数据。宿主选择引擎时才加载相应代码。出现同名入口时需指定发行包和版本。使用 ProviderRegistry(discover=False) 可关闭插件发现，只接受显式注册。
- 兼容性检查会向三个临时范围写入随机测试文本，要求同步可读、稳定 ID、完整保留输入文本与跨范围隔离。只用于可丢弃的测试库。异步提取和只读引擎需要自行准备数据和验收。
- 发布端为有写入权限的目录。网关提供只读搜索和下载。远端安装需使用来自可信渠道的 SHA-256。插件拥有当前进程权限，哈希只确认文件一致性。先审查代码，使用隔离环境，单独安装所需依赖。安装命令不联网解析依赖，最后运行 pip check。失败时保留原环境备份并检查变更。
- 升级与回滚使用同一个 install 命令指定不同版本及哈希。更换后重启工作进程并更新配置中的版本和 revision。数据库迁移由插件维护者负责。

使用仓库自带的两版 Otter 体验切换。远端安装时把目录替换为网关地址，并设置 OPENCMA_TOKEN。不要从不受信任的同一下载通道获取校验依据。

```bash
cma-provider search otter --registry examples/marketplace
cma-provider install otter --version 0.2.1 --registry examples/marketplace --sha256 907365a826ad89e2b44bb5f894002c5b4b8ebb8ff0923018bdc24fbc6e4f0865
cma-provider check otter --disposable
```

## 跨语言服务

[独立 Node.js 服务](../examples/http_provider.mjs) 不依赖 Python。在设置 OPENCMA_TOKEN 的终端运行 `node examples/http_provider.mjs alice poster`，用它输出的本机 URL 替换下例地址。远程服务应按授权范围持有自己的存储。

```python
from cma import OpenCMAMemory

cfg = {
    "engine": "team/cma",
    "providers": {"team": {"remote": {
        "base_url": "http://127.0.0.1:9000",
        "engine": "notebook/native",
        "token_env": "OPENCMA_TOKEN"
    }}}
}
with OpenCMAMemory.from_config(cfg, user_id="alice", thread_id="poster") as m:
    m.add("Atlas black")
    print(m.search("Atlas", engine="team/native")["results"])
    print(m.search("Atlas")["context"])
```

远端实现 GET /v1/engines 及声明的操作。返回 api_version=1、engines 和 binding。binding 为紧凑 UTF-8 JSON 数组 [user_id,thread_id] 的 SHA-256 前 32 个小写十六进制字符加 ocma- 前缀。服务必须先验证令牌，再核对客户端提供的 X-OpenCMA-Scope。binding 只用于防止作用域配错。响应的 routing 必须包含版本、实际引擎、提供方与操作。第三方也可直接实现 [Python 适配器](../examples/otter/opencma_otter.py)。任意不兼容的 REST 服务仍需协议转换。

## 混合模式和版本控制

每次混合查询先请求一页原生结果，校验来源和范围，然后在临时 CMA 数据库中执行检索和上下文编译。默认 R33，预算 448 个 UTF-8 字节。响应保留上游 ID，source_count 和 excluded_count 分别表示原始条数及生命周期排除数。默认不复制整库或保存查询快照。

可选字段 supersedes 是同一来源和作用域下被替代 ID 的数组，inactive 是布尔值。原生路由保留历史。CMA 路由排除已失活和被替代记录，拒绝循环关系。若新记录未进入召回页，提供方应在旧记录上标记 inactive。只有文本时框架不会自行假设两项存在覆盖关系。需要长期版本记录、人工失活或融合本地证据时使用 [持久化混合检索](providers-native.md) 中的 import_external 与 external_retriever，二者均支持合规插件。

## 迁移与评测

```python
from cma import Memory, open_engine, export_facts, FactPage

scope = dict(user_id="alice", thread_id="poster")
with open_engine("otter", path="otter.sqlite3") as src, Memory("copy.sqlite3") as dest:
    raw = export_facts(src, **scope).dumps()
    FactPage.loads(raw).restore(dest, **scope)
```

opencma.facts.v1 一次导出最多 128 条当前事实。默认使用 get_all，缺少列表能力的提供方可传 query 选择一页。导入 CMA 按来源、实例、范围和 ID 去重，保留 tool 角色。目标是其他原生库时，copy_text 要求 confirm_lossy=True，只保留文本和 ID 对照。中断时 TransferInterrupted 报告已完成和待核实的 ID。跨库操作没有分布式事务。该格式不迁移完整历史、向量、权限和依赖图。对已知期限字段采取拒绝策略，无法还原上游省略的保留信息。

`engine="auto"` 仅用于检索。策略仅考虑显式列出的候选。先检查过滤能力、质量下限和单次预计费用上限，再按质量减去费用、延迟秒数和失败率的加权和排序。延迟和失败率用当前句柄的指数移动平均，最新观测权重为 0.2。高权重表示更在意这一项。若启用费用限制，未知价格不能入选。每次只请求一个目标。写入必须选择明确引擎。预计费用来自宿主，不能作为实际扣款上限。不要混用授权范围或存储内容不同的候选。

`leaderboard` 和 `cma-provider benchmark CONFIG CASES --user alice --engines otter/native otter/cma` 对每个显式引擎执行同一组只读请求。CASES 是由 id、query、required 字符串列表、可选 forbidden 列表组成的 JSON 数组。只发送 query，保留逐题判定、数据摘要、召回、禁用文本出现率、检索延迟、失败数和可见用量。评分为大小写和空白归一化后的子串匹配。失败计入总题数，禁用文本出现率只在成功返回中计算。可用独立开发集校准配置，测试集保留用于验证。接口测试不代表论文评测。
