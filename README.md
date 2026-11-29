# Enterprise Knowledge AI

A multi-tenant assistant that answers questions from a company's documents and databases, and shows the exact passage or the exact rows each answer comes from. When the sources do not answer, it says so instead of guessing.

Built end to end by Ant&oacute;nio Vasconcelos (AI Engineer): retrieval, answer generation, evaluation, data access, security and production deployment.

## What it does

- **Answers with citations.** Answers cite the passages they come from, and each passage opens next to the answer.
- **Refuses when it should.** If the documents a person may read do not hold the answer, the assistant says it does not know.
- **Respects permissions.** Each person only finds what they may open, including Google Drive files, which keep their Drive permissions.
- **Answers from databases.** Questions about numbers become a read-only SQL query on a connected PostgreSQL database; the answer shows the query and the rows read.
- **Shows the gaps.** Administrators see which questions went unanswered, so they know which documents are missing, without seeing who asked.
- **Works in Portuguese, English and French**, including a question in one language about a document in another.
- **Acts, with your approval.** It offers to keep a checked answer as a private report, or to ask the same question again every day or every week; nothing happens until you confirm, and a bell tells you when a scheduled run is ready.

## AI engineering

| Stage | How it works |
|---|---|
| Ingestion | PDF, Word and text files are parsed, split into passages and versioned; spreadsheets are loaded as tables; Google Drive is synced incrementally by a background worker |
| Embeddings | `intfloat/multilingual-e5-base`, run locally (fastembed), stored in PostgreSQL with pgvector |
| Retrieval | Hybrid search: PostgreSQL full text and vector search, merged by a weighted fusion that counts exact codes double and moves near-duplicate passages down |
| Reranking | `BAAI/bge-reranker-v2-m3` (INT8 cross-encoder), local, on the first candidates |
| Generation | An OpenAI-compatible client; production uses Mistral (`mistral-small-latest`, EU, no training on data), local development uses Ollama |
| Grounding | A second check asks whether the answer actually gives what was asked; prompts are versioned files chosen by setting, so a change can be measured and rolled back |
| Text-to-SQL | The model writes one query from the database catalog and its comments; it runs read-only, with row and time limits, through an internal gateway that alone holds the credentials |

## An agent that acts, with a person in charge

Answering is reading; acting changes something, and the model reads text other people wrote, which may carry instructions. So the agent only proposes and the person decides ([ADR-009](docs/architecture/ADR-009-agent-actions.md)).

| Rule | How it is enforced |
|---|---|
| A closed list of actions, with arguments checked by code | Only `save_report` today; anything else the model writes is dropped |
| Nothing runs without the person's click | A proposal holds a preview of exactly what will happen; only its author sees and confirms it (row-level security) |
| Each action runs once | The database allows one change from proposed to confirmed, before the proposal expires |
| A report never becomes a source | Saved reports stay private to their author and search leaves them out, so answers cite the original documents |
| Scheduled questions run as their owner | A separate scheduler acts only as the owner of a task the database hands out, one at a time, and stops tasks of people who left |
| Alerts never carry content | They say what happened and link to it; the answer opens with the person's permissions at that moment |

Tested against a model that obeys injected instructions, and with database tests that try to confirm, run twice or act for someone else ([threat model](docs/architecture/agent-threat-model.md)).

## Evaluation

Every change to search or prompts is measured on fixed question sets before it ships, including a held-out set never used for tuning.

| Measure | Result |
|---|---|
| Retrieval Recall@5, 17 documents + 400 distractors | 0.91 with the reranker (0.81 hybrid search alone) |
| Answers, main set | 62/64 correct, 0 invented, 0 permission leaks |
| Answers, held-out set | 30/31 correct; all 9 unanswerable or forbidden questions refused |
| Database questions | 7/8 correct, 0 wrong |
| Latency per answer (production) | about 1.8 s |

Choosing the model was a measured decision: a local `gemma` on the CPU server scored 57/64 and 25/31 at about 60 s per answer; Mistral scored 62/64 and 30/31 at about 1.8 s, after the prompts were adjusted and re-measured for it.

Details: [`docs/development/evaluation.md`](docs/development/evaluation.md), [`embeddings.md`](docs/development/embeddings.md), [`reranking.md`](docs/development/reranking.md), [`answers.md`](docs/development/answers.md).

## Architecture

```mermaid
flowchart LR
  B[Browser] --> W[Next.js web app]
  W --> A[FastAPI API]
  A --> P[(PostgreSQL + pgvector, Row-Level Security)]
  A --> L[LLM: Mistral / Ollama]
  A --> G[Data gateway]
  G --> C[(Customer PostgreSQL, read-only)]
  K[Worker] --> P
  S[Scheduler] --> P
  S --> L
  K --> D[Google Drive]
  W -. sign in .-> O[Auth0]
```

- **Multi-tenancy in the database.** Organization data is protected by PostgreSQL Row-Level Security, so one organization's data cannot reach another even if application code has a bug ([ADR-005](docs/architecture/ADR-005-rls-trust-model.md)).
- **Credentials sealed.** Connection credentials are encrypted; the API cannot decrypt them, only the worker and the data gateway can ([ADR-007](docs/architecture/ADR-007-connection-credentials.md)).
- **Threat model** for the model's access to data: [`agent-threat-model.md`](docs/architecture/agent-threat-model.md).

## Stack

Python 3.12, FastAPI, SQLAlchemy, Alembic, PostgreSQL 16, pgvector, fastembed, Next.js 16, React, TypeScript, Tailwind CSS, Auth0, Docker Compose, Caddy, pytest, Vitest.

## In production

Runs on Oracle Cloud (Frankfurt) with Docker Compose behind Caddy (HTTPS, security headers and a Content Security Policy with a nonce per request): daily backups with a tested restore, uptime and backup monitoring (Checkly), per-person question limits, invitation-only access, and a privacy notice in three languages. See [`docs/deployment.md`](docs/deployment.md).

## Quality

About 830 backend tests (including row-level security, permission and agent tests against a real PostgreSQL) and 175 frontend tests run, with lint, type checks and a migration check, before every change is committed.

## Repository

| Folder | What is in it |
|---|---|
| `backend/` | API, worker, scheduler, data gateway, migrations, prompts, evaluation scripts and tests |
| `frontend/` | Next.js web app (PT, EN, FR) |
| `infrastructure/` | Docker Compose for development and production, Caddy, backups |
| `docs/` | Architecture decisions, development guides, deployment |

Local setup: [`docs/development/`](docs/development/) (start with `database-setup.md` and `backend-container.md`).
