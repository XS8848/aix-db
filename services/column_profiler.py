"""列内容分析器：对表字段做数据画像，结果持久化到 t_datasource_field.data_profile。

画像策略（按列数据特征分类）：
- categorical（分类/低基数）：DISTINCT 值全量枚举。如省份列 → ["北京市","上海市",...]
- numeric（数值/高基数）：MIN/MAX 范围。如用户 ID 列 → {"min":1,"max":1000}
- random（随机/高基数）：抽样 + distinct 统计。如订单号、备注文本
- empty：全 NULL/空表

触发时机：表结构同步（sync_tables）时对选中表重算；
数据库结构变更（其他部门的 CICD 落地后）再次触发同步即可自动刷新。
"""

import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any

logger = logging.getLogger(__name__)

PROFILE_ENABLED = os.getenv("PROFILE_ENABLED", "true").lower() in ("true", "1", "yes")
# 分类列判定阈值：DISTINCT 数 <= 此值 → 全量枚举
PROFILE_ENUM_MAX = int(os.getenv("PROFILE_ENUM_MAX", "200"))
# 数值/日期类型列的枚举上限：distinct 超过此值即转 min/max（避免 total_amount 之类被全量枚举）
PROFILE_NUMERIC_ENUM_CAP = int(os.getenv("PROFILE_NUMERIC_ENUM_CAP", "20"))
# DISTINCT 探测的扫描行数上限（大表保护：超过则截断采样统计）
PROFILE_SCAN_LIMIT = int(os.getenv("PROFILE_SCAN_LIMIT", "200000"))
# 随机列抽样行数
PROFILE_SAMPLE_SIZE = int(os.getenv("PROFILE_SAMPLE_SIZE", "20"))
# 单个值最大长度（超长截断）
PROFILE_VALUE_MAX_LEN = int(os.getenv("PROFILE_VALUE_MAX_LEN", "64"))
# 并行分析表数
PROFILE_MAX_WORKERS = int(os.getenv("PROFILE_MAX_WORKERS", "4"))

_NUMERIC_TYPE_HINTS = (
    "int",
    "decimal",
    "float",
    "double",
    "numeric",
    "number",
    "real",
)
_DATETIME_TYPE_HINTS = (
    "date",
    "time",
    "timestamp",
    "datetime",
    "year",
)
# 疑似敏感列名（内容不应进入 LLM 上下文 / 分析结果）
_SENSITIVE_COLUMN_HINTS = (
    "phone",
    "mobile",
    "tel",
    "email",
    "mail",
    "address",
    "id_card",
    "idcard",
    "card_no",
    "password",
    "pwd",
    "secret",
    "token",
    "ssn",
    "身份证",
    "手机",
    "电话",
    "邮箱",
    "地址",
    "密码",
)
# 每次探测查询的列数上限（避免单条 SQL 过长）
_PROBE_BATCH_COLS = 20

_profiler_executor = ThreadPoolExecutor(max_workers=PROFILE_MAX_WORKERS)


def is_sensitive_column(column_name: str) -> bool:
    """列名是否命中敏感黑名单（样例/枚举值不应进入分析结果与 LLM 上下文）。"""
    name = (column_name or "").lower()
    return any(hint in name for hint in _SENSITIVE_COLUMN_HINTS)


def is_id_column(column_name: str) -> bool:
    """ID 类列：列名 id 或以 _id 结尾（用户ID、订单ID等 → min/max 而非枚举）。"""
    name = (column_name or "").lower()
    return name == "id" or name.endswith("_id")


def _is_datetime_type(field_type: str | None) -> bool:
    if not field_type:
        return False
    ft = field_type.lower()
    return any(h in ft for h in _DATETIME_TYPE_HINTS)


def _quote(ds_type: str, name: str) -> str:
    """按方言给标识符加引号（MySQL 反引号，其余双引号）。"""
    if (ds_type or "").lower() == "mysql":
        return f"`{name}`"
    return f'"{name}"'


def _norm_value(v: Any) -> str | None:
    """值规范化：NULL/NaN/NaT/空串 → None；超长截断；其余转字符串。"""
    if v is None:
        return None
    s = str(v)
    if s in ("NaT", "nan", "None", ""):
        return None
    if len(s) > PROFILE_VALUE_MAX_LEN:
        return s[:PROFILE_VALUE_MAX_LEN]
    return s


def _is_numeric_type(field_type: str | None) -> bool:
    if not field_type:
        return False
    ft = field_type.lower()
    return any(h in ft for h in _NUMERIC_TYPE_HINTS)


def _run_query(ds_type: str, config: dict, sql: str) -> list[dict[str, Any]]:
    from common.datasource_util import DatasourceConnectionUtil

    return DatasourceConnectionUtil.execute_query(ds_type, config, sql)


def analyze_table(
    ds_type: str,
    config: dict[str, Any],
    table_name: str,
    fields: list[dict[str, Any]],
) -> dict[str, str]:
    """分析一张表的列内容，返回 {field_name: profile_json}。

    fields: [{"field_name": str, "field_type": str|None}, ...]（仅 checked 字段）
    单表失败不抛异常：记录日志并返回已成功的列。
    """
    if not PROFILE_ENABLED or not fields:
        return {}

    # 去重列名（防同名列），保留首个
    seen: dict[str, str | None] = {}
    for f in fields:
        fname = f.get("field_name")
        if fname and fname not in seen:
            seen[fname] = f.get("field_type")
    col_names = list(seen.keys())
    if not col_names:
        return {}

    q = _quote
    quoted_table = q(ds_type, table_name)
    quoted_cols = [q(ds_type, c) for c in col_names]
    profiles: dict[str, dict[str, Any]] = {}
    analyzed_at = datetime.now().isoformat(timespec="seconds")

    try:
        # ── 1. 探测：每列 DISTINCT 计数（合并查询，LIMIT 保护大表） ──
        distinct_counts: dict[str, int] = {}
        for start in range(0, len(col_names), _PROBE_BATCH_COLS):
            batch = col_names[start : start + _PROBE_BATCH_COLS]
            qb = quoted_cols[start : start + _PROBE_BATCH_COLS]
            select_items = ", ".join(
                f"COUNT(DISTINCT {c}) AS d_{i}" for i, c in enumerate(qb)
            )
            inner_cols = ", ".join(qb)
            sql = (
                f"SELECT {select_items} "
                f"FROM (SELECT {inner_cols} FROM {quoted_table} "
                f"LIMIT {PROFILE_SCAN_LIMIT}) AS _probe"
            )
            rows = _run_query(ds_type, config, sql)
            if rows:
                row = rows[0]
                for i, name in enumerate(batch):
                    val = row.get(f"d_{i}")
                    distinct_counts[name] = int(val) if val is not None else 0

        # ── 2. 列分类判定 ──
        # categorical：低基数且非 ID 列；数值/日期列超过枚举上限转 numeric；
        # 敏感列跳过（不写 profile）；日期列一律 min/max
        enum_cols = []
        numeric_cols = []
        random_cols = []
        for col in col_names:
            if is_sensitive_column(col):
                # 敏感列：写标记覆盖旧枚举值（防隐私泄露进 LLM 上下文），不再分析内容
                profiles[col] = {
                    "profile_type": "sensitive",
                    "analyzed_at": analyzed_at,
                }
                continue
            d = distinct_counts.get(col, 0)
            ft = seen.get(col)
            is_num = _is_numeric_type(ft)
            is_dt = _is_datetime_type(ft)
            is_id = is_id_column(col)
            if d == 0:
                profiles[col] = {
                    "profile_type": "empty",
                    "distinct_count": 0,
                    "analyzed_at": analyzed_at,
                }
            elif (not is_id and not is_dt and d <= PROFILE_ENUM_MAX
                  and not (is_num and d > PROFILE_NUMERIC_ENUM_CAP)):
                enum_cols.append(col)
            elif is_id or is_num or is_dt:
                numeric_cols.append(col)
            else:
                random_cols.append(col)

        # ── 3. 分类列：DISTINCT 全量枚举 ──
        for col in enum_cols:
            try:
                qc = q(ds_type, col)
                rows = _run_query(
                    ds_type,
                    config,
                    f"SELECT DISTINCT {qc} FROM {quoted_table} ORDER BY {qc}",
                )
                values: list[str] = []
                for r in rows:
                    v = _norm_value(r.get(col) if col in r else list(r.values())[0])
                    if v is not None and v not in values:
                        values.append(v)
                profiles[col] = {
                    "profile_type": "categorical",
                    "values": values,
                    "distinct_count": distinct_counts.get(col, len(values)),
                    "analyzed_at": analyzed_at,
                }
            except Exception as e:
                logger.warning("列枚举失败 %s.%s: %s", table_name, col, e)

        # ── 4. 数值列：MIN/MAX（合并查询） ──
        if numeric_cols:
            try:
                qn = [q(ds_type, c) for c in numeric_cols]
                select_items = ", ".join(
                    f"MIN({c}) AS min_{i}, MAX({c}) AS max_{i}"
                    for i, c in enumerate(qn)
                )
                rows = _run_query(
                    ds_type,
                    config,
                    f"SELECT {select_items} FROM {quoted_table}",
                )
                if rows:
                    row = rows[0]
                    for i, col in enumerate(numeric_cols):
                        min_v = _norm_value(row.get(f"min_{i}"))
                        max_v = _norm_value(row.get(f"max_{i}"))
                        if min_v is None and max_v is None:
                            continue
                        profiles[col] = {
                            "profile_type": "numeric",
                            "min": min_v,
                            "max": max_v,
                            "distinct_count": distinct_counts.get(col),
                            "analyzed_at": analyzed_at,
                        }
            except Exception as e:
                logger.warning("数值分析失败 %s: %s", table_name, e)

        # ── 5. 随机列：抽样（合并查询） ──
        if random_cols:
            try:
                qr = [q(ds_type, c) for c in random_cols]
                inner = ", ".join(qr)
                sql = (
                    f"SELECT {inner} FROM {quoted_table} "
                    f"LIMIT {PROFILE_SCAN_LIMIT}"
                )
                rows = _run_query(ds_type, config, sql)
                samples: dict[str, list[str]] = {c: [] for c in random_cols}
                for r in rows:
                    for col in random_cols:
                        if len(samples[col]) >= PROFILE_SAMPLE_SIZE:
                            continue
                        v = _norm_value(r.get(col) if col in r else None)
                        if v is not None and v not in samples[col]:
                            samples[col].append(v)
                for col in random_cols:
                    if samples[col]:
                        profiles[col] = {
                            "profile_type": "random",
                            "sample": samples[col],
                            "distinct_count": distinct_counts.get(col),
                            "sample_size": len(samples[col]),
                            "analyzed_at": analyzed_at,
                        }
            except Exception as e:
                logger.warning("随机列抽样失败 %s: %s", table_name, e)

    except Exception as e:
        logger.error("列内容分析失败（表 %s）: %s", table_name, e, exc_info=True)

    return {name: json.dumps(profiles[name], ensure_ascii=False) for name in profiles}


def run_analysis_for_datasource(
    ds_id: int,
    table_names: list[str] | None = None,
) -> int:
    """对数据源的 checked 表重算列内容分析（可限定表名列表）。

    并行分析（每表独立连接）。返回分析的字段数。
    """
    from model.datasource_models import Datasource, DatasourceField, DatasourceTable
    from model.db_connection_pool import get_db_pool

    if not PROFILE_ENABLED:
        return 0

    from common.datasource_util import DatasourceConfigUtil

    with get_db_pool().get_session() as session:
        ds = session.query(Datasource).filter(Datasource.id == ds_id).first()
        if not ds:
            return 0
        ds_type = ds.type or ""
        try:
            config = DatasourceConfigUtil.decrypt_config(ds.configuration)
        except Exception as e:
            logger.error("数据源配置解密失败 ds_id=%s: %s", ds_id, e)
            return 0

        tables = (
            session.query(DatasourceTable)
            .filter(
                DatasourceTable.ds_id == ds_id,
                DatasourceTable.checked,
            )
            .all()
        )
        if table_names:
            tables = [t for t in tables if t.table_name in table_names]
        if not tables:
            return 0

        # 提取纯标量数据（ORM 对象不能跨 session/线程使用）
        table_specs: list[tuple[int, str, list[dict]]] = []
        for t in tables:
            fields = (
                session.query(DatasourceField)
                .filter(
                    DatasourceField.ds_id == ds_id,
                    DatasourceField.table_id == t.id,
                    DatasourceField.checked,
                )
                .all()
            )
            field_specs = [
                {"field_name": f.field_name, "field_type": f.field_type}
                for f in fields
            ]
            if field_specs:
                table_specs.append((t.id, t.table_name, field_specs))

    def _analyze_one(spec) -> tuple[int, str, dict[str, str]]:
        table_id, table_name, field_specs = spec
        try:
            profiles = analyze_table(ds_type, config, table_name, field_specs)
            return table_id, table_name, profiles
        except Exception as e:
            logger.error("分析表 %s 失败: %s", table_name, e)
            return table_id, table_name, {}

    results = list(_profiler_executor.map(_analyze_one, table_specs))

    # 3. 回写 data_profile
    updated_fields = 0
    with get_db_pool().get_session() as session:
        for table_id, table_name, profiles in results:
            for field_name, profile_json in profiles.items():
                field = (
                    session.query(DatasourceField)
                    .filter(
                        DatasourceField.ds_id == ds_id,
                        DatasourceField.table_id == table_id,
                        DatasourceField.field_name == field_name,
                    )
                    .first()
                )
                if field:
                    field.data_profile = profile_json
                    updated_fields += 1
            if profiles:
                logger.info(
                    "✅ 列内容分析完成：%s.%s 共 %d 列",
                    ds_id,
                    table_name,
                    len(profiles),
                )
        session.commit()
    return updated_fields
