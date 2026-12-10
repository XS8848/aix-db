import json
import logging
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import bcrypt
import jwt
from sqlalchemy import text
from sqlalchemy.orm import Session

from common.exception import MyException
from common.token_decorator import get_jwt_secret
from constants.code_enum import DataTypeEnum, IntentEnum, SysCodeEnum
from model.db_connection_pool import get_db_pool
from model.db_models import TConversation, TUser, TUserQaRecord
from model.schemas import PaginatedResponse
from model.serializers import model_to_dict
from services.conversation_service import touch_conversation

logger = logging.getLogger(__name__)

# 固定盐值，确保相同的密码生成相同的哈希值（注意：生产环境通常建议随机盐值以提高安全性，但根据需求此处固定）
PASSWORD_SALT = b'$2b$12$rmnFss1KlnSgcRKCv/Q8e.'

pool = get_db_pool()


@dataclass
class UserQaRecord:
    """用户问答记录参数对象，避免函数签名膨胀。"""
    uuid_str: str
    chat_id: int
    question: str
    to2_answer: list[str]
    to4_answer: dict[str, Any]
    qa_type: str
    user_token: str
    file_list: dict[str, Any] = field(default_factory=dict)
    datasource_id: int = None
    sql_statement: str = ""
    t16_think: str = ""
    duration_ms: int = None
    tool_call_count: int = None
    error_type: str = None


def execute_sql_dict(sql: str, params: tuple = None) -> list[dict]:
    """
    执行 SQL 查询并返回字典列表
    :param sql: SQL 查询语句（支持 %s 占位符）
    :param params: 参数元组（可选）
    :return: 字典列表
    """
    with pool.get_session() as session:
        if params:
            # 将 %s 占位符转换为命名参数
            param_dict = {f"param_{i}": val for i, val in enumerate(params)}
            # 替换 %s 为命名参数
            sql_with_params = sql
            for i in range(len(params)):
                sql_with_params = sql_with_params.replace("%s", f":param_{i}", 1)
            result = session.execute(text(sql_with_params), param_dict)
        else:
            result = session.execute(text(sql))
        rows = result.fetchall()
        columns = result.keys()

        result_list = []
        for row in rows:
            row_dict = {}
            for i, col in enumerate(columns):
                value = row[i]
                # 处理日期时间类型
                if isinstance(value, datetime):
                    value = value.strftime("%Y-%m-%d %H:%M:%S")
                row_dict[col] = value
            result_list.append(row_dict)
        return result_list


def execute_sql_update(sql: str, params: tuple = None):
    """
    执行 SQL 更新/插入/删除操作
    :param sql: SQL 语句（支持 %s 占位符）
    :param params: 参数元组（可选）
    :return: 影响的行数
    """
    with pool.get_session() as session:
        if params:
            # 将 %s 占位符转换为命名参数
            param_dict = {f"param_{i}": val for i, val in enumerate(params)}
            # 替换 %s 为命名参数
            sql_with_params = sql
            for i in range(len(params)):
                sql_with_params = sql_with_params.replace("%s", f":param_{i}", 1)
            result = session.execute(text(sql_with_params), param_dict)
        else:
            result = session.execute(text(sql))
        session.commit()
        return result.rowcount


async def authenticate_user(username, password):
    """验证用户凭据并返回用户信息或 None"""
    with pool.get_session() as session:
        session: Session = session
        user = session.query(TUser).filter(TUser.userName == username).first()
        if user and user.password:
            # 1. 优先尝试使用固定盐值验证
            try:
                if bcrypt.hashpw(password.encode('utf-8'), PASSWORD_SALT).decode('utf-8') == user.password:
                    return model_to_dict(user)
            except Exception:
                pass

            # 2. 兼容性验证：尝试标准bcrypt验证 (适用于旧的随机盐值)
            try:
                if bcrypt.checkpw(password.encode('utf-8'), user.password.encode('utf-8')):
                    return model_to_dict(user)
            except ValueError:
                pass


        return False
    # sql = f"""select * from t_user where userName='{username}' and password='{password}'"""
    # report_dict = MysqlUtil().query_mysql_dict(sql)
    # if len(report_dict) > 0:
    #     return report_dict[0]
    # else:
    #     return False


async def generate_jwt_token(user_id, username, role="user"):
    """生成 JWT token"""
    payload = {
        "id": str(user_id),
        "username": username,
        "role": role,
        "exp": datetime.utcnow() + timedelta(hours=24),
    }  # Token 过期时间
    token = jwt.encode(payload, get_jwt_secret(), algorithm="HS256")
    return token


async def decode_jwt_token(token):
    """解析 JWT token 并返回 payload"""
    try:
        # 使用与生成 token 时相同的密钥和算法来解码 token
        payload = jwt.decode(token, key=get_jwt_secret(), algorithms=["HS256"])
        # 检查 token 是否过期
        if "exp" in payload and datetime.utcfromtimestamp(payload["exp"]) < datetime.utcnow():
            raise jwt.ExpiredSignatureError("Token has expired")
        return payload
    except jwt.ExpiredSignatureError as e:
        # 处理过期的 token
        return None, 401, str(e)
    except jwt.InvalidTokenError as e:
        # 处理无效的 token
        return None, 400, str(e)
    except Exception as e:
        # 处理其他可能的错误
        return None, 500, str(e)


async def get_user_info(request) -> dict:
    """获取登录用户信息"""
    token = request.headers.get("Authorization")

    # 检查 Authorization 头是否存在
    if not token:
        logging.error("Authorization header is missing")
        raise MyException(SysCodeEnum.c_401)

    # 检查 Authorization 头格式是否正确
    if not token.startswith("Bearer "):
        logging.error("Invalid Authorization header format")
        raise MyException(SysCodeEnum.c_400)

    # 提取 token
    token = token.split(" ")[1].strip()

    # 检查 token 是否为空
    if not token:
        logging.error("Token is empty or whitespace")
        raise MyException(SysCodeEnum.c_400)

    try:
        # 解码 JWT token
        user_info = await decode_jwt_token(token)
    except Exception as e:
        logging.error(f"Failed to decode JWT token: {e}")
        raise MyException(SysCodeEnum.c_401)

    return user_info


async def add_question_record(
    uuid_str, user_token, conversation_id, message_id, task_id, chat_id, question, t02_answer, t04_answer, qa_type
):
    """
    @:param uuid_str: 唯一ID
    @param user_token: 用户token
    @param conversation_id: dify会话ID
    @param message_id: 消息ID
    @param task_id: 任务ID
    @param chat_id: 聊天ID
    @param question: 问题
    @param t02_answer: 回答
    @param t04_answer: 回答
    @param qa_type: 问答类型
    记录用户问答记录，如果记录已存在，则更新之；否则，创建新记录。
    """
    try:
        user_dict = await decode_jwt_token(user_token)
        user_id = user_dict["id"]

        file_key = ""

        with pool.get_session() as session:
            existing = (
                session.query(TUserQaRecord)
                .filter(
                    TUserQaRecord.user_id == user_id,
                    TUserQaRecord.chat_id == chat_id,
                    TUserQaRecord.message_id == message_id,
                )
                .first()
            )

            if existing:
                existing.to4_answer = json.dumps(t04_answer, ensure_ascii=False)
            else:
                new_record = TUserQaRecord(
                    uuid=uuid_str,
                    user_id=user_id,
                    conversation_id=conversation_id,
                    message_id=message_id,
                    task_id=task_id,
                    chat_id=chat_id,
                    question=question,
                    to2_answer=json.dumps(t02_answer, ensure_ascii=False),
                    qa_type=qa_type,
                    file_key=file_key,
                )
                session.add(new_record)

    except Exception as e:
        traceback.print_exception(e)
        logger.error("保存用户问答日志失败: %s", e)


async def add_user_record(record: UserQaRecord) -> int | None:
    """
    新增用户问答记录
    """
    try:
        # 1. 解析用户信息
        user_info = await decode_jwt_token(record.user_token)
        user_id = user_info.get("id")
        if not user_id:
            raise ValueError("Invalid user token: missing user_id")

        # 2. 组装 answer 数据
        t02_content = "".join(str(item) for item in (record.to2_answer or []))
        t02_message_json = {
            "data": {"messageType": "continue", "content": t02_content},
            "dataType": DataTypeEnum.ANSWER.value[0],
        }
        t02_answer_str = json.dumps(t02_message_json, ensure_ascii=False)

        # 3. 插入数据库并返回插入的记录ID
        insert_sql = """
            INSERT INTO t_user_qa_record
            (uuid, user_id, chat_id, question, to2_answer,to4_answer, qa_type,file_key, datasource_id, sql_statement, t16_think, duration_ms, tool_call_count, error_type)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
        """
        file_list = record.file_list or {}
        insert_params = (
            record.uuid_str,
            user_id,
            record.chat_id,
            record.question,
            t02_answer_str,
            json.dumps(record.to4_answer, ensure_ascii=False),
            record.qa_type,
            json.dumps(file_list, ensure_ascii=False) if file_list and len(file_list) > 0 else "",
            record.datasource_id,
            record.sql_statement or "",
            record.t16_think or "",
            record.duration_ms,
            record.tool_call_count,
            record.error_type,
        )

        result = execute_sql_dict(sql=insert_sql, params=insert_params)
        record_id = result[0]["id"] if result else None

        # 登记/更新会话(t_conversation),保持会话实体与消息记录一致
        if record_id:
            touch_conversation(
                user_id,
                record.chat_id,
                qa_type=record.qa_type or "DATABASE_QA",
                datasource_id=record.datasource_id,
                title=record.question or "",
            )

        return record_id

    except Exception as e:
        logger.error("Failed to insert user QA record: %s", e, exc_info=True)
        raise


def list_recent_questions(user_id: int, datasource_id: int, limit: int = 10) -> list[str]:
    """查询当前用户在指定数据源下最近问过的问题。"""
    if not user_id or not datasource_id:
        return []

    try:
        with pool.get_session() as session:
            rows = (
                session.query(TUserQaRecord.question)
                .filter(
                    TUserQaRecord.user_id == user_id,
                    TUserQaRecord.datasource_id == datasource_id,
                    TUserQaRecord.qa_type == "DATABASE_QA",
                    TUserQaRecord.question.isnot(None),
                    TUserQaRecord.question != "",
                )
                .order_by(TUserQaRecord.create_time.desc(), TUserQaRecord.id.desc())
                .limit(max(limit * 3, limit))
                .all()
            )

        questions: list[str] = []
        seen: set[str] = set()
        for row in rows:
            question = (row[0] or "").strip()
            if not question or question in seen:
                continue
            seen.add(question)
            questions.append(question)
            if len(questions) >= limit:
                break
        return questions
    except Exception as e:
        logger.error("Failed to list recent questions: %s", e, exc_info=True)
        return []


async def delete_user_record(user_id, record_ids):
    """
    删除用户问答记录
    :param user_id: 用户ID
    :param record_ids: 要删除的记录ID列表
    :return: None
    """
    # 确保 record_ids 是一个非空列表
    if not isinstance(record_ids, list) or not record_ids:
        raise ValueError("record_ids 必须是非空列表")

    # 创建 IN 子句和对应的参数列表
    in_clause = ", ".join(["%s"] * len(record_ids))
    sql = f"""
        DELETE FROM t_user_qa_record
        WHERE user_id = %s AND chat_id IN ({in_clause})
    """

    # 将 user_id 添加到参数列表的开头
    params = tuple([user_id] + record_ids)

    # 执行更新操作
    execute_sql_update(sql=sql, params=params)


def get_chat_owner(chat_id: str) -> int | None:
    """查询 chat_id 归属用户 ID。

    以 t_conversation 为权威实体;无登记记录返回 None(新会话,允许创建)。
    """
    if not chat_id:
        return None
    try:
        with pool.get_session() as session:
            row = (
                session.query(TConversation.user_id)
                .filter(TConversation.chat_id == chat_id)
                .first()
            )
            return row[0] if row else None
    except Exception as e:
        logger.error(f"查询 chat_id 归属失败: {e}", exc_info=True)
        return None


async def query_user_record(user_id, page, size, search_text, chat_id):
    """
    根据用户id查询用户问答记录
    如果chat_id不为空，则查询该chat_id的所有记录；否则根据chat_id去重，取id最小的那条
    :param page
    :param size
    :param user_id
    :param search_text
    :param chat_id
    :return:
    """
    from sqlalchemy import and_, func

    from model.datasource_models import Datasource

    offset = (page - 1) * size

    with pool.get_session() as session:
        if chat_id:
            # 直接查询该对话下的所有记录
            base_query = (
                session.query(TUserQaRecord, Datasource.name.label("datasource_name"))
                .outerjoin(Datasource, TUserQaRecord.datasource_id == Datasource.id)
                .filter(TUserQaRecord.chat_id == chat_id)
            )
            if search_text:
                base_query = base_query.filter(
                    TUserQaRecord.question.like(f"%{search_text.strip()}%")
                )
            # 归属过滤与搜索词是 AND 关系,不能互相跳过,否则可越权读取他人对话
            if user_id:
                base_query = base_query.filter(TUserQaRecord.user_id == user_id)

            total_count = base_query.count()

            rows = (
                base_query
                .order_by(TUserQaRecord.id.asc())
                .offset(offset)
                .limit(size)
                .all()
            )
            records = []
            for rec, ds_name in rows:
                d = model_to_dict(rec)
                d["datasource_name"] = ds_name
                records.append(d)
        else:
            # 按 chat_id 去重，取 id 最小的记录
            filters = []
            if search_text:
                filters.append(
                    TUserQaRecord.question.like(f"%{search_text.strip()}%")
                )
            if user_id:
                filters.append(TUserQaRecord.user_id == user_id)

            # 子查询：每个 chat_id 取最小 id
            subq = (
                session.query(
                    TUserQaRecord.chat_id,
                    func.min(TUserQaRecord.id).label("min_id"),
                )
                .filter(*filters)
                .group_by(TUserQaRecord.chat_id)
                .subquery()
            )

            total_count = session.query(func.count()).select_from(subq).scalar() or 0

            rows = (
                session.query(TUserQaRecord, Datasource.name.label("datasource_name"))
                .join(
                    subq,
                    and_(
                        TUserQaRecord.chat_id == subq.c.chat_id,
                        TUserQaRecord.id == subq.c.min_id,
                    ),
                )
                .outerjoin(Datasource, TUserQaRecord.datasource_id == Datasource.id)
                .order_by(TUserQaRecord.id.desc())
                .offset(offset)
                .limit(size)
                .all()
            )
            records = []
            for rec, ds_name in rows:
                d = model_to_dict(rec)
                d["datasource_name"] = ds_name
                records.append(d)

    total_pages = (total_count + size - 1) // size if total_count > 0 else 0
    return PaginatedResponse(
        records=records,
        current_page=page,
        total_count=total_count,
        total_pages=total_pages,
    )


async def query_user_record_list(user_id, page, size, search_text):
    """
    查询用户对话历史列表（简化版，只返回必要字段，用于登录渲染优化）
    根据chat_id去重，取id最小的那条
    :param page: 页码
    :param size: 每页大小
    :param user_id: 用户ID
    :param search_text: 搜索关键词
    :return: 包含必要字段的记录列表
    """
    from sqlalchemy import and_, func

    from model.datasource_models import Datasource

    offset = (page - 1) * size

    with pool.get_session() as session:
        filters = []
        if search_text:
            filters.append(
                TUserQaRecord.question.like(f"%{search_text.strip()}%")
            )
        if user_id:
            filters.append(TUserQaRecord.user_id == user_id)

        # 子查询：每个 chat_id 取最小 id
        subq = (
            session.query(
                TUserQaRecord.chat_id,
                func.min(TUserQaRecord.id).label("min_id"),
            )
            .filter(*filters)
            .group_by(TUserQaRecord.chat_id)
            .subquery()
        )

        total_count = session.query(func.count()).select_from(subq).scalar() or 0
        total_pages = (total_count + size - 1) // size if total_count > 0 else 0

        rows = (
            session.query(
                TUserQaRecord.uuid,
                TUserQaRecord.question,
                TUserQaRecord.chat_id,
                TUserQaRecord.qa_type,
                TUserQaRecord.datasource_id,
                Datasource.name.label("datasource_name"),
            )
            .join(
                subq,
                and_(
                    TUserQaRecord.chat_id == subq.c.chat_id,
                    TUserQaRecord.id == subq.c.min_id,
                ),
            )
            .outerjoin(Datasource, TUserQaRecord.datasource_id == Datasource.id)
            .order_by(TUserQaRecord.id.desc())
            .offset(offset)
            .limit(size)
            .all()
        )

        records = [
            {
                "uuid": r.uuid,
                "question": r.question,
                "chat_id": r.chat_id,
                "qa_type": r.qa_type,
                "datasource_id": r.datasource_id,
                "datasource_name": r.datasource_name,
            }
            for r in rows
        ]

    return PaginatedResponse(
        records=records,
        current_page=page,
        total_count=total_count,
        total_pages=total_pages,
    )


def query_user_qa_record(chat_id):
    """
    根据chat_id查询对话记录
    :param chat_id:
    :return:
    """
    with pool.get_session() as session:
        session: Session = session
        records = (
            session.query(TUserQaRecord)
            .filter(TUserQaRecord.chat_id == chat_id)
            .order_by(TUserQaRecord.id.desc())
            .all()
        )
        return model_to_dict(records)
    # sql = f"select * from t_user_qa_record where chat_id='{chat_id}' order by id desc limit 1"
    # return mysql_client.query_mysql_dict(sql)


async def get_record_sql(record_id: int, user_id: int) -> dict:
    """
    根据记录ID查询SQL语句
    :param record_id: 记录ID
    :param user_id: 用户ID（用于权限验证）
    :return: 包含SQL语句的字典，如果记录不存在或用户无权限则返回空字符串
    """
    try:
        with pool.get_session() as session:
            session: Session = session
            record = (
                session.query(TUserQaRecord)
                .filter(
                    TUserQaRecord.id == record_id,
                    TUserQaRecord.user_id == user_id
                )
                .first()
            )
            if record:
                return {"sql_statement": record.sql_statement or ""}
            else:
                return {"sql_statement": ""}
    except Exception as e:
        logger.error("查询记录SQL失败: %s", e, exc_info=True)
        return {"sql_statement": ""}



async def query_user_list(page, size, name=None):
    """
    查询用户列表
    :param page: 页码
    :param size: 每页大小
    :param name: 用户名搜索
    :return:
    """
    with pool.get_session() as session:
        query = session.query(TUser)
        if name:
            query = query.filter(TUser.userName.like(f"%{name}%"))

        total_count = query.count()
        total_pages = (total_count + size - 1) // size

        users = query.order_by(TUser.createTime.desc()).offset((page - 1) * size).limit(size).all()

        user_list = []
        for user in users:
            u_dict = model_to_dict(user)
            # if u_dict.get("createTime"):
            #     u_dict["createTime"] = u_dict["createTime"].strftime("%Y-%m-%d %H:%M:%S")
            # if u_dict.get("updateTime"):
            #     u_dict["updateTime"] = u_dict["updateTime"].strftime("%Y-%m-%d %H:%M:%S")
            user_list.append(u_dict)

        return PaginatedResponse(
            records=user_list,
            current_page=page,
            total_count=total_count,
            total_pages=total_pages,
        )


async def add_user(username, password, mobile, role="user"):
    """
    添加用户
    :param username: 用户名
    :param password: 密码
    :param mobile: 手机号
    :param role: 角色
    :return:
    """
    with pool.get_session() as session:
        exist = session.query(TUser).filter(TUser.userName == username).first()
        if exist:
            raise MyException(SysCodeEnum.PARAM_ERROR, "用户名已存在")

        hashed_password = bcrypt.hashpw(password.encode('utf-8'), PASSWORD_SALT).decode('utf-8')

        new_user = TUser(
            userName=username,
            password=hashed_password,
            mobile=mobile,
            role=role,
            createTime=datetime.now(),
            updateTime=datetime.now(),
        )
        session.add(new_user)
        session.commit()
        return True


async def init_super_admin():
    """初始化超级管理员"""
    admin_name = "admin"
    # 默认密码，实际应从配置读取或更安全的方式
    admin_pass = "admin123"
    try:
        with pool.get_session() as session:
            # 检查是否存在 admin 角色或名为 admin 的用户
            # 这里简单检查用户名
            exist = session.query(TUser).filter(TUser.userName == admin_name).first()
            if not exist:
                print(f"Initializing super admin: {admin_name}")
                hashed_password = bcrypt.hashpw(admin_pass.encode('utf-8'), PASSWORD_SALT).decode('utf-8')
                admin_user = TUser(
                    userName=admin_name,
                    password=hashed_password,
                    mobile="",
                    role="admin",
                    createTime=datetime.now(),
                    updateTime=datetime.now(),
                )
                session.add(admin_user)
                session.commit()
                print("Super admin initialized.")
            else:
                # 确保已存在的 admin 用户有 admin 角色
                if exist.role != 'admin':
                    exist.role = 'admin'
                    session.commit()
                    print("Updated existing user 'admin' to role 'admin'.")
                else:
                    print("Super admin already exists.")
    except Exception as e:
        print(f"Failed to init super admin: {e}")



async def update_user(user_id, username, mobile, password=None):
    """
    更新用户
    :param user_id: 用户ID
    :param username: 用户名
    :param mobile: 手机号
    :param password: 密码（可选）
    :return:
    """
    with pool.get_session() as session:
        user = session.query(TUser).filter(TUser.id == user_id).first()
        if not user:
            raise MyException(SysCodeEnum.PARAM_ERROR, "用户不存在")

        if user.userName != username:
            exist = session.query(TUser).filter(TUser.userName == username).first()
            if exist:
                raise MyException(SysCodeEnum.PARAM_ERROR, "用户名已存在")

        user.userName = username
        user.mobile = mobile
        if password:
            user.password = bcrypt.hashpw(password.encode('utf-8'), PASSWORD_SALT).decode('utf-8')
        user.updateTime = datetime.now()
        session.commit()
        return True


async def delete_user(user_id):
    """
    删除用户
    :param user_id: 用户ID
    :return:
    """
    with pool.get_session() as session:
        user = session.query(TUser).filter(TUser.id == user_id).first()
        if not user:
            raise MyException(SysCodeEnum.PARAM_ERROR, "用户不存在")
        session.delete(user)
        session.commit()
        return True
