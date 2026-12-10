import logging

from sanic import Blueprint, Request
from sanic.response import ResponseStream
from sanic.response import json as sanic_json
from sanic_ext import openapi

from common.exception import MyException
from common.param_parser import parse_params
from common.res_decorator import async_json_resp
from common.token_decorator import check_token
from constants.code_enum import SysCodeEnum
from model.schemas import (
    LLMGetAnswerRequest,
    RecentQuestionsResponse,
    StopChatRequest,
    StopChatResponse,
    get_schema,
)
from services.llm_service import LLMRequest, stop_chat

bp = Blueprint("llmApi", url_prefix="/chat")

llm = LLMRequest()


@bp.post("/get_answer")
@openapi.summary("获取答案（流式）")
@openapi.description("调用Agent获取数据，以流式方式返回结果")
@openapi.tag("对话服务")
@openapi.body(
    {
        "application/json": {
            "schema": get_schema(LLMGetAnswerRequest),
        }
    },
    description="查询请求体",
    required=True,
)
@openapi.response(
    200,
    {"text/event-stream": {"schema": {"type": "string"}}},
    description="流式返回数据",
)
@check_token
@parse_params
async def get_answer(req: Request, body: LLMGetAnswerRequest):
    """
    调用diFy画布获取数据流式返回
    :param req: 请求对象
    :param body: 查询请求体（自动从请求中解析）
    :return:
    """
    try:
        token = req.headers.get("Authorization")
        if token and token.startswith("Bearer "):
            token = token.split(" ")[1]

        req_dict = body.model_dump()

        from sanic import response

        from services.user_service import decode_jwt_token

        # 解析当前用户（供数据源与会话归属校验；check_token 已保证 token 有效）
        user_dict = await decode_jwt_token(token)
        raw_user_id = user_dict.get("id", 1) if isinstance(user_dict, dict) else None
        # JWT payload 中 id 为 str（生成时 str(user_id)），归属校验为 Python 层 int 比较，
        # 必须统一转 int，否则 1 != "1" 会把本人会话误判为越权
        try:
            user_id = int(raw_user_id) if raw_user_id not in (None, "") else None
        except (TypeError, ValueError):
            user_id = None

        # 在创建流式响应之前检查权限（如果是数据库问答）
        # 这样可以提前返回 JSON 错误响应，而不是流式响应
        if req_dict.get("datasource_id"):
            from sqlalchemy import and_

            from common.permission_util import is_admin
            from model.datasource_models import DatasourceAuth
            from model.db_connection_pool import get_db_pool

            datasource_id = req_dict.get("datasource_id")

            # 管理员跳过权限检查
            if not is_admin(user_id):
                db_pool = get_db_pool()
                with db_pool.get_session() as session:
                    # 检查用户是否有该数据源的权限
                    auth = session.query(DatasourceAuth).filter(
                        and_(
                            DatasourceAuth.datasource_id == datasource_id,
                            DatasourceAuth.user_id == user_id,
                            DatasourceAuth.enable
                        )
                    ).first()

                    if not auth:
                        # 无权限，直接返回 JSON 错误响应（前端会显示通知提醒）
                        error_body = {
                            "code": 403,
                            "msg": "您没有访问该数据源的权限，请联系管理员授权。",
                            "data": None
                        }
                        return response.json(error_body, status=403)

        # chat_id 归属校验：非本人会话提前 403，防止越权读取他人对话
        if user_id is not None and req_dict.get("chat_id"):
            from services.user_service import get_chat_owner

            owner_id = get_chat_owner(req_dict.get("chat_id"))
            if owner_id is not None and owner_id != user_id:
                return response.json(
                    {"code": 403, "msg": "您没有访问该对话的权限。", "data": None},
                    status=403,
                )

        async def stream_fn(response):
            await llm.exec_query(response, req_obj=req_dict, token=token)

        response = ResponseStream(stream_fn, content_type="text/event-stream")
        return response
    except MyException:
        # 权限异常直接抛出，由异常处理器返回 JSON 响应
        raise
    except Exception as e:
        logging.error(f"Error Invoke diFy: {e}")
        raise MyException(SysCodeEnum.c_9999)



@bp.post("/stop_chat", name="stop_chat")
@openapi.summary("停止聊天")
@openapi.description("停止正在进行的聊天任务")
@openapi.tag("对话服务")
@openapi.body(
    {
        "application/json": {
            "schema": get_schema(StopChatRequest),
        }
    },
    description="停止请求体",
    required=True,
)
@openapi.response(
    200,
    {
        "application/json": {
            "schema": get_schema(StopChatResponse),
        }
    },
    description="停止成功",
)
@check_token
@async_json_resp
@parse_params
async def stop_chat_handler(request: Request, body: StopChatRequest):
    """
    👂 停止聊天
    :param request: 请求对象
    :param body: 停止请求体（自动从请求中解析）
    :return:
    """
    task_id = body.task_id
    qa_type = body.qa_type
    return await stop_chat(request, task_id, qa_type)


@bp.get("/recent_questions/<datasource_id:int>")
@openapi.summary("获取最近问题")
@openapi.description("获取当前用户在该数据源下的最近提问，用于快捷提问")
@openapi.tag("对话服务")
@openapi.response(
    200,
    {
        "application/json": {
            "schema": get_schema(RecentQuestionsResponse),
        }
    },
    description="最近问题列表",
)
@check_token
async def get_recent_questions(request: Request, datasource_id: int):
    token = request.headers.get("Authorization")
    if token and token.startswith("Bearer "):
        token = token.split(" ")[1]

    try:
        from services.user_service import decode_jwt_token, list_recent_questions

        user_dict = await decode_jwt_token(token)
        user_id = user_dict.get("id")
        questions = list_recent_questions(user_id=user_id, datasource_id=datasource_id)
        return sanic_json({
            "code": 200,
            "msg": "success",
            "data": questions,
        })
    except Exception as e:
        logging.error(f"获取最近问题失败: {e}", exc_info=True)
        return sanic_json({
            "code": 500,
            "msg": str(e),
            "data": [],
        })
