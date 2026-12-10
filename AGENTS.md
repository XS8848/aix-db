# Aix-DB 项目指南

## 项目简介

基于 AI 的智能数据库分析平台，核心是 Text-to-SQL（自然语言转 SQL 查询）。支持多数据源、多 Agent 协作、数据可视化、预测分析、文件对话。

## 技术栈

- **后端**: Python 3.11, Sanic 25.x, SQLAlchemy 2.0, PostgreSQL + pgvector
- **Agent**: LangGraph 1.x, LangChain, DeepAgents
- **前端**: Vue 3 + Composition API, TypeScript 5.x, Vite 6.x, Naive UI, Pinia, UnoCSS
- **AI**: OpenAI SDK, Anthropic, DashScope, Ollama, LangFuse (可观测性)
- **检索**: rank_bm25 + jieba (BM25 关键词), jieba.analyse (TF-IDF), faiss (向量检索)
- **存储**: MinIO (对象存储), FAISS (向量)
- **包管理**: uv (后端), pnpm (前端)

## 目录结构

```
multiAgent/         # 新版多 Agent 系统 (LangGraph Supervisor)
  ├── skills/              # 技能系统 (t_skill 表 + SkillRegistry)
  ├── workflows/           # 工作流图 (supervisor.py, team.py, events.py)
  ├── service.py           # exec_query 执行入口 (并发背压/图级超时/上下文压缩)
controllers/        # API 控制器 (Sanic Blueprint)
services/           # 业务逻辑层
common/             # 通用工具库
  ├── langfuse_setup.py    # Langfuse CallbackHandler 单例
  ├── local_embedding.py   # 本地 bge-small-zh-v1.5 embedding
  ├── local_rerank.py      # 本地 bge-reranker-v2-m3 重排
  ├── datasource_util.py   # 多数据源连接管理
  └── ...
model/              # 数据模型 (SQLAlchemy + Pydantic)
  ├── db_models.py           # ORM 模型 (TAiModel, TDsPermission 等)
  ├── datasource_models.py   # 数据源模型 (Datasource, DatasourceTable, DatasourceField)
  └── schemas.py             # Pydantic Schema
config/             # 配置 (环境变量 + 日志)
  ├── load_env.py   # 环境加载 (按 APP_ENV 加载 .env.dev/.env.pro/.env.test)
  └── logging.conf
constants/          # 常量/错误码
scripts/            # 运维/数据库脚本
  ├── seed_custom_comments.py       # 填充中文表/字段注释 + 重建 embedding
  └── embedding_test_suite.py       # 20 个测试用例验证表检索质量
web/                # 前端 (Vue 3 SPA)
tests/              # 测试
```

## 命令

### 后端

| 命令 | 说明 |
|------|------|
| `uv sync` | 安装依赖 |
| `uv run ruff check` | Lint 检查 |
| `uv run ruff format --check` | 格式检查 |
| `uv run ruff format` | 格式化 |
| `uv run pytest tests/ -v` | 运行测试 |
| `python serv.py` | 启动服务 (默认 8088) |
| `python scripts/embedding_test_suite.py` | 运行表检索质量测试 (20 个用例) |
| `python scripts/seed_custom_comments.py` | 填充中文注释 + 重建 table embedding |

### 前端 (web/ 目录下)

| 命令 | 说明 |
|------|------|
| `pnpm install` | 安装依赖 |
| `pnpm dev` | 开发服务器 (端口 2048) |
| `pnpm build` | 生产构建 |
| `pnpm exec tsc --noEmit` | 类型检查 |
| `pnpm lint` | Lint 检查 |
| `pnpm test` | 运行测试 |

## 环境配置 (`.env.dev`)

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `SERVER_PORT` | `8088` | 后端端口 |
| `SERVER_WORKERS` | `2` | Sanic worker 数 |
| `USE_LLM_ROUTER` | `false` | `true`=LLM 路由, `false`=关键词路由 |
| `MAX_CONCURRENT_AGENTS` | `8` | 全局并发 agent 工作流上限（背压） |
| `SQL_EXEC_TIMEOUT_MS` | `30000` | SQL 执行超时（毫秒，PG 系 statement_timeout） |
| `TOOL_TIMEOUT_SECONDS` | `120` | 工具级超时（秒，T1）；`sql_execute`/`sql_fetcher` 覆盖为 60 |
| `AGENT_GRAPH_TIMEOUT` | `180` | 图级超时（秒，L1），整图执行硬上限 |
| `SQL_RESULT_ROW_LIMIT` | `50` | sql_fetcher 返回给 LLM 的最大行数（T2，前端展示仍走 rows[:100]） |
| `HISTORY_CONTEXT_MAX_CHARS` | `4000` | 多轮上下文历史字符预算（C1），超限丢最旧 |
| `HISTORY_CONTEXT_ROUNDS` | `10` | 多轮上下文查询轮数（C1），近 3 轮原文 + 更早轮 LLM 摘要 |
| `MAX_QUERY_ROWS` | `5000` | 无 LIMIT 查询的兜底行数上限 |
| `EMBEDDING_MODEL_PATH` | — | 本地 embedding 模型路径 (bge-small-zh-v1.5) |
| `RERANK_MODEL_PATH` | — | 本地 rerank 模型路径 (bge-reranker-v2-m3) |
| `TABLE_RETURN_COUNT` | `5` | 表检索返回的最大表数 |
| `RERANK_CANDIDATE_COUNT` | `TABLE_RETURN_COUNT` | 进入 rerank 的候选表数 |
| `SQLALCHEMY_DATABASE_URI` | — | PostgreSQL 连接串 |
| `MEMORY_STORE_TYPE` | `postgres` | 长期记忆存储类型 |
| `LANGFUSE_TRACING_ENABLED` | — | `true` 启用 Langfuse 追踪 |
| `LANGFUSE_SECRET_KEY` | — | Langfuse 密钥 |
| `LANGFUSE_PUBLIC_KEY` | — | Langfuse 公钥 |
| `LANGFUSE_BASE_URL` | — | Langfuse 服务地址 |

## 代码规范

1. **后端**: 使用 Ruff (isort 风格排序 import, 单引号, 行尾逗号)
2. **前端**: ESLint + StyleLint + Prettier
3. **环境切换**: `.env.dev` / `.env.pro` / `.env.test` 通过环境变量 `APP_ENV` 加载
4. **LLM 可观测性**: 通过 Langfuse 全链路追踪。在 `common/langfuse_setup.py` 中初始化 `CallbackHandler`，通过 `config={"callbacks": [handler]}` 传入 `workflow.astream()` / `agent.ainvoke()` 即可自动捕获节点内 LLM 调用
5. **测试**: pytest (后端), Vitest (前端)
6. **表检索**: BM25 + 向量加权融合 (`0.7 * vec_norm + 0.3 * bm25_norm`)。BM25 查询经过中文停用词过滤 (`_CHINESE_STOP_WORDS`)。当 BM25 无区分度时回退到纯向量排序
7. **行级权限**: 通过 `t_ds_rules` + `t_ds_permission`（`type=row`）配置，在 `common/row_permission.py` 中用 sqlglot 在 SQL 执行前强制注入 WHERE 条件，重写失败时拒绝执行（fail-closed）。管理员与未配置权限的用户不受影响

## 注意事项

- Controller 层只做请求/响应处理，业务逻辑写在 `services/`
- 前端 API 请求封装在 `web/src/api/`，通用组件在 `web/src/components/`
- 新增数据源需要在 `common/datasource_util.py` 中注册
- 数据源表/字段定义在 `model/datasource_models.py` (DatasourceTable, DatasourceField)
- ORM 模型在 `model/db_models.py`，Pydantic Schema 在 `model/schemas.py`
- **表注释**: `custom_comment` 优先于 `table_comment`，修改注释后需要通过 `scripts/seed_custom_comments.py` 重建 embedding（存储在 `t_datasource_table.embedding` 字段）
- **表检索测试**: `scripts/embedding_test_suite.py` 包含 20 个测试用例（housekeeping_db + book_list 各 10 个），验证 Top-3 命中率。运行前确认 embedding 已重建
