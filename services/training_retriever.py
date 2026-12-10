import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from model.db_connection_pool import get_db_pool
from services.embedding_service import generate_embedding

logger = logging.getLogger(__name__)
pool = get_db_pool()

SIMILARITY_THRESHOLD = 0.4


def retrieve_training_examples(
    question: str,
    datasource_id: int | None = None,
    oid: int = 1,
    top_k: int = 5,
) -> str:
    if not question or not question.strip():
        return ""

    if not datasource_id:
        return ""

    try:
        with pool.get_session() as session:
            import asyncio

            loop = None
            should_close_loop = False

            try:
                loop = asyncio.get_event_loop()
                if loop.is_closed():
                    raise RuntimeError("Event loop is closed")
            except (RuntimeError, AttributeError):
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                should_close_loop = True

            try:
                results = loop.run_until_complete(
                    _select_training_by_question(
                        session=session,
                        question=question,
                        oid=oid,
                        datasource_id=datasource_id,
                        top_k=top_k,
                    )
                )
            finally:
                if should_close_loop and loop and not loop.is_closed():
                    try:
                        pending = asyncio.all_tasks(loop)
                        for task in pending:
                            if not task.done():
                                task.cancel()

                        if pending:
                            try:
                                loop.run_until_complete(
                                    asyncio.wait_for(
                                        asyncio.gather(
                                            *pending, return_exceptions=True
                                        ),
                                        timeout=2.0,
                                    )
                                )
                            except (TimeoutError, Exception):
                                pass

                        remaining = [t for t in asyncio.all_tasks(loop) if not t.done()]
                        if remaining:
                            for task in remaining:
                                if not task.done():
                                    task.cancel()
                            try:
                                loop.run_until_complete(
                                    asyncio.wait_for(
                                        asyncio.gather(
                                            *remaining, return_exceptions=True
                                        ),
                                        timeout=0.5,
                                    )
                                )
                            except (TimeoutError, Exception):
                                pass
                    except Exception as e:
                        logger.debug(f"关闭事件循环时出现异常（可忽略）: {e}")
                    finally:
                        try:
                            if not loop.is_closed():
                                loop.close()
                        except Exception as e:
                            logger.debug(f"关闭事件循环时出现异常（可忽略）: {e}")

            if not results or len(results) == 0:
                return ""

            xml_str = _format_training_examples_to_xml(results)

            from services.template.loader import TemplateLoader

            base_template = TemplateLoader.load_base_template()
            data_training_template = base_template["template"]["data_training"]

            return data_training_template.format(data_training=xml_str)

    except Exception as e:
        logger.error(f"检索训练示例失败: {e}", exc_info=True)
        return ""


async def retrieve_training_examples_async(
    question: str,
    datasource_id: int | None = None,
    oid: int = 1,
    top_k: int = 5,
) -> tuple[str, list]:
    if not question or not question.strip():
        return "", []

    if not datasource_id:
        return "", []

    try:
        with pool.get_session() as session:
            results = await _select_training_by_question(
                session=session,
                question=question,
                oid=oid,
                datasource_id=datasource_id,
                top_k=top_k,
            )

            if not results:
                return "", []

            xml_str = _format_training_examples_to_xml(results)

            from services.template.loader import TemplateLoader

            base_template = TemplateLoader.load_base_template()
            data_training_template = base_template["template"]["data_training"]

            return data_training_template.format(data_training=xml_str), results

    except Exception as e:
        logger.error(f"异步检索训练示例失败: {e}", exc_info=True)
        return "", []


async def _select_training_by_question(
    session: Session,
    question: str,
    oid: int,
    datasource_id: int,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    try:
        embedding = await generate_embedding(question)

        if not embedding:
            return []

        embedding_str = "[" + ",".join(map(str, embedding)) + "]"

        embedding_sql = text("""
            SELECT id, question, description
            FROM t_data_training
            WHERE oid = :oid
              AND datasource = :datasource
              AND enabled = true
              AND embedding IS NOT NULL
              AND embedding <=> CAST(:embedding_array AS vector) < :threshold
            ORDER BY embedding <=> CAST(:embedding_array AS vector)
            LIMIT :top_k
        """)

        rows = session.execute(
            embedding_sql,
            {
                "embedding_array": embedding_str,
                "oid": oid,
                "datasource": datasource_id,
                "top_k": top_k,
                "threshold": SIMILARITY_THRESHOLD,
            },
        ).fetchall()

        if not rows:
            return []

        result_list = []
        for row in rows:
            result_list.append({
                "question": row.question or "",
                "suggestion-answer": row.description or "",
            })

        return result_list

    except Exception as e:
        logger.error(f"Q&A 示例检索失败: {e}", exc_info=True)
        return []


def _format_training_examples_to_xml(examples: list[dict[str, Any]]) -> str:
    if not examples:
        return ""

    xml_parts = ["<sql-examples>"]

    for example in examples:
        question = example.get("question", "")
        suggestion_answer = example.get("suggestion-answer", "")

        xml_parts.append("  <sql-example>")
        if question:
            xml_parts.append(f"    <question><![CDATA[{question}]]></question>")
        if suggestion_answer:
            xml_parts.append(
                f"    <suggestion-answer><![CDATA[{suggestion_answer}]]></suggestion-answer>"
            )
        xml_parts.append("  </sql-example>")

    xml_parts.append("</sql-examples>")

    return "\n".join(xml_parts)
