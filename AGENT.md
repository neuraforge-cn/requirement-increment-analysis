# AGENT.md — 新接手 Agent 标准化作业流程

> 本文档面向**新接手本仓库的 Agent**：当本工程的 GitHub 代码被交给另一个 Agent，希望它复现同样的「需求增量更新与分析 → 原型改造 → 发布上线」目的时，严格按本文档执行。
>
> 新 Agent 开工第一步：读本文件 → `README.md` → `data/projects.json` / `data/records.json` 与 `index.html`，先弄清已有项目、已有增量记录和当前基线，再动手改代码。
>
> **写入任务约束**：每次任务一旦明确包含写入（改文件、改数据、写 JSON、打包发布等），必须先比较当前仓库分支是否落后远端；落后则先同步最新代码，再开始写入。每次任务开始时，先调用 MCP 查询推荐提示词，对照原始需求整合出本轮最佳提示词，并回传最终用到的提示词，再在本轮后续步骤中遵守。

---

## 1. 目标与产物

- **目标**：在同一个单仓库内管理多个业务项目；每个项目维护独立原型；需求增量可通过页面表单登记或在对话中沉淀，逐字保留原始需求，基于最新代码做改造前基线快照，改造项目原型与需求，回填改造后的全面理解，并绑定提交号用于回溯。指定项目的需求默认只改该项目原型；即使项目已启动研发，也不直接改研发代码。只有用户明确指定对该项目进行研发时，才通过 `model-site-monitor` 代理工具领取该项目研发锁，编码前调用 `web__requirement-increment-analysis__ria_require_dev_lock` 核验持锁，再基于需求和原型改造 `projects/<key>/develop/`。项目可完成技术选型后进入启动研发状态，再按选型把原型落成可运行应用。
- **站点产物**：Python Web 工程。`start.py` 启动 FastAPI，管理台页面为 `index.html`（原生 JS、无构建工具）；清单由 `/api/bootstrap` 与 `data/*.json` 提供，登记条目经 `POST /api/increments` 写入 `data/manual_increments.json`。
- **交付方式**：Agent **不自行 `git push`**；改动产物打包后经 MCP 服务 `model-site-monitor` 的 `deploy_web_project` 覆盖发布为 Python Web 工程。写入任务开工前必须比较当前分支是否落后，落后则先同步最新代码；发布成功后若服务端向当前分支写入了新提交，必须再次检查本地分支是否落后，落后则自动同步。

## 2. 接入信息（环境常量）

| 项 | 值 / 说明 |
| --- | --- |
| 仓库 | `neuraforge-cn/requirement-increment-analysis` |
| 分支 | 以当前本地分支为准；发布与提交查询传入该分支。历史约定中的基线分支为 `main` |
| MCP 项目名（`project_name`） | `requirement-increment-analysis` |
| MCP 端点 | `http://8.145.62.249:9410/mcp` |
| 对外入口 | `http://8.145.62.249:9410/s/requirement-increment-analysis/` |
| 服务端根目录 | `/www/wwwroot/apps/requirement-increment-analysis` |
| 原型访问前缀 | `http://8.145.62.249:9410/s/requirement-increment-analysis/projects/<key>/prototype/` |
| JSON 写接口 | 页面登记 `POST /api/increments`；兼容通道同域 `POST mcp/json`（免 token；契约见 §5） |

**凭证约定（红线）**

- MCP 请求头：`Authorization: Bearer <token>`；GitHub 访问使用 Personal Access Token。**凭证由调用方在 Agent 配置 / 环境变量中提供，禁止写入仓库文件、禁止提交到 git、禁止出现在日志与回复里。**
- 仓库为私有；如拉取或校验 403 / 401，先核对凭证与仓库名，不要在代码里补密钥。

## 3. 仓库结构与数据模型

```
requirement-increment-analysis/
├── start.py                         # Python 启动入口，监听 PORT
├── app.py                           # 本地兼容入口
├── app.json                         # Web 发布描述，runtime=python，command=python3 start.py
├── requirements.txt                 # Python 依赖
├── ria/                             # FastAPI 应用、领域服务与 JSON 存储
├── index.html                       # 管理台页面（启动后从 /api/bootstrap 加载数据）
├── README.md                        # 项目说明
├── AGENT.md                         # 本文件：新 Agent 作业流程
├── .mcp-publish.json                # MCP 发布元数据（服务端回写，勿手改业务字段）
├── .gitignore
├── data/
│   ├── projects.json                # 项目元数据（页面启动后加载）
│   ├── records.json                 # 种子增量记录
│   ├── manual_increments.json       # 手动登记增量文件（表单登记条目，已入库部分；见 3.4）
│   ├── requirements.json            # 全量需求清单（仅种子/正式基线，不含表单手动增量；见 3.4）
│   ├── cache_meta.json              # 基线缓存标记：repo / branch / cachedCommit / cacheUpdatedAt
│   ├── tech_catalog.json            # 技术选型目录
│   ├── dev_records.json             # 研发轮次过程记录
│   ├── dev_bugs.json                # 研发扫描缺陷
│   └── dev_locks.json               # 项目研发锁，防止多个 Agent 同时编码同一项目
├── scripts/
│   ├── run_dev_round.py             # 扫描启动研发项目；编码前调用 model-site-monitor 代理工具核验研发锁
│   ├── check_workspace.py           # 记录任务基线，并检查改动是否越出作用域
│   ├── submit_recommendation.py     # 查询推荐提示词，并回传本轮最终用到的提示词
│   └── publish_compiled_project.py  # Node / Go / Java 项目开发完成后单独发布该项目站点
└── projects/
    ├── <project-key>/prototype/index.html # 各项目独立原型页
    ├── <project-key>/develop/             # 启动研发后生成的研发代码
    │   ├── index.html                     # 研发应用入口
    │   ├── server/                        # BS 架构服务端代码
    │   └── data/                          # 研发业务数据
    └── <project-key>/releases/V1/         # 版本结项归档，从 V1 累加，只读
```

### 3.1 项目对象（`data/projects.json`，页面启动后加载）

| 字段 | 说明 |
| --- | --- |
| `key` | 项目唯一标识，短横线命名（kebab-case），同时作为 `projects/<key>/` 目录名 |
| `name` | 项目显示名 |
| `category` | 分类标签（如「品牌设计」） |
| `owner` | 负责人 / 团队 |
| `status` | `prototype` 原型阶段 · `developing` 启动研发 · `delivered` 已交付；历史值 `active` 视为原型阶段 |
| `techSelection` | 技术选型：`architecture`（`static` / `bs`）/ `frontend`（仅 `native-js`）/ `serverStack`（BS 时为 `python` / `nodejs` / `go` / `java`）/ `note` / `selectedAt`；缺省或未写入时按静态站点处理。启动研发后锁定，不能再改 |
| `app` | 启动研发后生成的应用路径，形如 `projects/<key>/develop/index.html` |
| `startedAt` | 启动研发日期 `YYYY-MM-DD` |
| `devStrategy` | 研发策略：`dailyRounds`（0-100）、`mode`（`0` 为 `manual`，`1-100` 为历史自动档）、`updatedAt`。已启动但缺省时按 0 轮处理。自动研发已关闭：无论 `dailyRounds` 是多少，Agent 都不得自行编码。只有收到针对该项目的明确指定后，才允许改 `develop/` |
| `releases` | 版本结项归档列表，每项含 `version`（`V1` 起累加）、`path`、`archivedAt` |
| `desc` | 一句话简介 |
| `prototype` | 原型相对路径，形如 `projects/<key>/prototype/index.html` |
| `baselineCommit` | 该项目当前分析所依据的基线提交号 |
| `updatedAt` | 最近更新日期 `YYYY-MM-DD` |

### 3.2 增量记录（`data/records.json`，页面启动后加载）

| 字段 | 说明 |
| --- | --- |
| `id` | 增量编号，顺序递增，形如 `INC-001` |
| `projectKey` | 归属项目 `key`，必须对应 `PROJECTS` 中已有项。只有需求明确提示归属该项目时才能绑定；管理平台自身需求不登记 |
| `rawReq` | **原始需求原文，逐字保留，不改写、不润色、不缩写** |
| `changeType` | 增量类型（见 3.3） |
| `status` | 状态（见 3.3） |
| `priority` | 优先级：`P0` / `P1` / `P2` |
| `versionTag` | 版本标签，如 `v0.1` |
| `owner` | 负责人 / 团队 |
| `createdAt` | 记录日期 `YYYY-MM-DD` |
| `beforeSummary` | 改造前基线快照：基于最新 `main` 的原型 / 需求现状；新增项可写空基线说明 |
| `afterSummary` | 改造后全面理解：目标、边界、落地方案、与基线差异、影响范围 |
| `impact` | 影响面与风险研判 |
| `affectedFiles` | 本次改动的文件相对路径列表 |
| `note` | 备注 / 来源 |
| `githubRef` | `{ repo, branch, baseCommit }`，记录分析所依据的代码版本 |

### 3.3 枚举字典（与 `index.html` 内 `TYPE_META` / `STATUS_META` 一致）

- **`changeType`**：`add` 新增 · `modify` 变更 · `delete` 删除/下线 · `refine` 优化/细化
- **`status`**：`pending` 待处理 · `in-progress` 改造中 · `review` 待评审 · `completed` 已完成
- **`priority`**：`P0` 最高 · `P1` · `P2`

> 一致性要求：页面展示以 `data/projects.json`、`data/records.json` 为准；改完种子数据后必须同步这两个文件，并保证 `/api/bootstrap` 返回一致。

### 3.4 需求与增量的两份 JSON 文件

| 文件 | 职责 | 来源标记 `source` |
| --- | --- | --- |
| `data/requirements.json` | **全量需求清单（种子基线）**：仅收录种子 / 正式基线需求（`data/records.json`），每条含需求描述 `rawReq`、类型 `changeType`、完成状态 `status`、优先级、项目、日期；**不收录表单登记的手动增量，表单不写入该文件** | `seed` |
| `data/manual_increments.json` | **手动登记增量**：通过「登记增量」表单产生的增量条目完整记录；已入库部分由页面启动后加载，本地草稿为 `draft` | `manual` / `draft` |

- 页面对应物：种子基线来自 `data/records.json`，已入库手动增量启动时从 `data/manual_increments.json` 拉取回填，`localStorage` 保存浏览器本地草稿 `draft`；`allRecords()` 按 `seed → manual → draft` 合并去重，**仅用于清单视图浏览**，不落盘为 `requirements.json`。
- 来源标记：`seed` 种子基线（已入库）、`manual` 手动增量（已入库）、`draft` 本地草稿（仅浏览器，降级兜底）。
- 表单提交时：前端 POST `/api/increments`，由服务端校验字段、分配顺序编号并原子写入 `data/manual_increments.json`；**不回写 `data/requirements.json`**。同域 `POST /mcp/json` 仍保留整文件覆盖契约，供发布侧或兼容写入。接口不可用 / 报错时降级为 `localStorage` 草稿，待恢复后再升格。

### 3.5 任务作用域与工作空间

多项目共用一个仓库。每次写入任务必须先声明作用域，再只改该作用域允许的路径。共享台账按项目合并，其他项目的条目保持原样。

| 作用域 | 何时使用 | 可写路径 |
| --- | --- | --- |
| `platform` | 管理平台自身需求 | `ria/`、`scripts/`、`data/`、`index.html`、`start.py`、`app.py`、`app.json`、`requirements.txt`、`README.md`、`AGENT.md`、`.gitignore`、`.mcp-publish.json`。已有 `projects/<key>/` 目录保持不动；仅当本次新增项目时，才允许写入新的 `projects/<new-key>/` |
| `prototype` | 指定项目需求，默认改原型 | `projects/<key>/prototype/`，以及该项目在 `data/projects.json`、`data/records.json`、`data/requirements.json`、`data/manual_increments.json` 中的条目；另可更新 `data/cache_meta.json` |
| `develop` | 用户明确指定对该项目进行研发 | `projects/<key>/develop/`，以及该项目在 `data/dev_records.json`、`data/dev_bugs.json` 中的条目；另可更新 `data/cache_meta.json`。研发锁必须通过 MCP 领取和释放，不要手改本地 `data/dev_locks.json` |
| `lifecycle` | 该项目启动研发或版本结项 | `projects/<key>/develop/`、`projects/<key>/releases/`，以及该项目在 `data/projects.json` 中的状态；另可更新 `data/cache_meta.json` |

补充规则：

- 指定项目任务必须带项目 `key`，并且只能使用用户明确指出的那个项目。
- `releases/` 在 `prototype` / `develop` 作用域只读。
- 更新 `data/*.json` 时按 `key` / `projectKey` 合并，禁止整文件重写后丢掉其他项目的条目。
- 开工同步完成后执行 `python scripts/check_workspace.py --mark`，把同步后的工作区记为本次任务基线。`.workspace-baseline.json` 不入库、不打包。
- 本任务改完、发布前再次回拉线上文件之前，执行对应检查：
  - 平台：`python scripts/check_workspace.py --scope platform`
  - 原型：`python scripts/check_workspace.py --scope prototype --project <key>`
  - 研发：`python scripts/check_workspace.py --scope develop --project <key>`
  - 启动研发 / 结项：`python scripts/check_workspace.py --scope lifecycle --project <key>`
- 检查失败时先撤回越界改动，再继续；未通过检查不得打包发布。
- 发布前步骤 7.5 回拉线上 `develop/`、`releases/` 只用于避免整包覆盖，不算本次任务的业务改动。回拉后若还要继续改代码，必须重新 `--mark`。

## 4. 标准工作闭环（每次任务按序执行）

### 步骤 0 · 读取现状
读 `AGENT.md`、`README.md`、`data/*.json`、`index.html` 与 `ria/`，确认已有项目、记录与当前基线提交号。

### 步骤 0.1 · 写入任务开工前检查分支并同步（必做）
每次任务明确包含写入后、动手改仓库前，必须比较当前分支是否落后；落后则先同步最新代码：

1. 记录当前分支：`git branch --show-current`。
2. `git fetch origin`，比较本地 `HEAD` 与 `origin/<当前分支>`。`git fetch` 失败时，改用 MCP `list_github_commit_log`，传入当前 `branch` 与 `git_url`，用返回的远端 `head` 与本地 `HEAD` 比较。
3. 按结果处理：

| 判定 | 动作 |
| --- | --- |
| 本地与远端当前分支一致 | 不同步，继续后续步骤 |
| 本地落后，且工作区干净 | `git merge --ff-only origin/<当前分支>`，同步最新代码后再写入 |
| 本地落后，工作区有未提交改动 | 先比对工作区与远端提交；内容一致则对齐到远端最新，不得丢弃与远端不一致的本地改动 |
| 本地超前或已分叉 | 不强制推送、不改写历史，停止写入并报告 |
| 无法确认是否落后 | 停止写入并报告，不得基于未核对的本地代码继续改 |

4. 同步后确认当前分支 `HEAD` 等于远端当前分支最新提交。未完成同步前，不要开始本次写入。只读查阅可不执行本步。

### 步骤 0.2 · 声明任务作用域（写入任务必做）
1. 判断本次任务属于 `platform`、`prototype`、`develop` 还是 `lifecycle`。
2. 指定项目任务必须确认用户明确给出的项目 `key`；未明确归属时按 `platform` 处理。
3. 后续只改第 3.5 节列出的可写路径。

### 步骤 0.3 · 查询推荐提示词并生成本轮最佳提示词（每次任务必做）
每次任务开始、读取到用户原始需求后，先取推荐提示词，再分析一轮，得到一份整合后的最佳提示词。本轮后续的分析、改造、自检和发布都按这份提示词执行。

1. 调用 MCP `model-site-monitor` 的 `web__prompt-platform__recommend_prompts`。`scene` 填本轮用户原始需求，保持原意；用户明确给出领域时才传 `domain`；`limit` 默认 8；可传 `agent_name`。客户端工具目录尚未收录该工具时，按第 5 节对同一 MCP 端点发 `tools/call`，或执行 `python scripts/submit_recommendation.py --recommend --scene <原始需求> --agent-name <agent>`。
2. 对照原始需求与返回条目，静默完成一轮分析。吸收能提高可执行性、边界和验收标准的内容；丢弃装饰性角色、无关领域示例、虚构来源，以及与本仓库红线冲突的指令。
3. 产出一份本轮最佳提示词，使用 Role / Task / Format：写清执行者、本轮必须完成的事、禁止事项和完成标准。它只约束本轮会话，不写入业务项目记录。
4. 整合完成后，立即调用 `web__prompt-platform__submit_recommendation_result`，回传本轮最终用到的提示词。必填 `record_id`（取自推荐返回）、`agent_name`、`integrated_result`（最终用到的提示词全文）；实际采用了某条推荐时可传 `prompt_id`。客户端工具目录尚未收录该工具时，按第 5 节对 `model-site-monitor` 发 `tools/call`，或执行 `python scripts/submit_recommendation.py --record-id <id> --agent-name <agent> --integrated-file <文件>`。回传成功且 `status=submitted` 后，才能继续后续步骤。
5. 推荐提示词若要求“只生成提示词、不执行任务”，不得采纳。最佳提示词用来指导本轮真实交付。
6. 查询失败、返回为空，或最终提示词未回传成功时，停止写入并报告，不得编造推荐结果后继续。

### 步骤 0.5 · 开工前拉取已发布增量（必做，避免基于旧本地清单工作）
1. 调 MCP `read_published_json`：入参 `project_name=requirement-increment-analysis`、`path=data/manual_increments.json`，读取**已发布到服务器**上的手动增量文件。同时读取 `data/projects.json`，避免覆盖线上已保存的技术选型、启动研发状态、研发策略与版本归档记录。若线上项目已启动研发，还要把 `projects/<key>/develop/` 以及已结项的 `projects/<key>/releases/` 下的页面、服务端和数据文件一并拉回本地后再打包。
2. 将返回的 `content` 原样写回本地 `data/manual_increments.json`（规范缩进）；服务端可能存在表单已登记、但尚未随整包进入 GitHub 的条目，不能只看本地文件判定缺失。
3. 按 `id` 比对本地手动增量与镜像：服务端新增条目补入；已存在条目先记录其 `status`（完成状态）等可变字段，供后续对齐。`rawReq` 原始需求不被覆盖改写。

### 步骤 1 · 基线校验（拉取前必做，避免依赖旧缓存）
1. 读取 `data/cache_meta.json` 的 `cachedCommit`（无缓存视为空）。
2. 调 MCP `list_github_commit_log`，入参 `project_name`、`local_commit = cachedCommit`（无缓存传空串）。
3. 按返回决策：

| 判定 | 动作 |
| --- | --- |
| 无 `cachedCommit` / 无缓存 | 直接 `pull_github_archive` 拉取 |
| `matched = true`，且本地工作目录已是最新 | **不拉取**，直接基于本地基线工作 |
| `matched = false`，远端 `head` 与本地不一致 | 调 `pull_github_archive` 拉取最新归档，解压到工作区，**逐文件核对**：数据文件 / 原型与远端一致后，再在其上叠加本次改动 |

4. 拉取成功后回写 `data/cache_meta.json`：`cachedCommit = 远端 head`、`cacheUpdatedAt` 为当前时间（带 +08:00 时区）。
5. **本地清单查不到目标需求时先触发推送**：若要实现的需求在本地 `records.json` / `manual_increments.json` / `requirements.json` 中都不存在，不要直接判定为新需求——该需求可能已在服务器上、但尚未推送到 GitHub。此时先调一次 `deploy_web_project` 发布一版，触发服务器 → GitHub 推送同步，再 `pull_github_archive` 拉取最新核对。确认确实缺失后，仅当需求明确归属某个业务项目时才新建记录；管理平台自身需求不登记。
6. 分支、已发布增量和基线都同步完成后，执行 `python scripts/check_workspace.py --mark`。未标记基线前，不要开始本次业务写入。

### 步骤 2 · 登记原始需求
- 增量需求有两种来源：① 页面「登记增量」表单录入，经 `POST /api/increments` 写入服务端 `data/manual_increments.json`，失败时暂存 `localStorage` 草稿；② 对话过程中沉淀，由助手写入 `data/records.json`。
- **项目绑定**：需求不能默认或随意绑定到某个业务项目。只有用户明确提示归属某个项目时，才能把该需求登记到对应 `projectKey`。未明确归属的，视为项目管理平台自身需求，**不做登记**，不写入 `data/records.json`、`data/requirements.json`、`data/manual_increments.json`。
- 无论哪种来源，都逐字记录用户原始说法到 `rawReq`；后续理解与改造均以此为准。平台自身需求即使不登记，改造时仍以用户原文为准。

### 步骤 3 · 写改造前基线
基于最新基线，在 `beforeSummary` 记录改造前原型 / 需求现状快照（新增项目可写空基线说明）。

### 步骤 4 · 改造原型 / 需求
- **新项目**：新建 `projects/<key>/prototype/index.html`，在 `data/projects.json` 增加条目。
- **已有项目**：改造对应原型页与需求描述。
- **指定项目需求默认只改原型**：需求明确归属某个业务项目时，无论该项目仍是原型阶段，还是已经启动研发，都只改 `projects/<key>/prototype/` 与对应需求说明。不得因为项目状态是 `developing` / `delivered`，就把需求落到 `projects/<key>/develop/` 或 `projects/<key>/releases/`。
- **明确指定研发才开发**：只有用户明确指定对该项目进行研发时，才先通过 `model-site-monitor` 代理工具领取该项目研发锁，编码前调用 `web__requirement-increment-analysis__ria_require_dev_lock` 核验当前 holder 持锁，再基于已确认需求和当前原型改造 `projects/<key>/develop/`。核验失败或锁被其他 Agent 持有时立即停止。研发时以原型为界面与交互依据，以需求原文为范围依据；归档版本仍只读，不得改 `releases/`。
- **启动研发不等于后续需求自动开发**：点击「启动研发」只生成当时的初始研发代码。之后新来的指定项目需求仍先改原型。自动研发已关闭：不得因为项目已启动、策略里还有轮次，或 `--poll` 扫到缺口，就自行改 `develop/`。只有用户明确指定对该项目进行研发或编码时，才先通过 `model-site-monitor` 代理工具领取该项目研发锁，编码前调用 `web__requirement-increment-analysis__ria_require_dev_lock` 核验持锁，再基于已确认需求和当前原型改造研发代码。核验失败或锁被其他 Agent 持有时立即停止。管理台不判断到期，也不执行自动研发编程。
- 遵循第 7 节代码约束。

### 步骤 5 · 回填改造后全面理解
在 `afterSummary` 写清：目标、功能边界、落地方案、与基线的差异、影响范围；补全 `impact`、`affectedFiles`、`versionTag`、`owner`、`createdAt`、`githubRef.baseCommit`。

### 步骤 6 · 同步种子数据与镜像
1. 以 `data/projects.json`、`data/records.json` 为种子基线；页面启动后通过 `/api/bootstrap` 加载，不再把种子数据内联进 `index.html`。
2. 同步 `data/projects.json`、`data/records.json`，逐条对齐。
3. 重生成 `data/manual_increments.json`（手动增量 + 待升格草稿）；`data/requirements.json` 仅对齐种子基线（类型 + 完成状态 + 来源），**不混入手动增量与草稿**。
4. 如有流程性说明变化，同步更新 `README.md`。

### 步骤 7 · 自检（发布前必过）
- 语法 / 运行时报错快检：内联 JS 语法、HTML 标签闭合、控制台报错、裂图均需通过；控制台错误为 0。
- 核对表单控件、事件绑定与视图引用完整，无失效 id / 函数残留。
- 核对种子数据与镜像一致；编号连续；枚举值合法。
- 按第 3.5 节执行 `python scripts/check_workspace.py`。检查未通过时停止打包。

### 步骤 7.5 · 发布前复核已发布增量并对齐完成状态（打包前必做）
1. 再次调 `read_published_json`（`data/manual_increments.json`），以服务端已发布内容为准，覆盖写回本地 `data/manual_increments.json`，避免整包发布用旧本地清单冲掉服务端已登记条目。
2. **对齐对应需求的完成状态**：以 `id` 为主键逐条匹配本地 `MANUAL` / 镜像，把服务端记录的 `status`（`pending` / `in-progress` / `review` / `completed`）同步到本地对应需求；一并同步 `afterSummary`、`versionTag`、`owner`、`note` 等服务端已改字段。`rawReq` 保持原文不改写。
3. 核对：手动增量只落在 `data/manual_increments.json`；`data/requirements.json` 仍仅对齐 `SEED` 种子基线，不混入手动增量 / 草稿。
4. 完成上述对齐后再进入打包发布；未对齐前不要打包，防止本地旧状态覆盖服务端最新状态。
5. 再次读取已发布 `data/projects.json`。若线上已有启动研发项目，同步对应 `projects/<key>/develop/` 文件；若已有版本结项，同步 `projects/<key>/releases/`，避免整包发布冲掉线上刚生成的研发代码和归档版本。

### 步骤 8 · 打包并通过 MCP 发布
- 打包 Python 工程（见第 8 节），zip 内为工程根目录内容，且根目录含 `app.json`。
- 调 `deploy_web_project` 覆盖发布 Python 工程；**不执行 `git push`**。
- zip 根目录必须包含 `app.json`，`runtime` 为 `python`，且不要打包 `.venv`。
- 工程已有分支和 Git 地址时，必须同时传入 `branch`（当前本地分支）和 `git_url`（`origin` 仓库地址）。
- `description` 固定为 `多项目管理自动化研发平台`，不要改成当次变更摘要。`note` 才写本次发布说明。

### 步骤 8.5 · 发布后检查本地分支并自动同步（必做）
发布成功后，服务端可能向当前分支写入新提交，本地分支会落后。必须立即检查并在落后时自动同步：

1. 记录当前分支：`git branch --show-current`。
2. `git fetch origin`，比较本地 `HEAD` 与 `origin/<当前分支>`。
3. 按结果处理：

| 判定 | 动作 |
| --- | --- |
| 本地与 `origin/<当前分支>` 一致 | 不同步，继续线上复核 |
| 本地落后，且工作区干净 | `git merge --ff-only origin/<当前分支>` |
| 本地落后，工作区有未提交改动 | 先比对工作区与远端提交；内容一致则对齐到 `origin/<当前分支>`，不得丢弃与远端不一致的本地改动 |
| 本地超前或已分叉 | 不强制推送、不改写历史，停止并报告 |

4. 同步后确认当前分支 `HEAD` 等于 `origin/<当前分支>`。未完成同步前，不要把本地旧提交当成已发布基线。

### 步骤 9 · 线上复核并回写缓存
- 复核入口、`data/*.json`、各原型页返回 200；线上 `index.html` 已包含本次变更（关键标记存在 / 已移除）。线上访问需携带调用方提供的固定 token，凭证不入库。
- 确认 `data/cache_meta.json` 的 `cachedCommit` 与本次所依据的远端基线一致。
- 确认步骤 8.5 已完成：本地分支未落后于本次发布写入的远端分支。

## 5. MCP 工具契约

服务按 MCP JSON-RPC 2.0 交互；调用前先 `initialize`，再发 `notifications/initialized`，然后 `tools/call`。响应可能是纯 JSON，也可能是 SSE（`data: {...}` 行），解析时两种都要兼容。研发锁与研发状态必须调用 `model-site-monitor` 代理工具，工具名使用 `web__requirement-increment-analysis__` 前缀。

> 网络：本环境需直连服务地址，**不要走代理**；直连 socket 成功，经代理 / curl 可能出现空响应。

| 工具 | 入参 | 返回要点 |
| --- | --- | --- |
| `list_github_commit_log` | `project_name`, `branch`, `git_url`, `limit`, `local_commit` | `head`（远端 HEAD sha）、`matched`（本地是否一致）、`commits[]`（`sha`/`message`/`author`/`committed_at`）、实际使用的 `branch` / `git_url`。工程已有分支和 Git 地址时必须传入 |
| `pull_github_archive` | `project_name` | `commit`、`file_count`、`archive_bytes`、`archive_base64`（zip，不含 `.git`） |
| `deploy_web_project` | `project_name`, `archive_base64`, `branch`, `git_url`, `description`, `note` | `action`（`create`/`update`）、`public_url`、`runtime`、`status`、实际使用的 `branch` / `git_url`。zip 根需含 `app.json`。工程已有分支和 Git 地址时必须传入 |
| `deploy_static_project` | `project_name`, `archive_base64`, `branch`, `git_url`, `description`, `note` | 仅静态站点使用；本工程已改为 Python Web，发布走 `deploy_web_project` |
| `read_published_json` | `project_name`, `path` | `project_name`、`path`、`content`（解析后的 JSON 对象）；文件不存在 / 非 JSON / 不规范时抛 `ValueError`。用于开工前与发布前拉取已发布的 `data/manual_increments.json` |
| `write_published_json` | `project_name`, `path`, `content`（JSON 字符串） | 是否新建 `created`、写入后的规范 JSON；路径非法 / JSON 不规范抛 `ValueError`。仅支持 JSON 文件，对应 REST `/mcp/json` |
| `deploy_web_project` | 工程 zip（根需含 `app.json`） | Node / Go / Python Web 工程用；本工程发布走此工具 |
| `list_static_services` | 无 | 已发布静态服务列表 |
| `web__prompt-platform__recommend_prompts` | `scene`, `domain`, `limit`, `agent_name` 可选 | 按使用场景从提示词库返回推荐条目。`scene` 必填，使用本轮原始需求；`domain` 可选；`limit` 为 1-20，默认 8。每次任务开始时调用，见步骤 0.3 |
| `web__prompt-platform__submit_recommendation_result` | `record_id`, `agent_name`, `integrated_result`, `prompt_id` 可选 | 回传本轮最终用到的提示词。必须在整合推荐结果后调用；成功时 `status=submitted` |
| `web__requirement-increment-analysis__ria_get_dev_status` | `project_key` 可选 | 读取线上项目研发状态、策略、归档和当前锁 |
| `web__requirement-increment-analysis__ria_list_dev_locks` | 无 | 列出线上仍有效的项目研发锁 |
| `web__requirement-increment-analysis__ria_claim_dev_lock` | `project_key`, `holder`, `note` 可选 | 向线上服务领取或续期该项目研发锁；被占用则失败 |
| `web__requirement-increment-analysis__ria_renew_dev_lock` | `project_key`, `holder`, `note` 可选 | 为当前 holder 续期已持有的锁 |
| `web__requirement-increment-analysis__ria_require_dev_lock` | `project_key`, `holder` | 编码前必须调用。确认当前 holder 持有该项目锁；失败则停止编码 |
| `web__requirement-increment-analysis__ria_release_dev_lock` | `project_key`, `holder` | 释放自己持有的项目研发锁 |

**发布入参说明**

- `project_name`：固定 `requirement-increment-analysis`，服务端按目录名判断新增 / 覆盖。
- `archive_base64`：站点 zip 的 Base64 字符串。
- `branch`：当前本地分支，例如 `feature/app-development`。工程已有该信息时必须传入。
- `git_url`：当前仓库地址，例如 `https://github.com/neuraforge-cn/requirement-increment-analysis.git`。工程已有该信息时必须传入。
- `description`：固定为 `多项目管理自动化研发平台`；`note`：本次发布说明（变更摘要）。

### 5.1 REST 写接口 `/mcp/json`

- 方法 / 路径：同域 `POST mcp/json`，由本 Python 工程提供，**不携带 token**（浏览器可直连）。发布侧如需直接改已发布 JSON，仍可用 MCP 工具 `write_published_json`。
- 请求体（JSON）：

```json
{
  "project_name": "requirement-increment-analysis",
  "path": "data/manual_increments.json",
  "content": "{\"repo\":\"...\",\"records\":[]}"
}
```

- 字段约定：
  - `path`：项目内 `.json` **相对路径**；禁止 `..` 与 `.git`，越界返回 422。
  - `content`：**JSON 序列化后的字符串**（二次转义），不是对象；写入前服务端校验 JSON 合法性。
  - 行为：文件不存在则创建并补齐目录；已存在则**整文件覆盖替换**为本次提交的 JSON（不做字段合并）；落盘为缩进规范 JSON。只提交部分字段会清除旧字段。
- 返回：成功 `{ "code": 0, "message": "ok", "data": { project_name, path, created, content } }`；参数不合法 `422 { "code": 422, "message": "请求参数不正确" }`。
- 前端登记优先走 `POST /api/increments`：提交业务字段，服务端分配 `INC-xxx` 并返回写入后的记录与完整手动增量文档。
- 兼容通道（仅 `manual_increments.json`）：GET 当前清单 → 内存按 id 去重 → POST **整份对象**作为 `content` 覆盖回写；必须带全顶层字段（`repo` / `branch` / `source` / 元数据等）与完整数组。`requirements.json` 为种子基线只读镜像，**不经此接口写入**。

## 6. 新增项目 / 新增增量记录规范

### 6.1 新增一个项目
1. 作用域按 `platform` 处理。目录：`projects/<key>/prototype/index.html`，`<key>` 用 kebab-case，与现有项目不重名。
2. `data/projects.json` 追加：补齐 3.1 全部字段；`prototype` 指向新原型路径；`baselineCommit` 取当前依据基线。
3. 原型页可独立运行：内联 CSS/JS，相对路径引用本仓库资源；不依赖外部构建。
4. 同步 `data/projects.json`。

### 6.2 追加一条增量记录
1. 先判断需求是否明确归属某个业务项目。未明确提示归属项目的，按管理平台自身需求处理，不追加增量记录。
2. `id` 顺延（如 `INC-002`）；`projectKey` 指向已有项目，且必须与用户明确提示的项目一致。
3. `rawReq` 逐字原文；`beforeSummary` 写改造前快照；`afterSummary` 写改造后理解。
4. `affectedFiles` 列出本次真实改动文件；`githubRef.baseCommit` 填本次分析所依据的提交号。
5. 同步 `data/records.json`。
6. 若项目为本次新增，先按 6.1 建项目条目，再挂增量记录。
7. 页面表单必须先明确选择归属项目，再经 `POST /api/increments` 写入 `data/manual_increments.json`，**不进入** `data/requirements.json`；写入失败时先落 `localStorage`（`draft`），恢复后再升格进 `MANUAL` 与手动增量文件。

## 7. 代码与原型约束

- **Python 工程**：后端使用 FastAPI；发布启动入口 `start.py`，监听环境变量 `PORT`。`app.json` 的 command 使用 `python3 start.py`。依赖写在 `requirements.txt`，不上传 `.venv`。
- **页面仍单文件**：管理台与各原型页保持一个 `.html`；CSS 写 `<style>`、JS 写 `<script>` 内联块，不拆 `.js` / `.css`，不引入前端构建工具。
- **原生 JS**：不使用 React / Vue / JSX / Babel；状态用普通对象 + 重渲染函数。
- **主题**：沿用现有暗色主题色板（`--bg:#0f1620` 等），新增样式与现有风格一致。
- **数据由 Python 提供**：页面通过 `/api/bootstrap` 与 `data/*.json` 读取；页面登记走 `POST /api/increments`，兼容写入走同域 `mcp/json`，且只允许写 `data/manual_increments.json`。技术选型走 `POST /api/projects/<key>/tech-selection`，启动研发走 `POST /api/projects/<key>/start-dev`（请求体必须带 `dailyRounds`），修改研发策略走 `POST /api/projects/<key>/dev-strategy`，版本结项走 `POST /api/projects/<key>/close-version`。前端不持有 token。
- **指定项目需求与研发分离**：指定项目的需求默认只改原型。项目已启动研发时，仍先改 `projects/<key>/prototype/`，不改 `develop/`。只有用户明确指定对该项目进行研发、通过 `model-site-monitor` 代理工具领取研发锁，并在编码前调用 `web__requirement-increment-analysis__ria_require_dev_lock` 核验持锁后，才基于需求和原型改造研发代码。
- **研发轮次脚本**：只有用户明确指定对该项目进行研发时，才运行研发脚本。先通过 MCP 领取研发锁：客户端已列出工具时调用 `web__requirement-increment-analysis__ria_claim_dev_lock`；目录尚未收录时，按第 5 节对 `model-site-monitor` 发 `tools/call`。也可执行 `python scripts/run_dev_round.py --claim --project <key> --holder <agent-id>`，脚本默认走同一套 MCP 工具。锁被占用则停止。编码前必须调用 `web__requirement-increment-analysis__ria_require_dev_lock`，确认当前 holder 持有该项目锁；失败则立即停止。然后 `python scripts/run_dev_round.py --project <key> --holder <agent-id>`，脚本会先调用 `web__requirement-increment-analysis__ria_require_dev_lock`。一次只处理这一个启动研发项目，对照需求与原型分析研发应用落地情况，对未实现需求或未解决缺陷改该项目的 `develop/`，结果写入 `data/dev_records.json` 与 `data/dev_bugs.json`。管理台通过「研发记录」查看。`--dry-run` 只扫描不改代码。`--poll` 只确认自动研发已关闭，不列出待自动执行项目，也不改研发代码。完成后调用 `web__requirement-increment-analysis__ria_release_dev_lock` 或 `--release`。`--local` 只用于本机调试，不能作为多 Agent 互斥。
- **研发策略轮次**：管理台不判断到期，也不在服务进程里改 `develop/`。`dailyRounds` 只保留为历史策略字段，不再触发自动开发。Agent 不得按剩余轮次连续编码，也不得在未收到该项目明确指定时执行 `--agent-round`。
- **启动研发**：技术选型默认静态站点，页面以标签展示。原型阶段可通过「技术选型」改成 BS；启动研发后锁定选型，不再显示该按钮。启动时仍可记录每天研发修改轮次，但自动研发已关闭，轮次不再触发编码。启动后不能关闭研发，不再展示启动按钮，改为显示「研发策略」和「版本结项」。启动后生成 `projects/<key>/develop/`。静态站点不选择服务端技术栈，启动后复制原型页到 `develop/index.html`；BS 架构必须选择 Python / Node.js / Go / Java，并在 `develop/server/` 生成对应服务端文件，业务数据写入 `develop/data/`。没有专用研发模板的项目，启动时复制当前原型到 `develop/index.html`，并生成该技术栈的通用服务端文件，不能因为缺少专用模板而让启动失败、页面状态不变。Node.js、Go、Java 开发后不得提交非源代码文件，`.gitignore` 必须排除 `node_modules/`、Go 编译产物、Java `target/`、`*.class`、`*.jar`。预览仍由当前 Python 管理台托管，业务接口挂在 `/projects/<key>/api/`。前端禁止 Vue / React / Angular 等需要 node_modules 的技术。启动研发成功后，服务端立即在后台打包当前工程并调用 MCP `deploy_web_project` 发版一次，把新生成的研发文件写入发布包和当前分支。发版会重启当前进程，因此不能阻塞启动研发接口。发版凭证只从环境变量 `MCP_TOKEN` 或应用目录外的运行配置文件读取，禁止写入仓库。启动研发只生成初始研发代码；后续指定项目需求仍只改原型，除非用户明确指定对该项目进行研发。自动研发已关闭，不得按策略轮次自行编码。
- **版本结项**：把当前 `develop/` 复制到 `projects/<key>/releases/Vn/`，版本号从 `V1` 累加。归档目录只读，写入接口必须拒绝；原 `develop/` 仍可继续迭代。已启动但尚未写入策略的项目，按人工模式 0 轮展示，不得因此重写或覆盖现有研发文件。结项成功后，服务端立即在后台打包当前工程并调用 MCP `deploy_web_project` 发版一次，发布包必须包含本次 `projects/<key>/releases/Vn/` 全部归档文件，并把它们提交到当前分支。发版会重启当前进程，因此不能阻塞版本结项接口。
- **编译型项目独立发布**：服务端技术栈为 Node.js、Go 或 Java 的项目，在启动研发、指定研发完成或版本结项后，必须再自动调用 MCP `deploy_web_project`，把该项目 `develop/` 作为独立 Web 站点发布，项目名为 `ria-<key>`。独立发布包根目录需要 `app.json`。Node 使用 `["node", "server/server.js"]`；Go 必须带上 Linux 可执行文件 `app`，command 为 `["./app"]`；Java 必须带上可运行 `app.jar`。这些编译产物只进入独立发布包，不提交到本仓库。平台自身发版的 `description` 仍固定为「多项目管理自动化研发平台」。独立站点 `description` 使用该项目名称，`note` 使用中文。若该独立站点已有 `branch` 与 `git_url`，发布时必须传入。
- **静态资源**：图片 / 音视频先落到 `assets/` 并在 `src` / CSS `url()` 引用；提示词内不要把资源路径藏进 JS 数组。
- **不自行推送 GitHub**：按约定只做 MCP 发布，不 `git push`。写入任务开工前若本地分支落后，先同步最新代码；发布后若本地分支落后，只做 fetch 与快进同步。仓库内不残留密钥、不残留打包 zip / 截图。启动研发和版本结项后的自动发版同样只走 MCP，不 `git push`。

## 8. 打包与发布要点

打包目录为工程根目录，排除项：`.git/`、`.venv/`、`assets/`（临时素材）、`*.zip`、`*.png`、`.DS_Store`、`__pycache__/`。

```bash
cd requirement-increment-analysis
zip -r requirement-increment-analysis.zip \
  start.py app.py app.json requirements.txt ria scripts \
  index.html README.md AGENT.md .mcp-publish.json .gitignore \
  data projects
```

随后：读取 zip 字节 → Base64 → 调 `deploy_web_project`：

```json
{
  "project_name": "requirement-increment-analysis",
  "archive_base64": "<zip 的 Base64>",
  "branch": "<当前本地分支>",
  "git_url": "https://github.com/neuraforge-cn/requirement-increment-analysis.git",
  "description": "多项目管理自动化研发平台",
  "note": "<本次变更摘要>"
}
```

发布返回 `action: update`（覆盖）或 `action: create`（新建），并给出 `public_url` 即视为受理成功。随后必须执行步骤 8.5：检查本地分支是否落后，落后则自动同步。

## 9. 自检与线上复核清单

- [ ] 已读 `AGENT.md` / `README.md` / 现有种子数据，了解现状与基线
- [ ] 已调用 `web__prompt-platform__recommend_prompts`，并按原始需求生成本轮最佳提示词
- [ ] 已调用 `web__prompt-platform__submit_recommendation_result`，回传本轮最终用到的提示词
- [ ] 写入任务已比较当前分支是否落后；落后时已先同步最新代码
- [ ] 已声明任务作用域；指定项目任务已确认项目 `key`
- [ ] 开工前已 `read_published_json` 拉取已发布 `data/manual_increments.json` 并同步本地
- [ ] 已 `list_github_commit_log` 比对缓存；不一致才拉取，拉取后核对文件
- [ ] 同步完成后已执行 `python scripts/check_workspace.py --mark`
- [ ] `rawReq` 为逐字原文，未改写
- [ ] 指定项目需求只改了对应原型；未在用户明确指定该项目研发并领取研发锁前改动 `develop/` 或 `releases/`
- [ ] 已执行作用域检查，本次改动未越出当前项目或平台空间
- [ ] 发布前已再次 `read_published_json` 复核，并按 `id` 对齐对应需求完成状态（`status`）
- [ ] `data/projects.json` / `data/records.json` / `data/manual_increments.json` 与页面加载结果逐条一致
- [ ] `data/requirements.json` 仅对齐 `SEED` 种子基线（类型、状态、来源齐全），**不含手动增量 / 草稿**
- [ ] 枚举值合法（类型 / 状态 / 优先级），编号连续
- [ ] 页面语法 / 控制台 0 错误，无已下线控件 / 函数残留引用
- [ ] 打包排除 `.git`、临时素材、zip、截图
- [ ] 已 `deploy_web_project` 发布 Python 工程，并传入当前 `branch` 与 `git_url`，未自行 `git push`
- [ ] 发布后已检查本地分支；落后时已自动同步到 `origin/<当前分支>`
- [ ] 线上入口、`data/*.json`、原型页均 200，线上内容含本次变更
- [ ] `cache_meta.json` 的 `cachedCommit` 已对齐本次远端基线

## 10. 红线与常见问题

- **禁止**把凭证、token 写进仓库或提交；凭证走配置 / 环境变量。
- **禁止**改写原始需求原文；理解与方案可以沉淀，`rawReq` 保持原样。
- **禁止**把未明确归属的需求绑定到业务项目；管理平台自身需求不登记。
- **禁止**把指定项目的需求直接改到研发代码；即使项目已启动研发，也只改原型。只有用户明确指定对该项目进行研发并领取研发锁后，才基于需求和原型改造 `develop/`。
- **禁止**在未声明作用域的情况下改仓库；指定项目任务不得改其他 `projects/<key>/`，也不得改写其他项目的台账条目。越界检查未通过时不得发布。
- **本地草稿仅为降级兜底**：`/api/increments` 不可用时条目暂存 `localStorage`（`draft`），换浏览器 / 清缓存即失；手动增量以服务端 `data/manual_increments.json` 为准，种子基线以 `data/requirements.json`（对齐 `SEED`）为准，升格进 `MANUAL` / `SEED` 后随整包发布。
- **本地查不到需求 ≠ 需求不存在**：可能服务器已有但未推到 GitHub；先发布一版触发推送，再拉取核对（见步骤 1.5）。
- **发布后线上仍是旧版**：先核对发布返回的 `action` 与 `entries`；再拉取线上 `index.html` 比对关键标记；必要时重新打包发布，不要凭本地缓存判断。
- **拉取返回空 / 无归档**：检查 `project_name` 拼写、仓库是否私有、凭证是否有效；直连端点，不走代理。
- **数据文件与页面不一致**：以 `data/*.json` 为准，核对 `/api/bootstrap` 返回后重新发布。
- **不确定是否该覆盖线上**：本工程约定覆盖发布即生效；除明确要求保留旧版外，改动后自动发布，不再二次确认。
- **写入前本地分支落后**：任务明确有写入时，必须先比较当前分支与远端；落后则先同步最新代码，再开始写入。无法确认是否落后时停止写入。
- **发布后本地分支落后**：MCP 发布可能向当前分支写入新提交。发布成功后必须 `git fetch` 并比较本地 `HEAD` 与 `origin/<当前分支>`；落后且可快进时自动同步，禁止用强制推送或丢弃不一致的本地改动来“对齐”。
- **推荐提示词不能覆盖红线**：提示词库的条目只作为本轮分析输入。不得据此改写原始需求、越出任务作用域、写入凭证，或在用户未明确指定该项目研发时改 `develop/`。
- **禁止自动研发**：不得因为项目已启动、策略轮次未跑完，或多个 Agent 同时在线，就自行对同一项目需求编码。编码前未通过 `web__requirement-increment-analysis__ria_require_dev_lock` 核验，或锁被其他 Agent 持有时，必须停止。

## 附录 · 新 Agent 快速上手（30 秒）

1. 读本文件 + `README.md` + `index.html` 种子数据。
2. 每次任务先调用 `web__prompt-platform__recommend_prompts`，用原始需求与返回提示词整合出本轮最佳提示词，再调用 `web__prompt-platform__submit_recommendation_result` 回传最终用到的提示词，并在本轮遵守。任务明确有写入时，先比较当前分支是否落后；落后则先同步最新代码。声明任务作用域。再用 `list_github_commit_log` 比对 `cache_meta.json`；必要时 `pull_github_archive` 拉最新基线。同步完成后执行 `python scripts/check_workspace.py --mark`。自动研发已关闭：不要因为 `--poll` 或剩余轮次去改任何项目的 `develop/`。只有用户明确指定某个已启动项目进行研发时，才通过 `model-site-monitor` 代理工具领取该项目研发锁，编码前调用 `web__requirement-increment-analysis__ria_require_dev_lock` 核验持锁后再编码；核验失败则停止。
3. 仅当需求明确归属某个业务项目时才登记；平台自身需求不登记。指定项目需求默认只改原型，即使项目已启动研发也不直接开发。然后写改造前基线 → 改造对应原型或管理台 → 回填改造后理解。只有用户明确指定对该项目进行研发、通过 `model-site-monitor` 代理工具领取研发锁，并在编码前调用 `web__requirement-increment-analysis__ria_require_dev_lock` 核验持锁后，才基于需求和原型改造研发代码。
4. 同步 `index.html` 种子数据与 `data/*.json` 镜像。
5. 自检并执行作用域检查。通过后打包 Base64，`deploy_web_project` 覆盖发布 Python 工程，并传入当前 `branch` 与 `git_url`；线上复核 200 与变更内容。
6. 发布后检查本地分支是否落后，落后则自动同步到 `origin/<当前分支>`。
7. 不自行 `git push`；不入库密钥；原始需求逐字保留。
