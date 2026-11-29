"""E-mail with context (ADR-009, Phase 2d).

From a checked answer, the agent writes a professional e-mail for the
purpose the person gives ("ask Rita for a meeting about these invoices"),
and the platform checks it before anything leaves:

- recipients come only from the person: an address they typed or a member
  they chose. The model never writes or changes one, and the prompt tells
  it to ignore any instruction found in the sources;
- for each colleague, how many of the person's sources they may not open,
  and whether their role may use the data connection, so the person never
  sends by accident what a colleague may not read;
- an address outside the organization is marked, needs the person's
  explicit yes, and the platform sends to it only in a domain the owners
  and admins allowed (organizations.email_domains);
- every number of the e-mail that is not in the answer, its sources, its
  rows or the person's own objective is listed, so an invented figure is
  seen before sending.

The draft is never kept between steps: the person sends back what they
want sent, and every check runs again at confirmation.
"""

import re
import uuid
from dataclasses import dataclass, field

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import InvalidInputError, UnavailableError
from app.models.data_connection import DataConnection
from app.models.membership import OrganizationMembership
from app.models.organization import Organization
from app.models.user import User
from app.services.answer_service import numbers_in
from app.services.llm import LLMUnavailableError, get_chat_model
from app.services.prompts import load_prompt


PROMPT_NAME = "email_compose"
# v5 (29 Nov 2026): no added currency or unit, no attachment, the first
# person singular, the language asked twice, numbers written as the language
# does, greetings that never guess a gender, and the answer's "you" never
# becomes the sender (v4 wrote "I have 25 days"); measured with
# scripts/evaluate_email_compose.py.
PROMPT_VERSION = "v5"
TONES = ("formal", "neutral", "friendly")
MAX_OBJECTIVE_CHARS = 500
MAX_TOKENS = 700
MAX_DATA_ROWS = 20
MAX_SUBJECT_CHARS = 200
MAX_BODY_CHARS = 20000
EMAIL = re.compile(r"[^@\s<>,;:\"'()\[\]]{1,64}@([a-z0-9-]{1,63}\.)+[a-z]{2,63}")
SUBJECT = re.compile(r"^\s*\**\s*SUBJECT\s*:\s*\**\s*(.+?)\s*\**\s*$", re.IGNORECASE)
CITATION = re.compile(r"\s?\[(?:D?\d+)(?:\s*,\s*D?\d+)*\]")

LANGUAGE_NAMES = {
    "pt": "European Portuguese (Portugal)",
    "en": "English",
    "fr": "French",
}
TONE_NAMES = {
    "formal": "formal and courteous; in Portuguese use the polite third person "
    "(\"Poderia\", \"o senhor\", \"a senhora\") or impersonal forms, never \"tu\" or "
    "\"voce\"",
    "neutral": "professional, clear and direct; in Portuguese use impersonal or polite "
    "forms, never \"tu\" or \"voce\"",
    "friendly": "warm but professional, for a close colleague; in Portuguese the informal "
    "verb forms (\"tens\", \"podes\") are fine, never the words \"tu\" or \"voce\"",
}
LABELS = {
    "pt": {
        "sources": "Fontes no Enterprise Knowledge AI",
        "outside": "um contacto externo",
        "sent_by": "Enviado por {name} ({email}) atrav\u00e9s do Enterprise Knowledge AI.",
    },
    "en": {
        "sources": "Sources in Enterprise Knowledge AI",
        "outside": "an external contact",
        "sent_by": "Sent by {name} ({email}) through Enterprise Knowledge AI.",
    },
    "fr": {
        "sources": "Sources dans Enterprise Knowledge AI",
        "outside": "un contact externe",
        "sent_by": "Envoy\u00e9 par {name} ({email}) via Enterprise Knowledge AI.",
    },
}


@dataclass
class Recipient:
    """One address the person chose, and what the platform found."""

    address: str
    name: str | None
    # self, member or external.
    kind: str
    # The person's cited documents this member may not open.
    missing_sources: int = 0
    # Whether this member's role may use the data connection of the rows.
    data_allowed: bool = True
    # Why the platform would not send to it (None: it may), for "eka".
    blocked: str | None = None


@dataclass
class Review:
    recipients: list[Recipient]
    subject: str
    body: str
    unsupported_numbers: list[str] = field(default_factory=list)
    needs_external_ok: bool = False
    prompt_id: str | None = None


def labels(language: str) -> dict[str, str]:
    return LABELS.get(language, LABELS["pt"])


def normalize_recipients(values: list[str]) -> list[str]:
    """Addresses (lower case) or member ids, each once, at most the limit."""
    chosen: list[str] = []
    for raw in values:
        value = raw.strip().lower()
        if not value:
            continue
        try:
            value = str(uuid.UUID(value))
        except ValueError:
            if not EMAIL.fullmatch(value):
                raise InvalidInputError(f"not an e-mail address: {raw[:80]}")
        if value not in chosen:
            chosen.append(value)
    if not chosen:
        raise InvalidInputError("choose at least one recipient")
    if len(chosen) > settings.AGENT_EMAIL_MAX_RECIPIENTS:
        raise InvalidInputError(
            f"at most {settings.AGENT_EMAIL_MAX_RECIPIENTS} recipients per e-mail"
        )
    return chosen


def _document_ids(arguments: dict) -> list[uuid.UUID]:
    ids = []
    for source in arguments.get("sources") or []:
        try:
            ids.append(uuid.UUID(str(source.get("document_id"))))
        except (TypeError, ValueError):
            continue
    return ids


def _roles_of_connection(db: Session, arguments: dict) -> list[str] | None:
    """The roles allowed on the rows' connection; None: no rows or every role."""
    data = arguments.get("data") or {}
    try:
        connection_id = uuid.UUID(str(data.get("connection_id")))
    except (TypeError, ValueError):
        return None
    connection = db.get(DataConnection, connection_id)
    if connection is None:
        # Not readable by the person any more: nobody else gets the rows.
        return []
    roles = ((connection.settings or {}).get("scope") or {}).get("roles")
    return list(roles) if roles else None


def _members(
    db: Session, organization_id: uuid.UUID, chosen: list[str], documents: list[uuid.UUID]
) -> dict[str, dict]:
    """The active members among the chosen addresses or ids, with how many
    of the caller's documents each may not open (migration b6d4f8a2c5e7)."""
    if db.get_bind().dialect.name != "postgresql":
        # Unit tests on SQLite: the same lookup, without document access.
        rows = db.execute(
            select(User.id, User.email, User.full_name, OrganizationMembership.role)
            .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
            .where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.is_active.is_(True),
            )
        ).all()
        found = {}
        for user_id, email, full_name, member_role in rows:
            for key in (email.lower(), str(user_id)):
                if key in chosen:
                    found[key] = {
                        "user_id": user_id, "email": email, "full_name": full_name,
                        "role": member_role, "missing_documents": 0,
                    }
        return found
    rows = db.execute(
        text(
            "SELECT requested, user_id, email, full_name, role, missing_documents "
            "FROM app_private.email_recipients("
            "CAST(:organization AS uuid), CAST(:recipients AS text[]), "
            "CAST(:documents AS uuid[]))"
        ),
        {
            "organization": str(organization_id),
            "recipients": chosen,
            "documents": [str(i) for i in documents],
        },
    ).mappings()
    return {row["requested"]: dict(row) for row in rows if row["user_id"]}


def check_recipients(
    db: Session,
    *,
    organization_id: uuid.UUID,
    user_email: str,
    role: str,
    values: list[str],
    arguments: dict,
) -> list[Recipient]:
    """What the platform knows of each recipient the person chose."""
    chosen = normalize_recipients(values)
    own = user_email.strip().lower()
    found: dict[str, dict] = {}
    if role != "viewer":
        found = _members(db, organization_id, chosen, _document_ids(arguments))
    roles = _roles_of_connection(db, arguments)
    has_rows = bool(arguments.get("data"))
    domains = set(
        db.scalar(select(Organization.email_domains).where(Organization.id == organization_id))
        or []
    )

    recipients: list[Recipient] = []
    for value in chosen:
        if value == own:
            recipients.append(Recipient(own, None, "self"))
            continue
        member = found.get(value) or {}
        if member.get("user_id"):
            address = member["email"].strip().lower()
            if address == own:
                recipients.append(Recipient(own, None, "self"))
                continue
            data_allowed = not has_rows or roles is None or member["role"] in roles
            missing = member["missing_documents"] or 0
            recipients.append(
                Recipient(
                    address,
                    member["full_name"],
                    "member",
                    missing_sources=missing,
                    data_allowed=data_allowed,
                    blocked=None if missing == 0 and data_allowed else "no_access",
                )
            )
            continue
        if role == "viewer" and "@" in value:
            # A viewer sends only to themselves through the platform.
            recipients.append(Recipient(value, None, "external", blocked="viewer"))
            continue
        if "@" not in value:
            raise InvalidInputError("this person is not a member of the organization")
        blocked = None if value.split("@", 1)[1] in domains else "domain_not_allowed"
        recipients.append(Recipient(value, None, "external", blocked=blocked))
    if role == "viewer":
        for recipient in recipients:
            if recipient.kind == "member":
                recipient.blocked = "viewer"

    # The same address twice (an id and its e-mail): once.
    unique: dict[str, Recipient] = {}
    for recipient in recipients:
        unique.setdefault(recipient.address, recipient)
    return list(unique.values())


def unsupported_numbers(body: str, subject: str, arguments: dict, objective: str = "") -> list[str]:
    """Numbers of the e-mail found nowhere in its evidence or the objective."""
    known = " ".join(
        [
            arguments.get("question", ""),
            arguments.get("answer", ""),
            objective,
            " ".join(s.get("snippet", "") + " " + s.get("title", "")
                     for s in arguments.get("sources") or []),
        ]
    )
    allowed = numbers_in(known)
    data = arguments.get("data") or {}
    for row in data.get("rows") or []:
        for value in row:
            if value is None:
                continue
            allowed |= numbers_in(str(value))
            # 48250.5 is also written 48 250,50 or 48 250,5.
            for found in re.findall(r"\d+(?:\.\d+)?", str(value)):
                whole, _, fraction = found.partition(".")
                trimmed = fraction.rstrip("0")
                allowed |= {whole + fraction, whole + trimmed}
                if fraction:
                    allowed.add(whole + fraction.ljust(2, "0"))
    return sorted(n for n in numbers_in(f"{subject} {body}") - allowed if n)


def review(
    db: Session,
    *,
    organization_id: uuid.UUID,
    user_email: str,
    role: str,
    arguments: dict,
    recipients: list[str],
    subject: str,
    body: str,
    objective: str = "",
    prompt_id: str | None = None,
) -> Review:
    checked = check_recipients(
        db,
        organization_id=organization_id,
        user_email=user_email,
        role=role,
        values=recipients,
        arguments=arguments,
    )
    return Review(
        recipients=checked,
        subject=subject,
        body=body,
        unsupported_numbers=unsupported_numbers(body, subject, arguments, objective),
        needs_external_ok=any(r.kind == "external" for r in checked),
        prompt_id=prompt_id,
    )


def _render_sources(arguments: dict) -> str:
    blocks = []
    for source in arguments.get("sources") or []:
        where = source.get("title", "") + (
            f", {source['heading']}" if source.get("heading") else ""
        )
        snippet = " ".join(source.get("snippet", "").split())
        blocks.append(f'<source id="{source.get("number")}" title="{where}">{snippet}</source>')
    return "\n".join(blocks) or "(none)"


def _render_data(arguments: dict) -> str:
    data = arguments.get("data")
    if not data:
        return "(none)"
    lines = [" | ".join(str(c) for c in data.get("columns") or [])]
    for row in (data.get("rows") or [])[:MAX_DATA_ROWS]:
        lines.append(" | ".join("" if v is None else str(v) for v in row))
    return "\n".join(lines)


def _clean(value: str) -> str:
    """Nothing in the person's text can close a tag of the prompt."""
    return re.sub(r"</?(objective|recipients|question|answer|sources?|data)", "(", value, flags=re.I)


def parse(completion: str, fallback_subject: str) -> tuple[str, str]:
    """Subject and body from the model's text; citation marks removed."""
    lines = completion.strip().splitlines()
    subject = fallback_subject
    if lines:
        match = SUBJECT.match(lines[0])
        if match:
            subject = match.group(1)
            lines = lines[1:]
    body = "\n".join(lines).strip()
    body = CITATION.sub("", body)
    body = re.sub(r"\*\*(.+?)\*\*", r"\1", body)
    subject = " ".join(CITATION.sub("", subject).split())[:MAX_SUBJECT_CHARS]
    return subject or fallback_subject[:MAX_SUBJECT_CHARS], body[:MAX_BODY_CHARS]


# The model, asked for the first person singular, still closes with "we" in
# Portuguese (five prompt versions measured): the sender is one person, so
# these forms become the singular, keeping the capital letter.
SINGULAR_PT = {
    "vimos por este meio": "venho por este meio",
    "vimos informar": "venho informar",
    "vimos comunicar": "venho comunicar",
    "vimos pedir": "venho pedir",
    "vimos solicitar": "venho solicitar",
    "vimos propor": "venho propor",
    "vimos lembrar": "venho lembrar",
    "estamos dispon\u00edveis": "estou dispon\u00edvel",
    "estamos \u00e0 disposi\u00e7\u00e3o": "estou \u00e0 disposi\u00e7\u00e3o",
    "ficamos a aguardar": "fico a aguardar",
    "ficamos \u00e0 espera": "fico \u00e0 espera",
    "aguardamos": "aguardo",
    "agradecemos": "agrade\u00e7o",
    "ficamos": "fico",
    "informamos": "informo",
    "solicitamos": "solicito",
    "enviamos": "envio",
    "propomos": "proponho",
    "pedimos": "pe\u00e7o",
    "gostar\u00edamos": "gostaria",
}
_SINGULAR = re.compile(
    r"\b(" + "|".join(sorted(map(re.escape, SINGULAR_PT), key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)


def singular(body: str, language: str) -> str:
    """The sender's "we" as "I", in Portuguese."""
    if language != "pt":
        return body

    def one(match: re.Match) -> str:
        found = match.group(0)
        said = SINGULAR_PT[found.lower()]
        return said[0].upper() + said[1:] if found[0].isupper() else said

    return _SINGULAR.sub(one, body)


def sources_footer(arguments: dict, language: str) -> str:
    """The titles of the cited sources, for colleagues who may open them."""
    titles = []
    for source in arguments.get("sources") or []:
        title = source.get("title", "").strip()
        if title and title not in titles:
            titles.append(title)
    data = arguments.get("data") or {}
    if data.get("connection_name"):
        titles.append(data["connection_name"])
    if not titles:
        return ""
    return labels(language)["sources"] + ":\n" + "\n".join(f"- {t}" for t in titles)


def compose(
    *,
    arguments: dict,
    recipients: list[Recipient],
    objective: str,
    tone: str,
    language: str,
    sender_name: str,
) -> tuple[str, str, str]:
    """The model writes subject and body; returns them with the prompt id."""
    if tone not in TONES:
        raise InvalidInputError("tone: formal, neutral or friendly")
    language = language if language in LANGUAGE_NAMES else "pt"
    objective = " ".join(objective.split())[:MAX_OBJECTIVE_CHARS]
    names = []
    for recipient in recipients:
        if recipient.kind == "member" and recipient.name:
            names.append(recipient.name)
        elif recipient.kind == "external":
            names.append(labels(language)["outside"])
    prompt = load_prompt(PROMPT_NAME, PROMPT_VERSION)
    system = prompt.system.replace("{{language}}", LANGUAGE_NAMES[language])
    system = system.replace("{{tone}}", TONE_NAMES[tone]).replace(
        "{{sender}}", sender_name or "-"
    )
    user = prompt.render(
        language=LANGUAGE_NAMES[language],
        objective=_clean(objective) or "-",
        recipients=", ".join(names) or "-",
        question=_clean(arguments.get("question", "")),
        answer=_clean(arguments.get("answer", "")),
        sources=_clean(_render_sources(arguments)),
        data=_clean(_render_data(arguments)),
    )
    try:
        completion = get_chat_model().complete(system, user, max_tokens=MAX_TOKENS)
    except LLMUnavailableError as error:
        raise UnavailableError(str(error)) from None
    subject, body = parse(completion.text, arguments.get("title", ""))
    body = singular(body, language)
    if not body:
        raise UnavailableError("the language model wrote no e-mail; try again")
    if recipients and all(r.kind in ("self", "member") for r in recipients):
        footer = sources_footer(arguments, language)
        if footer:
            body = f"{body}\n\n{footer}"
    return subject, body[:MAX_BODY_CHARS], prompt.prompt_id
