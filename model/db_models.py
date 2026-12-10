import datetime

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    TIMESTAMP,
    BigInteger,
    Boolean,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from model.db_connection_pool import Base

"""
读取数据生成ORM数据库实体Bean
sqlacodegen postgresql+psycopg2://postgres:postgres@127.0.0.1:5432/chat_db --outfile=models.py
"""


class TUser(Base):
    __tablename__ = "t_user"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    userName: Mapped[str | None] = mapped_column(String(200), comment="用户名称")
    password: Mapped[str | None] = mapped_column(String(300), comment="密码")
    mobile: Mapped[str | None] = mapped_column(String(100), comment="手机号")
    role: Mapped[str | None] = mapped_column(String(20), default="user", comment="角色: admin/user")
    createTime: Mapped[datetime.datetime | None] = mapped_column(TIMESTAMP, comment="创建时间")
    updateTime: Mapped[datetime.datetime | None] = mapped_column(TIMESTAMP, comment="修改时间")


class TUserQaRecord(Base):
    __tablename__ = "t_user_qa_record"
    __table_args__ = {"comment": "问答记录表"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(Integer, comment="用户id")
    uuid: Mapped[str | None] = mapped_column(String(200), comment="自定义id")
    conversation_id: Mapped[str | None] = mapped_column(String(100), comment="对话id")
    message_id: Mapped[str | None] = mapped_column(String(100), comment="消息id")
    task_id: Mapped[str | None] = mapped_column(String(100), comment="任务id")
    chat_id: Mapped[str | None] = mapped_column(String(100), comment="对话id")
    question: Mapped[str | None] = mapped_column(Text, comment="用户问题")
    to2_answer: Mapped[str | None] = mapped_column(Text, comment="大模型答案")
    to4_answer: Mapped[str | None] = mapped_column(Text, comment="业务数据")
    qa_type: Mapped[str | None] = mapped_column(String(100), comment="问答类型")
    datasource_id: Mapped[int | None] = mapped_column(BigInteger, comment="数据源ID")
    file_key: Mapped[str | None] = mapped_column(String(100), comment="文件minio/key")
    sql_statement: Mapped[str | None] = mapped_column(Text, comment="SQL语句（数据问答时保存）")
    t16_think: Mapped[str | None] = mapped_column(Text, comment="LLM思考过程（JSON数组）")
    duration_ms: Mapped[int | None] = mapped_column(BigInteger, comment="端到端耗时(ms)")
    tool_call_count: Mapped[int | None] = mapped_column(Integer, comment="工具调用次数")
    error_type: Mapped[str | None] = mapped_column(
        String(32), comment="错误类型: llm/db/parse/permission/timeout/unknown"
    )
    create_time: Mapped[datetime.datetime | None] = mapped_column(
        TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="创建时间"
    )


class TConversation(Base):
    __tablename__ = "t_conversation"
    __table_args__ = {"comment": "会话实体表"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    chat_id: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False, comment="对外会话标识"
    )
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="归属用户ID")
    title: Mapped[str] = mapped_column(
        String(200), default="", nullable=False, comment="会话标题"
    )
    qa_type: Mapped[str] = mapped_column(
        String(50), default="DATABASE_QA", nullable=False, comment="会话类型"
    )
    datasource_id: Mapped[int | None] = mapped_column(BigInteger, comment="默认数据源ID")
    status: Mapped[str] = mapped_column(
        String(20), default="active", nullable=False, comment="状态: active/archived/deleted"
    )
    last_active_at: Mapped[datetime.datetime | None] = mapped_column(
        TIMESTAMP, comment="最后活跃时间"
    )
    created_at: Mapped[datetime.datetime | None] = mapped_column(
        TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="创建时间"
    )
    updated_at: Mapped[datetime.datetime | None] = mapped_column(
        TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="更新时间"
    )


class TAiModel(Base):
    __tablename__ = "t_ai_model"
    __table_args__ = {"comment": "AI模型表"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    supplier: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="供应商: 1:OpenAI, 2:Azure, 3:Ollama, 4:vLLM, 5:DeepSeek, 6:Qwen, 7:Moonshot, 8:ZhipuAI, 9:Other",
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False, comment="模型名称")
    model_type: Mapped[int] = mapped_column(Integer, nullable=False, comment="模型类型: 1:LLM, 2:Embedding, 3:Rerank")
    base_model: Mapped[str] = mapped_column(String(255), nullable=False, comment="基础模型")
    default_model: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, comment="是否默认")
    fallback_model: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, comment="是否备选(fallback)模型")
    api_key: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="API Key")
    api_domain: Mapped[str] = mapped_column(String(255), nullable=False, comment="API Domain")
    protocol: Mapped[int] = mapped_column(Integer, default=1, nullable=False, comment="协议: 1:OpenAI, 2:Ollama")
    config: Mapped[str | None] = mapped_column(Text, comment="配置JSON")
    status: Mapped[int] = mapped_column(Integer, default=1, nullable=False, comment="状态: 1:正常")
    create_time: Mapped[int] = mapped_column(BigInteger, default=0, comment="创建时间")


class TDsRules(Base):
    __tablename__ = "t_ds_rules"
    __table_args__ = {"comment": "权限规则组"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="规则名称")
    description: Mapped[str | None] = mapped_column(String(512), comment="描述")
    permission_list: Mapped[str | None] = mapped_column(Text, comment="权限ID列表(JSON)")
    user_list: Mapped[str | None] = mapped_column(Text, comment="用户ID列表(JSON)")
    white_list_user: Mapped[str | None] = mapped_column(Text, comment="白名单用户")
    enable: Mapped[bool | None] = mapped_column(Boolean, default=True, comment="是否启用")
    create_time: Mapped[datetime.datetime | None] = mapped_column(
        TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="创建时间"
    )
    oid: Mapped[int | None] = mapped_column(BigInteger, comment="OID")


class TDsPermission(Base):
    __tablename__ = "t_ds_permission"
    __table_args__ = {"comment": "数据权限详情"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str | None] = mapped_column(String(128), comment="权限名称")
    type: Mapped[str] = mapped_column(String(64), nullable=False, comment="权限类型: row, column")
    ds_id: Mapped[int | None] = mapped_column(BigInteger, comment="数据源ID")
    table_id: Mapped[int | None] = mapped_column(BigInteger, comment="表ID")
    expression_tree: Mapped[str | None] = mapped_column(Text, comment="行权限表达式树(JSON)")
    permissions: Mapped[str | None] = mapped_column(Text, comment="列权限配置(JSON)")
    white_list_user: Mapped[str | None] = mapped_column(Text, comment="白名单用户")
    enable: Mapped[bool | None] = mapped_column(Boolean, default=True, comment="是否启用")
    create_time: Mapped[datetime.datetime | None] = mapped_column(
        TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="创建时间"
    )
    auth_target_type: Mapped[str | None] = mapped_column(String(128), comment="授权目标类型")
    auth_target_id: Mapped[int | None] = mapped_column(BigInteger, comment="授权目标ID")


class TTerminology(Base):
    __tablename__ = "t_terminology"
    __table_args__ = {"comment": "术语配置表"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    oid: Mapped[int | None] = mapped_column(BigInteger, default=1, comment="组织ID")
    pid: Mapped[int | None] = mapped_column(BigInteger, comment="父ID")
    word: Mapped[str | None] = mapped_column(String(255), comment="术语名称")
    description: Mapped[str | None] = mapped_column(Text, comment="描述")
    specific_ds: Mapped[bool | None] = mapped_column(Boolean, default=False, comment="是否指定数据源")
    datasource_ids: Mapped[str | None] = mapped_column(Text, comment="数据源ID列表(JSON)")
    enabled: Mapped[bool | None] = mapped_column(Boolean, default=True, comment="是否启用")
    create_time: Mapped[datetime.datetime | None] = mapped_column(
        TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="创建时间"
    )
    # VECTOR 类型：用于在数据库中进行向量相似度搜索（使用 <=> 操作符）
    # 不指定维度，支持动态维度（768/1024等），pgvector 会自动处理
    # Python 类型：List[float] 或 numpy.ndarray，SQLAlchemy 会自动转换
    embedding: Mapped[list[float] | str | None] = mapped_column(
        VECTOR, nullable=True, comment="术语向量数据（pgvector VECTOR 类型，支持动态维度）"
    )


class TDataTraining(Base):
    __tablename__ = "t_data_training"
    __table_args__ = {"comment": "数据训练表"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    oid: Mapped[int | None] = mapped_column(BigInteger, default=1, comment="组织ID")
    datasource: Mapped[int | None] = mapped_column(BigInteger, comment="数据源ID")
    create_time: Mapped[datetime.datetime | None] = mapped_column(
        TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="创建时间"
    )
    question: Mapped[str | None] = mapped_column(String(255), comment="问题描述")
    description: Mapped[str | None] = mapped_column(Text, comment="示例SQL")
    # VECTOR 类型：用于在数据库中进行向量相似度搜索（使用 <=> 操作符）
    # 不指定维度，支持动态维度（768/1024等），pgvector 会自动处理
    # Python 类型：List[float] 或 numpy.ndarray，SQLAlchemy 会自动转换
    embedding: Mapped[list[float] | str | None] = mapped_column(
        VECTOR, nullable=True, comment="向量数据（pgvector VECTOR 类型，支持动态维度）"
    )
    enabled: Mapped[bool | None] = mapped_column(Boolean, default=True, comment="是否启用")
    advanced_application: Mapped[int | None] = mapped_column(BigInteger, comment="高级应用ID")


class TAgentMemory(Base):
    __tablename__ = "t_agent_memory"
    __table_args__ = {"comment": "Agent 长期记忆存储（langmem）"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="用户ID", index=True)
    namespace: Mapped[str] = mapped_column(String(200), nullable=False, comment="记忆命名空间，如 user:123:semantic")
    key: Mapped[str] = mapped_column(String(200), nullable=False, comment="记忆条目 Key（UUID）")
    content: Mapped[str] = mapped_column(Text, nullable=False, comment="记忆内容（JSON）")
    embedding: Mapped[list[float] | str | None] = mapped_column(
        VECTOR, nullable=True, comment="向量数据（pgvector VECTOR 类型）"
    )
    created_at: Mapped[datetime.datetime | None] = mapped_column(
        TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="创建时间"
    )
    updated_at: Mapped[datetime.datetime | None] = mapped_column(
        TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="更新时间"
    )


class TSkill(Base):
    """技能表：用户可创建、保存、复用、执行的流程模板（S1）。

    steps 元素格式与 TeamState.execution_plan 一致：
    {"name": "<agent>", "task": "<任务>", "parallel_group": <int>}
    name 取值限定 {"sql_fetcher", "analyst", "chart_tool", "reporter"}；
    task 支持 {query} 占位符，执行时用请求 user_query 替换。
    """

    __tablename__ = "t_skill"
    __table_args__ = {"comment": "技能表"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, comment="技能唯一名称")
    display_name: Mapped[str] = mapped_column(String(200), nullable=False, comment="展示名称")
    description: Mapped[str | None] = mapped_column(Text, comment="描述")
    steps: Mapped[str] = mapped_column(Text, nullable=False, comment="步骤JSON串")
    created_by: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="创建者ID，0=系统内置")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, comment="是否启用")
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False, comment="版本号")
    updated_at: Mapped[datetime.datetime | None] = mapped_column(
        TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), onupdate=text("CURRENT_TIMESTAMP"), comment="更新时间"
    )
