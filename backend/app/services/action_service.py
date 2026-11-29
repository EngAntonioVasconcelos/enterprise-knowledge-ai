"""Actions the agent proposes and a person confirms (ADR-009, Phase 2a).

The only action so far is save_report: a checked answer and its sources
kept as a private document of the person who asked. Its content is the
answer that already passed the checks (citations, numbers); nothing here
asks a model for more text. The database decides who sees a proposal and
which status changes are allowed (migration c4e8a2f6b9d3).
"""

import re
import unicodedata
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import DomainError, NotFoundError, TooManyRequestsError
from app.models.agent_action import AgentAction
from app.models.data_connection import DataConnection
from app.services.upload_service import create_upload


# Viewers read only; they do not add documents.
REPORT_ROLES = ("owner", "admin", "member")
MAX_TITLE_CHARS = 100
MAX_DATA_ROWS = 50
LANGUAGES = ("pt", "en", "fr")

LABELS = {
    "pt": {
        "preview": "Guardar como relat\u00f3rio privado \u00ab{title}\u00bb, com {sources}. "
        "S\u00f3 tu o v\u00eas.",
        "one": "1 fonte",
        "many": "{n} fontes",
        "question": "Pergunta",
        "sources": "Fontes",
        "data": "Dados",
        "query": "Consulta",
        "rows_cut": "Mostradas as primeiras {n} linhas.",
        "footer": "Relat\u00f3rio criado pelo Enterprise Knowledge AI a {date}, a partir de "
        "uma resposta verificada. S\u00f3 o autor o v\u00ea.",
        "no_place": "Esta organiza\u00e7\u00e3o ainda n\u00e3o tem onde guardar ficheiros.",
    },
    "en": {
        "preview": "Save as a private report \u201c{title}\u201d, with {sources}. "
        "Only you can see it.",
        "one": "1 source",
        "many": "{n} sources",
        "question": "Question",
        "sources": "Sources",
        "data": "Data",
        "query": "Query",
        "rows_cut": "The first {n} rows are shown.",
        "footer": "Report made by Enterprise Knowledge AI on {date}, from a verified "
        "answer. Only its author can see it.",
        "no_place": "This organization has no place to keep files yet.",
    },
    "fr": {
        "preview": "Enregistrer comme rapport priv\u00e9 \u00ab {title} \u00bb, avec {sources}. "
        "Vous seul le voyez.",
        "one": "1 source",
        "many": "{n} sources",
        "question": "Question",
        "sources": "Sources",
        "data": "Donn\u00e9es",
        "query": "Requ\u00eate",
        "rows_cut": "Les {n} premi\u00e8res lignes sont affich\u00e9es.",
        "footer": "Rapport cr\u00e9\u00e9 par Enterprise Knowledge AI le {date}, \u00e0 partir "
        "d\u2019une r\u00e9ponse v\u00e9rifi\u00e9e. Seul son auteur le voit.",
        "no_place": "Cette organisation n\u2019a pas encore d\u2019endroit pour les fichiers.",
    },
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _labels(language: str) -> dict[str, str]:
    return LABELS[language if language in LANGUAGES else "pt"]


def report_title(question: str, today: date) -> str:
    """The question as a title, with the day: "Faturas pendentes por regiao
    (29/11/2026)"."""
    words = " ".join(question.split()).rstrip("?!. ")
    if len(words) > MAX_TITLE_CHARS:
        words = words[:MAX_TITLE_CHARS].rsplit(" ", 1)[0] + "..."
    words = words[:1].upper() + words[1:]
    return f"{words} ({today:%d/%m/%Y})"


def report_filename(title: str, today: date) -> str:
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:60].strip("-")
    return f"relatorio-{slug or 'eka'}-{today:%Y%m%d}.md"


def _cell(value) -> str:
    return "" if value is None else str(value).replace("|", "/").replace("\n", " ")


def render_report(arguments: dict, today: date) -> str:
    """The report as Markdown: the answer, its sources or its rows, the
    question, and where it came from."""
    labels = _labels(arguments.get("language", "pt"))
    lines = [f"# {arguments['title']}", "", arguments["answer"].strip(), ""]
    sources = arguments.get("sources") or []
    if sources:
        lines += [f"## {labels['sources']}", ""]
        for source in sources:
            where = source["title"] + (f", {source['heading']}" if source.get("heading") else "")
            lines.append(f"[{source['number']}] {where}")
            lines.append(f"> {' '.join(source['snippet'].split())}")
            lines.append("")
    data = arguments.get("data")
    if data:
        lines += [f"## {labels['data']}: {data['connection_name']}", ""]
        columns = data["columns"]
        lines.append("| " + " | ".join(_cell(c) for c in columns) + " |")
        lines.append("|" + "---|" * len(columns))
        rows = data["rows"][:MAX_DATA_ROWS]
        lines += ["| " + " | ".join(_cell(v) for v in row) + " |" for row in rows]
        if len(data["rows"]) > MAX_DATA_ROWS or data.get("truncated"):
            lines += ["", labels["rows_cut"].format(n=len(rows))]
        lines += ["", f"{labels['query']}:", "", "```sql", data["sql"].strip(), "```", ""]
    lines += [
        f"**{labels['question']}:** {arguments['question']}",
        "",
        "---",
        labels["footer"].format(date=f"{today:%d/%m/%Y}"),
        "",
    ]
    return "\n".join(lines)


def _upload_place(db: Session, organization_id: uuid.UUID) -> DataConnection | None:
    return db.scalar(
        select(DataConnection)
        .where(
            DataConnection.organization_id == organization_id,
            DataConnection.provider == "file_upload",
            DataConnection.status != "disconnected",
        )
        .order_by(DataConnection.created_at)
        .limit(1)
    )


def propose_report(
    db: Session,
    *,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    role: str,
    question: str,
    answer: str,
    language: str,
    sources: list[dict],
    data: dict | None = None,
) -> AgentAction | None:
    """Offers to keep a checked answer as a report, when the person may add
    documents and the organization has a place for them."""
    if not settings.AGENT_ACTIONS_ENABLED or role not in REPORT_ROLES:
        return None
    if _upload_place(db, organization_id) is None:
        return None
    language = language if language in LANGUAGES else "pt"
    labels = _labels(language)
    now = _now()
    title = report_title(question, now.date())
    count = len(sources) + (1 if data else 0)
    counted = labels["one"] if count == 1 else labels["many"].format(n=count)
    action = AgentAction(
        organization_id=organization_id,
        user_id=user_id,
        kind="save_report",
        status="proposed",
        arguments={
            "title": title,
            "question": question.strip(),
            "answer": answer,
            "language": language,
            "sources": sources,
            "data": data,
        },
        preview=labels["preview"].format(title=title, sources=counted)[:300],
        created_at=now,
        expires_at=now + timedelta(minutes=settings.AGENT_ACTION_MINUTES),
    )
    db.add(action)
    db.flush()
    return action


def _get(db: Session, organization_id: uuid.UUID, action_id: uuid.UUID) -> AgentAction:
    # Row-level security hides other people's proposals: not found.
    action = db.scalar(
        select(AgentAction).where(
            AgentAction.id == action_id,
            AgentAction.organization_id == organization_id,
        )
    )
    if action is None:
        raise NotFoundError("Action not found")
    return action


def _move(db: Session, action: AgentAction, frm: str, **values) -> bool:
    """One status change, only from the expected status: of two requests
    at once, one moves the row and the other finds it moved."""
    moved = db.execute(
        update(AgentAction)
        .where(AgentAction.id == action.id, AgentAction.status == frm)
        .values(**values)
        .execution_options(synchronize_session=False)
    ).rowcount
    db.flush()
    db.refresh(action)
    return bool(moved)


def _done_today(db: Session, user_id: uuid.UUID) -> int:
    return db.scalar(
        select(func.count())
        .select_from(AgentAction)
        .where(
            AgentAction.user_id == user_id,
            AgentAction.status.in_(("confirmed", "done", "failed")),
            AgentAction.decided_at >= _now() - timedelta(days=1),
        )
    )


def confirm(
    db: Session,
    *,
    organization_id: uuid.UUID,
    action_id: uuid.UUID,
    user_id: uuid.UUID,
    user_email: str,
    role: str,
) -> AgentAction:
    """Runs a proposal once. Confirming again returns what happened."""
    action = _get(db, organization_id, action_id)
    if action.status != "proposed":
        return action
    now = _now()
    expires_at = action.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if not settings.AGENT_ACTIONS_ENABLED or expires_at <= now:
        _move(db, action, "proposed", status="expired", arguments={}, decided_at=now)
        return action
    if _done_today(db, user_id) >= settings.AGENT_ACTIONS_PER_DAY:
        raise TooManyRequestsError("Too many actions today", retry_after=3600)
    arguments = dict(action.arguments)
    if not _move(db, action, "proposed", status="confirmed", decided_at=now):
        return action

    try:
        with db.begin_nested():
            place = _upload_place(db, organization_id)
            if place is None:
                raise NotFoundError(_labels(arguments.get("language", "pt"))["no_place"])
            upload = create_upload(
                db,
                connection=place,
                user_id=user_id,
                user_email=user_email,
                filename=report_filename(arguments["title"], now.date()),
                data=render_report(arguments, now.date()).encode("utf-8"),
                visibility="private",
                uploader_role=role,
                # Never a source of answers: it repeats one.
                purpose="report",
            )
    except DomainError as error:
        _move(
            db,
            action,
            "confirmed",
            status="failed",
            error=str(error)[:300],
            arguments={},
            finished_at=_now(),
        )
        return action
    _move(
        db,
        action,
        "confirmed",
        status="done",
        result_upload_id=upload.id,
        arguments={},
        finished_at=_now(),
    )
    return action


def cancel(db: Session, *, organization_id: uuid.UUID, action_id: uuid.UUID) -> AgentAction:
    action = _get(db, organization_id, action_id)
    if action.status == "proposed":
        _move(db, action, "proposed", status="cancelled", arguments={}, decided_at=_now())
    return action


def purge(db: Session) -> int:
    """Deletes expired proposals and old finished rows (worker, PostgreSQL)."""
    return int(db.execute(text("SELECT app_private.purge_agent_actions()")).scalar_one())
