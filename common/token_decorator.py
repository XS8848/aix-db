import logging
import os
from datetime import datetime
from functools import wraps

import jwt
from sanic import response

logger = logging.getLogger(__name__)

_JWT_SECRET_KEY: str | None = None


def get_jwt_secret() -> str:
    """获取 JWT 签名密钥，启动时校验一次"""
    global _JWT_SECRET_KEY
    if _JWT_SECRET_KEY is None:
        key = os.environ.get("JWT_SECRET_KEY")
        if not key:
            logger.warning(
                "JWT_SECRET_KEY 未设置，使用不安全的默认密钥！"
                "请设置环境变量 JWT_SECRET_KEY 为一个随机 UUID。"
            )
            key = "550e8400-e29b-41d4-a716-446655440000"
        _JWT_SECRET_KEY = key
    return _JWT_SECRET_KEY


def invalidate_jwt_secret():
    """强制重新读取 JWT_SECRET_KEY（轮换密钥后调用）"""
    global _JWT_SECRET_KEY
    _JWT_SECRET_KEY = None


def check_token(f):
    """
    jwt token 校验注解
    """

    @wraps(f)
    async def wrapper(request, *args, **kwargs):
        token = request.headers.get("Authorization")
        if not token:
            return response.json({"message": "无效Token", "code": 401}, status=401)
        try:
            # 去掉 Bearer 前缀（如果有的话）
            if token.startswith("Bearer "):
                token = token.split(" ")[1]

            # 解码 JWT token
            payload = jwt.decode(token, key=get_jwt_secret(), algorithms=["HS256"])
            # 检查 token 是否过期
            if "exp" in payload and datetime.utcfromtimestamp(payload["exp"]) < datetime.utcnow():
                return response.json({"message": "Token已过期", "code": 401}, status=401)

            request.ctx.user_payload = payload
        except jwt.ExpiredSignatureError:
            return response.json({"message": "Token已过期", "code": 401}, status=401)
        except Exception:
            return response.json({"message": "无效Token", "code": 401}, status=401)

        # 继续处理请求
        return await f(request, *args, **kwargs)

    return wrapper
