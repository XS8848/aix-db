"""
API 请求和响应 Schema 定义
用于 Swagger 文档生成
"""

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field


def get_schema(model: type[BaseModel]) -> dict:
    """将 Pydantic 模型转换为 OpenAPI schema，并展开所有 $defs 引用"""
    schema = model.model_json_schema()

    # 如果存在 $defs，需要展开所有引用
    if "$defs" in schema:
        defs = schema.pop("$defs")

        def resolve_refs(obj, defs_dict):
            """递归解析所有 $ref 引用"""
            if isinstance(obj, dict):
                if "$ref" in obj:
                    # 解析 $ref: #/$defs/ModelName -> ModelName
                    ref_path = obj["$ref"]
                    if ref_path.startswith("#/$defs/"):
                        model_name = ref_path.replace("#/$defs/", "")
                        if model_name in defs_dict:
                            # 递归解析引用的模型（深拷贝避免修改原对象）
                            import copy

                            resolved = resolve_refs(
                                copy.deepcopy(defs_dict[model_name]), defs_dict
                            )
                            # 合并其他属性（如 description, title 等）
                            other_props = {k: v for k, v in obj.items() if k != "$ref"}
                            if other_props and isinstance(resolved, dict):
                                # 保留原有属性，但用 other_props 中的属性覆盖
                                resolved = {**resolved, **other_props}
                            return resolved
                    # 如果不是 $defs 引用，保持原样
                    return obj
                else:
                    # 递归处理所有值
                    return {k: resolve_refs(v, defs_dict) for k, v in obj.items()}
            elif isinstance(obj, list):
                return [resolve_refs(item, defs_dict) for item in obj]
            else:
                return obj

        # 展开所有引用
        schema = resolve_refs(schema, defs)

    return schema


# ==================== 通用响应模型 ====================
class BaseResponse(BaseModel):
    """通用响应模型"""

    code: int = Field(description="响应码，200表示成功")
    msg: str = Field(description="响应消息")
    data: Any = Field(description="响应数据")


# ==================== 分页模型 ====================
T = TypeVar("T")


class PaginationParams(BaseModel):
    """分页请求参数"""

    page: int = Field(1, description="页码，从1开始")
    size: int = Field(20, description="每页大小")
    order_by: str | None = Field(None, description="排序字段")
    desc: bool = Field(False, description="是否降序")


class PaginatedResponse(BaseModel, Generic[T]):
    """分页响应模型"""

    records: list[T] = Field(description="数据列表")
    total_count: int = Field(description="总记录数")
    current_page: int = Field(description="当前页码")
    total_pages: int = Field(description="总页数")


# ==================== 数据源相关模型 ====================
class DatasourceItem(BaseModel):
    """数据源项"""

    id: int = Field(description="数据源ID")
    name: str = Field(description="数据源名称")
    description: str | None = Field(None, description="描述")
    type: str = Field(description="数据源类型")
    type_name: str | None = Field(None, description="类型名称")
    status: str | None = Field(None, description="状态")
    num: str | None = Field(None, description="编号")
    create_time: str | None = Field(None, description="创建时间")


class DatasourceListResponse(BaseResponse):
    """数据源列表响应"""

    data: list[DatasourceItem]


class CreateDatasourceRequest(BaseModel):
    """创建数据源请求"""

    name: str = Field(description="数据源名称")
    description: str | None = Field(None, description="描述")
    type: str = Field(description="数据源类型")
    type_name: str | None = Field(None, description="类型名称")
    configuration: str = Field(description="配置信息(加密)")
    tables: list[dict[str, Any]] | None = Field(None, description="表列表")


class CreateDatasourceResponse(BaseResponse):
    """创建数据源响应"""

    data: dict[str, Any] = Field(description="创建的数据源信息")


class UpdateDatasourceRequest(BaseModel):
    """更新数据源请求"""

    id: int = Field(description="数据源ID")
    name: str | None = Field(None, description="数据源名称")
    description: str | None = Field(None, description="描述")
    type: str | None = Field(None, description="数据源类型")
    type_name: str | None = Field(None, description="类型名称")
    configuration: str | None = Field(None, description="配置信息(加密)")


class UpdateDatasourceResponse(BaseResponse):
    """更新数据源响应"""

    data: dict[str, Any] = Field(description="更新的数据源信息")


class SyncTablesRequest(BaseModel):
    """同步表请求"""

    tables: list[dict[str, Any]] = Field(default_factory=list, description="表列表")
    is_select_all: bool | None = Field(
        default=False, description="是否全选（用于判断是全选还是部分选择）"
    )


class SyncTablesResponse(BaseResponse):
    """同步表响应"""

    data: dict[str, str] = Field(description="同步结果")


class DeleteDatasourceResponse(BaseResponse):
    """删除数据源响应"""

    data: dict[str, str] = Field(description="删除结果")


class DatasourceDetailResponse(BaseResponse):
    """数据源详情响应"""

    data: dict[str, Any] = Field(description="数据源详情")


class CheckDatasourceRequest(BaseModel):
    """测试数据源连接请求"""

    id: int | None = Field(None, description="数据源ID")
    type: str | None = Field(None, description="数据源类型")
    configuration: str | None = Field(None, description="配置信息")


class CheckDatasourceResponse(BaseResponse):
    """测试数据源连接响应"""

    data: dict[str, Any] = Field(description="连接测试结果")


class GetTablesByConfRequest(BaseModel):
    """根据配置获取表列表请求"""

    type: str = Field(description="数据源类型")
    configuration: str = Field(description="配置信息")


class GetTablesByConfResponse(BaseResponse):
    """根据配置获取表列表响应"""

    data: list[dict[str, Any]] = Field(description="表列表")


class GetFieldsByConfRequest(BaseModel):
    """根据配置获取字段列表请求"""

    type: str = Field(description="数据源类型")
    configuration: str = Field(description="配置信息")
    table_name: str = Field(description="表名")


class GetFieldsByConfResponse(BaseResponse):
    """根据配置获取字段列表响应"""

    data: list[dict[str, Any]] = Field(description="字段列表")


class TableListResponse(BaseResponse):
    """表列表响应"""

    data: list[dict[str, Any]] = Field(description="表列表")


class FieldListResponse(BaseResponse):
    """字段列表响应"""

    data: list[dict[str, Any]] = Field(description="字段列表")


class SaveTableRequest(BaseModel):
    """保存表信息请求"""

    id: int = Field(description="表ID")
    table_name: str | None = Field(None, description="表名")
    table_comment: str | None = Field(None, description="表注释")
    custom_comment: str | None = Field(None, description="自定义注释")
    checked: bool | None = Field(None, description="是否选中")


class SaveTableResponse(BaseResponse):
    """保存表信息响应"""

    data: dict[str, str] = Field(description="保存结果")


class SaveFieldRequest(BaseModel):
    """保存字段信息请求"""

    id: int = Field(description="字段ID")
    field_name: str | None = Field(None, description="字段名")
    field_type: str | None = Field(None, description="字段类型")
    field_comment: str | None = Field(None, description="字段注释")
    custom_comment: str | None = Field(None, description="自定义注释")
    checked: bool | None = Field(None, description="是否选中")


class SaveFieldResponse(BaseResponse):
    """保存字段信息响应"""

    data: dict[str, str] = Field(description="保存结果")


class PreviewDataRequest(BaseModel):
    """预览数据请求"""

    ds_id: int = Field(description="数据源ID")
    table: dict[str, Any] = Field(description="表信息")
    fields: list[dict[str, Any]] = Field(default_factory=list, description="字段列表")


class PreviewDataResponse(BaseResponse):
    """预览数据响应"""

    data: dict[str, Any] = Field(description="预览数据")


class TableRelationRequest(BaseModel):
    """保存表关系请求"""

    ds_id: int = Field(description="数据源ID")
    relations: list[dict[str, Any]] = Field(
        default_factory=list, description="表关系列表"
    )


class TableRelationResponse(BaseResponse):
    """保存表关系响应"""

    data: dict[str, str] = Field(description="保存结果")


class GetTableRelationResponse(BaseResponse):
    """获取表关系响应"""

    data: list[dict[str, Any]] = Field(description="表关系列表")


class DatasourceAuthRequest(BaseModel):
    """数据源授权请求"""

    datasource_id: int = Field(description="数据源ID")
    user_ids: list[int] = Field(description="用户ID列表")


class DatasourceAuthResponse(BaseResponse):
    """数据源授权响应"""

    data: dict[str, str] = Field(description="授权结果")


class GetAuthorizedUsersResponse(BaseResponse):
    """获取已授权用户响应"""

    data: list[int] = Field(description="已授权的用户ID列表")


# ==================== 用户服务相关模型 ====================
class LoginRequest(BaseModel):
    """登录请求"""

    username: str = Field(description="用户名")
    password: str = Field(description="密码")


class LoginResponse(BaseResponse):
    """登录响应"""

    data: dict[str, str] = Field(description="登录结果，包含token")


class QueryUserRecordRequest(PaginationParams):
    """查询用户聊天记录请求"""

    search_text: str | None = Field(None, description="搜索关键词，可选")
    chat_id: str | None = Field(None, description="聊天ID，可选")


class QueryUserRecordResponse(BaseResponse):
    """查询用户聊天记录响应"""

    data: PaginatedResponse[dict[str, Any]] = Field(description="聊天记录列表和总数")


class ConversationHistoryListItem(BaseModel):
    """对话历史列表项（简化版，只包含必要字段）"""

    uuid: str = Field(description="唯一ID")
    question: str = Field(description="用户问题")
    chat_id: str = Field(description="对话ID")
    qa_type: str = Field(description="问答类型")
    datasource_id: int | None = Field(None, description="数据源ID")
    datasource_name: str | None = Field(None, description="数据源名称")


class QueryUserRecordListRequest(PaginationParams):
    """查询用户对话历史列表请求（简化版，用于登录渲染）"""

    search_text: str | None = Field(None, description="搜索关键词，可选")


class QueryUserRecordListResponse(BaseResponse):
    """查询用户对话历史列表响应（简化版）"""

    data: PaginatedResponse[ConversationHistoryListItem] = Field(
        description="对话历史列表和总数"
    )


class DeleteUserRecordRequest(BaseModel):
    """删除用户聊天记录请求"""

    record_ids: list[str] = Field(description="要删除的记录ID列表")


class DeleteUserRecordResponse(BaseResponse):
    """删除用户聊天记录响应"""

    data: dict[str, str] = Field(description="删除结果")



class GetRecordSqlRequest(BaseModel):
    """获取记录SQL请求"""

    record_id: int = Field(description="记录ID")


class GetRecordSqlResponse(BaseResponse):
    """获取记录SQL响应"""

    data: dict[str, str] = Field(description="SQL语句")


# ==================== 用户管理相关模型 ====================
class UserBase(BaseModel):
    """用户基本信息"""

    userName: str = Field(description="用户名")
    mobile: str | None = Field(None, description="手机号")


class AddUserRequest(UserBase):
    """添加用户请求"""

    password: str = Field(description="密码")


class UpdateUserRequest(UserBase):
    """更新用户请求"""

    id: int = Field(description="用户ID")
    password: str | None = Field(None, description="密码(留空则不修改)")


class UserResponse(UserBase):
    """用户响应"""

    id: int = Field(description="用户ID")
    createTime: str | None = Field(None, description="创建时间")
    updateTime: str | None = Field(None, description="修改时间")


class UserListResponse(BaseResponse):
    """用户列表响应"""

    data: PaginatedResponse[UserResponse] = Field(description="用户列表")


class QueryUserListRequest(PaginationParams):
    """查询用户列表请求"""

    name: str | None = Field(None, description="用户名搜索")


class DeleteUserRequest(BaseModel):
    """删除用户请求"""

    id: int = Field(description="用户ID")


# ==================== Dify 服务相关模型 ====================
class LLMGetAnswerRequest(BaseModel):
    """获取LLM答案请求"""

    query: str = Field(description="查询内容")
    chat_id: str = Field(description="聊天ID")
    uuid: str = Field(description="uuid")
    qa_type: str = Field(default="DATABASE_QA", description="问答类型")
    file_list: list[dict] = Field(default_factory=list, description="文件列表")
    datasource_id: int | None = Field(None, description="数据源ID")
    skill_id: int | None = Field(None, description="技能ID（存在时按技能步骤执行，跳过 supervisor 决策）")


# ==================== 技能（S3）相关模型 ====================
class SkillStepItem(BaseModel):
    """技能步骤，与 TeamState.execution_plan 格式一致"""

    name: str = Field(description="步骤节点名: sql_fetcher/analyst/chart_tool/reporter")
    task: str = Field(description="任务描述，支持 {query} 占位符")
    parallel_group: int = Field(0, description="并行组编号，同组并行、不同组顺序")


class SkillCreateRequest(BaseModel):
    """创建技能请求"""

    name: str = Field(description="技能唯一名称")
    display_name: str = Field(description="展示名称")
    description: str = Field("", description="描述")
    steps: list[SkillStepItem] = Field(description="步骤列表")


class SkillUpdateRequest(BaseModel):
    """更新技能请求"""

    name: str | None = Field(None, description="技能唯一名称")
    display_name: str | None = Field(None, description="展示名称")
    description: str | None = Field(None, description="描述")
    steps: list[SkillStepItem] | None = Field(None, description="步骤列表")
    enabled: bool | None = Field(None, description="是否启用")


class SkillResponse(BaseResponse):
    """技能响应"""

    data: dict[str, Any] = Field(description="技能数据")



class StopChatRequest(BaseModel):
    """停止聊天请求"""

    task_id: str = Field(description="任务ID")
    qa_type: str = Field(description="问答类型")


class StopChatResponse(BaseResponse):
    """停止聊天响应"""

    data: dict[str, str] = Field(description="停止结果")


class RecentQuestionsResponse(BaseResponse):
    """最近问题响应"""

    data: list[str] = Field(description="最近问题列表")


# ==================== AI模型相关模型 ====================
class AiModelItem(BaseModel):
    name: str = Field(description="模型名称")
    model_type: int = Field(default=1, description="模型类型")
    base_model: str = Field(description="基础模型")
    supplier: int = Field(default=1, description="供应商")
    protocol: int = Field(default=1, description="协议")
    default_model: bool = Field(False, description="是否默认")
    fallback_model: bool = Field(False, description="是否备选(fallback)模型")


class AiModelConfigItem(BaseModel):
    key: str = Field(description="配置Key")
    val: Any = Field(description="配置Value")
    name: str | None = Field(None, description="配置名称")


class AiModelCreator(AiModelItem):
    api_domain: str = Field(description="API域名")
    api_key: str | None = Field(None, description="API Key（可选，某些模型如本地 Ollama 不需要）")
    config_list: list[AiModelConfigItem] = Field(default=[], description="额外配置列表")


class AiModelEditor(AiModelCreator):
    id: int = Field(description="模型ID")


class AiModelGridItem(AiModelItem):
    id: int = Field(description="模型ID")
    create_time: int = Field(description="创建时间")


class AiModelListResponse(BaseResponse):
    data: list[AiModelGridItem] = Field(description="模型列表")


class AiModelDetailResponse(BaseResponse):
    data: AiModelEditor = Field(description="模型详情")


# ==================== 权限管理相关模型 ====================
class PermissionItem(BaseModel):
    id: int | None = Field(None, description="规则ID")
    name: str = Field(description="规则名称")
    description: str | None = Field(None, description="描述")
    permission_list: list[dict[str, Any]] | None = Field(
        None, description="权限列表"
    )
    user_list: list[int] | None = Field(None, description="用户ID列表")
    white_list_user: list[int] | None = Field(None, description="白名单用户")
    enable: bool = Field(True, description="是否启用")
    create_time: str | None = Field(None, description="创建时间")
    permissions: list[dict[str, Any]] | None = Field(
        None, description="前端用权限列表"
    )
    users: list[int] | None = Field(None, description="前端用用户列表")


class PermissionListResponse(BaseResponse):
    data: list[PermissionItem] = Field(description="权限规则列表")


class SavePermissionRequest(BaseModel):
    id: int | None = Field(None, description="规则ID")
    name: str = Field(description="规则名称")
    permissions: list[dict[str, Any]] = Field(
        default_factory=list, description="权限配置"
    )
    users: list[int] = Field(default_factory=list, description="用户ID列表")


class SavePermissionResponse(BaseResponse):
    data: dict[str, str] = Field(description="保存结果")


class DeletePermissionResponse(BaseResponse):
    data: dict[str, str] = Field(description="删除结果")


# ==================== 术语管理相关模型 ====================
class TerminologyItem(BaseModel):
    id: int | None = Field(None, description="ID")
    word: str = Field(description="术语名称")
    description: str = Field(description="描述")
    other_words: list[str] = Field(default=[], description="同义词")
    specific_ds: bool = Field(False, description="是否指定数据源")
    datasource_ids: list[int] = Field(default=[], description="数据源ID列表")
    datasource_names: list[str] = Field(default=[], description="数据源名称列表")
    enabled: bool = Field(True, description="是否启用")
    create_time: str | None = Field(None, description="创建时间")


class TerminologyListResponse(BaseResponse):
    data: PaginatedResponse[TerminologyItem] = Field(description="术语列表")


class QueryTerminologyRequest(PaginationParams):
    word: str | None = Field(None, description="搜索关键词")
    dslist: list[int] | None = Field(None, description="数据源筛选")


class SaveTerminologyRequest(BaseModel):
    id: int | None = Field(None, description="ID，更新时必填")
    word: str = Field(description="术语名称")
    description: str = Field(description="描述")
    other_words: list[str] = Field(default=[], description="同义词")
    specific_ds: bool = Field(False, description="是否指定数据源")
    datasource_ids: list[int] = Field(default=[], description="数据源ID列表")
    enabled: bool = Field(True, description="是否启用")


class DeleteTerminologyRequest(BaseModel):
    ids: list[int] = Field(description="ID列表")


class GenerateSynonymsRequest(BaseModel):
    word: str = Field(description="术语名称")


class GenerateSynonymsResponse(BaseResponse):
    data: list[str] = Field(description="生成的同义词列表")


# ==================== 数据训练相关模型 ====================
class DataTrainingItem(BaseModel):
    id: int | None = Field(None, description="ID")
    question: str = Field(description="问题描述")
    description: str = Field(description="示例SQL")
    datasource: int | None = Field(None, description="数据源ID")
    datasource_name: str | None = Field(None, description="数据源名称")
    advanced_application: int | None = Field(None, description="高级应用ID")
    advanced_application_name: str | None = Field(None, description="高级应用名称")
    enabled: bool = Field(True, description="是否启用")
    create_time: str | None = Field(None, description="创建时间")


class DataTrainingListResponse(BaseResponse):
    data: PaginatedResponse[DataTrainingItem] = Field(description="数据训练列表")


class SaveDataTrainingRequest(BaseModel):
    id: int | None = Field(None, description="ID")
    question: str = Field(description="问题描述")
    description: str = Field(description="示例SQL")
    datasource: int | None = Field(None, description="数据源ID")
    advanced_application: int | None = Field(None, description="高级应用ID")
    enabled: bool = Field(True, description="是否启用")


class DeleteDataTrainingRequest(BaseModel):
    ids: list[int] = Field(description="ID列表")


class EnableDataTrainingRequest(BaseModel):
    id: int = Field(description="ID")
    enabled: bool = Field(description="是否启用")
    enabled: bool = Field(description="是否启用")


# ==================== 会话管理 ====================

class ConversationCreateRequest(BaseModel):
    qa_type: str = Field(default="DATABASE_QA", description="会话类型")
    datasource_id: int | None = Field(None, description="默认数据源ID")
    title: str | None = Field(None, description="会话标题(可选)")


class ConversationCreateResponse(BaseResponse):
    data: dict[str, Any] = Field(description="创建的会话(chat_id/title)")


class ConversationListRequest(BaseModel):
    page: int = Field(default=1, ge=1, description="页码")
    size: int = Field(default=10, ge=1, le=100, description="每页数量")
    keyword: str | None = Field(None, description="标题搜索关键词,可选")
    qa_type: str | None = Field(None, description="会话类型过滤,可选")


class ConversationItem(BaseModel):
    chat_id: str = Field(description="会话ID")
    title: str = Field(description="会话标题")
    qa_type: str = Field(description="会话类型")
    datasource_id: int | None = Field(None, description="默认数据源ID")
    status: str = Field(description="状态: active/archived/deleted")
    last_active_at: str | None = Field(None, description="最后活跃时间")
    created_at: str | None = Field(None, description="创建时间")


class ConversationListResponse(BaseResponse):
    data: PaginatedResponse[ConversationItem] = Field(description="会话列表")


class ConversationDetailResponse(BaseResponse):
    data: dict[str, Any] = Field(description="会话详情 + 消息列表")


class ConversationUpdateRequest(BaseModel):
    title: str | None = Field(None, description="新标题(不更新时省略)")
    datasource_id: int | None = Field(None, description="默认数据源ID(不更新时省略)")
    status: str | None = Field(None, description="状态: active/archived/deleted")


class ConversationUpdateResponse(BaseResponse):
    data: dict[str, Any] = Field(description="更新结果")


class ConversationDeleteResponse(BaseResponse):
    data: dict[str, Any] = Field(description="删除结果")
