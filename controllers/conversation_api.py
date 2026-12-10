"""会话(conversation)管理接口"""
from sanic import Blueprint, Request
from sanic_ext import openapi

from common.exception import MyException
from common.param_parser import parse_params
from common.res_decorator import async_json_resp
from common.token_decorator import check_token
from constants.code_enum import SysCodeEnum
from model.schemas import (
    ConversationCreateRequest,
    ConversationCreateResponse,
    ConversationDeleteResponse,
    ConversationDetailResponse,
    ConversationListRequest,
    ConversationListResponse,
    ConversationUpdateRequest,
    ConversationUpdateResponse,
    get_schema,
)
from services.conversation_service import (
    create_conversation,
    delete_conversation,
    get_conversation,
    list_conversations,
    update_conversation,
)
from services.user_service import get_user_info

bp = Blueprint("conversation", url_prefix="/chat/conversation")


@bp.post("", name="create_conversation")
@openapi.summary("创建会话")
@openapi.description("创建会话并返回后端生成的 chat_id")
@openapi.tag("会话服务")
@openapi.body(
    {"application/json": {"schema": get_schema(ConversationCreateRequest)}},
    description="创建参数",
    required=True,
)
@openapi.response(
    200,
    {"application/json": {"schema": get_schema(ConversationCreateResponse)}},
    description="创建成功",
)
@check_token
@async_json_resp
@parse_params
async def create_conversation_api(request: Request, body: ConversationCreateRequest):
    user_info = await get_user_info(request)
    return create_conversation(
        user_info["id"],
        qa_type=body.qa_type,
        datasource_id=body.datasource_id,
        title=body.title or "",
    )


@bp.post("/list", name="list_conversations")
@openapi.summary("会话列表")
@openapi.description("分页列出当前用户会话(按最后活跃倒序)")
@openapi.tag("会话服务")
@openapi.body(
    {"application/json": {"schema": get_schema(ConversationListRequest)}},
    description="查询参数",
    required=True,
)
@openapi.response(
    200,
    {"application/json": {"schema": get_schema(ConversationListResponse)}},
    description="查询成功",
)
@check_token
@async_json_resp
@parse_params
async def list_conversations_api(request: Request, body: ConversationListRequest):
    user_info = await get_user_info(request)
    return list_conversations(
        user_info["id"],
        body.page,
        body.size,
        body.keyword or "",
        body.qa_type or "",
    )


@bp.get("/<chat_id>", name="get_conversation")
@openapi.summary("会话详情")
@openapi.description("获取会话详情与消息列表(归属校验)")
@openapi.tag("会话服务")
@openapi.response(
    200,
    {"application/json": {"schema": get_schema(ConversationDetailResponse)}},
    description="查询成功",
)
@check_token
@async_json_resp
async def get_conversation_api(request: Request, chat_id: str):
    user_info = await get_user_info(request)
    result = get_conversation(user_info["id"], chat_id)
    if result is None:
        raise MyException(SysCodeEnum.DATA_NOT_FOUND, "会话不存在或无权访问")
    return result


@bp.put("/<chat_id>", name="update_conversation")
@openapi.summary("更新会话")
@openapi.description("重命名/改默认数据源/改状态(归属校验)")
@openapi.tag("会话服务")
@openapi.body(
    {"application/json": {"schema": get_schema(ConversationUpdateRequest)}},
    description="更新参数",
    required=True,
)
@openapi.response(
    200,
    {"application/json": {"schema": get_schema(ConversationUpdateResponse)}},
    description="更新成功",
)
@check_token
@async_json_resp
@parse_params
async def update_conversation_api(
    request: Request, chat_id: str, body: ConversationUpdateRequest
):
    user_info = await get_user_info(request)
    ok = update_conversation(
        user_info["id"],
        chat_id,
        title=body.title,
        datasource_id=body.datasource_id,
        status=body.status,
    )
    if not ok:
        raise MyException(SysCodeEnum.DATA_NOT_FOUND, "会话不存在或无权访问")
    return {"updated": True}


@bp.delete("/<chat_id>", name="delete_conversation")
@openapi.summary("删除会话")
@openapi.description("软删除会话(归属校验)")
@openapi.tag("会话服务")
@openapi.response(
    200,
    {"application/json": {"schema": get_schema(ConversationDeleteResponse)}},
    description="删除成功",
)
@check_token
@async_json_resp
async def delete_conversation_api(request: Request, chat_id: str):
    user_info = await get_user_info(request)
    ok = delete_conversation(user_info["id"], chat_id)
    if not ok:
        raise MyException(SysCodeEnum.DATA_NOT_FOUND, "会话不存在或无权访问")
    return {"deleted": True}
