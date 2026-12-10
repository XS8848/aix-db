"""会话(conversation)管理服务。

t_conversation 是会话的唯一权威实体：chat_id 归属、标题、状态、活跃时间。
t_user_qa_record 是消息明细；本模块负责两者的一致性：
- 新消息写入时 touch_conversation() 登记/更新会话
- 所有读取按 user_id 过滤归属
"""
import logging
import uuid
from datetime import datetime

from model.db_connection_pool import get_db_pool
from model.db_models import TConversation, TUserQaRecord
from model.serializers import model_to_dict

logger = logging.getLogger(__name__)

pool = get_db_pool()

TITLE_LEN = 50


def create_conversation(
    user_id: int,
    qa_type: str = "DATABASE_QA",
    datasource_id: int | None = None,
    title: str = "",
) -> dict:
    """创建会话,返回 {chat_id, title}。chat_id 由后端生成。"""
    chat_id = str(uuid.uuid4())
    title_saved = (title or "")[:TITLE_LEN]
    with pool.get_session() as session:
        session.add(
            TConversation(
                chat_id=chat_id,
                user_id=user_id,
                title=title_saved,
                qa_type=qa_type,
                datasource_id=datasource_id,
                status="active",
                last_active_at=datetime.now(),
            )
        )
        session.commit()
    return {"chat_id": chat_id, "title": title_saved}


def list_conversations(
    user_id: int,
    page: int,
    size: int,
    keyword: str = "",
    qa_type: str = "",
) -> dict:
    """分页列出用户会话(按最后活跃倒序,排除已删除)。"""
    with pool.get_session() as session:
        query = session.query(TConversation).filter(
            TConversation.user_id == user_id,
            TConversation.status != "deleted",
        )
        if keyword:
            query = query.filter(TConversation.title.like(f"%{keyword.strip()}%"))
        if qa_type:
            query = query.filter(TConversation.qa_type == qa_type)
        total_count = query.count()
        rows = (
            query.order_by(
                TConversation.last_active_at.desc(), TConversation.id.desc()
            )
            .offset((page - 1) * size)
            .limit(size)
            .all()
        )
        return {
            "records": [model_to_dict(c) for c in rows],
            "total_count": total_count,
            "current_page": page,
            "total_pages": (total_count + size - 1) // size if size else 0,
        }


def get_conversation(user_id: int, chat_id: str) -> dict | None:
    """获取会话详情 + 消息列表(归属校验)。非本人或不存在返回 None。"""
    with pool.get_session() as session:
        conv = (
            session.query(TConversation)
            .filter(TConversation.chat_id == chat_id, TConversation.user_id == user_id)
            .first()
        )
        if not conv:
            return None
        msgs = (
            session.query(TUserQaRecord)
            .filter(
                TUserQaRecord.chat_id == chat_id,
                TUserQaRecord.user_id == user_id,
            )
            .order_by(TUserQaRecord.id.asc())
            .all()
        )
        return {
            "conversation": model_to_dict(conv),
            "messages": [model_to_dict(m) for m in msgs],
        }


def update_conversation(
    user_id: int,
    chat_id: str,
    title: str | None = None,
    datasource_id: int | None = None,
    status: str | None = None,
) -> bool:
    """更新会话(归属校验)。成功返回 True,非本人/不存在返回 False。"""
    with pool.get_session() as session:
        conv = (
            session.query(TConversation)
            .filter(TConversation.chat_id == chat_id, TConversation.user_id == user_id)
            .first()
        )
        if not conv:
            return False
        if title is not None:
            conv.title = title[:TITLE_LEN]
        if datasource_id is not None:
            conv.datasource_id = datasource_id
        if status is not None:
            conv.status = status
        session.commit()
        return True


def delete_conversation(user_id: int, chat_id: str) -> bool:
    """软删除会话(归属校验)。"""
    return update_conversation(user_id, chat_id, status="deleted")


def touch_conversation(
    user_id: int,
    chat_id: str,
    qa_type: str = "DATABASE_QA",
    datasource_id: int | None = None,
    title: str = "",
) -> None:
    """消息写入后登记/更新会话最后活跃时间。

    会话不存在时自动登记(兼容前端旧 chat_id 直传流程),标题取首条问题截断。
    """
    if not chat_id or not user_id:
        return
    try:
        with pool.get_session() as session:
            conv = (
                session.query(TConversation)
                .filter(
                    TConversation.chat_id == chat_id,
                    TConversation.user_id == user_id,
                )
                .first()
            )
            now = datetime.now()
            if conv:
                conv.last_active_at = now
                if not conv.title and title:
                    conv.title = title[:TITLE_LEN]
            else:
                session.add(
                    TConversation(
                        chat_id=chat_id,
                        user_id=user_id,
                        title=title[:TITLE_LEN],
                        qa_type=qa_type,
                        datasource_id=datasource_id,
                        status="active",
                        last_active_at=now,
                    )
                )
            session.commit()
    except Exception as e:
        logger.error(f"登记会话失败: {e}", exc_info=True)
