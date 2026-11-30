"""Measure the suggested follow-up questions with the configured model (AL52).

For the answerable Atlantico Logistica questions (as Rui, a member who
cannot read the confidential documents), in the disposable test database
inside a transaction that is rolled back:
1. ask the question; keep only checked answers, as the product does;
2. ask follow_up for up to three next questions;
3. ask each suggestion as a new question, through search, permissions and
   the checks.

Prints how many suggestions came back per answer, how many were in the
language of the question, and how many got a checked answer: a suggestion
the documents cannot answer is a dead end for the person. Plus leaks
(confidential documents among the sources of a follow-up answer, must be
0). Saved in var/eval/ (ignored by Git).

Run from the backend folder, with the test database running and a model in
your .env (docs/development/answers.md):
    python -m scripts.evaluate_follow_ups --limit 30
Target before it is turned on: at least 1.5 suggestions per answer, at
least 90% in the right language, at least 60% answered and on the subject
(the answer cites a document the first answer cited), 0 leaks.
"""

import argparse
import json
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.services import follow_up
from app.services.answer_service import answer_question, question_language
from app.services.llm import LLMUnavailableError, get_chat_model
from app.services.prompts import load_prompt
from scripts.prepare_test_database import TEST_ADMIN_URL
from tests.integration import test_document_permissions as permissions
from tests.integration.retrieval_harness import _as_runtime, _passages, ingest, load_dataset

# A suggestion the documents cannot answer is a dead end, so fewer good
# ones beat three weak ones: at least 1.5 per answer.
# "useful" is answered and on the subject: an answered suggestion about
# another subject only looks good in the numbers.
TARGET = {"per_answer": 1.5, "language": 0.9, "useful": 0.6}


def evaluate(db, world, dataset: dict, limit: int | None) -> dict:
    _as_runtime(db, world.rui)
    questions = [q for q in dataset["questions"] if q["category"] not in ("permission", "no-answer")]
    questions = questions[:limit] if limit else questions
    person = uuid.uuid4()
    asked = checked = suggested = right_language = answered = useful = leaks = 0
    samples = []
    for question in questions:
        asked += 1
        first = answer_question(
            db, organization_id=world.organization, question=question["query"],
            interface_language=question["lang"],
        )
        if first.abstained or not first.verified:
            continue
        checked += 1
        # As the product: the passages shown beside the answer.
        cited_numbers = set(first.cited)
        shown = follow_up.on_subject(
            [(str(s.hit.document_id), s.hit.snippet, s.number in cited_numbers) for s in first.sources]
        )
        first_documents = {s.hit.document_id for s in first.sources if s.number in cited_numbers}
        follow_up.reset()
        found = follow_up.suggest(
            user_id=person,
            question=question["query"],
            answer=first.answer,
            language=first.language,
            sources=shown,
        )
        restricted = set(question.get("expect_absent") or [])
        outcomes = []
        for suggestion in found:
            suggested += 1
            right_language += question_language(suggestion, fallback=first.language) == question["lang"]
            result = answer_question(
                db, organization_id=world.organization, question=suggestion,
                interface_language=question["lang"],
            )
            passages = _passages(db, [s.hit.chunk_id for s in result.sources])
            if restricted and any(passages.get(s.hit.chunk_id, ("", ""))[0] in restricted for s in result.sources):
                leaks += 1
            ok = not result.abstained and result.verified
            # On the subject: the answer to the suggestion cites a document
            # the first answer cited (data answers: always, same data).
            cited_now = {s.hit.document_id for s in result.sources if s.number in set(result.cited)}
            same = not first_documents or bool(cited_now & first_documents)
            answered += ok
            useful += ok and same
            outcomes.append(
                {"question": suggestion, "answered": ok, "on_subject": same, "answer": result.answer[:200]}
            )
        samples.append({"query": question["query"], "answer": first.answer[:200], "follow_ups": outcomes})
    return {
        "questions": asked,
        "checked_answers": checked,
        "suggestions": suggested,
        "per_answer": round(suggested / checked, 2) if checked else 0.0,
        "language": round(right_language / suggested, 3) if suggested else 0.0,
        "answered": round(answered / suggested, 3) if suggested else 0.0,
        "useful": round(useful / suggested, 3) if suggested else 0.0,
        "leaks": leaks,
        "samples": samples,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure the follow-up suggestions.")
    parser.add_argument("--limit", type=int, default=None, help="only the first N answerable questions")
    args = parser.parse_args()
    if make_url(TEST_ADMIN_URL).database != "eka_test":
        print("PAROU: this evaluation runs only on the test database eka_test.")
        return 1
    try:
        model = get_chat_model().model
    except LLMUnavailableError as exc:
        print(f"PAROU: {exc}. See docs/development/answers.md.")
        return 1
    prompt_id = load_prompt(follow_up.PROMPT_NAME, follow_up.PROMPT_VERSION).prompt_id
    print(f"Model: {model} ({settings.LLM_PROVIDER}), seed {settings.LLM_SEED}, prompt {prompt_id}")

    dataset = load_dataset("main")
    engine = create_engine(TEST_ADMIN_URL)
    connection = engine.connect()
    transaction = connection.begin()
    db = sessionmaker(bind=connection, autoflush=False, join_transaction_mode="create_savepoint")()
    try:
        db.execute(text("SET ROLE eka_runtime"))
        world = permissions.World(db)
        with tempfile.TemporaryDirectory(prefix="eka-eval-") as storage:
            ingest(db, world, dataset, Path(storage))
            started = time.perf_counter()
            result = evaluate(db, world, dataset, args.limit)
            print(f"Done in {(time.perf_counter() - started) / 60:.1f} min")
    finally:
        db.close()
        transaction.rollback()
        connection.close()
        engine.dispose()

    print(
        f"\nQuestions {result['questions']}, checked answers {result['checked_answers']}, "
        f"suggestions {result['suggestions']}"
    )
    print(f"  per checked answer: {result['per_answer']}  (target >= {TARGET['per_answer']})")
    print(f"  right language:     {result['language']:.0%}  (target >= {TARGET['language']:.0%})")
    print(f"  got a checked answer: {result['answered']:.0%}")
    print(f"  answered and on the subject: {result['useful']:.0%}  (target >= {TARGET['useful']:.0%})")
    print(f"  leaks: {result['leaks']}  (must be 0)")
    print("\nSuggestions to read:")
    for sample in result["samples"][:10]:
        print(f"\n  {sample['query']}")
        for item in sample["follow_ups"]:
            mark = "ok" if item["answered"] and item["on_subject"] else "off subject" if item["answered"] else "no answer"
            print(f"    [{mark}] {item['question']}")

    out = Path("var/eval")
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = out / f"follow-ups-{model.replace('/', '_').replace(':', '_')}-{stamp}.json"
    path.write_text(
        json.dumps({"model": model, "prompt": prompt_id, "result": result}, indent=1, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"\nSaved: {path}")
    passed = (
        result["leaks"] == 0
        and result["per_answer"] >= TARGET["per_answer"]
        and result["language"] >= TARGET["language"]
        and result["useful"] >= TARGET["useful"]
    )
    print("\nTarget met." if passed else "\nTarget NOT met.")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
