import logging
from typing import Any

from sqlalchemy import and_, or_, text
from sqlalchemy.orm import Session

from model.db_connection_pool import get_db_pool
from model.db_models import TTerminology

logger = logging.getLogger(__name__)
pool = get_db_pool()


def retrieve_terminologies(
    question: str,
    datasource_id: int | None = None,
    oid: int = 1,
    top_k: int = 10,
) -> str:
    if not question or not question.strip():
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
                    _select_terminology_by_word(
                        session=session,
                        word=question,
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

            xml_str = _format_terminologies_to_xml(results)

            from services.template.loader import TemplateLoader

            base_template = TemplateLoader.load_base_template()
            terminology_template = base_template["template"]["terminology"]

            return terminology_template.format(terminologies=xml_str)

    except Exception as e:
        logger.error(f"检索术语失败: {e}", exc_info=True)
        return ""


async def retrieve_terminologies_async(
    question: str,
    datasource_id: int | None = None,
    oid: int = 1,
    top_k: int = 10,
) -> tuple[str, list]:
    if not question or not question.strip():
        return "", []

    try:
        with pool.get_session() as session:
            results = await _select_terminology_by_word(
                session=session,
                word=question,
                oid=oid,
                datasource_id=datasource_id,
                top_k=top_k,
            )

            if not results:
                return "", []

            xml_str = _format_terminologies_to_xml(results)

            from services.template.loader import TemplateLoader

            base_template = TemplateLoader.load_base_template()
            terminology_template = base_template["template"]["terminology"]

            return terminology_template.format(terminologies=xml_str), results

    except Exception as e:
        logger.error(f"异步检索术语失败: {e}", exc_info=True)
        return "", []


async def _select_terminology_by_word(
    session: Session,
    word: str,
    oid: int,
    datasource_id: int | None = None,
    top_k: int = 10,
) -> list[dict[str, Any]]:
    terminology_ids = set()

    stmt = session.query(TTerminology).filter(
        and_(
            text(":sentence ILIKE '%' || word || '%'"),
            TTerminology.oid == oid,
            TTerminology.enabled,
        )
    )

    if datasource_id is not None:
        stmt = stmt.filter(
            or_(
                or_(not TTerminology.specific_ds, TTerminology.specific_ds.is_(None)),
                and_(
                    TTerminology.specific_ds,
                    TTerminology.datasource_ids.isnot(None),
                    text(
                        f"datasource_ids::jsonb @> jsonb_build_array({datasource_id})"
                    ),
                ),
            )
        )
    else:
        stmt = stmt.filter(
            or_(not TTerminology.specific_ds, TTerminology.specific_ds.is_(None))
        )

    keyword_results = stmt.params(sentence=word).limit(top_k * 2).all()

    for term in keyword_results:
        if term.pid is not None:
            terminology_ids.add(term.pid)
        else:
            terminology_ids.add(term.id)

    if len(terminology_ids) == 0:
        return []

    all_terms = (
        session
        .query(TTerminology)
        .filter(
            or_(
                TTerminology.id.in_(list(terminology_ids)),
                TTerminology.pid.in_(list(terminology_ids)),
            )
        )
        .all()
    )

    term_dict = {}
    for term in all_terms:
        pid = term.pid if term.pid is not None else term.id
        if pid not in term_dict:
            term_dict[pid] = {
                "words": [],
                "description": term.description or "",
            }
        term_dict[pid]["words"].append(term.word or "")

    result_list = []
    for pid, term_data in list(term_dict.items())[:top_k]:
        result_list.append(term_data)

    return result_list


def _format_terminologies_to_xml(terminologies: list[dict[str, Any]]) -> str:
    if not terminologies:
        return ""

    xml_parts = ["<terminologies>"]

    for term in terminologies:
        words = term.get("words", [])
        description = term.get("description", "")

        xml_parts.append("  <terminology>")
        xml_parts.append("    <words>")
        for word in words:
            if word:
                xml_parts.append(f"      <word><![CDATA[{word}]]></word>")
        xml_parts.append("    </words>")
        if description:
            xml_parts.append(
                f"    <description><![CDATA[{description}]]></description>"
            )
        xml_parts.append("  </terminology>")

    xml_parts.append("</terminologies>")

    return "\n".join(xml_parts)
