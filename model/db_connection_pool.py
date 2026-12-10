"""
基于sqlalchemy ORM框架数据库连接池
"""

import logging
import os
import traceback
from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


class DBConnectionPool:
    """
    数据库连接池 (单例模式)
    """

    _instance = None
    _initialized = False

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        # 防止重复初始化（单例模式由 __new__ 保证）
        if DBConnectionPool._initialized:
            return
        DBConnectionPool._initialized = True
        self.engine = None
        self.SessionLocal = None
        self.Base = Base

    def _ensure_initialized(self):
        """延迟初始化引擎和连接池——直到首次 get_session 调用时才创建"""
        if self.engine is not None:
            return
        database_uri = os.getenv(
            "SQLALCHEMY_DATABASE_URI",
            "postgresql+psycopg2://aix_db:1@127.0.0.1:5432/aix_db",
        )
        try:
            self.engine = create_engine(
                database_uri,
                pool_size=10,
                max_overflow=20,
                pool_recycle=3600,
                pool_timeout=30,
                pool_pre_ping=True,
                echo=False,
            )
            self.SessionLocal = sessionmaker(bind=self.engine)
            logger.info("Database connection pool initialized.")
        except Exception as e:
            traceback.print_exception(e)
            logger.error(f"Error initializing database connection pool: {e}")
            raise

    @contextmanager
    def get_session(self) -> Generator[Session, None, None]:
        """
        获取数据库会话的上下文管理器
        用法:
        with db_pool.get_session() as session:
            # 使用session进行数据库操作
        """
        self._ensure_initialized()
        session: Session = self.SessionLocal()
        try:
            yield session
            session.commit()
        except Exception as e:
            traceback.print_exception(e)
            session.rollback()
            raise
        finally:
            session.close()

    def get_engine(self):
        """
        获取数据库引擎
        :return: Engine
        """
        self._ensure_initialized()
        return self.engine

    def create_tables(self):
        """
        创建所有表
        """
        self._ensure_initialized()
        self.Base.metadata.create_all(self.engine)


# 提供全局访问点
def get_db_pool() -> DBConnectionPool:
    """
    获取数据库连接池实例
    :return: DBConnectionPool
    """
    return DBConnectionPool()
