# Deployment (Phase 10a): the public demo on one server

One Linux server with Docker runs everything: `infrastructure/prod/`.
The demo runs on an Oracle Cloud Always Free ARM machine in Frankfurt
(2 OCPUs, 12 GB, 100 GB, Ubuntu 24.04); the same files run on any server,
only `.env` changes.

## What runs

| Service | Role | Reachable from |
|---|---|---|
| caddy | HTTPS (Let's Encrypt), redirects HTTP | the internet, ports 80 and 443 |
| frontend | the web app (Next.js, production build) | caddy |
| api | the backend API | frontend |
| worker | reads files, computes vectors | nothing (polls the database) |
| data-gateway | the only process that queries customer databases | api |
| ollama | the local model, kept loaded in memory | api |
| postgres | PostgreSQL 18 with pgvector | the services above |
| migrate | one-off: roles and migrations | run by hand |

No port but 80 and 443 is published. Logs rotate (5 files of 10 MB per
service).

## Logins

| Login | Used by | Can do |
|---|---|---|
| eka_admin | migrate only | everything (owner of the database) |
| eka_runtime | api | what the policies allow, never BYPASSRLS |
| eka_worker_login | worker, data-gateway | only `SET ROLE eka_worker`; nothing before it |
| eka_mailer_login | the e-mail dispatcher (later) | only `SET ROLE eka_mailer` |

`scripts/bootstrap_service_logins.py` creates the two service logins after
the migrations (`NOINHERIT`, membership `WITH INHERIT FALSE, SET TRUE`).
Each service receives only the settings it needs: the API never sees the
master private key, the worker never sees the Auth0 secrets.

## Secrets

`infrastructure/prod/make-env.sh DOMAIN EMAIL` writes `.env` once, on the
server, readable only by its owner: random database passwords, internal
secrets and the master key pair (made by the app's own code). It prints
nothing secret and refuses to run when `.env` exists. The Auth0 values are
typed on the server with `nano .env`. `.env` is never committed, copied or
sent.

## First installation

On the server, in `~/eka` (a clone of the repository):

    cd ~/eka/infrastructure/prod
    sh make-env.sh 92-6-167-96.sslip.io you@example.com
    nano .env                                  # AUTH0_* and OIDC_*
    docker compose up -d postgres ollama
    docker compose run --rm migrate
    docker compose exec ollama ollama pull gemma3:4b
    docker compose up -d --build
    docker compose exec api python -m scripts.try_embeddings --model intfloat/multilingual-e5-base
    docker compose exec api python -m scripts.try_reranker
    docker compose restart api worker

Then open TCP 80 and 443 in the subnet's security list. In Auth0, the
application allows `https://DOMAIN/auth/callback` (callback),
`https://DOMAIN` (logout and web origin).

`sslip.io` turns the address into a name (`92-6-167-96.sslip.io` is
92.6.167.96), so Let's Encrypt can issue a certificate without buying a
domain; the demo started that way. Moving to `eka-assistant.com` (29 Nov
2026) changed only `EKA_DOMAIN`, after adding the new address to Auth0
(callback, logout, web origin) and to the Google OAuth client (redirect
URI and authorized domain), and checking the DNS before the switch.

The API and the worker never download a model while they serve requests
(`local_files_only`), so the two search models are downloaded once into the
`eka_models` volume, which both share. Without them, search falls back to
words only: questions in another language than the document find nothing,
and the vector jobs (`document.embed`) fail. `try_embeddings` downloads
`multilingual-e5-small` unless `--model` names the configured one.

## Vectors missing

When `document.embed` jobs failed for good (the models were not there yet)
or `EMBEDDING_MODEL` changed, queue them again. The first command only
counts; `--apply` adds one job per document without vectors and changes
nothing else:

    docker compose --profile setup run --rm migrate python -m scripts.queue_missing_embeddings
    docker compose --profile setup run --rm migrate python -m scripts.queue_missing_embeddings --apply

## Updating

    cd ~/eka && git pull --ff-only
    cd infrastructure/prod
    docker compose build
    docker compose run --rm migrate
    docker compose up -d

## Why the model stays loaded

Oracle may stop Always Free instances that stay below 20% CPU, network
and memory for 7 days. With the model kept in memory (`OLLAMA_KEEP_ALIVE=-1`)
and the embedding models loaded by the API and the worker, memory use
stays well above that, and the first answer does not wait for the model to
load.

## Backups

`backup.sh` copies the database (`pg_dump`, custom format) and the uploaded
files (`eka_storage`) every day at 03:17. One copy stays on the server in
`~/eka-backups` for 7 days; one goes to the Oracle Object Storage bucket
`eka-backups`, whose lifecycle rule deletes objects older than 30 days.
The models and the certificate are not copied: they come back on their own.
`.env` stays only on the server; if the server is lost, new secrets are
generated and only encrypted connector credentials have to be entered again.

The upload uses a pre-authenticated request of the bucket that only permits
object writes, so this server cannot read or delete the copies. Its URL is
kept in `infrastructure/prod/backup.par` (chmod 600, ignored by Git) and is
never printed. Without that file the copy stays only on the server.

    sh backup.sh                       # one backup now
    sh restore-check.sh                # restore the last one into eka_restore_check, compare, remove it
    crontab -e                         # 17 3 * * * cd $HOME/eka/infrastructure/prod && sh backup.sh >> $HOME/eka-backups/backup.log 2>&1

To restore for real, stop the api and the worker, restore the dump into a
new database, check it with the same counts and only then switch `eka`.

## Monitoring

An outside service (Checkly) watches the demo, so an alert still goes
out when the server itself is down:

- `https://DOMAIN/` answers (the site and its certificate);
- `https://DOMAIN/health` answers 200: the frontend asked the API, and the
  API asked the database (`/health/ready`). It needs no session and shows
  nothing about the inside;
- a heartbeat: `backup.sh` calls the URL kept in
  `infrastructure/prod/backup.heartbeat` (chmod 600, ignored by Git) after
  a full backup. When a day passes without it, the monitor sends an e-mail.
- a second heartbeat for the language model (C2): `model-check.sh` runs
  `scripts.check_model` in the api container (one tiny call with the
  production key, no company data) and calls the URL kept in
  `infrastructure/prod/model.heartbeat` (chmod 600, ignored by Git) only
  when the model answers. A refused key (401) or a spending limit (429)
  therefore reaches you by e-mail within a day.

      sh model-check.sh                  # one check now
      crontab -e                         # 43 6 * * * cd $HOME/eka/infrastructure/prod && sh model-check.sh >> $HOME/eka-backups/model-check.log 2>&1

When a model call fails, the api logs why, never the request or the key:

    docker compose logs api | grep "model call failed"   # status=401, status=429, error=ConnectTimeout

## The demo's sales database

`demo-sales` plays a customer's PostgreSQL database: 40 customers and 240
invoices (June to November 2026), invented and recreated on every start
(`infrastructure/demo-db/init/01_sales.sql`). It sits on the `demo`
network, which has no way out and holds only it, the worker (catalog) and
the data gateway (queries). The platform reads it with `eka_reader`
(SELECT only), whose password `make-env.sh` generates
(`DEMO_SALES_READER_PASSWORD`); `demo-sales/02_reader_password.sh` sets it
when the database is created.

The connector refuses private addresses in production. The one exception
is an exact name in `DATABASE_CONNECTOR_ALLOWED_INTERNAL_HOSTS`
(`["demo-sales"]`): only that name may resolve to a private address and
use `sslmode=disable` (the traffic stays on the server's internal
network). The platform's own database hosts are never accepted there.

    docker compose up -d demo-sales
    docker compose --profile setup run --rm migrate python -m scripts.create_demo_connection --production

The second command creates "Vendas (exemplo)" in the organization (with
`--organization` when there is more than one) and queues its catalog.

## A hosted model in the EU (Phase 8)

The local model (gemma3:4b on 2 ARM cores) takes about a minute per answer
and is the limit the evaluations keep finding. A hosted model changes only
`.env`, never the code:

    LLM_BASE_URL=https://api.mistral.ai/v1
    LLM_MODEL=mistral-small-latest
    LLM_API_KEY=...            # secret: only in .env
    LLM_SEED_FIELD=random_seed # Mistral's name for the seed
    ANSWER_PROMPT_VERSION=v4   # answers in the question's language
    RELEVANCE_PROMPT_VERSION=v3 # the check worded for a larger model

then `docker compose up -d api`. Mistral is a French company and its API
runs in the EU; the account's option to use API data for training must be
switched off. The questions and the passages of the answer go to the
provider; the documents and the database stay on the server. Ollama keeps
running: removing the four lines brings the local model back, and its
memory use keeps the instance above Oracle's idle threshold.

## Scheduled tasks (ADR-009, Phase 2b)

The `scheduler` service runs the questions people asked to have asked
again, as their owners, and leaves them an alert. It has the API's runtime
login and settings, and acts as a person only for the tasks
`app_private.claim_due_task` hands out. `AGENT_ACTIONS_ENABLED=false` in
`.env` stops every run; `AGENT_TASKS_PER_PERSON` (5) caps enabled tasks per
person. Runs follow the organization's history setting; the worker deletes
older ones and alerts after 90 days. To see what it does:

    docker compose logs --tail 20 scheduler

## Domain and e-mail (ADR-009, Phases 2c and 2d)

The site runs on `eka-assistant.com` (Cloudflare Registrar, DNS only, so
Caddy obtains the certificate). E-mail leaves through Brevo (EU, SMTP, free
plan: 300 e-mails a day), with the domain authenticated by four DNS records
Brevo gives: `brevo-code` (TXT), two DKIM CNAMEs (`brevo1._domainkey`,
`brevo2._domainkey`, DNS only) and DMARC (`_dmarc`, `p=none` to start).

The `mailer` service sends the outbox (invitations and agent e-mails) with
`scripts.send_outbox_emails --watch`, as `eka_mailer_login`, which may only
switch to `eka_mailer`. It is off unless `.env` turns it on, so nothing is
sent without a provider. To turn it on:

1. Count what is waiting, before anything is sent (expired e-mails are
   cancelled, never sent):

       docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT kind, count(*) FROM email_outbox WHERE sent_at IS NULL AND cancelled_at IS NULL AND expires_at > now() GROUP BY kind"'

2. In `.env`: `SMTP_USERNAME` and `SMTP_PASSWORD` (the SMTP key from Brevo,
   SMTP & API), `EMAIL_FROM` (for example `EKA <no-reply@eka-assistant.com>`),
   `COMPOSE_PROFILES=mail` and, for "Send through EKA", `AGENT_EMAIL_ENABLED=true`.
3. `docker compose up -d`, then `docker compose logs --tail 20 mailer`:
   each batch logs `outbox: {'sent': n, 'failed': n, 'cancelled': n}`.

Phase 2d (migration b6d4f8a2c5e7): the agent writes an e-mail for a
purpose and the person chooses the recipients. Without a provider, "Open in
my e-mail" still works: the draft opens in the person's own e-mail program
and nothing leaves through the server. With a provider, the platform sends
to members who may open every source, and outside only to the domains the
owners and admins list (`email_domains`, empty by default). Each rewrite
counts as one question of the person's limits.

## Security (Phase 10b)

- Questions per person: `QUESTIONS_PER_HOUR` (20) and `QUESTIONS_PER_DAY`
  (100), counted in the API process before any model call; past them the
  API answers 429 with `Retry-After` and the page says when to come back.
  With a hosted model this also caps what one person can cost.
- Browser headers (Caddyfile): HSTS, `X-Frame-Options: DENY`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy`,
  `Permissions-Policy` and `Cross-Origin-Opener-Policy`.
- Content Security Policy (Phase 10d), set by `frontend/src/proxy.ts` with
  a new nonce on every request (`frontend/src/lib/csp.ts`): scripts run
  only with that nonce or when loaded by one ('strict-dynamic'), so a
  script injected into a page is refused. Next.js reads the nonce from the
  request's policy and puts it on its own scripts. Forms may lead only to
  the app, Google and the Auth0 domain; no plugins, no framing, no other
  base URL, and every request upgraded to HTTPS. Development also allows
  eval and the reload websocket. To check a page, open the browser's
  console: a refused script shows as a Content Security Policy error.
- The server: security updates install themselves
  (`unattended-upgrades`); SSH takes keys only, never passwords, and never
  root (`/etc/ssh/sshd_config.d/99-eka-hardening.conf`); `rpcbind`, which
  nothing here uses, is disabled. Only 22, 80 and 443 are open, in the
  Oracle security list and on the host.

## Not yet (rest of Phase 10)

E-mail delivery and the fictional company's sales database.

## The first question after a restart (AL52e)

The API loads the embedding model and the reranker from disk the first time
they are needed. Measured on 30 Nov 2026, the first question after a
restart spent 36.3 s in search and the next one 2.4 s. With `EKA_WARM_UP=1`
(set for the api service in both Compose files) the API loads both models
in a background thread as it starts, with one embedding and one reranking
of a fixed text, no company data. The log shows it:

    docker compose logs api | grep warm-up

`INFO:eka.warmup:warm-up ms={'embeddings': ..., 'reranker': ...}`. Health
checks answer during the load; a question asked in those seconds waits for
the same models, as before.

## The demo organization for testers (C3)

`scripts.seed_demo_organization` creates "Atlantico Logistica (demo)"
(slug `atlantico-demo`), owned by the account whose e-mail you give: the
invented company of the measurements, 15 ordinary documents in the source
"Ficheiros enviados" (everyone in the organization) and the 2 confidential
ones in "Confidencial (so administradores)", whose scope lets in only
owners and admins. Testers join as members: they never see the
confidential documents, and asking about them shows the honest "no safe
answer". The files go through the upload service, so the worker reads them
like any upload. Running it again adds only what is missing.

After a backup, in `infrastructure/prod`:

    docker compose --profile setup run --rm migrate python -m scripts.seed_demo_organization --production --owner-email YOUR_SIGN_IN_EMAIL
    docker compose --profile setup run --rm migrate python -m scripts.create_demo_connection --production --organization atlantico-demo
