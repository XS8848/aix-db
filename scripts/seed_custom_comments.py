"""
为 housekeeping_db (#2) 和 book_list (#3) 填充自定义注释并重建表 embedding。
"""
import logging
import sys
import time

from dotenv import load_dotenv

load_dotenv(".env.dev")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
)
logger = logging.getLogger(__name__)


from model.db_connection_pool import get_db_pool
from model.datasource_models import Datasource, DatasourceTable, DatasourceField


def main():

    with get_db_pool().get_session() as session:
        # ── 第一步: housekeeping_db ──────────────────────────
        ds1 = session.query(Datasource).filter(Datasource.name == "housekeeping_db").first()
        if ds1:
            logger.info("=" * 60)
            logger.info("数据源: housekeeping_db (#%s)", ds1.id)
            logger.info("=" * 60)
            _seed_housekeeping(session, ds1)
        else:
            logger.warning("未找到 housekeeping_db 数据源")

        # ── 第二步: book_list ────────────────────────────────
        ds2 = session.query(Datasource).filter(Datasource.name == "book_list").first()
        if ds2:
            logger.info("=" * 60)
            logger.info("数据源: book_list (#%s)", ds2.id)
            logger.info("=" * 60)
            _seed_book_list(session, ds2)
        else:
            logger.warning("未找到 book_list 数据源")

        session.commit()

        # ── 第三步: 重建 embedding ──────────────────────────
        for ds in [ds1, ds2]:
            if not ds:
                continue
            logger.info("=" * 60)
            logger.info("重建 embedding: %s", ds.name)
            logger.info("=" * 60)
            _recalc_embeddings(session, ds)

        session.commit()
        logger.info("✅ 全部完成")


# ── 表/字段注释定义 ─────────────────────────────────────

HOUSEKEEPING_TABLE_COMMENTS = {
    "users": "用户信息表（统计用户数量按城市，关联订单）",
    "regions": "地区/城市信息表（关联用户地址和订单所属地区）",
    "orders": "订单主表（含订单金额统计，关联用户和地区）",
    "order_items": "服务项购买明细表（每个服务项的数量和价格）",
    "services": "服务项目表（可提供的服务/产品）",
    "employees": "员工信息表",
}

HOUSEKEEPING_FIELD_COMMENTS = {
    "users": {
        "id": "用户ID",
        "name": "用户名",
        "phone": "用户手机号",
        "email": "用户邮箱",
        "address": "用户地址",
        "region_id": "所属地区ID（关联regions表）",
        "created_at": "创建时间",
        "updated_at": "更新时间",
    },
    "regions": {
        "id": "地区ID",
        "name": "地区名称",
        "city": "城市名",
        "province": "省份名",
        "created_at": "创建时间",
    },
    "orders": {
        "id": "订单ID",
        "user_id": "用户ID（关联users表）",
        "region_id": "地区ID（关联regions表）",
        "order_number": "订单编号",
        "total_amount": "订单总金额（金额排序用）",
        "status": "订单状态",
        "payment_status": "支付状态",
        "scheduled_date": "预约日期",
        "completed_date": "完成日期",
        "created_at": "创建时间",
        "updated_at": "更新时间",
    },
    "order_items": {
        "id": "明细ID",
        "order_id": "订单ID（关联orders表）",
        "service_id": "服务ID（关联services表）",
        "quantity": "数量",
        "unit_price": "单价",
        "total_price": "小计金额",
        "created_at": "创建时间",
    },
    "services": {
        "id": "服务ID",
        "name": "服务名称",
        "description": "服务描述",
        "price": "服务价格",
        "category": "服务分类",
        "duration_hours": "服务时长（小时）",
        "is_active": "是否启用",
        "created_at": "创建时间",
        "updated_at": "更新时间",
    },
    "employees": {
        "id": "员工ID",
        "name": "员工姓名",
        "phone": "员工手机号",
        "email": "员工邮箱",
        "position": "职位",
        "region_id": "所属地区ID（关联regions表）",
        "hire_date": "入职日期",
        "is_active": "是否在职",
        "created_at": "创建时间",
    },
}

BOOK_LIST_TABLE_COMMENTS = {
    "books": "书目信息表（含书名、作者、ISBN、出版年份、分类）",
    "clc_classification": "中图法分类表（含I文学、TP计算机等图书分类信息）",
    "users": "系统用户表（含管理员、普通用户）",
    "folder_books": "收藏夹-书目关联表",
    "user_favorites": "用户收藏表（收藏次数、收藏排行）",
    "visit_logs": "网站访问日志记录表",
    "visit_stats": "网站访问量统计汇总表（日访问量、独立访客）",
    "search_history": "用户搜索关键词记录表（含搜索词、搜索次数）",
    "page_stats": "页面访问统计表（页面访问量、页面排行）",
}

BOOK_LIST_FIELD_COMMENTS = {
    "books": {
        "id": "书目ID",
    },
    "clc_classification": {
        "id": "分类ID",
        "created_at": "创建时间",
        "updated_at": "更新时间",
    },
    "users": {
        "id": "用户ID",
    },
    "folder_books": {
        "id": "关联ID",
    },
    "user_favorites": {
        "id": "收藏ID",
    },
    "visit_logs": {
        "id": "日志ID",
    },
    "visit_stats": {
        "id": "统计ID",
    },
    "search_history": {
        "id": "历史ID",
    },
    "page_stats": {
        "id": "统计ID",
    },
}


# ── 填充函数 ────────────────────────────────────────


def _seed_housekeeping(session, ds):
    tables = session.query(DatasourceTable).filter(
        DatasourceTable.ds_id == ds.id,
        DatasourceTable.checked == True,
    ).all()

    for t in tables:
        tname = t.table_name

        # 表注释
        if tname in HOUSEKEEPING_TABLE_COMMENTS:
            comment = HOUSEKEEPING_TABLE_COMMENTS[tname]
            if t.custom_comment != comment:
                old = t.custom_comment
                t.custom_comment = comment
                logger.info("  📋 表 %-15s: custom_comment %r -> %r", tname, old, comment)

        # 字段注释
        field_comments = HOUSEKEEPING_FIELD_COMMENTS.get(tname, {})
        fields = session.query(DatasourceField).filter(
            DatasourceField.table_id == t.id,
        ).all()
        for f in fields:
            if f.field_name in field_comments:
                comment = field_comments[f.field_name]
                if f.custom_comment != comment:
                    old = f.custom_comment
                    f.custom_comment = comment
                    logger.info("  📝 表 %-15s 字段 %-15s: custom_comment %r -> %r", tname, f.field_name, old, comment)

    session.flush()
    logger.info("  ✅ housekeeping_db 注释填充完成")


def _seed_book_list(session, ds):
    tables = session.query(DatasourceTable).filter(
        DatasourceTable.ds_id == ds.id,
        DatasourceTable.checked == True,
    ).all()

    for t in tables:
        tname = t.table_name

        # 表注释
        if tname in BOOK_LIST_TABLE_COMMENTS:
            comment = BOOK_LIST_TABLE_COMMENTS[tname]
            if t.custom_comment != comment:
                old = t.custom_comment
                t.custom_comment = comment
                logger.info("  📋 表 %-20s: custom_comment %r -> %r", tname, old, comment)

        # 字段注释
        field_comments = BOOK_LIST_FIELD_COMMENTS.get(tname, {})
        fields = session.query(DatasourceField).filter(
            DatasourceField.table_id == t.id,
        ).all()
        for f in fields:
            if f.field_name in field_comments:
                comment = field_comments[f.field_name]
                if f.custom_comment != comment:
                    old = f.custom_comment
                    f.custom_comment = comment
                    logger.info("  📝 表 %-20s 字段 %-15s: custom_comment %r -> %r", tname, f.field_name, old, comment)

    session.flush()
    logger.info("  ✅ book_list 注释填充完成")


# ── 重建 embedding ──────────────────────────────────


def _recalc_embeddings(session, ds):
    from common.local_embedding import generate_embedding_local_sync

    tables = session.query(DatasourceTable).filter(
        DatasourceTable.ds_id == ds.id,
        DatasourceTable.checked == True,
    ).all()

    success = 0
    for t in tables:
        fields = session.query(DatasourceField).filter(
            DatasourceField.table_id == t.id,
            DatasourceField.checked == True,
        ).order_by(DatasourceField.field_index or 0).all()

        # 构建文档（使用 custom_comment）
        parts = [t.table_name]
        table_comment = t.custom_comment or t.table_comment or ""
        if table_comment:
            parts.append(table_comment)
        for f in fields:
            parts.append(f.field_name)
            comment = f.custom_comment or f.field_comment or ""
            if comment:
                parts.append(comment)
        document = " ".join(parts)

        if not document.strip():
            logger.warning("  ⚠️ 表 %s 文档为空，跳过", t.table_name)
            continue

        logger.info("  🧮 计算表 %s 的 embedding（文档长度: %d 字符）", t.table_name, len(document))
        t0 = time.time()
        embedding_vec = generate_embedding_local_sync(document)
        if embedding_vec:
            import json
            t.embedding = json.dumps(embedding_vec)
            session.flush()
            success += 1
            logger.info("  ✅ 表 %s 完成（%.2fs, 维度: %d）", t.table_name, time.time() - t0, len(embedding_vec))
        else:
            logger.warning("  ⚠️ 表 %s embedding 生成失败", t.table_name)

    logger.info("  ✅ embedding 重建完成: %d/%d 成功", success, len(tables))


if __name__ == "__main__":
    main()
