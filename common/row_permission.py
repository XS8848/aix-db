"""行级权限：解析 t_ds_permission (type=row) 表达式树并注入 SQL。

表达式树格式（前端 row-auth 组件生成，存储于 TDsPermission.expression_tree）：
    {
        "logic": "or" | "and",
        "items": [
            {"type": "item", "field_id": <DatasourceField.id>,
             "filter_type": "logic",
             "term": "eq|not_eq|in|not in|like|not like|null|not_null|empty|not_empty|lt|gt|le|ge",
             "value": ..., "enum_value": [...], "sub_tree": null},
            {"type": "tree", "sub_tree": {"logic": ..., "items": [...]}}
        ]
    }

value 支持系统参数：${sysParams.userId} / ${sysParams.userName} / ${sysParams.userEmail}，
执行时替换为当前请求用户。

权限规则匹配：TDsRules.enable + user_list(JSON 用户ID列表) 命中当前用户
（与 services/db_service.py 列权限的匹配逻辑保持一致）。

安全策略：SQL 重写失败时 fail-closed（拒绝执行），保证权限边界不被绕过。
"""

import json
import logging
import threading
import time
from typing import Any

import sqlglot
from sqlglot import exp

logger = logging.getLogger(__name__)

# 行权限缓存：key=(datasource_id, user_id) → (data, timestamp)
# 与 db_service._table_info_cache 相同的 TTL 缓存模式
_perm_cache: dict[tuple[int, int], tuple[dict[str, Any], float]] = {}
_perm_cache_lock = threading.Lock()
PERM_CACHE_TTL = int(__import__("os").getenv("ROW_PERMISSION_CACHE_TTL", "60"))

# 方言映射：datasource.type → sqlglot dialect
_DIALECT_MAP = {
    "mysql": "mysql",
    "postgresql": "postgres",
    "pg": "postgres",
    "oracle": "oracle",
    "sqlserver": "tsql",
    "sqlServer": "tsql",
    "kingbase": "postgres",
    "redshift": "postgres",
    "dm": "postgres",
    "duckdb": "duckdb",
    "clickhouse": "clickhouse",
    "starrocks": "mysql",
    "doris": "mysql",
}

# 操作符映射：term → (sql 操作符, 是否需要值)
_OPERATOR_MAP = {
    "eq": "=",
    "not_eq": "<>",
    "in": "IN",
    "not in": "NOT IN",
    "like": "LIKE",
    "not like": "NOT LIKE",
    "null": "IS NULL",
    "not_null": "IS NOT NULL",
    "empty": "IS EMPTY",
    "not_empty": "IS NOT EMPTY",
    "lt": "<",
    "gt": ">",
    "le": "<=",
    "ge": ">=",
}

# 无需值的操作符
_NO_VALUE_OPS = {"null", "not_null", "empty", "not_empty"}

# 需要 LIKE 通配符包裹的操作符（前端语义：like=包含, not like=不包含）
_LIKE_OPS = {"like", "not like"}


def _get_sqlglot_dialect(datasource_type: str | None) -> str:
    return _DIALECT_MAP.get(datasource_type or "", "postgres")


def get_datasource_type(datasource_id: int) -> str:
    """查询数据源类型（mysql/postgresql/oracle/...），失败默认 postgresql"""
    from model.datasource_models import Datasource
    from model.db_connection_pool import get_db_pool

    try:
        with get_db_pool().get_session() as session:
            ds = session.get(Datasource, datasource_id)
            return (ds.type or "postgresql") if ds else "postgresql"
    except Exception:
        return "postgresql"


def _parse_json_list(raw: str | None) -> list:
    """解析 JSON 数组字段（user_list / permission_list），失败返回空列表"""
    if not raw:
        return []
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _rule_matches_user(rule, user_id: int) -> bool:
    """规则是否命中当前用户：user_list 包含 user_id，或 white_list_user 包含"""
    user_ids = _parse_json_list(rule.user_list)
    if user_id in user_ids or str(user_id) in user_ids:
        return True
    if rule.white_list_user:
        white = _parse_json_list(rule.white_list_user)
        if user_id in white or str(user_id) in white:
            return True
    return False


def _field_name_by_id(field_id) -> str | None:
    """field_id → DatasourceField.field_name"""
    from model.datasource_models import DatasourceField
    from model.db_connection_pool import get_db_pool

    try:
        with get_db_pool().get_session() as session:
            field = session.get(DatasourceField, int(field_id))
            return field.field_name if field else None
    except Exception:
        return None


def _resolve_sys_param(value: Any, user_id: int | None) -> Any:
    """替换 ${sysParams.xxx} 系统参数为当前请求上下文"""
    if not isinstance(value, str) or "${sysParams." not in value:
        return value
    param = value.strip()
    if param == "${sysParams.userId}":
        return user_id
    if param in ("${sysParams.userName}", "${sysParams.userEmail}"):
        from model.db_connection_pool import get_db_pool
        from model.db_models import TUser

        try:
            with get_db_pool().get_session() as session:
                user = session.get(TUser, user_id) if user_id else None
                if user:
                    return user.user_name if param.endswith("Name}") else user.email
        except Exception:
            pass
        return ""
    # 其他系统参数无法解析 → 返回不可匹配的哨兵值，保证 fail-closed
    return "\x00__UNRESOLVED_PARAM__\x00"


def _coerce_literal(value: Any) -> exp.Expression:
    """将值转换为 sqlglot 字面量。数字串转数字，其余为字符串（DB 侧隐式转换）。"""
    if isinstance(value, bool):
        return exp.Literal.boolean(value)
    if isinstance(value, (int, float)):
        return exp.Literal.number(value)
    if isinstance(value, str):
        v = value.strip()
        try:
            # 仅当整串是合法数字时转数字字面量，避免 "007"/"1.2.3" 误转
            num = float(v)
            if v.replace(".", "", 1).lstrip("-").isdigit():
                return exp.Literal.number(num if "." in v else int(v))
        except ValueError:
            pass
        return exp.Literal.string(v)
    return exp.Literal.string(str(value))


def _item_to_condition(
    item: dict, user_id: int | None, column: str
) -> exp.Expression | None:
    """将单个 item 转换为 sqlglot 条件表达式"""
    term = item.get("term", "")
    op = _OPERATOR_MAP.get(term)
    if not op:
        logger.warning("行权限: 未知操作符 %s, 跳过该条件", term)
        return None

    col_expr = exp.Column(
        this=exp.Identifier(this=column, quoted=False),
    )

    if term in _NO_VALUE_OPS:
        if term in ("null", "not_null"):
            is_null = exp.Is(this=col_expr, expression=exp.Null())
            return is_null if term == "null" else exp.Not(this=is_null)
        # empty / not_empty：'' 或 NULL 视为空
        is_empty = exp.Or(
            this=exp.EQ(this=col_expr.copy(), expression=exp.Literal.string("")),
            expression=exp.Is(this=col_expr.copy(), expression=exp.Null()),
        )
        return is_empty if term == "empty" else exp.Not(this=is_empty)

    raw_value = _resolve_sys_param(item.get("value"), user_id)
    if isinstance(raw_value, str) and "\x00__UNRESOLVED_PARAM__\x00" in raw_value:
        # 系统参数无法解析 → 生成永假条件，fail-closed
        return exp.EQ(this=exp.Literal.number(1), expression=exp.Literal.number(0))

    if op in ("IN", "NOT IN"):
        if isinstance(raw_value, list):
            values = raw_value
        else:
            raw = str(raw_value or "")
            values = [v.strip() for v in raw.split(",") if v.strip()]
        if not values:
            return None
        in_expr = exp.In(
            this=col_expr,
            expressions=[_coerce_literal(v) for v in values],
        )
        return in_expr if op == "IN" else exp.Not(this=in_expr)

    if op == "LIKE":
        like_expr = exp.Like(
            this=col_expr,
            expression=exp.Literal.string(f"%{raw_value}%"),
        )
        return like_expr

    if op == "NOT LIKE":
        like_expr = exp.Like(
            this=col_expr,
            expression=exp.Literal.string(f"%{raw_value}%"),
        )
        return exp.Not(like_expr)

    # 比较操作符
    op_ctor = {
        "=": exp.EQ,
        "<>": exp.NEQ,
        "<": exp.LT,
        ">": exp.GT,
        "<=": exp.LTE,
        ">=": exp.GTE,
    }
    ctor = op_ctor.get(op)
    if ctor is None:
        logger.warning("行权限: 不支持的比较操作符 %s, 跳过该条件", op)
        return None
    return ctor(this=col_expr, expression=_coerce_literal(raw_value))


def _tree_to_condition(
    tree: dict, user_id: int | None, field_names: dict[int, str]
) -> exp.Expression | None:
    """递归解析表达式树 → sqlglot 条件表达式。field_names: field_id → column_name"""
    logic = tree.get("logic", "or")
    items = tree.get("items", [])
    conditions: list[exp.Expression] = []

    for item in items:
        if item.get("type") == "tree" and item.get("sub_tree"):
            sub = _tree_to_condition(item["sub_tree"], user_id, field_names)
            if sub is not None:
                conditions.append(sub)
            continue
        if item.get("type") not in (None, "item"):
            continue
        field_id = item.get("field_id")
        column = field_names.get(int(field_id)) if field_id is not None else None
        if not column:
            logger.warning("行权限: 字段 ID %s 无法映射到列名, 跳过该条件", field_id)
            continue
        cond = _item_to_condition(item, user_id, column)
        if cond is not None:
            conditions.append(cond)

    if not conditions:
        return None
    if len(conditions) == 1:
        return conditions[0]
    connector = exp.And if logic == "and" else exp.Or
    result = conditions[0]
    for cond in conditions[1:]:
        result = connector(this=result, expression=cond)
    return result


def _load_row_permissions(datasource_id: int, user_id: int) -> dict[int, list[dict]]:
    """加载该用户在该数据源下的所有行权限表达式树。返回 {table_id: [tree, ...]}"""
    from model.db_connection_pool import get_db_pool
    from model.db_models import TDsPermission, TDsRules

    result: dict[int, list[dict]] = {}
    try:
        with get_db_pool().get_session() as session:
            rules = session.query(TDsRules).filter(TDsRules.enable).all()
            for rule in rules:
                if not _rule_matches_user(rule, user_id):
                    continue
                perm_ids = _parse_json_list(rule.permission_list)
                if not perm_ids:
                    continue
                perms = (
                    session
                    .query(TDsPermission)
                    .filter(
                        TDsPermission.id.in_(perm_ids),
                        TDsPermission.type == "row",
                        TDsPermission.enable,
                    )
                    .all()
                )
                for perm in perms:
                    if perm.ds_id and perm.ds_id != datasource_id:
                        continue
                    if not perm.expression_tree:
                        continue
                    try:
                        tree = json.loads(perm.expression_tree)
                    except Exception:
                        logger.warning(
                            "行权限: expression_tree 解析失败, permission_id=%s",
                            perm.id,
                        )
                        continue
                    if not isinstance(tree, dict) or not tree.get("items"):
                        continue
                    if perm.table_id:
                        result.setdefault(perm.table_id, []).append(tree)
    except Exception as e:
        logger.error("行权限: 加载权限配置失败: %s", e, exc_info=True)
    return result


def _get_permissions_cached(datasource_id: int, user_id: int) -> dict[int, list[dict]]:
    """带 TTL 缓存的行权限加载"""
    cache_key = (datasource_id, user_id)
    with _perm_cache_lock:
        cached = _perm_cache.get(cache_key)
        if cached and time.time() - cached[1] < PERM_CACHE_TTL:
            return cached[0]
    data = _load_row_permissions(datasource_id, user_id)
    with _perm_cache_lock:
        _perm_cache[cache_key] = (data, time.time())
    return data


def _collect_select_tables(select_ast: exp.Select) -> list[tuple[str, str | None]]:
    """收集 SELECT 顶层 FROM/JOIN 的表: [(表名, 别名)]。不进入子查询。"""
    tables: list[tuple[str, str | None]] = []
    # sqlglot 28 中 FROM 存储在 from_ 键（旧版本为 from，兼容两者）
    from_exp = select_ast.args.get("from_") or select_ast.args.get("from")
    if from_exp is not None:
        t = from_exp.this
        if isinstance(t, exp.Table):
            tables.append((t.name, t.alias))
    for join in select_ast.args.get("joins", []):
        t = join.this
        if isinstance(t, exp.Table):
            tables.append((t.name, t.alias))
    return tables


def _inject_select(
    select_ast: exp.Select,
    perms: dict[str, Any],
    user_id: int,
    dialect: str,
    _visited: set[int] | None = None,
) -> None:
    """给单个 SELECT 注入行权限条件（含子查询与 UNION 分支）。

    _visited 按对象 id 去重，防止嵌套子查询被重复注入或递归死循环。
    """
    if _visited is None:
        _visited = set()
    if id(select_ast) in _visited:
        return
    _visited.add(id(select_ast))

    # UNION/INTERSECT：逐个处理叶子分支
    if isinstance(select_ast, exp.Union):
        for branch in select_ast.flatten():
            if isinstance(branch, exp.Select) and not isinstance(branch, exp.Union):
                _inject_select(branch, perms, user_id, dialect, _visited)
        return

    # 1. 递归处理子查询（FROM/JOIN/WHERE 中的 Subquery）
    for sub in select_ast.find_all(exp.Subquery):
        sub_inner = sub.this
        if isinstance(sub_inner, exp.Select):
            _inject_select(sub_inner, perms, user_id, dialect, _visited)

    # 2. 处理当前层 FROM/JOIN 表
    tables = _collect_select_tables(select_ast)
    if not tables:
        return

    injected: list[exp.Expression] = []
    for table_name, alias in tables:
        base_name = table_name.split(".")[-1]  # 去掉 schema 前缀
        entry = perms.get(base_name) or perms.get(table_name)
        if entry is None:
            continue
        cond = _tree_to_condition(entry["tree"], user_id, entry["field_names"])
        if cond is None:
            continue
        # 用别名（有）或表名限定列，避免多表 JOIN 时列名歧义
        prefix = alias or base_name
        for col_node in cond.find_all(exp.Column):
            if not col_node.table:
                col_node.set("table", exp.Identifier(this=prefix, quoted=False))
        injected.append(cond)

    if not injected:
        return

    combined = injected[0]
    for cond in injected[1:]:
        combined = exp.And(this=combined, expression=cond)

    existing_where = select_ast.args.get("where")
    if existing_where is not None:
        select_ast.set(
            "where",
            exp.Where(
                this=exp.And(this=existing_where.this, expression=combined),
            ),
        )
    else:
        select_ast.set("where", exp.Where(this=combined))


def apply_row_permission(
    sql: str, datasource_id: int, user_id: int | None
) -> tuple[str, str | None]:
    """对 SQL 应用行级权限过滤。

    Args:
        sql: 原始 SQL（只读 SELECT/WITH）
        datasource_id: 数据源 ID
        user_id: 当前用户 ID（None/管理员返回原 SQL）

    Returns:
        (重写后的 SQL, 错误信息)。错误信息非空表示重写失败（fail-closed，调用方应拒绝执行）。
    """
    from common.permission_util import is_admin

    if not user_id or not datasource_id or is_admin(user_id):
        return sql, None

    table_perms = _get_permissions_cached(datasource_id, user_id)
    if not table_perms:
        return sql, None

    # field_id → 列名映射
    field_names: dict[int, str] = {}
    for table_id in table_perms:
        for tree in table_perms[table_id]:
            for item in tree.get("items", []):
                fid = item.get("field_id")
                if fid is None:
                    continue
                fid = int(fid)
                if fid not in field_names:
                    name = _field_name_by_id(fid)
                    if name:
                        field_names[fid] = name

    # 组装 perms: {表名: {"tree": 合并树, "field_names": ...}}
    perms: dict[str, Any] = {}
    from model.datasource_models import DatasourceTable
    from model.db_connection_pool import get_db_pool

    try:
        with get_db_pool().get_session() as session:
            tables = (
                session
                .query(DatasourceTable)
                .filter(DatasourceTable.ds_id == datasource_id)
                .all()
            )
            for t in tables:
                if t.id in table_perms:
                    # 同表多条规则：AND 合并（越权风险取交集）
                    tree = {
                        "logic": "and",
                        "items": [
                            {"type": "tree", "sub_tree": sub_tree}
                            for sub_tree in table_perms[t.id]
                        ],
                    }
                    perms[t.table_name] = {"tree": tree, "field_names": field_names}
    except Exception as e:
        logger.error("行权限: 加载表映射失败: %s", e, exc_info=True)
        return sql, f"行权限表映射加载失败: {e}"

    if not perms:
        return sql, None

    try:
        dialect = _get_sqlglot_dialect(get_datasource_type(datasource_id))
        ast = sqlglot.parse_one(sql, read=dialect)
        if ast is None:
            return sql, "行权限: SQL 解析失败"
        if isinstance(ast, (exp.Select, exp.Union)):
            _inject_select(ast, perms, user_id, dialect)
        else:
            return sql, "行权限: 不支持的 SQL 类型"
        return ast.sql(dialect=dialect), None
    except Exception as e:
        logger.error("行权限: SQL 重写失败, fail-closed: %s", e, exc_info=True)
        return sql, f"行权限应用失败: {e}"
