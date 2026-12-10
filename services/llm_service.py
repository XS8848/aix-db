import json
import logging
import traceback

from common.exception import MyException
from constants.code_enum import DataTypeEnum, SysCodeEnum

logger = logging.getLogger(__name__)


class LLMRequest:
    """
    llm_request 操作服务类
    """

    def __init__(self):
        pass

    async def exec_query(self, res, req_obj=None, token=None):
        try:
            if req_obj is None:
                req_body_content = res.request.body
                body_str = req_body_content.decode("utf-8")
                req_obj = json.loads(body_str)

            logger.info("query param: %s", json.dumps(req_obj, ensure_ascii=False))

            if token is None:
                token = res.request.headers.get("Authorization")
                if not token:
                    raise MyException(SysCodeEnum.c_401)
                if token.startswith("Bearer "):
                    token = token.split(" ")[1]

            from multiAgent.service import get_multi_agent_request

            multi_agent = get_multi_agent_request()
            await multi_agent.exec_query(res, req_obj=req_obj, token=token)
            return None

        except Exception as e:
            logging.error(f"Error during get_answer: {e}")
            traceback.print_exception(e)
            return {"error": str(e)}
        finally:
            await self.res_end(res)

    @staticmethod
    async def res_end(res):
        """
        :param res:
        :return:
        """
        await res.write(
            "data:"
            + json.dumps({
                "data": "DONE",
                "dataType": DataTypeEnum.STREAM_END.value[0],
            })
            + "\n\n"
        )


async def stop_chat(request, task_id, qa_type) -> dict:
    """取消正在运行的 agent 任务。

    通过 task_id 匹配 multiAgent 运行中任务注册表，取消对应 asyncio.Task。
    取消后工作流抛 CancelledError，SSE 流自然终止。
    """
    if not task_id:
        return {"success": False, "message": "缺少 task_id"}

    try:
        from multiAgent.service import cancel_task

        cancelled = await cancel_task(str(task_id))
        if cancelled:
            return {"success": True, "message": "任务已取消"}
        return {"success": False, "message": "任务不存在或已结束"}
    except Exception as e:
        logging.error(f"停止任务失败: {e}", exc_info=True)
        return {"success": False, "message": f"停止任务失败: {e}"}
