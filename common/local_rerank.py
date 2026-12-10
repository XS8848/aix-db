"""
离线 Rerank 模型支持
当没有配置在线 rerank 模型时，使用本地 CPU 模式模型作为回退
"""

import logging
import os
import threading

logger = logging.getLogger(__name__)

# 全局锁，用于线程安全的模型初始化
_lock = threading.Lock()
_rerank_model: object | None = None

# 用户自定义模型路径（优先使用）
RERANK_MODEL_PATH = os.getenv("RERANK_MODEL_PATH", "")


def _get_local_rerank_model():
    """
    获取本地 rerank 模型实例（单例模式，线程安全）

    Returns:
        SentenceTransformer 实例（用于 rerank），如果加载失败则返回 None
    """
    global _rerank_model

    if _rerank_model is not None:
        return _rerank_model

    with _lock:
        # 双重检查锁定
        if _rerank_model is not None:
            return _rerank_model

        if not RERANK_MODEL_PATH:
            logger.warning("RERANK_MODEL_PATH not configured, cannot load local rerank model")
            return None

        if not os.path.exists(RERANK_MODEL_PATH):
            logger.warning(f"RERANK_MODEL_PATH does not exist: {RERANK_MODEL_PATH}")
            return None

        try:
            # 设置环境变量，避免 tokenizers 并行警告
            os.environ["TOKENIZERS_PARALLELISM"] = "false"

            # 禁用 HuggingFace Hub 连接
            os.environ["HF_HUB_OFFLINE"] = "1"
            logger.debug("Set HF_HUB_OFFLINE=1 to disable HuggingFace Hub connections")

            # 设置缓存目录到可写位置
            cache_dir = "/tmp/huggingface_cache"
            os.environ["HF_HOME"] = cache_dir
            os.environ["HF_HUB_CACHE"] = cache_dir
            os.environ["TRANSFORMERS_CACHE"] = cache_dir
            os.environ["SENTENCE_TRANSFORMERS_HOME"] = cache_dir
            os.makedirs(cache_dir, exist_ok=True)

            from sentence_transformers import CrossEncoder

            _rerank_model = CrossEncoder(
                RERANK_MODEL_PATH,
                max_length=512,
                device="cpu",
            )

            logger.info(f"✅ Local rerank model loaded successfully from: {RERANK_MODEL_PATH}")
            return _rerank_model

        except ImportError as e:
            logger.error(f"Failed to import sentence_transformers: {e}. Please install: pip install sentence-transformers")
            return None
        except Exception as e:
            logger.error(f"Failed to load local rerank model: {e}", exc_info=True)
            return None


def rerank_local(query: str, documents: list[str], top_k: int | None = None) -> list[tuple[int, float]]:
    """
    使用本地模型进行 rerank

    Args:
        query: 查询文本
        documents: 文档列表
        top_k: 返回前 k 个结果，None 则返回全部

    Returns:
        List of (index, score) tuples, sorted by score descending
    """
    model = _get_local_rerank_model()
    if not model:
        logger.warning("Local rerank model not available")
        return [(i, 1.0) for i in range(len(documents))]

    try:
        # CrossEncoder 需要 query-document pairs
        pairs = [[query, doc] for doc in documents]
        scores = model.predict(pairs)

        # 如果是单个数字的 numpy array，转为列表
        if hasattr(scores, 'tolist'):
            scores = scores.tolist()

        # 如果是标量，转为列表
        if not isinstance(scores, list):
            scores = [scores]

        # 组装结果并排序
        results = list(enumerate(scores))
        results.sort(key=lambda x: x[1], reverse=True)

        if top_k is not None:
            results = results[:top_k]

        return results

    except Exception as e:
        logger.error(f"Local rerank failed: {e}", exc_info=True)
        return [(i, 1.0) for i in range(len(documents))]


def preload_rerank_model() -> bool:
    """
    预热 Rerank 模型，在服务启动时调用。

    Returns:
        True if model loaded successfully, False otherwise
    """
    if not RERANK_MODEL_PATH:
        logger.info("RERANK_MODEL_PATH not configured, skipping rerank model preload")
        return False

    logger.info("🚀 Preloading rerank model...")
    model = _get_local_rerank_model()
    if model:
        logger.info("✅ Rerank model preloaded successfully")
        return True
    logger.error("❌ Failed to preload rerank model")
    return False
