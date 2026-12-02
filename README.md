# TextSwap: Second-Hand Textbook Exchange

A web platform where students list used textbooks, find the ones their courses need, and arrange a safe meetup.
Stack: HTML/CSS/vanilla JS, Python (Flask), MySQL 8.

## Roadmap (one branch per phase)

| Phase | Branch | Scope | Status |
|---|---|---|---|
| 1 | `phase-1-foundation-auth` | Project scaffold, full DB schema, authentication, security baseline, frontend shell | Done |
| 2 | `phase-2-courses-books` | Institutions, courses, books, My Courses, crowdsourced course book lists, admin merge | Planned |
| 3 | `phase-3-listings-search` | Listings, photo uploads, search, filters, listing detail, seller dashboard | Planned |
| 4 | `phase-4-requests-meetups` | Requests, transactional accept, meetups, ratings, notifications, scheduled jobs | Planned |
| 5 | `phase-5-matching-moderation` | Suggestions and scoring, wanted posts, reports, admin tools, tests, deployment | Planned |

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env          # then edit SECRET_KEY and DATABASE_URL
mysql -u root -p -e "CREATE DATABASE textswap CHARACTER SET utf8mb4; \
  CREATE USER 'textswap'@'localhost' IDENTIFIED BY 'textswap'; \
  GRANT ALL ON textswap.* TO 'textswap'@'localhost';"

flask --app backend/run.py init-db        # creates all tables (drops existing ones!)
flask --app backend/run.py create-admin --email you@example.com --password 'Str0ngPass1'
flask --app backend/run.py run            # http://127.0.0.1:5000
```

In development, emails (verification, password reset) are printed in the terminal (`MAIL_MODE=console`).
For real delivery set `MAIL_MODE=smtp` and the `MAIL_*` variables (Mailtrap works well for testing).

## Tests

Tests run against a real MySQL/MariaDB database that they **wipe**, so use a separate one:

```bash
mysql -u root -p -e "CREATE DATABASE textswap_test CHARACTER SET utf8mb4; \
  GRANT ALL ON textswap_test.* TO 'textswap'@'localhost';"
export TEST_DATABASE_URL='mysql+pymysql://textswap:textswap@127.0.0.1:3306/textswap_test?charset=utf8mb4'
pytest tests -q
```

## Project layout

```
backend/app/        Flask app (create_app factory)
  auth/             routes, services (business logic), decorators, profile endpoints
  utils/            validators, errors, mailer, time helpers
  security.py       CSRF protection and security headers
  cli.py            init-db, create-admin
db/schema.sql       Complete MySQL schema for all phases
frontend/           Static pages, served by Flask at "/"
tests/              pytest suite
```

## Conventions

- All API routes live under `/api`. Errors are always `{"error": {"code": "...", "message": "..."}}`.
- Every write request needs the `X-CSRF-Token` header (get it from `GET /api/auth/csrf`; `frontend/js/api.js` does this for you).
- Routes stay thin; business logic lives in `services.py` modules. SQL is always parameterised.
- Decorators in `auth/decorators.py`: `login_required`, `verified_required` (listings and requests), `admin_required`.
- Secrets come from environment variables only. Never commit `.env`.

## Phase 1 API

| Method | Path | Notes |
|---|---|---|
| GET | `/api/auth/csrf` | Returns the CSRF token for this session |
| POST | `/api/auth/register` | Needs `accept_terms: true` (16+). Sends a verification email |
| GET | `/api/auth/verify/<token>` | Single use, valid 24 hours |
| POST | `/api/auth/resend-verification` | Login required |
| POST | `/api/auth/login` / `/api/auth/logout` | Lockout after 5 failed attempts (15 min) |
| POST | `/api/auth/forgot` / `/api/auth/reset` | Reset link valid 60 minutes. Same response for unknown emails |
| GET, PUT | `/api/me` | Profile (name, city, phone, email notifications) |
| POST | `/api/me/password` | Change password |
| DELETE | `/api/me` | Delete account (anonymises the row, withdraws listings) |

## Deviations from the PRD (all small)

- `listings.condition` is named `book_condition` because `CONDITION` is a reserved word in MySQL.
- `exchange_requests.status` gains a `queued` value to support the "queue pending requests on accept" option (default on, `QUEUE_PENDING_ON_ACCEPT`).
- Extra tables and columns: `auth_tokens` (verify and reset tokens, stored hashed), and on `users`: `failed_logins`, `locked_until`, `terms_accepted_at`, `notify_email`.
- One live request per buyer per listing is enforced by a unique key over a generated column, since MySQL has no partial indexes.
