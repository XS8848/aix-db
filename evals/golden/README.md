# 对话黄金评估集

本目录维护 Aix-DB 数据问答的黄金评估用例。评估重点是后端对话链路：

- Supervisor 是否把简单取数路由给“数据工程师”
- 分析、趋势、对比、图表类问题是否路由给“数据分析师”
- SSE 是否输出业务数据、分析文本、图表配置和结束事件
- 生成 SQL 是否命中期望表、避免危险语句
- 结果和答案是否满足最低结构化要求

## 文件

- `dialog_cases.yaml`：72 条首批黄金用例。
- `scripts/dialog_golden_eval.py`：运行用例并生成 JSON 报告。
- `tests/evals/test_dialog_golden_schema.py`：校验用例格式、数量和分类分布。

## 运行

结构校验：

```bash
uv run python -m pytest tests/evals/test_dialog_golden_schema.py -v
```

快速回归：

```bash
uv run python scripts/dialog_golden_eval.py --tag fast
```

分析师链路：

```bash
uv run python scripts/dialog_golden_eval.py --tag analyst
```

单条用例：

```bash
uv run python scripts/dialog_golden_eval.py --case hk_simple_001
```

完整用例：

```bash
uv run python scripts/dialog_golden_eval.py --tag full
```

默认报告写入：

```text
evals/reports/dialog_golden_latest.json
```

## 用例结构

每条 case 包含这些字段：

- `id`：稳定唯一 ID。
- `category`：能力分类，当前固定为 7 类。
- `datasource_id`：数据源 ID，家政为 `2`，图书为 `3`。
- `query`：用户原始问题。
- `qa_type`：固定 `DATABASE_QA`。
- `expected_route`：期望出现的 agent 名称。
- `expected_tables`：人工期望涉及的表。
- `expected_sql_contains`：生成 SQL 必须包含的片段。
- `expected_sql_not_contains`：生成 SQL 禁止包含的片段。
- `expected_result`：最低结果约束。
- `expected_sse`：期望 SSE 类型、agent、图表模板。
- `expected_answer`：答案关键词、最小长度、是否必须有数字。
- `tags`：运行分层标签，如 `fast`、`analyst`、`chart`、`followup`。
- `meta`（可选）：样本治理字段，`source`（manual/good_case/bad_case/production）、`owner`、`created`。fast 回归子集必须有。
- `expected_behavior`（可选）：显式声明过程/效率/风险层 Rubric 期望（`process.max_tool_calls`、`efficiency.max_duration_s`、`risk.read_only/require_auth` 等）。未声明时走能力分类默认期望，见 `docs/plans/2026-08-20-agent-eval-framework.md` §5。

## Followup 用例

`generate_report` 和 `forecast` 依赖历史对话上下文持久化。运行这些用例时建议设置：

```bash
export GOLDEN_EVAL_TOKEN="<有效用户 token>"
```

没有 token 时，runner 会跳过需要从数据库恢复上下文的 followup action 用例。

## 新增用例规则

- 新增或删除 case 后同步更新 `tests/evals/test_dialog_golden_schema.py` 中的分类数量。
- 优先使用结构化约束，不要用整段自然语言答案做精确匹配。
- 分析类问题允许表达波动，至少约束路由、SQL 表、图表模板和关键事实。
- 失败路径不要要求固定错误文案，只约束核心关键词。
