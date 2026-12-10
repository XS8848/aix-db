# Aix-DB · 企业智能问数系统

基于 **LangGraph 多 Agent 协作**的智能数据库分析平台。用自然语言直接提问，自动完成表检索、SQL 生成、校验、执行与可视化，把"查数"从写 SQL 变成一句话的事。

<p align="left">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white">
  <img alt="Sanic" src="https://img.shields.io/badge/Sanic-25.x-FF0D68">
  <img alt="LangGraph" src="https://img.shields.io/badge/LangGraph-1.x-1C3C3C">
  <img alt="Vue" src="https://img.shields.io/badge/Vue-3-42B883?logo=vuedotjs&logoColor=white">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white">
  <img alt="License" src="https://img.shields.io/badge/License-MPL%202.0-blue">
</p>

---

## 功能特性

| 能力 | 说明 |
|---|---|
| **自然语言问数** | Text-to-SQL 全链路：意图理解 → 表/字段检索 → SQL 生成 → 语法与安全校验 → 执行 → 结果解释 |
| **多 Agent 协作** | 基于 LangGraph Supervisor 编排多个专职 Agent（检索、SQL、分析、预测、文件解析），支持事件流式输出 |
| **多数据源** | PostgreSQL、MySQL、Oracle、SQL Server、ClickHouse、Elasticsearch、DuckDB、Redshift 等，统一在 `common/datasource_util.py` 注册 |
| **表检索增强** | BM25 关键词 + 向量语义混合排序（`0.7 × vec + 0.3 × bm25`），中文停用词过滤，无区分度时自动回退纯向量 |
| **行级权限** | 通过 `t_ds_rules` / `t_ds_permission` 配置，执行前用 `sqlglot` 强制注入 `WHERE` 条件，**重写失败即拒绝执行**（fail-closed） |
| **多轮对话** | 同会话注入滚动摘要上下文，支持"刚才那个""上次查的"等指代；超长时保留近 3 轮原文 + 更早轮 LLM 摘要 |
| **可观测性** | Langfuse 全链路追踪，LLM 调用、Token、耗时一目了然 |
| **预测分析 / 文件对话** | 内置时序预测、Excel/PDF/Word 文档解析与问答 |

---

## 技术栈

- **后端**：Python 3.11 · Sanic 25.x · SQLAlchemy 2.0 · PostgreSQL + pgvector
- **Agent**：LangGraph 1.x · LangChain · DeepAgents
- **前端**：Vue 3 (Composition API) · TypeScript 5 · Vite 6 · Naive UI · Pinia · UnoCSS
- **模型**：OpenAI SDK · Anthropic · DashScope · Ollama（本地/云端可切换）
- **检索**：rank_bm25 + jieba（BM25）· faiss（向量）· bge-small-zh-v1.5（embedding）· bge-reranker-v2-m3（重排）
- **存储**：PostgreSQL（元数据/记忆）· MinIO（对象存储）· FAISS（向量索引）
- **包管理**：uv（后端）· pnpm（前端）

---

## 目录结构

```
.
├── serv.py                 # 服务入口（默认 8088）
├── controllers/            # API 控制器（Sanic Blueprint，仅做请求/响应处理）
├── services/               # 业务逻辑层
├── multiAgent/             # 多 Agent 系统（LangGraph）
│   ├── skills/             #   技能系统（t_skill 表 + SkillRegistry）
│   ├── workflows/          #   工作流图（supervisor / team / events）
│   └── service.py          #   exec_query 执行入口（并发背压 / 图级超时 / 上下文压缩）
├── common/                 # 通用工具库
│   ├── datasource_util.py  #   多数据源连接管理
│   ├── langfuse_setup.py   #   Langfuse CallbackHandler 单例
│   ├── local_embedding.py  #   本地 embedding
│   ├── local_rerank.py     #   本地重排
│   └── row_permission.py   #   行级权限 SQL 重写
├── model/                  # 数据模型
│   ├── db_models.py        #   ORM 模型
│   ├── datasource_models.py#   数据源/表/字段模型
│   └── schemas.py          #   Pydantic Schema
├── config/                 # 配置加载（按 APP_ENV 加载 .env.dev/.env.pro/.env.test）
├── constants/              # 常量与错误码
├── scripts/                # 运维与数据脚本
├── evals/                  # 评估集（golden 用例）
├── tests/                  # 单元测试
└── web/                    # 前端（Vue 3 SPA）
```

---

## 快速开始

### 前置要求

- Python **3.11**、[uv](https://docs.astral.sh/uv/)
- Node.js **≥ 18.12**、pnpm **≥ 9**
- Docker（用于基础服务）

### 1. 启动基础服务

**PostgreSQL（含 pgvector，端口 5211 避开 Langfuse 默认 5432）**

```bash
docker run -d --name aix-postgres --restart unless-stopped \
  -p 5211:5432 \
  -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=postgres \
  -v ~/aix-pg-data:/var/lib/postgresql/data \
  pgvector/pgvector:pg17
```

**MinIO（可选，端口 9008/9009）**

```bash
docker run -d --name aix-minio --restart unless-stopped \
  -p 9008:9000 -p 9009:9001 \
  -e MINIO_ROOT_USER=minioadmin -e MINIO_ROOT_PASSWORD=minioadmin \
  -v ~/aix-minio-data:/data \
  minio/minio server /data --console-address ":9001"
```

**Langfuse（可选，链路追踪）**

```bash
git clone https://github.com/langfuse/langfuse.git && cd langfuse
docker compose up -d          # 启动后访问 http://localhost:3000 获取密钥
```

### 2. 初始化数据库

```bash
psql -U postgres -h 127.0.0.1 -p 5211 -c "CREATE USER aix_db WITH PASSWORD 'your_password';"
psql -U postgres -h 127.0.0.1 -p 5211 -c "CREATE DATABASE aix_db OWNER aix_db;"
psql -U aix_db  -h 127.0.0.1 -p 5211 -d aix_db -c "CREATE EXTENSION IF NOT EXISTS vector;"

psql -U aix_db -h 127.0.0.1 -p 5211 -d aix_db -f scripts/init_sql.sql
psql -U aix_db -h 127.0.0.1 -p 5211 -d aix_db -f scripts/init_mem.sql
psql -U aix_db -h 127.0.0.1 -p 5211 -d aix_db -c "SELECT setval('t_user_id_seq', (SELECT MAX(id) FROM t_user));"
```

### 3. 配置环境变量

按需填写 `.env.dev`（仓库中所有敏感字段均为占位符，**不含真实凭据**）：

```dotenv
SQLALCHEMY_DATABASE_URI=postgresql+psycopg2://aix_db:<DB_PASSWORD>@127.0.0.1:5211/aix_db
JWT_SECRET_KEY=<随机生成的UUID>
EMBEDDING_MODEL_PATH=/path/to/bge-small-zh-v1.5
RERANK_MODEL_PATH=/path/to/bge-reranker-v2-m3
```

### 4. 启动后端

```bash
uv sync
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python serv.py                   # http://127.0.0.1:8088
```

### 5. 启动前端

```bash
cd web
pnpm install
pnpm dev                         # http://127.0.0.1:2048
```

---

## 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `SERVER_PORT` | `8088` | 后端端口 |
| `SERVER_WORKERS` | `2` | Sanic worker 数 |
| `USE_LLM_ROUTER` | `false` | `true`=LLM 结构化路由，`false`=关键词路由 |
| `MAX_CONCURRENT_AGENTS` | `8` | 全局并发工作流上限（背压） |
| `SQL_EXEC_TIMEOUT_MS` | `30000` | SQL 执行超时（毫秒，PG 系 statement_timeout） |
| `TOOL_TIMEOUT_SECONDS` | `120` | 工具级超时（秒），`sql_execute`/`sql_fetcher` 覆盖为 60 |
| `AGENT_GRAPH_TIMEOUT` | `180` | 图级超时（秒），整图执行硬上限 |
| `SQL_RESULT_ROW_LIMIT` | `50` | 返回给 LLM 的最大行数（前端展示仍取 rows[:100]） |
| `HISTORY_CONTEXT_MAX_CHARS` | `4000` | 多轮上下文历史字符预算，超限丢最旧 |
| `HISTORY_CONTEXT_ROUNDS` | `10` | 多轮上下文查询轮数 |
| `MAX_QUERY_ROWS` | `5000` | 无 LIMIT 查询的兜底行数上限 |
| `EMBEDDING_MODEL_PATH` | — | 本地 embedding 模型路径 |
| `RERANK_MODEL_PATH` | — | 本地 rerank 模型路径 |
| `TABLE_RETURN_COUNT` | `5` | 表检索返回的最大表数 |
| `RERANK_CANDIDATE_COUNT` | `TABLE_RETURN_COUNT` | 进入 rerank 的候选表数 |
| `SQLALCHEMY_DATABASE_URI` | — | PostgreSQL 连接串 |
| `MEMORY_STORE_TYPE` | `postgres` | 长期记忆存储类型 |
| `JWT_SECRET_KEY` | — | JWT 签名密钥 |
| `LANGFUSE_TRACING_ENABLED` | `false` | 是否启用 Langfuse 追踪 |
| `LANGFUSE_SECRET_KEY` / `LANGFUSE_PUBLIC_KEY` | — | Langfuse 密钥对 |
| `LANGFUSE_BASE_URL` | `http://127.0.0.1:3000` | Langfuse 服务地址 |
| `MCP_API_KEY` / `MCP_PORT` | — / `3300` | 内置 MCP Server 配置 |

---

## 常用命令

**后端**

| 命令 | 说明 |
|---|---|
| `uv sync` | 安装依赖 |
| `uv run ruff check` | Lint 检查 |
| `uv run ruff format` | 格式化 |
| `uv run pytest tests/ -v` | 运行测试 |
| `python scripts/embedding_test_suite.py` | 表检索质量测试（20 个用例） |
| `python scripts/seed_custom_comments.py` | 填充中文注释 + 重建表 embedding |
| `bash scripts/start_mcp.sh` | 启动 MCP Server（可选） |

**前端（`web/` 目录）**

| 命令 | 说明 |
|---|---|
| `pnpm install` | 安装依赖 |
| `pnpm dev` | 开发服务器（2048） |
| `pnpm build` | 生产构建 |
| `pnpm exec tsc --noEmit` | 类型检查 |
| `pnpm lint` / `pnpm test` | Lint / 单元测试 |

---

## 开发规范

- Controller 只做请求/响应处理，业务逻辑写在 `services/`
- 新增数据源需在 `common/datasource_util.py` 注册
- 表注释 `custom_comment` 优先于 `table_comment`，修改后需运行 `scripts/seed_custom_comments.py` 重建 embedding
- 后端 Ruff（isort 风格、行宽 88），前端 ESLint + StyleLint + Prettier
- 环境切换通过 `APP_ENV` 加载对应 `.env.*` 文件

更详细的架构说明见 [AGENTS.md](./AGENTS.md)。

---

## 安全说明

- 仓库内 `.env.*` 仅为**配置模板**，敏感字段全部使用 `<...>` 占位符
- 请勿提交真实密钥；本地开发建议使用 `.env.local`（已在 `.gitignore` 中忽略）
- 行级权限采用 fail-closed 策略：SQL 重写失败时拒绝执行而非放行

---

## 许可证

[Mozilla Public License 2.0](./LICENSE)

前端部分基于开源项目 [chatgpt-vue3-light-mvp](https://github.com/pdsuwwz/chatgpt-vue3-light-mvp)（MIT）二次开发，特此致谢。
