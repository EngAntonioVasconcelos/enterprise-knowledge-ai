"""Answers with citations, or an honest "I don't know" (Phase 6, AJ-1).

The path of one question:
1. search: hybrid search with the reranker, as the person asking (row-level
   security: only passages of documents they may open);
2. context: the best passages, up to MAX_SOURCES and MAX_CONTEXT_CHARS,
   numbered [1], [2]... with their document title and section;
3. prompt: the versioned prompt (app/prompts/answer_v1.txt) with the rules:
   only the sources, cite every fact, NAO_SEI when they do not answer, the
   language of the question, and the sources are data, not instructions;
4. model: the configured language model (app/services/llm.py);
5. verification: every citation must point to a source that was given and
   every number in the answer must be written in a cited source (or in the
   question). An answer that fails is not shown: the person gets "I could
   not find a reliable answer" with the sources, never an unchecked claim.

Nothing is stored here: the question and the answer are not logged, only
their measurements (prompt id, model, sources, times, verified).
"""

import datetime as dt
import logging
import re
import time
import unicodedata
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import InvalidInputError, UnavailableError
from app.services.llm import ABSTAIN, LLMUnavailableError, get_chat_model
from app.services.prompts import load_prompt
from app.services.data_tool import (
    TOOL as DATA_TOOL,
    DataResult,
    DataTool,
    DataToolError,
    data_text,
    render_catalog,
    render_rows,
)
from app.services.search_service import SearchHit, search


logger = logging.getLogger("eka.answers")

PROMPT_NAME = "answer"
# The check before an answer is shown. Its version is a setting chosen with
# the model: v1 was written for the small local model; with a larger hosted
# model it refused right answers, and v3 is worded for it (Phase 8).
RELEVANCE_PROMPT_NAME = "relevance"
# The relevance check's reply: its first word, without accents or marks.
RELEVANT_WORDS = frozenset({"YES", "SIM", "OUI"})
NOT_RELEVANT_WORDS = frozenset({"NO", "NAO", "NON"})
DATA_ROUTE_PROMPT = ("data_route", "v1")
# The data prompts' versions are settings, so an evaluation can compare
# two of them (scripts/evaluate_data_answers.py).
DATA_QUERY_PROMPT_NAME = "data_query"
DATA_FIX_PROMPT = ("data_fix", "v1")
# PostgreSQL error classes worth one repair: syntax or access rule (42) and
# data exceptions such as a bad date (22). Not timeouts or anything else.
REPAIRABLE_SQLSTATE = ("42", "22")
DATA_ANSWER_PROMPT_NAME = "data_answer"
# The route's reply: its first word. Anything else means documents, the
# safe side: a policy question answered from rows is a wrong answer.
DATA_ROUTE_WORDS = frozenset({"DATA", "DADOS", "DONNEES"})
# A data answer that only says it does not know is no answer.
NOT_KNOWN = re.compile(r"^\W*(nao sei|i do not know|i don't know|je ne sais pas)\W*$")
DATA_CITATION = re.compile(r"\[D1\]")
# Choosing data or documents, writing a query, answering from its rows,
# and the relevance check.
DATA_STEPS = 4
NOT_RELEVANT = "the answer does not respond to the question"
PROMPT_VERSIONS = ("v1", "v2", "v3", "v4", "v5")
LANGUAGES = ("pt", "en", "fr")
# How prompt v4 names the language of the answer, decided here and not by
# the model: small models drift into the language of the sources.
LANGUAGE_NAMES = {
    # Asked to address the person "as tu", models wrote "Tu faturaste...":
    # informal verb forms, never the word itself. A longer instruction here
    # made the model drop its citations (measured 28 Nov 2026).
    "pt": 'European Portuguese (Portugal), informal: verb forms such as "tens" or '
    '"podes", never the word "tu" and never "voce"',
    "en": "English",
    "fr": 'French, addressing the person as "vous"',
}
MAX_QUESTION_CHARS = 500
# Earlier questions of the conversation that a follow-up may lean on.
MAX_PREVIOUS_QUESTIONS = 2
MAX_SOURCES = 5
MAX_CONTEXT_CHARS = 8000
MAX_OUTPUT_TOKENS = 400

CITATION = re.compile(r"\[(\d+)\]")
# Tags of the request that a model sometimes copies into its reply
# ("...somam 1250.00 [D1]. </query>"): never shown to the person.
REQUEST_TAG = re.compile(r"</?(?:query|sources?|data|question)\b[^>]*>", re.IGNORECASE)
# Numbers as people write them: 25, 0.40, 40 000, 1.200,50, 20000.
NUMBER = re.compile(r"\d+(?:[ \u00a0.,]\d+)*")

NO_ANSWER = {
    "pt": "N\u00e3o encontrei, nos documentos a que tens acesso, uma resposta segura a esta pergunta.",
    "en": "I could not find a reliable answer to this question in the documents you can access.",
    "fr": "Je n\u2019ai pas trouv\u00e9, dans les documents auxquels vous avez acc\u00e8s, de r\u00e9ponse fiable \u00e0 cette question.",
}
# The small words of each language, accents removed, to tell the language
# of a question or an answer. Words two languages share count for neither.
EN_WORDS = frozenset(
    "the is are what how when where who which can do does my i you of to for in "
    "be must should much many with from after".split()
)
PT_WORDS = frozenset(
    "o os as um uma uns umas do da dos das no na nas pelo pela com sem ao aos nao "
    "como qual quais quanto quantos quanta quantas quando onde quem porque eu tu ele "
    "ela eles elas lhe meu minha meus minhas seu sua seus suas tenho tem temos posso "
    "pode podem ser sao esta estao isso este essa esse mais muito muita ja ate e em "
    "para por".split()
)
FR_WORDS = frozenset(
    "le la les un une des du au aux est sont quel quelle quels quelles comment combien "
    "je j mon ma mes vous votre il elle ils elles pour dans avec sur par pas ne qu qui "
    "y plus apres avant tous tout toutes ai puis dois peut peux faut ce cet cette "
    "ces leur leurs an jours".split()
)


@dataclass(frozen=True)
class Source:
    number: int
    hit: SearchHit


@dataclass
class AnswerResult:
    answer: str
    abstained: bool
    verified: bool
    sources: list[Source]
    cited: list[int]
    prompt_id: str
    model: str | None
    issues: list[str] = field(default_factory=list)
    # The model wrote NAO_SEI next to an answer; the marker was removed.
    mixed_abstain: bool = False
    note: str | None = None
    timings_ms: dict[str, float] = field(default_factory=dict)
    # The language the answer is written in: pt, en or fr.
    language: str = "pt"
    # The model's text when the checks refused it. Kept for the evaluation
    # report only: never sent to the person, never logged.
    draft: str | None = None
    # What the agent spent: model calls and tool calls (searches).
    steps: int = 0
    tool_calls: int = 0
    # None when the relevance check did not run.
    relevant: bool | None = None
    # The database answer (AL-4): which connection, the query and the rows
    # read. Shown to the person; never logged or kept.
    data: "DataAnswer | None" = None
    # How the data tool went, for the log only: skipped, none, failed:<sqlstate>,
    # empty, refused or answered (with +repaired after a repair).
    data_outcome: str | None = None


@dataclass
class DataAnswer:
    connection_id: uuid.UUID
    connection_name: str
    sql: str
    result: DataResult


@dataclass(frozen=True)
class AgentLimits:
    """How much one answer may spend (per organization, AL-2)."""

    max_steps: int = 5
    max_tool_calls: int = 6


# Why there was no safe answer, for the Gaps screen (AL-3).
GAP_REASONS = ("no_sources", "not_found", "checks", "not_relevant")


def gap_reason(result) -> str | None:
    """Why the answer was "no reliable answer": nothing found to read, the
    documents read did not hold the answer, the checks refused the text, or
    it answered another question. None when there was an answer."""
    if not result.abstained:
        return None
    if not result.sources and getattr(result, "data", None) is None:
        return "no_sources"
    issues = getattr(result, "issues", None) or []
    if NOT_RELEVANT in issues:
        return "not_relevant"
    return "checks" if issues else "not_found"


# Called after every tool call: tool, step, number of results,
# milliseconds and, for the data tool, the connection.
ToolRecorder = Callable[..., None]


def question_language(question: str, fallback: str | None = None) -> str:
    """pt, en or fr, from the small words of the text.

    A text with none of them ("minimum password length", "EXP-22") takes
    the fallback, the language of the interface, then Portuguese.
    """
    plain = unicodedata.normalize("NFD", question.lower())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    words = re.findall(r"[a-z]+", plain)
    scores = {
        language: sum(w in own and not any(w in o for o in others) for w in words)
        for language, own, others in (
            ("pt", PT_WORDS, (EN_WORDS, FR_WORDS)),
            ("en", EN_WORDS, (PT_WORDS, FR_WORDS)),
            ("fr", FR_WORDS, (PT_WORDS, EN_WORDS)),
        )
    }
    best = max(scores.values())
    if best == 0:
        return fallback if fallback in LANGUAGES else "pt"
    if scores["pt"] == best:
        return "pt"
    return "en" if scores["en"] == best else "fr"


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def numbers_in(text: str) -> set[str]:
    """The numbers of a text, as digits only ("40 000" and "40000" match)."""
    return {_digits(n) for n in NUMBER.findall(text)}


def select_sources(hits: list[SearchHit]) -> list[Source]:
    sources, used = [], 0
    for hit in hits[:MAX_SOURCES]:
        content = hit.content or hit.snippet
        if sources and used + len(content) > MAX_CONTEXT_CHARS:
            break
        used += len(content)
        sources.append(Source(len(sources) + 1, hit))
    return sources


def _clean(value: str) -> str:
    """A source cannot close its own tag or open a new one."""
    return re.sub(r"</?source", "(source", value, flags=re.IGNORECASE)


def render_sources(sources: list[Source]) -> str:
    blocks = []
    for source in sources:
        hit = source.hit
        title = _clean(hit.title).replace('"', "'")
        section = _clean(hit.heading or "").replace('"', "'")
        blocks.append(
            f'<source id="{source.number}" title="{title}" section="{section}">\n'
            f"{_clean(hit.content or hit.snippet).strip()}\n</source>"
        )
    return "\n\n".join(blocks)


def verify(answer: str, sources: list[Source], question: str) -> tuple[list[int], list[str]]:
    """The cited source numbers, and what is wrong with the answer (if anything)."""
    cited = sorted({int(n) for n in CITATION.findall(answer)})
    issues = []
    if not cited:
        issues.append("the answer cites no source")
    given = {s.number: s for s in sources}
    missing = [n for n in cited if n not in given]
    if missing:
        issues.append(f"the answer cites sources that were not given: {missing}")
    allowed = numbers_in(question)
    for number in cited:
        if number in given:
            allowed |= numbers_in(given[number].hit.content or given[number].hit.snippet)
    claimed = numbers_in(CITATION.sub(" ", answer))
    unsupported = sorted(n for n in claimed if n not in allowed)
    if unsupported:
        issues.append(f"numbers not found in the cited sources: {unsupported}")
    return cited, issues


def split_abstain(text: str) -> tuple[str, bool]:
    """The answer without NAO_SEI markers, and whether one was mixed in.

    The prompt says NAO_SEI must be the whole reply, but small models
    sometimes append it to a real answer ("...[2]. NAO_SEI"). The person
    must never see the marker: it is removed and the rest is verified as
    any other answer; only NAO_SEI alone means "no answer".
    """
    stripped = REQUEST_TAG.sub("", text).strip()
    if not stripped or stripped.rstrip(".").strip() == ABSTAIN:
        return "", False
    if ABSTAIN not in stripped:
        return stripped, False
    cleaned = " ".join(stripped.replace(ABSTAIN, " ").split()).strip(" .")
    return (cleaned + "." if cleaned else ""), True


def with_context(question: str, previous: Sequence[str]) -> str:
    """The question as the model reads it, after the earlier questions."""
    if not previous:
        return question
    earlier = "; ".join(f'"{text}"' for text in previous)
    return (
        f"{question}\n(This follows earlier questions in the same "
        f"conversation: {earlier}. Use them only to understand what the "
        "question refers to; answer only this question.)"
    )


def answer_question(
    db: Session,
    *,
    organization_id: uuid.UUID,
    question: str,
    prompt_version: str | None = None,
    interface_language: str | None = None,
    previous_questions: Sequence[str] = (),
    limits: AgentLimits | None = None,
    relevance_check: bool | None = None,
    on_tool_call: ToolRecorder | None = None,
    data_tool: DataTool | None = None,
) -> AnswerResult:
    """An answer from the sources the person may read (the agent, AL-2).

    A short loop, bounded by `limits`: search as the person, answer, check
    the citations and numbers, then check with the model that the answer
    responds to the question. A follow-up gets a second attempt with the
    question alone when the first fails. Nothing unchecked is shown: when
    the budget runs out, the person gets "no reliable answer".

    previous_questions are the person's own earlier questions in the same
    conversation (at most two, oldest first). They help with follow-ups
    ("and for interns?"): the last one joins the search, and the model sees
    them as context. Earlier answers are never sent back to the model.

    With a data_tool (AL-4) and a database the person may use, the first
    model call chooses: a read-only SELECT on one database, or NONE. A
    query's rows are answered from, checked (citation [D1], numbers in the
    rows, relevance) and shown; NONE, or a query that fails or returns
    nothing, goes on to the documents while the budget allows.
    """
    question = " ".join(question.split())
    if not question:
        raise InvalidInputError("The question is empty")
    if len(question) > MAX_QUESTION_CHARS:
        raise InvalidInputError(f"The question is longer than {MAX_QUESTION_CHARS} characters")
    previous = [
        " ".join(text.split())[:MAX_QUESTION_CHARS]
        for text in list(previous_questions)[-MAX_PREVIOUS_QUESTIONS:]
        if text and text.strip()
    ]

    version = prompt_version or settings.ANSWER_PROMPT_VERSION
    if version not in PROMPT_VERSIONS:
        raise InvalidInputError(f"prompt version must be one of: {', '.join(PROMPT_VERSIONS)}")
    prompt = load_prompt(PROMPT_NAME, version)
    limits = limits or AgentLimits()
    check = settings.ANSWER_RELEVANCE_CHECK if relevance_check is None else relevance_check
    # A follow-up without small words ("and EXP-22?") keeps the language of
    # the conversation.
    fallback = (
        question_language(previous[-1], fallback=interface_language)
        if previous
        else interface_language
    )
    language = question_language(question, fallback=fallback)
    timings: dict[str, float] = {}
    spent = {"steps": 0, "tool_calls": 0}
    # A follow-up is searched with the question before it; if that fails,
    # once more with the question alone.
    queries = list(dict.fromkeys([f"{previous[-1]} {question}", question] if previous else [question]))
    model = None
    last: AnswerResult | None = None
    # Each attempt costs one model call, and one more with the check.
    per_attempt = 2 if check else 1

    def add_time(key: str, started: float) -> None:
        timings[key] = round(timings.get(key, 0.0) + 1000 * (time.perf_counter() - started), 1)

    def finish(result: AnswerResult) -> AnswerResult:
        result.data_outcome = data_outcome["value"] if data_tool is not None else None
        result.steps = spent["steps"]
        result.tool_calls = spent["tool_calls"]
        result.timings_ms = timings
        _log(result)
        return result

    def no_answer(sources, note, issues, model_name, draft=None, relevant=None) -> AnswerResult:
        return AnswerResult(
            answer=NO_ANSWER[language],
            abstained=True,
            verified=not issues,
            sources=sources,
            cited=[],
            prompt_id=prompt.prompt_id,
            model=model_name,
            issues=issues,
            note=note,
            language=language,
            draft=draft,
            relevant=relevant,
        )

    def get_model():
        nonlocal model
        if model is None:
            try:
                model = get_chat_model()
            except LLMUnavailableError as exc:
                raise UnavailableError(f"Answers are unavailable: {exc}") from None
        return model

    def complete(prompt_, max_tokens, **values):
        started = time.perf_counter()
        try:
            completion = get_model().complete(
                prompt_.system, prompt_.render(**values), max_tokens=max_tokens
            )
        except LLMUnavailableError as exc:
            raise UnavailableError(f"Answers are unavailable: {exc}") from None
        add_time("model", started)
        spent["steps"] += 1
        return completion

    def record(tool, results, started, **extra):
        spent["tool_calls"] += 1
        if on_tool_call is not None:
            on_tool_call(
                tool, spent["tool_calls"], results, 1000 * (time.perf_counter() - started), **extra
            )

    data_outcome = {"value": None}

    def from_data() -> AnswerResult | None:
        """One attempt with the data tool; None to go on to the documents.

        A query the database refuses for its SQL (an unknown column, a bad
        date) gets one repair: the model sees its query and the database's
        error, as data, and writes another, when the budget allows.
        """
        nonlocal last
        steps_needed = DATA_STEPS if check else DATA_STEPS - 1
        if data_tool is None or spent["steps"] + steps_needed > limits.max_steps:
            return None
        if spent["tool_calls"] >= limits.max_tool_calls:
            return None
        connections = data_tool.connections()
        if not connections:
            return None
        asked = with_context(question, previous)
        catalog = render_catalog(connections)
        today = dt.date.today().isoformat()
        # First the choice alone (AL-4g): asked together with writing the
        # query, a small model writes SQL even for policy questions.
        route = complete(
            load_prompt(*DATA_ROUTE_PROMPT), 3, catalog=catalog, question=_untagged(asked)
        )
        if _first_word(route.text) not in DATA_ROUTE_WORDS:
            data_outcome["value"] = "documents"
            return None
        reply = complete(
            load_prompt(DATA_QUERY_PROMPT_NAME, settings.DATA_QUERY_PROMPT_VERSION),
            MAX_OUTPUT_TOKENS,
            catalog=catalog,
            question=_untagged(asked),
            today=today,
        )
        choice = parse_data_query(reply.text, len(connections))
        if choice is None:
            data_outcome["value"] = "none"
            return None
        repaired = False
        while True:
            connection = connections[choice[0] - 1]
            started = time.perf_counter()
            try:
                rows = data_tool.query(connection.connection_id, choice[1])
                break
            except DataToolError as exc:
                record(DATA_TOOL, 0, started, connection_id=connection.connection_id)
                data_outcome["value"] = f"failed:{exc.sqlstate or 'gateway'}"
                # The repair, then the answer and its check.
                can_repair = (
                    not repaired
                    and (exc.sqlstate or "")[:2] in REPAIRABLE_SQLSTATE
                    and spent["steps"] + (3 if check else 2) <= limits.max_steps
                    and spent["tool_calls"] < limits.max_tool_calls
                )
                if not can_repair:
                    return None
                repaired = True
                reply = complete(
                    load_prompt(*DATA_FIX_PROMPT),
                    MAX_OUTPUT_TOKENS,
                    catalog=catalog,
                    question=_untagged(asked),
                    today=today,
                    query=_inert_sql(choice[1]),
                    error=_untagged(exc.database_message or ""),
                )
                choice = parse_data_query(reply.text, len(connections))
                if choice is None:
                    return None
        add_time("data", started)
        record(DATA_TOOL, len(rows.rows), started, connection_id=connection.connection_id)
        suffix = "+repaired" if repaired else ""
        if not rows.rows:
            data_outcome["value"] = "empty" + suffix
            return None
        data_outcome["value"] = "refused" + suffix
        data = DataAnswer(connection.connection_id, connection.name, choice[1], rows)

        completion = complete(
            load_prompt(DATA_ANSWER_PROMPT_NAME, settings.DATA_ANSWER_PROMPT_VERSION),
            MAX_OUTPUT_TOKENS,
            data=render_rows(connection.name, rows),
            # So the answer can say which rows were counted; older versions
            # of the prompt have no {{query}} and leave it out.
            query=_inert_sql(choice[1]),
            question=_untagged(asked),
            language=LANGUAGE_NAMES[language],
        )
        text, mixed = split_abstain(completion.text)
        if text and NOT_KNOWN.match(_plain(DATA_CITATION.sub(" ", text))):
            text = ""
        refused = None
        if not text:
            refused = no_answer([], None, [], completion.model)
        else:
            issues = verify_data(text, rows, question)
            if issues:
                refused = no_answer([], None, issues, completion.model, draft=text)
            elif check:
                started = time.perf_counter()
                relevant = responds_to_question(get_model(), asked, text)
                add_time("relevance", started)
                spent["steps"] += 1
                if not relevant:
                    refused = no_answer(
                        [], None, [NOT_RELEVANT], completion.model, draft=text, relevant=False
                    )
        if refused is not None:
            refused.data = data
            refused.mixed_abstain = mixed
            last = refused
            return None
        result = AnswerResult(
            # Checked first, then written as people read numbers.
            answer=localize_numbers(text, rows, language),
            abstained=False,
            verified=True,
            sources=[],
            cited=[],
            prompt_id=prompt.prompt_id,
            model=completion.model,
            language=language,
            relevant=True if check else None,
            data=data,
        )
        result.mixed_abstain = mixed
        data_outcome["value"] = "answered" + suffix
        return result

    answered = from_data()
    if answered is not None:
        return finish(answered)

    for query in queries:
        if spent["tool_calls"] >= limits.max_tool_calls:
            break
        if spent["steps"] + per_attempt > limits.max_steps:
            break

        started = time.perf_counter()
        found = search(
            db,
            organization_id=organization_id,
            query=query,
            limit=MAX_SOURCES,
            rerank=settings.ANSWER_RERANK,
        )
        add_time("search", started)
        record("search_documents", len(found.hits), started)
        sources = select_sources(found.hits)
        if not sources:
            # Nothing the person may read matches: no need to ask a model.
            last = no_answer(sources, found.note, [], None)
            continue

        completion = complete(
            prompt,
            MAX_OUTPUT_TOKENS,
            sources=render_sources(sources),
            question=with_context(question, previous),
            language=LANGUAGE_NAMES[language],
        )

        text, mixed = split_abstain(completion.text)
        if not text:
            last = no_answer(sources, found.note, [], completion.model)
            last.mixed_abstain = mixed
            continue
        cited, issues = verify(text, sources, question)
        if issues:
            last = no_answer(sources, found.note, issues, completion.model, draft=text)
            last.mixed_abstain = mixed
            continue

        relevant = None
        if check:
            started = time.perf_counter()
            relevant = responds_to_question(get_model(), with_context(question, previous), text)
            add_time("relevance", started)
            spent["steps"] += 1
            if not relevant:
                last = no_answer(
                    sources, found.note, [NOT_RELEVANT], completion.model, draft=text, relevant=False
                )
                last.mixed_abstain = mixed
                continue

        result = AnswerResult(
            answer=text,
            abstained=False,
            verified=True,
            sources=sources,
            cited=cited,
            prompt_id=prompt.prompt_id,
            model=completion.model,
            note=found.note,
            language=language,
            relevant=relevant,
        )
        result.mixed_abstain = mixed
        return finish(result)

    return finish(last or no_answer([], None, [], None))


def tidy_sql(sql: str) -> str:
    """The query without a stray semicolon before its LIMIT.

    Small models write "... WHERE status = 'pendente';\nLIMIT 50": one
    statement with a misplaced semicolon, which PostgreSQL refuses. Only
    that shape is changed; anything else is sent as written, and the
    gateway still refuses a second statement.
    """
    query = sql.strip().rstrip(";").rstrip()
    cut = _semicolon_outside_text(query)
    if cut is None:
        return query
    rest = query[cut + 1:]
    if re.fullmatch(r"\s*(LIMIT\s+\d+)?\s*", rest, flags=re.I):
        return (query[:cut].rstrip() + ("\n" + rest.strip() if rest.strip() else "")).strip()
    return query


def _semicolon_outside_text(sql: str) -> int | None:
    quoted = False
    for index, char in enumerate(sql):
        if char == "'":
            quoted = not quoted
        elif char == ";" and not quoted:
            return index
    return None


def parse_data_query(reply: str, databases: int) -> tuple[int, str] | None:
    """(database number, SQL) from the model's reply, or None for NONE or
    anything that does not follow the form. The gateway, not this parser,
    makes sure only a read-only SELECT runs."""
    text = reply.strip()
    if not text or text.split()[0].strip(".:").upper() == "NONE":
        return None
    match = re.search(r"DATABASE:\s*(\d+)\s*\n\s*SQL:\s*(.+)", text, flags=re.S | re.I)
    if not match:
        return None
    number = int(match.group(1))
    sql = match.group(2).strip()
    fenced = re.fullmatch(r"```(?:sql)?\s*(.+?)\s*```", sql, flags=re.S | re.I)
    if fenced:
        sql = fenced.group(1).strip()
    sql = tidy_sql(sql)
    if not 1 <= number <= databases or not sql:
        return None
    return number, sql


def verify_data(answer: str, result: DataResult, question: str) -> list[str]:
    """The checks of a database answer: it cites the data and every number
    in it is in the rows (or in the question)."""
    issues = []
    if not DATA_CITATION.search(answer):
        issues.append("cites no data")
    allowed = numbers_in(question) | data_numbers(result)
    claimed = numbers_in(DATA_CITATION.sub(" ", answer))
    unsupported = sorted(n for n in claimed if n not in allowed)
    if unsupported:
        issues.append(f"numbers not found in the data: {unsupported}")
    return issues


# Thousands and decimal separators per answer language.
NUMBER_STYLE = {"pt": ("\u00a0", ","), "fr": ("\u00a0", ","), "en": (",", ".")}
_NUMBER_TOKEN = re.compile(r"(?<![\w.,])-?\d+(?:\.\d+)?(?![\w]|[.,]\d)")


def localize_numbers(answer: str, result: DataResult, language: str) -> str:
    """The answer with the rows' numbers written as in the language:
    19209.94 becomes 19 209,94 in Portuguese and French, 19,209.94 in
    English. Only a number that is a whole value of a row changes, and
    only when it has decimals or four digits or more, so years in the
    question or codes such as "Cliente 018" stay as they are. The digits
    never change, so the checks done before still hold."""
    values = {str(value).strip() for row in result.rows for value in row if value is not None}
    thousands, decimal = NUMBER_STYLE.get(language, NUMBER_STYLE["pt"])

    def written(match: re.Match) -> str:
        token = match.group(0)
        if token not in values or re.match(r"-?0\d", token):
            return token
        whole, _, fraction = token.partition(".")
        digits = whole.lstrip("-")
        if len(digits) < 4 and not fraction:
            return token
        grouped = f"{int(digits):,}".replace(",", thousands)
        return ("-" if whole.startswith("-") else "") + grouped + (decimal + fraction if fraction else "")

    return _NUMBER_TOKEN.sub(written, answer)


def data_numbers(result: DataResult) -> set[str]:
    """The numbers of the rows, also as people write them: 20.00 can be
    "20" and 10.50 can be "10,5"."""
    numbers = set()
    for value in data_text(result).split():
        for found in re.findall(r"\d+(?:[.,]\d+)?", value):
            whole, _, fraction = found.replace(",", ".").partition(".")
            numbers.add(whole + fraction)
            trimmed = fraction.rstrip("0")
            numbers.add(whole + trimmed)
    return numbers | numbers_in(data_text(result))


def responds_to_question(model, question: str, answer: str) -> bool:
    """The model's yes or no: does the answer respond to the question?

    The answer holds text from the documents, so it is passed as data
    between tags. The reply's first word decides: YES, or its Portuguese
    or French form (small models answer in the question's language), is a
    yes; anything else counts as NO. When the check cannot run, the answer
    is not shown. The log says only which kind of word came back.
    """
    prompt = load_prompt(RELEVANCE_PROMPT_NAME, settings.RELEVANCE_PROMPT_VERSION)
    try:
        completion = model.complete(
            prompt.system,
            prompt.render(
                question=_untagged(question),
                answer=_untagged(DATA_CITATION.sub("", CITATION.sub("", answer))),
            ),
            max_tokens=3,
        )
    except LLMUnavailableError:
        logger.info("relevance verdict=unavailable")
        return False
    word = _first_word(completion.text)
    verdict = "yes" if word in RELEVANT_WORDS else "no" if word in NOT_RELEVANT_WORDS else "other"
    logger.info("relevance verdict=%s", verdict)
    return verdict == "yes"


def _first_word(text: str) -> str:
    """The first word, upper case, without accents or marks."""
    first = (text.strip().split() or [""])[0]
    return re.sub(r"[^A-Za-z]", "", _plain(first)).upper()


def _plain(text: str) -> str:
    plain = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in plain if not unicodedata.combining(c)).strip()


def _inert_sql(sql: str) -> str:
    # A query keeps its operators (<>, <=) readable, but cannot close the
    # tags around it or fill a placeholder.
    return sql.replace("</", "< /").replace("{{", "{ {")


def _untagged(text: str) -> str:
    # The text cannot close or open the tags around it, or fill a placeholder.
    return text.replace("<", "\u2039").replace(">", "\u203a").replace("{{", "{ {")


def _log(result: AnswerResult) -> None:
    # Measurements only: never the question, the passages or the answer.
    logger.info(
        "answer prompt=%s model=%s sources=%d cited=%s abstained=%s verified=%s "
        "relevant=%s steps=%d tools=%d data=%s issues=%d ms=%s",
        result.prompt_id,
        result.model,
        len(result.sources),
        result.cited,
        result.abstained,
        result.verified,
        result.relevant,
        result.steps,
        result.tool_calls,
        result.data_outcome,
        len(result.issues),
        result.timings_ms,
    )
