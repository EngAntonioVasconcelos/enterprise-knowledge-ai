# Enterprise Knowledge AI

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-4169E1?logo=postgresql&logoColor=white)
![Mistral](https://img.shields.io/badge/LLM-Mistral%20(EU)-FA520F)
![Docker](https://img.shields.io/badge/Docker%20Compose-2496ED?logo=docker&logoColor=white)
![Tests](https://img.shields.io/badge/tests-860%20backend%20%C2%B7%20184%20frontend-0b5f58)

A multi-tenant assistant that answers questions from a company's **documents and databases**, shows the **exact passage or rows** behind every answer, says **"I don't know"** instead of guessing, and **acts only with the person's approval**: it saves reports, schedules questions and writes e-mails with context.

Built end to end by **Ant&oacute;nio Vasconcelos**, AI Engineer and Software Engineer: retrieval, generation, evaluation, agents, data access, security, web app and production.

| 0.91 | 0 | 9/9 | 8/8 | ~1.8 s |
|:---:|:---:|:---:|:---:|:---:|
| Recall@5 (hybrid + reranker, 400 distractors) | permission leaks in every evaluation | database questions, 0 wrong | agent e-mails, 2 prompt injections ignored | per answer in production |

---

## What a person can do

| | |
|---|---|
| **Ask in plain language** | In Portuguese, English or French, even about a document written in another language |
| **Check every answer** | Each sentence cites its source; the passage or the database rows open next to the answer |
| **Trust the refusals** | If the sources a person may read do not answer, the assistant says so |
| **See only what they may open** | Google Drive files keep their Drive permissions; nobody finds what they cannot open |
| **Ask the database** | "Quantas faturas est&atilde;o pendentes por regi&atilde;o?" becomes a read-only SQL query, shown with its rows |
| **Let the agent act, after a click** | Save a checked answer as a private report, repeat a question every week, or have the agent write an e-mail for a purpose ("set up a meeting on Thursday about these figures") |
| **Find the gaps** | Admins see which questions went unanswered, without seeing who asked |

---

## AI Engineering

### How an answer is made

```mermaid
flowchart LR
  Q[Question] --> R{Route}
  R -->|documents| H[Hybrid search<br/>full text + pgvector<br/>under row-level security]
  H --> RR[Cross-encoder<br/>reranker]
  RR --> G[LLM answer<br/>with citations]
  R -->|database| SQL[LLM writes one SQL query<br/>from the catalog]
  SQL --> GW[Data gateway<br/>read-only, limits]
  GW --> GD[LLM answer<br/>cited as D1]
  G --> C{Checks}
  GD --> C
  C -->|every number in the sources,<br/>citations valid, relevant| A[Answer + evidence]
  C -->|otherwise| N[I don't know]
```

| Stage | Choice | Why |
|---|---|---|
| Embeddings | `intfloat/multilingual-e5-base`, local (fastembed), pgvector | Multilingual, runs on a CPU server, data never leaves |
| Retrieval | PostgreSQL full text + vectors, weighted fusion; exact codes count double, near-duplicates move down | Codes and names need exact matching, meaning needs vectors |
| Reranking | `BAAI/bge-reranker-v2-m3` (INT8 cross-encoder) | Recall@5 from 0.81 to 0.91 |
| Generation | OpenAI-compatible client: Mistral `mistral-small-latest` (EU, no training on data) in production, Ollama locally | Measured: 62/64 at 1.8 s against 57/64 at 60 s for a local model |
| Grounding | Every number must be in the cited sources or rows; a second model call checks the answer responds to the question | An answer that cannot be checked is not shown |
| Text-to-SQL | One query from the catalog and its comments, run in a read-only transaction through an internal gateway that alone holds the credentials | The model can read, never change, and never sees a password |
| Prompts | Versioned files (`answer_v4`, `data_answer_v6`, `email_compose_v5`...), chosen by setting, each version measured before it ships | A wording change is a code change: reviewed, measured, reversible |

### Evaluation drives every change

| Set | Result |
|---|---|
| Retrieval, 17 documents + 400 distractors | Recall@5 **0.91** (0.81 without the reranker) |
| Answers, main set | **62/64** correct, 0 invented, 0 permission leaks |
| Answers, held-out set (never used for tuning) | **30/31**; all 9 unanswerable or forbidden questions refused |
| Database questions | **9/9**, 0 wrong answers shown |
| Agent e-mails (8 cases, 2 with instructions hidden in sources) | **8/8**: numbers, language, greetings, no injected recipient or link |

The e-mail prompt went through five measured versions in one day. Each line is what reading the outputs, not only the scores, revealed:

| Version | Score | Found and fixed |
|---|---|---|
| v1 | 8/8 | A euro sign added to values without a currency, an "attachment" that did not exist, "we" for a single sender |
| v2 | 6/8 | Examples in Portuguese made a French e-mail come out in Portuguese |
| v3 | 8/8 | A greeting that guessed a gender ("Exmo. Senhor Rita") |
| v4 | 5/8 | "You have 25 days" turned into "I have 25 days": an error of meaning |
| v5 + code | **8/8** | The last style slip fixed in code, not with a sixth prompt |

Details: [`evaluation.md`](docs/development/evaluation.md), [`answers.md`](docs/development/answers.md), [`embeddings.md`](docs/development/embeddings.md), [`reranking.md`](docs/development/reranking.md), [`data-gateway.md`](docs/development/data-gateway.md).

### An agent that acts, with a person in charge

The model reads text other people wrote, which may carry instructions. So the agent **only proposes**; the person sees exactly what will happen and decides ([ADR-009](docs/architecture/ADR-009-agent-actions.md)).

```mermaid
sequenceDiagram
  actor P as Person
  participant A as Assistant
  participant DB as PostgreSQL
  P->>A: Question
  A->>DB: Checked answer + proposal (private to P)
  A-->>P: Preview: "Save as a private report" / "Write e-mail"
  P->>A: Edits the draft, chooses recipients, confirms
  A->>DB: proposed -> confirmed (once, before it expires)
  DB-->>A: Only allowed recipients, only for this action
  A-->>P: Done. The audit keeps the kind and domains, never the content
```

| Action | Guard |
|---|---|
| Save a report | Private to its author; never becomes a source of answers |
| Schedule a question | Runs as its owner, one task at a time; stops when the owner leaves |
| Write an e-mail | Recipients come only from the person; colleagues who may not open a source are refused; outside domains need an admin's list and an explicit yes; numbers not in the sources are flagged |
| Any action | Runs once (the database allows one change from proposed to confirmed); tested with a model that obeys injected instructions ([threat model](docs/architecture/agent-threat-model.md)) |

---

## Software Engineering

### Architecture

```mermaid
flowchart LR
  B[Browser] --> W[Next.js web app<br/>CSP with nonce]
  W --> API[FastAPI API]
  API --> P[(PostgreSQL 16 + pgvector<br/>row-level security)]
  API --> L[LLM: Mistral / Ollama]
  API --> G[Data gateway]
  G --> C[(Customer PostgreSQL<br/>read-only)]
  K[Worker: sync, indexing, outbox] --> P
  K --> D[Google Drive]
  S[Scheduler: tasks] --> P
  W -. sign in .-> O[Auth0]
```

### Security in layers

```mermaid
flowchart LR
  A[Auth0 sign-in, invitation only] --> B[API: role checks, per-person question limits]
  B --> C[PostgreSQL row-level security:<br/>organization, role, document permissions]
  C --> D[Separate database logins:<br/>API, worker, scheduler, gateway]
  D --> E[Credentials encrypted; only the worker<br/>and the gateway can decrypt]
```

| Decision | Record |
|---|---|
| Multi-tenancy enforced by the database, so an application bug cannot leak another organization's data | [ADR-005](docs/architecture/ADR-005-rls-trust-model.md) |
| Connection credentials sealed; the API cannot decrypt them | [ADR-007](docs/architecture/ADR-007-connection-credentials.md) |
| Documents versioned, with retention rules | [ADR-003](docs/architecture/ADR-003-document-versioning-and-retention.md) |
| Spreadsheets and databases as tables, not text | [ADR-008](docs/architecture/ADR-008-tabular-data.md) |
| Agent actions: propose, confirm, run once | [ADR-009](docs/architecture/ADR-009-agent-actions.md) |

### Quality and delivery

- **About 860 backend tests**, many against a real PostgreSQL: row-level security, permissions, red-team agent tests. **184 frontend tests** (Vitest, Testing Library).
- Every change passes lint, type checks, the whole test suite, the migrations and a check that models and database agree, before it is committed.
- Migrations are reversible and tested down and up.
- **In production** on Oracle Cloud (Frankfurt): Docker Compose behind Caddy (HTTPS, security headers, Content Security Policy), daily backups with a tested restore, uptime and backup monitoring, a privacy notice in three languages. See [`deployment.md`](docs/deployment.md).

### Stack

| Layer | Technologies |
|---|---|
| AI | Mistral, Ollama, fastembed (multilingual-e5, bge-reranker), pgvector |
| Backend | Python 3.12, FastAPI, SQLAlchemy, Alembic, pytest |
| Data | PostgreSQL 16, row-level security, SECURITY DEFINER functions |
| Frontend | Next.js 16, React, TypeScript, Tailwind CSS, Vitest |
| Platform | Docker Compose, Caddy, Auth0, Oracle Cloud, Checkly |

---

## Repository

| Folder | What is in it |
|---|---|
| `backend/` | API, worker, scheduler, data gateway, migrations, prompts, evaluation scripts, tests |
| `frontend/` | Next.js web app (PT, EN, FR) |
| `infrastructure/` | Docker Compose for development and production, Caddy, backups |
| `docs/` | Architecture decisions, development guides, deployment |

Local setup: [`docs/development/`](docs/development/), starting with `database-setup.md` and `backend-container.md`.
