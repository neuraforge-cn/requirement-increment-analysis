# 需求增量更新与分析 · 多项目管理台（requirement-increment-analysis）

单仓库多项目的**需求管理与原型设计** Python Web 工程。所有业务项目都作为逻辑条目维护在本仓库内，**不单独开设 GitHub 仓库**。入口由 `start.py` / `app.py` 启动 FastAPI 服务：`ria/main.py` 负责路由，`ria/service.py` 负责清单聚合与登记校验，`ria/store.py` 负责 JSON 原子读写。管理台页面为 `index.html`；清单从 `/api/bootstrap` 读取，「登记增量」表单通过 `POST /api/increments` 写入 `data/manual_increments.json`，接口不可用时降级为浏览器本地草稿。

> **新接手的 Agent**：先读 [`AGENT.md`](./AGENT.md)，其中固化了推荐提示词整合 → 写入前分支同步 → 基线校验 → 需求沉淀 → 原型改造 → 理解回填 → 种子数据同步 → 自检 → MCP 发布 → 本地分支同步 → 线上复核的标准闭环、数据模型、MCP 工具契约与红线清单。

## 核心工作闭环

> 每次任务开始时，先查询推荐提示词并生成本轮最佳提示词，再回传最终用到的提示词。每次分析 / 改造前，先校验远端基线并按缓存策略决定是否拉取，不依赖旧缓存。任务明确有写入时，先比较当前分支是否落后，落后则先同步最新代码。

1. **推荐提示词**：调用 MCP `web__prompt-platform__recommend_prompts`，用本轮原始需求作为 `scene`。对照返回结果分析一轮，形成 Role / Task / Format 的最佳提示词。整合完成后立即调用 `web__prompt-platform__submit_recommendation_result`，回传 `record_id`、`agent_name` 和最终用到的提示词。客户端目录未列出回传工具时，对 `model-site-monitor` 发 `tools/call`，或执行 `python scripts/submit_recommendation.py`。推荐结果不能改写原始需求，也不能覆盖仓库红线。未回传成功前不得继续写入。
2. **写入前同步分支**：任务明确包含写入时，`git fetch` 后比较本地 `HEAD` 与 `origin/<当前分支>`；本地落后则先同步最新代码，再开始写入。
3. **拉取已发布增量**：开工前先调 MCP `read_published_json` 读取已发布的 `data/manual_increments.json`，同步到本地文件，避免基于旧本地清单工作。
4. **校验基线**：调用 `list_github_commit_log` 取远端当前分支 HEAD，与 `data/cache_meta.json` 的 `cachedCommit` 比对；无缓存或不一致才调用 `pull_github_archive` 拉取最新代码，拉取成功后回写缓存元数据。
5. **登记原始需求**：在「登记增量」表单中逐字保留收到的原始描述，不改写；后续理解与改造均以此为准。
6. **改造原型 / 需求**：指定项目的需求默认只改对应原型，并记录影响文件。即使项目已启动研发，也不直接改研发代码；只有明确指定对该项目进行研发并领取研发锁后，才基于需求和原型改造 `projects/<key>/develop/`。
7. **回填全面理解**：结合改造结果沉淀规范描述（目标、边界、方案、与基线差异、影响范围）。
8. **发布前复核对齐**：再次 `read_published_json` 拉取已发布手动增量覆盖本地，按 `id` 对齐对应需求的完成状态（`status`）等字段，再打包发布。
9. **发布**：调用 MCP `deploy_web_project` 覆盖发布 Python 工程，并传入当前 `branch` 与 `git_url`；每条增量绑定 `baseCommit` 支持回溯。
10. **发布后同步本地分支**：`git fetch` 后比较本地 `HEAD` 与 `origin/<当前分支>`；本地落后则自动快进同步，再做线上复核。

> 当前基线：已登记 `logo-generator`（Logo 自动生成软件原型）、`doc-kb-manager`（研发文档与知识库优化平台原型）、`digital-twin`（数字孪生原型）、`wiki`（团队 Wiki 知识库原型）、`ops-ticket`（运维工单闭环原型）5 个项目、6 条增量记录。只有明确归属某个业务项目的需求才登记；管理平台自身需求不登记。

## 功能

- **多项目管理**：管理台采用侧栏工作台布局，分为工作台、项目管理、需求中心、研发中心、版本中心和系统管理。项目作为逻辑条目隔离，各有独立原型路径、负责人与基线提交。项目卡片点击不跳转；查看原型请点「原型页面」，查看该项目需求请点「需求清单」。技术选型、启动研发、研发策略、研发记录和版本结项仍走原有接口，入口放在卡片「更多」中。
- **需求默认改原型**：指定项目的需求无论项目处于原型阶段还是启动研发，都先改 `projects/<key>/prototype/`。启动研发不会让后续需求自动进入开发；只有明确指定对该项目进行研发并领取研发锁后，才基于需求和原型改造研发代码。
- **启动研发**：项目状态分为原型阶段、启动研发、已交付；默认按静态站点启动。启动时仍可记录每天研发修改轮次，但自动研发已关闭，轮次不再触发编码。启动后不能关闭研发，也不再显示启动按钮。原型放在 `projects/<key>/prototype/`，启动后把可运行研发代码生成到 `projects/<key>/develop/`，并立即调用 MCP 发版一次，避免后续整包发布覆盖掉线上新生成的研发文件。没有专用模板的项目会复制当前原型，并生成对应技术栈的通用服务端文件。启动后可改研发策略，也可做版本结项。启动只生成初始研发代码，后续需求仍先改原型。
- **指定后才编码**：已启动研发的项目，只有收到针对该项目的明确指定后才执行编码。多个 Agent 同时在线时，必须先向线上管理台服务领取项目研发锁；锁被占用则停止，避免对同一项目需求并行开发。管理台服务不改研发代码。过程写入研发记录。
- **研发锁 MCP**：本服务在 `/mcp` 提供 Streamable HTTP MCP，供 `model-site-monitor` 发现并代理。调用方必须使用代理工具：`web__requirement-increment-analysis__ria_get_dev_status`、`web__requirement-increment-analysis__ria_list_dev_locks`、`web__requirement-increment-analysis__ria_claim_dev_lock`、`web__requirement-increment-analysis__ria_renew_dev_lock`、`web__requirement-increment-analysis__ria_require_dev_lock`、`web__requirement-increment-analysis__ria_release_dev_lock`。锁由线上服务原子写入 `data/dev_locks.json`。
- **技术选型**：全部默认静态站点，并以标签展示架构与前端。原型阶段可点「技术选型」改为 BS 架构，再选择 Python / Node.js / Go / Java。启动研发后锁定选型，不再显示修改按钮。静态站点不需要选择服务端技术栈。前端仅允许原生 HTML/JS，禁止使用需要 node_modules 依赖的语言或框架。Node.js、Go、Java 开发后不提交 `node_modules`、Go 编译产物、Java `target` / `*.class` / `*.jar` 等非源代码文件。
- **版本结项**：把当前 `projects/<key>/develop/` 复制到 `projects/<key>/releases/V1/` 起累加归档。归档版本研发代码不允许变更，原研发目录仍可继续迭代。结项成功后立即调用 MCP 发版，把归档文件提交到当前分支。
- **编译型项目独立发布**：Node.js、Go、Java 项目在启动研发、开发完成或版本结项后，自动把该项目 `develop/` 打成独立 Web 包，调用 MCP `deploy_web_project` 以 `ria-<key>` 单独发布。发布包只带运行所需文件；Go 需生成 Linux 可执行文件，Java 需生成可运行 jar，这些产物不写入 git。也可执行 `python scripts/publish_compiled_project.py --project <key>`。
- **研发轮次脚本**：只有明确指定某个已启动项目后，才先通过 `model-site-monitor` 代理工具领取锁。执行 `python scripts/run_dev_round.py --claim --project <key> --holder <agent-id>`。编码前调用 `web__requirement-increment-analysis__ria_require_dev_lock` 核验当前 holder 持锁，再执行 `python scripts/run_dev_round.py --project <key> --holder <agent-id>`。脚本默认调用 `model-site-monitor` 上的代理工具。一次只处理这一个项目，对照需求与原型检查研发应用落地情况，对未实现需求或未解决缺陷改 `projects/<key>/develop/`，并把过程写入 `data/dev_records.json`。`--poll` 只确认自动研发已关闭。完成后 `--release`。`--local` 只用于本机调试。管理台已启动项目可点「研发记录」查看当前锁状态。
- **三段式记录**：原始需求（原文）→ 改造前基线快照 → 改造后全面理解。
- **项目绑定**：需求必须明确提示归属项目后才能登记到该项目；未明确归属的，视为项目管理平台自身需求，不做登记。
- **任务作用域**：每次写入先声明 `platform` / `prototype` / `develop` / `lifecycle`。指定项目任务只改该项目目录和该项目台账；平台任务不改已有项目目录。开工同步后执行 `python scripts/check_workspace.py --mark`，发布前再按作用域检查，越界则停止打包。
- **统计分析**：增量类型、状态、各项目记录数分布，以及待处理 / P0 风险条目汇总。
- **筛选检索**：按项目、类型、状态过滤，支持关键词搜索原始描述 / 理解 / 备注。
- **导出存档**：导出 `records.json` 与 Markdown 变更纪要；页面本地新增可清空。

## 目录结构

```
requirement-increment-analysis/
├── start.py                         # Python 启动入口，监听环境变量 PORT
├── app.py                           # 本地兼容入口
├── app.json                         # Web 发布描述：runtime=python，command=python3 start.py
├── requirements.txt                 # Python 依赖
├── ria/                             # FastAPI 应用与 JSON 存储
│   ├── main.py                      # 路由与页面入口
│   ├── service.py                   # 清单聚合、登记校验与编号分配
│   ├── develop.py                   # 项目状态、技术选型与研发应用生成
│   ├── dev_round.py                 # 扫描原型落地情况并开发未实现需求
│   ├── dev_poll.py                  # 确认自动研发已关闭，不再列出待自动执行项目
│   ├── dev_lock.py                  # 项目研发锁，防止多个 Agent 同时编码同一项目
│   ├── dev_status.py                # 线上研发状态快照
│   ├── mcp_app.py                   # /mcp：研发状态与研发锁工具
│   ├── dev_lock_mcp.py              # 脚本通过 model-site-monitor 代理工具领取、核验和释放研发锁
│   ├── prompt_mcp.py                # 脚本通过 model-site-monitor 代理工具查询并回传推荐提示词
│   ├── publish.py                   # 启动研发后打包并调用 MCP 发版
│   ├── apps/                        # 启动研发后的业务接口
│   ├── templates/                   # 研发应用页面模板
│   └── store.py                     # JSON 读取与原子写入
├── index.html                       # 管理台页面（原生 JS，启动后从 /api/bootstrap 加载数据）
├── data/
│   ├── projects.json                # 项目元数据
│   ├── records.json                 # 种子增量记录
│   ├── manual_increments.json       # 手动登记增量文件（表单登记条目）
│   ├── requirements.json            # 全量需求清单（需求 + 类型 + 完成状态 + 来源）
│   ├── cache_meta.json              # 基线缓存标记：repo / branch / cachedCommit / cacheUpdatedAt
│   ├── tech_catalog.json            # 技术选型目录
│   ├── dev_records.json             # 研发轮次过程记录
│   ├── dev_bugs.json                # 研发扫描发现的缺陷
│   └── dev_locks.json               # 项目研发锁
├── scripts/
│   ├── run_dev_round.py             # 扫描启动研发项目；编码前调用 model-site-monitor 代理工具核验研发锁
│   ├── check_workspace.py           # 记录任务基线，并检查改动是否越出作用域
│   ├── submit_recommendation.py     # 查询推荐提示词，并回传本轮最终用到的提示词
│   └── publish_compiled_project.py  # Node / Go / Java 项目开发完成后单独发布该项目站点
├── projects/
│   ├── logo-generator/
│   │   ├── prototype/index.html     # Logo 自动生成软件原型
│   │   ├── develop/                 # 启动研发后生成的研发代码
│   │   └── releases/V1/             # 版本结项后的只读归档，从 V1 累加
│   ├── doc-kb-manager/
│   │   ├── prototype/index.html     # 研发文档与知识库优化平台原型
│   │   ├── develop/                 # 启动研发后生成的研发代码
│   │   └── releases/V1/             # 版本结项后的只读归档，从 V1 累加
│   ├── digital-twin/
│   │   ├── prototype/index.html     # 数字孪生园区模型导入、监测、挂载与三维呈现原型
│   │   └── develop/                 # 启动研发后生成的研发代码
│   ├── wiki/
│   │   ├── prototype/index.html     # 团队 Wiki 知识库原型
│   │   └── develop/                 # 启动研发后生成的研发代码
│   └── ops-ticket/
│       └── prototype/index.html     # 运维工单全闭环原型
├── README.md
├── AGENT.md                         # 新接手 Agent 标准化作业流程
└── .mcp-publish.json                # MCP 发布元数据（服务回写）
```

## 本地启动

```bash
python -m pip install -r requirements.txt
python start.py
```

默认监听 `8000`；发布环境使用 `PORT`。

## 数据模型（每条增量记录）

| 字段 | 说明 |
| --- | --- |
| `id` | 增量编号，如 INC-001 |
| `projectKey` | 归属项目标识，对应 `projects.json` |
| `rawReq` | 原始需求描述，**原文保留不改写** |
| `changeType` | 增量类型：`add` 新增 / `modify` 变更 / `delete` 删除 / `refine` 优化细化 |
| `status` | 状态：`pending` 待处理 / `in-progress` 改造中 / `review` 待评审 / `completed` 已完成 |
| `priority` | 优先级：P0 / P1 / P2 |
| `beforeSummary` | 改造前基线：基于最新代码的原型 / 需求现状快照（新增可留空） |
| `afterSummary` | 改造后全面理解：目标、边界、方案、差异与影响 |
| `affectedFiles` | 本次改动的文件列表 |
| `versionTag` | 版本标签，如 v1.2 |
| `owner` | 负责人 / 团队 |
| `createdAt` | 登记日期 |
| `impact` | 影响面与风险研判 |
| `note` | 备注 / 来源 |
| `githubRef` | 分析依据的代码版本：`repo` / `branch` / `baseCommit` |

### 需求与增量数据文件

- **`data/requirements.json`（全量需求清单 · 种子基线）**：仅收录种子 / 正式基线需求，每条含需求描述、类型 `changeType`、完成状态 `status`、优先级、来源 `source`；**不收录表单登记的手动增量**，表单不写入该文件。
- **`data/manual_increments.json`（手动增量）**：表单「登记增量」产生的增量条目完整记录；页面 POST `/api/increments`，由服务端校验并分配编号后原子写入；写入失败时降级为浏览器本地草稿。
- 发布时整包上传，两份 JSON 随仓库进入最新版本；本地清单查不到目标需求时，先发布一版触发服务器 → GitHub 推送，再拉取核对，避免把服务器已有内容误判为缺失。

## 更新方式

1. **页面内登记**：表单必须明确选择归属项目后才能提交。前端 POST `/api/increments`。服务端校验归属项目、原文、类型、状态与优先级，分配顺序编号 `INC-xxx`，再原子写入 `data/manual_increments.json`；**不回写 `data/requirements.json`**。未选择项目时拒绝登记。管理平台自身需求不走登记。同域 `mcp/json` 仍可用于整文件覆盖写入。
2. **降级兜底**：接口不可用或写入报错时，条目暂存浏览器 localStorage 草稿，可导出 JSON / Markdown 存档，也可清空草稿。
3. **重新打包发布**：经 MCP `deploy_web_project` 覆盖发布；服务端已写入的条目和启动研发后生成的 `projects/<key>/develop/` 文件，在下次整包发布前应先拉取核对，避免被仓库旧内容覆盖。启动研发成功后，服务端会自动再发版一次。线上发版凭证放在应用目录外的运行配置文件中，重新发布不会覆盖该文件。

## 代码归属与 MCP 发布

- 源码仓库：<https://github.com/neuraforge-cn/requirement-increment-analysis>（当前开发分支以本地检出为准）
- MCP 服务 `model-site-monitor`：`http://8.145.62.249:9410/mcp`
  - `list_github_commit_log`：查询指定分支提交记录，比对本地 / 远端 HEAD；工程已有分支和 Git 地址时传入 `branch` 与 `git_url`
  - `pull_github_archive`：按仓库名拉取最新代码与提交号
  - `read_published_json`：读取已发布项目中的 JSON 文件（开工前 / 发布前拉取 `data/manual_increments.json` 同步本地）
  - `write_published_json`：覆盖写入已发布项目中的 JSON 文件
  - `deploy_web_project`：上传 Python / Node / Go Web 工程 zip，按项目目录名判断新增 / 更新覆盖；工程已有分支和 Git 地址时传入 `branch` 与 `git_url`
  - `web__prompt-platform__recommend_prompts`：每次任务开始时按原始需求查询推荐提示词，整合后用于本轮会话
  - `web__prompt-platform__submit_recommendation_result`：整合完成后回传本轮最终用到的提示词
  - 项目名：`requirement-increment-analysis`
  - 对外入口：`http://8.145.62.249:9410/s/requirement-increment-analysis/`
- **同域 `mcp/json`（由本 Python 工程提供）**：`POST mcp/json`
  - 请求体：`{ "project_name": "<项目名>", "path": "data/xxx.json", "content": "<JSON 字符串>" }`
  - `path` 为项目内 `.json` 相对路径，禁止 `..` 与 `.git`；`content` 是 JSON 序列化后的字符串（不是对象）。
  - 行为：仅允许写入 `data/manual_increments.json`；已存在则**整文件覆盖替换**为本次提交的 JSON（不做字段合并）；写入前校验 JSON，落盘为缩进规范格式。
  - 覆盖语义下，提交前必须先 GET 现有内容，补齐全部顶层字段（含元数据）与完整数组后整份回写；只提交部分字段会导致旧字段被清除。
  - 返回：`{ "code": 0, "message": "ok", "data": { project_name, path, created, content } }`；参数不合法返回 `422`。

### 本地打包

```bash
cd requirement-increment-analysis
zip -r requirement-increment-analysis.zip start.py app.py app.json requirements.txt ria scripts index.html README.md AGENT.md data projects .mcp-publish.json .gitignore
```

将 zip 的 Base64 传入 `deploy_web_project` 的 `archive_base64`，`project_name` 填 `requirement-increment-analysis`。不要打包 `.venv`。
