# HomeCrew

A home-services marketplace. Customers find a verified professional, book a free time slot, pay once the job is done and leave a review. Professionals register with verification documents, list their services and weekly hours, and accept, reject and complete jobs. Admins verify or block professionals, run the service catalogue and read the numbers.

FastAPI, SQLAlchemy 2, Alembic and Postgres on the back end; Celery and Redis for background jobs; Vue 3, Vite and TypeScript on the front end; nginx and docker compose to run it all.

![Catalogue](docs/screenshots/catalogue.png)

| Booking a slot | Professional's jobs | Admin dashboard |
| --- | --- | --- |
| ![Booking](docs/screenshots/booking.png) | ![Jobs](docs/screenshots/professional-jobs.png) | ![Dashboard](docs/screenshots/admin-dashboard.png) |

The screenshots show the seeded demo data. `SCREENSHOTS=1 pnpm e2e screenshots` in `frontend/` captures them again.

## Run it

You need Docker with the compose plugin.

```sh
cp .env.example .env
# Set POSTGRES_PASSWORD and JWT_SECRET in .env, for example with `openssl rand -hex 32`.
docker compose up --build -d
docker compose run --rm api python -m homecrew.seed
```

Open http://localhost:8088. The seed script prints the demo accounts; they all use the password `demo-password`:

| Account | Role |
| --- | --- |
| `customer@example.com` | customer |
| `plumber.arun@example.com` | verified professional |
| `admin@example.com` | admin |

Interactive API docs are at http://localhost:8088/api/docs. Payments use the built-in fake provider unless you configure Stripe (see [Payments](#payments)).

`docker compose down -v` stops the stack and deletes its data.

## How it fits together

```mermaid
flowchart LR
  browser[Browser] --> web[nginx: SPA + /api proxy]
  web --> api[FastAPI app]
  api --> db[(Postgres)]
  api --> redis[(Redis)]
  beat[Celery beat] --> redis
  redis --> worker[Celery worker]
  worker --> db
  api -. uploads, exports .-> files[(Volumes outside the web root)]
  worker -. CSV exports .-> files
```

| Path | What is there |
| --- | --- |
| `backend/homecrew/` | the API: `main.py` (app factory), `api/` (routers), `models.py`, `booking_states.py`, `bookings.py`, `payments.py`, `storage.py`, `reports.py`, `worker.py` |
| `backend/migrations/` | Alembic migrations, the only source of the schema |
| `backend/tests/` | pytest suite, run against a real Postgres |
| `frontend/src/` | the Vue app: `api/` (typed client), `router/` (role guards), `stores/`, `views/` |
| `frontend/e2e/` | Playwright tests |
| `docker-compose.yml` | db, redis, a one-shot `migrate` job, api, worker, beat, web |

### Why FastAPI

For an API with a separate front end, FastAPI gives three things that a minimal framework such as Flask needs extensions for. Request and response models are Pydantic classes, so validation and the OpenAPI schema come from the same type hints. Dependencies give one place for "load the signed-in user" and "require this role". And the OpenAPI schema is good enough to generate the front end's client from: `frontend/src/api/schema.d.ts` is produced by `openapi-typescript`, and CI fails if it drifts from the backend. The handlers are plain synchronous functions over SQLAlchemy sessions, so FastAPI runs them in its thread pool and Celery workers share the same code.

## Design notes

**Bookings are a state machine.** `backend/homecrew/booking_states.py` lists every allowed move in one table, with the role allowed to make it:

```
requested --accept--> accepted --complete--> completed
    |--reject--> rejected
    |--cancel--> cancelled <--cancel-- accepted
```

Professionals accept, reject and complete; customers cancel. Anything else returns `409 illegal_transition`. The unit tests walk every state and action pair, and the API tests try illegal moves over HTTP. Each move is written to `booking_events`, and the row is locked (`SELECT … FOR UPDATE`) while it changes.

**A professional cannot be double-booked, and the database enforces it.** The initial migration adds a `btree_gist` exclusion constraint:

```sql
EXCLUDE USING gist (professional_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&)
  WHERE (status IN ('requested', 'accepted', 'completed'))
```

The booking code also locks the professional's row and checks the slot first, so the usual case gets a clear `409 slot_unavailable`. `tests/test_double_booking.py` covers three layers:

- overlapping inserts in plain SQL;
- eight raw inserts racing each other with no application lock;
- six threads calling the booking service at once, repeated 20 times, with exactly one winner each time.

**Payments sit behind an interface.** `PaymentProvider` in `backend/homecrew/payments.py` has two implementations:

- `FakeProvider` is the default. Its checkout page is part of the SPA and approves every payment, so the whole flow works without an account. Production settings refuse to start with it.
- `StripeProvider` creates a Stripe Checkout session in test mode, checks the session when the customer returns, and accepts signed webhooks (`/api/v1/payments/webhooks/stripe`). Signatures are verified by the Stripe SDK.

Customers pay after the job is marked done, so there is no refund path to get wrong.

**Verification documents** are checked against their first bytes (PDF, PNG or JPEG only) rather than the file name or the type the client claims. They are capped in size, written with owner-only permissions under `UPLOAD_DIR` with random names, and only served back through an authorised download route, as attachments with `nosniff`.

**Auth.** Passwords are hashed with argon2id. A failed login costs the same time whether or not the e-mail exists. The API issues short-lived JWT access tokens and loads the user from the database on every request, so blocking someone signs them out at once. Login and registration are rate limited per client address (fixed window, stored in Redis). nginx overwrites `X-Forwarded-For`, so a client cannot choose the address the limiter sees.

**One error format.** Every failure, including validation errors, 404s, 405s and oversized request bodies (413), looks like this:

```json
{"error": {"code": "slot_unavailable", "message": "That time is no longer available", "details": [], "request_id": "…"}}
```

Lists are paginated (`page`, `page_size` up to 100) and return `{items, total, page, page_size}`.

**Operations.**

- Logs are JSON lines from structlog. Each request gets an id (taken from `X-Request-ID` or generated), which is logged and returned in the response header.
- `/health/live` says the process is up. `/health/ready` checks Postgres and Redis and returns 503 if either is down.
- All configuration comes from environment variables (`backend/homecrew/config.py`; `.env.example` lists them). Production mode refuses weak secrets, wildcard CORS and the fake payment provider.

**Background jobs.** Celery beat runs `homecrew.send_reminders` every ten minutes. It notifies both sides of each accepted booking that starts within 24 hours, once per booking (`reminder_sent_at`, `SKIP LOCKED`). Admins can start a CSV export of all bookings. The worker writes the file, the admin page polls until it is ready, and cells that a spreadsheet would treat as formulas are escaped.

## Develop

Backend (Python 3.13, [uv](https://docs.astral.sh/uv/)):

```sh
docker run -d --name homecrew-pg -e POSTGRES_USER=homecrew -e POSTGRES_PASSWORD=homecrew \
  -e POSTGRES_DB=homecrew -p 5432:5432 postgres:17
# once Postgres is up:
docker exec homecrew-pg createdb -U homecrew homecrew_test
cd backend
uv sync
export DATABASE_URL=postgresql+psycopg://homecrew:homecrew@localhost:5432/homecrew
export JWT_SECRET=$(openssl rand -hex 32)
uv run alembic upgrade head
uv run python -m homecrew.seed
uv run uvicorn homecrew.main:app --reload
```

Rate limits are kept in memory unless `RATE_LIMIT_STORAGE_URI` points at Redis, and without `REDIS_URL` the readiness check skips Redis. To process exports and reminders, set `REDIS_URL` and run `uv run celery -A homecrew.worker worker` and `uv run celery -A homecrew.worker beat`.

Frontend (Node 24, pnpm):

```sh
cd frontend
pnpm install
pnpm dev        # http://localhost:5173, proxies /api to http://127.0.0.1:8000
```

After changing an API model, run `pnpm gen:api` to regenerate the typed client.

## Tests

| What | Command | Needs |
| --- | --- | --- |
| Backend lint, format, types | `uv run ruff check . && uv run ruff format --check . && uv run mypy` (in `backend/`) | nothing |
| Backend tests | `uv run pytest` (in `backend/`) | an empty Postgres database; set `TEST_DATABASE_URL` (default `postgresql+psycopg://homecrew:homecrew@localhost:5432/homecrew_test`) |
| Migrations match the models | `uv run alembic upgrade head && uv run alembic check` | the same database |
| Frontend lint, types, unit tests | `pnpm lint && pnpm typecheck && pnpm test` (in `frontend/`) | nothing |
| End to end | `pnpm exec playwright install chromium && pnpm e2e` (in `frontend/`) | an empty database at `E2E_DATABASE_URL` (default `…/homecrew_e2e`), uv |

The backend suite builds its schema with the Alembic migrations rather than `create_all`, so the exclusion constraint under test is the one that ships. The end-to-end run starts the real API (migrated and seeded) and the built SPA. One test goes from search to booking, acceptance, completion, payment and review across two accounts. The other fires two bookings for the same slot at once and checks that exactly one gets through.

GitHub Actions (`.github/workflows/ci.yml`) runs all of the above on pushes to `main` and on pull requests, and also builds the Docker images.

## Payments

`PAYMENT_PROVIDER=fake` (the default) needs nothing. To try Stripe in test mode (these steps have not been run against a real Stripe account; see the limits below):

1. Put test-mode keys in `.env`: `PAYMENT_PROVIDER=stripe`, `STRIPE_SECRET_KEY=…`, `STRIPE_WEBHOOK_SECRET=…`.
2. Forward webhooks to the API, for example `stripe listen --forward-to localhost:8088/api/v1/payments/webhooks/stripe`.
3. Pay with one of Stripe's test cards.

Amounts are stored as integers in the currency's minor unit (paise for INR) and passed to Stripe unchanged.

## Limits and what is not done

- **The Stripe adapter has only run against stubs.** Its tests check the request it builds and use the real SDK to verify webhook signatures. It has not been run against a live Stripe test account.
- **No e-mail or SMS.** Reminders and status changes are in-app notifications plus log lines. A mailer would plug in where `homecrew/notify.py` writes them.
- **Tokens live in `localStorage`.** There are no refresh tokens. Access tokens expire after `JWT_TTL_MINUTES`, and the strict Content-Security-Policy on the SPA limits the damage of a script injection, but an httpOnly cookie with CSRF protection would be stronger.
- **One time zone.** Availability windows are read in `TIMEZONE` (default Asia/Kolkata).
- **No refunds, disputes or payouts to professionals.**
- **Not deployed anywhere.** The compose file is for running locally. A real deployment needs TLS in front of nginx, managed Postgres and Redis, backups, and `ENVIRONMENT=production`.

## Licence

Source-available, not open source: free for noncommercial use, no AI training, and no rights for Anthropic, OpenAI, Google or Meta. See [LICENSE](LICENSE). Versions published before this change stay under the MIT License.
