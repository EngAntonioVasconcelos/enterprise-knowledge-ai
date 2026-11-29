from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    DATABASE_URL: str
    MIGRATION_DATABASE_URL: str | None = None

    CORS_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    OIDC_ISSUER: str | None = None
    OIDC_AUDIENCE: str | None = None
    OIDC_JWKS_URL: str | None = None
    OIDC_JWKS_TIMEOUT_SECONDS: float = 5.0
    # Clocks drift (the Docker VM after the computer sleeps, servers): a
    # token issued a few seconds "in the future" is still accepted.
    OIDC_CLOCK_SKEW_SECONDS: int = 60
    # Prefix of the custom claims that carry email, email_verified and
    # name in the access token (an Auth0 Action adds them). Empty means
    # the standard claim names.
    OIDC_CLAIMS_NAMESPACE: str | None = None

    # Invitation e-mails (docs/development/email-outbox.md).
    FRONTEND_BASE_URL: str = "http://localhost:3000"
    EMAIL_SENDER: str = "console"
    EMAIL_FROM: str = "Enterprise Knowledge AI <no-reply@localhost>"
    # Login of the outbox dispatcher; it must hold the eka_mailer role.
    MAILER_DATABASE_URL: str | None = None

    # Login of the background worker; it must hold the eka_worker role
    # (docs/development/background-jobs.md).
    WORKER_DATABASE_URL: str | None = None

    # Connection credentials (ADR-007). The API needs only the public
    # key; the private key belongs to the worker.
    CREDENTIALS_MASTER_PUBLIC_KEY: str | None = None
    CREDENTIALS_MASTER_PRIVATE_KEY: str | None = None

    # Object storage for document snapshots (ADR-004, docs/development/
    # sync.md). "local" is for development; S3 comes with hosting.
    STORAGE_BACKEND: str = "local"
    LOCAL_STORAGE_PATH: str = "var/storage"

    # Google Drive (docs/development/google-drive.md). The OAuth client
    # is the platform's own; each connection's authorization is sealed
    # in the credential store (ADR-007). The API and the worker both
    # need the client id and secret.
    GOOGLE_OAUTH_CLIENT_ID: str | None = None
    GOOGLE_OAUTH_CLIENT_SECRET: str | None = None
    # Where Google sends the browser back; empty means
    # FRONTEND_BASE_URL + /connections/google/callback.
    GOOGLE_OAUTH_REDIRECT_URI: str | None = None
    GOOGLE_DRIVE_SCOPE: str = (
        "https://www.googleapis.com/auth/drive.readonly"
    )
    # Signs the OAuth state: a long random value, API only.
    OAUTH_STATE_SECRET: str | None = None

    # Database connectors (docs/development/postgresql-connector.md).
    # Private and local addresses are refused unless this is true;
    # development only.
    DATABASE_CONNECTOR_ALLOW_PRIVATE_HOSTS: bool = False
    # Production exception for the demo's own sales database: these exact
    # host names may resolve to a private address (and use sslmode
    # disable, the traffic staying on the server's internal network). The
    # platform's own database hosts are never accepted here.
    DATABASE_CONNECTOR_ALLOWED_INTERNAL_HOSTS: list[str] = []

    # Embeddings (docs/development/embeddings.md): fastembed runs
    # intfloat/multilingual-e5-small locally; hashing is for tests;
    # none turns search by meaning off.
    EMBEDDING_PROVIDER: str = "fastembed"
    EMBEDDING_CACHE_DIR: str = "var/models"
    # One of the multilingual e5 models (embeddings.E5_MODELS). Changing it
    # means computing new vectors (scripts/reembed_dev_documents.py in
    # development). e5-base since AJ-2b (measured on 20 Nov 2026).
    EMBEDDING_MODEL: str = "intfloat/multilingual-e5-base"

    # Reranking (docs/development/reranking.md): fastembed runs
    # BAAI/bge-reranker-v2-m3 (INT8) locally, in EMBEDDING_CACHE_DIR;
    # overlap is for tests; none turns it off.
    RERANK_PROVIDER: str = "fastembed"
    # How many of the first results it reads, and how many characters of
    # each (0 = the whole passage). Measured in AI-2b: 10 x 600 is the
    # only setting within 1.5 s on a laptop CPU. Off unless rerank=true.
    RERANK_CANDIDATES: int = 10
    RERANK_MAX_CHARS: int = 600

    # Answers (docs/development/answers.md). LLM_PROVIDER:
    # openai_compatible (hosted or local, e.g. Ollama), extractive (tests)
    # or none. LLM_API_KEY is a secret: only in .env, never in Git.
    LLM_PROVIDER: str = "none"
    LLM_BASE_URL: str | None = None
    LLM_MODEL: str | None = None
    LLM_API_KEY: str | None = None
    LLM_TIMEOUT_SECONDS: float = 120.0
    # The answer step reorders the first results with the reranker (AI-2c).
    ANSWER_RERANK: bool = True
    # Before an answer is shown, the model checks that it responds to the
    # question (AL-2): one more model call per answer.
    ANSWER_RELEVANCE_CHECK: bool = True
    # Questions one person may ask (0 turns a limit off), so nobody uses up
    # the model for everyone (Phase 10b).
    QUESTIONS_PER_HOUR: int = 20
    QUESTIONS_PER_DAY: int = 100
    # Actions the agent proposes and a person confirms (ADR-009): off
    # switch, how many one person may run a day, how long a proposal waits.
    AGENT_ACTIONS_ENABLED: bool = True
    AGENT_ACTIONS_PER_DAY: int = 20
    AGENT_ACTION_MINUTES: int = 60
    # Scheduled tasks (ADR-009, Phase 2b): enabled tasks per person, at
    # most five (the database refuses a sixth).
    AGENT_TASKS_PER_PERSON: int = 5
    # E-mail a checked answer to oneself (ADR-009, Phase 2c). Off in
    # production until an e-mail provider and a domain are set up.
    AGENT_EMAIL_ENABLED: bool = True
    # Phase 2d: people chosen by the person, at most this many per e-mail.
    AGENT_EMAIL_MAX_RECIPIENTS: int = 3
    # EMAIL_SENDER=smtp: any SMTP provider (Brevo, Scaleway TEM...).
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_STARTTLS: bool = True
    # The check's prompt, chosen with the model: v1 for the small local
    # model, v3 for a larger hosted one (Phase 8).
    RELEVANCE_PROMPT_VERSION: str = "v1"
    # The data gateway (AL-4): the internal service that runs the agent's
    # read-only queries on customer databases. Empty URL = no data tool.
    # DATA_GATEWAY_TOKEN is a secret: only in .env, never in Git.
    DATA_GATEWAY_URL: str | None = None
    DATA_GATEWAY_TOKEN: str | None = None
    DATA_QUERY_MAX_ROWS: int = 50
    DATA_QUERY_TIMEOUT_MS: int = 5000
    # Fixed seed sent to the model, so the same question gives the same
    # answer on a CPU (empty = do not send one).
    LLM_SEED: int | None = 0
    # The request field that carries the seed: "seed" (OpenAI, Ollama) or
    # "random_seed" (Mistral's API).
    LLM_SEED_FIELD: str = "seed"
    # The answer prompt in use (app/prompts/answer_<version>.txt); a new
    # version becomes the default only after it wins the evaluation
    # (v3 since 20 Nov 2026: 50 of 54 correct, 0 wrong, 0 leaks).
    ANSWER_PROMPT_VERSION: str = "v3"
    # The data tool's prompts (docs/development/data-gateway.md); v3 and v4
    # use the meanings written in the catalog and say which rows a total
    # counted (AL23). Measured with scripts/evaluate_data_answers.py.
    DATA_QUERY_PROMPT_VERSION: str = "v3"
    DATA_ANSWER_PROMPT_VERSION: str = "v6"

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
