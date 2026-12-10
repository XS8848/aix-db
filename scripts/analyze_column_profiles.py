"""列内容分析全量重算脚本。

用法：
    python scripts/analyze_column_profiles.py              # 分析全部数据源
    python scripts/analyze_column_profiles.py --ds-id 2    # 仅分析指定数据源
    python scripts/analyze_column_profiles.py --ds-id 2 --tables orders,regions  # 限定表

说明：
    - 对每个数据源的 checked 表做列内容分析（分类枚举/数值范围/随机抽样），
      结果写入 t_datasource_field.data_profile，供 M-Schema 提示词使用。
    - 数据库结构变更（其他部门 CICD 落地后）再次运行本脚本即可刷新，
      或在数据源管理页重新"同步表结构"（sync_tables 自动触发分析）。
"""

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.load_env import load_env  # noqa: E402

load_env()

logger = logging.getLogger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(description="列内容分析全量重算")
    parser.add_argument("--ds-id", type=int, default=None, help="数据源ID（缺省分析全部）")
    parser.add_argument("--tables", type=str, default="", help="逗号分隔的表名列表（可选）")
    args = parser.parse_args()

    from model.datasource_models import Datasource
    from model.db_connection_pool import get_db_pool
    from services.column_profiler import run_analysis_for_datasource

    table_names = [t.strip() for t in args.tables.split(",") if t.strip()] or None

    if args.ds_id:
        ds_ids = [args.ds_id]
    else:
        with get_db_pool().get_session() as session:
            ds_ids = [ds.id for ds in session.query(Datasource).all()]
        if not ds_ids:
            logger.warning("没有可分析的数据源")
            return 0

    total = 0
    for ds_id in ds_ids:
        logger.info("开始分析数据源 ds_id=%s ...", ds_id)
        try:
            n = run_analysis_for_datasource(ds_id, table_names=table_names)
            total += n
            logger.info("ds_id=%s 完成，更新 %d 个字段", ds_id, n)
        except Exception as e:
            logger.error("ds_id=%s 分析失败: %s", ds_id, e, exc_info=True)

    logger.info("全量列内容分析完成，共更新 %d 个字段", total)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(main())
