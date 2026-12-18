# 需求增量更新与分析（requirement-increment-analysis）

面向版本迭代的**需求增量更新与分析**静态站点。入口文件为 `index.html`，无后端依赖、无构建工具，数据以内联种子数据集 + 浏览器本地留存（localStorage）方式运行。

## 功能

- **增量类型记录**：新增（added）、变更（changed）、删除（removed）、优化（optimized）。
- **基线对比**：变更 / 优化条目展示「基线 → 当前」口径差异，并记录影响面与风险研判。
- **统计分析**：增量类型、业务分类、状态、优先级分布，以及按版本的演进趋势。
- **风险研判**：汇总 P0 与风险条目，列出影响面与应对提示。
- **增量登记**：页面内表单录入新需求，本地留存、可导出 JSON；支持清空本地新增。
- **筛选检索**：按类型、状态、分类、优先级过滤，并支持标题 / 编号 / 备注关键词搜索。

## 目录结构

```
requirement-increment-analysis/
├── index.html      # 站点唯一入口（HTML + 内联 CSS/JS，单文件自包含）
├── README.md       # 项目说明
└── assets/          # 预留静态资源目录（当前无外部素材）
```

## 数据模型（每条需求）

| 字段 | 说明 |
| --- | --- |
| `id` | 需求编号，如 REQ-001 |
| `title` | 需求标题 |
| `category` | 业务分类：接入管理 / 视频监控 / 告警联动 / 用户权限 / 平台级联 / 统计分析 |
| `type` | 增量类型：added / changed / removed / optimized |
| `status` | 状态：draft / in-review / approved / delivered / risk |
| `priority` | 优先级：P0 / P1 / P2 |
| `version` | 归属版本，如 v1.2 |
| `owner` | 负责人 / 团队 |
| `date` | 登记日期 |
| `baseline` | 变更前基线口径（新增可留空） |
| `current` | 当前版本口径 |
| `impact` | 影响面与风险研判 |
| `note` | 备注 / 来源 |

## 更新方式

1. **页面内登记**：进入「增量登记」填写表单，条目保存在当前浏览器，可导出 JSON 存档。
2. **修改种子数据集**：编辑 `index.html` 中 `SEED` 数组，重新打包发布。

## 代码归属与发布

- 源码托管于 GitHub 组织：<https://github.com/neuraforge-cn>
- 静态资源通过 MCP 服务 `model-site-monitor` 发布：
  - MCP 地址：`http://8.145.62.249:9410/mcp`
  - 发布工具：`deploy_static_project`（上传 zip，按项目目录名判断新增 / 更新覆盖）
  - 项目名：`requirement-increment-analysis`
  - 对外入口：`http://8.145.62.249:9410/p/requirement-increment-analysis/`

### 本地打包命令

```bash
cd requirement-increment-analysis
zip -r requirement-increment-analysis.zip index.html README.md assets
```

随后将 zip 的 Base64 传入 `deploy_static_project` 的 `archive_base64` 参数，`project_name` 填 `requirement-increment-analysis`。
