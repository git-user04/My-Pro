# TextSwap: Second-Hand Textbook Exchange

A web platform where students list used textbooks, find the ones their courses need, and arrange a safe meetup.
Stack: HTML/CSS/vanilla JS, Python (Flask), MySQL 8.

## Roadmap (one branch per phase)

| Phase | Branch | Scope | Status |
|---|---|---|---|
| 1 | `phase-1-foundation-auth` | Project scaffold, full DB schema, authentication, security baseline, frontend shell | Done |
| 2 | `phase-2-courses-books` | Institutions, courses, books, My Courses, crowdsourced course book lists, admin merge | Done |
| 3 | `phase-3-listings-search` | Listings, photo uploads, search, filters, listing detail, seller dashboard | Done |
| 4 | `phase-4-requests-meetups` | Requests, transactional accept, meetups, ratings, notifications, scheduled jobs | Done |
| 5 | `phase-5-matching-moderation` | Suggestions and scoring, wanted posts, reports, admin tools, tests, deployment | Planned |

> Full step-by-step instructions (Windows, macOS, Linux): **[docs/SETUP.md](docs/SETUP.md)**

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
flask --app backend/run.py seed-demo      # optional demo colleges, courses and books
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

## Phase 2 API

Reads are public. Writes need a verified email. "Add" endpoints return the existing record (`created: false`) instead of making duplicates.

| Method | Path | Notes |
|---|---|---|
| GET, POST | `/api/institutions` | `?q=`. POST returns `409 possible_duplicate` with `suggestions`, unless `force: true` |
| GET, POST | `/api/courses` | `?q=&institution_id=`. Course code is normalised (`CS 301` = `CS-301` = `CS301`) |
| GET | `/api/courses/<id>` | Includes `in_my_courses` when logged in |
| GET, POST | `/api/courses/<id>/books` | GET returns `verified` and `pending` lists. POST takes `requirement` and `book_id` or `book{...}` |
| POST | `/api/course-books/<id>/confirm` | Becomes Verified after 2 confirmations from other users (`VERIFY_THRESHOLD`) |
| POST | `/api/course-books/<id>/flag` | Creates an open report for admins |
| GET, POST | `/api/books` | Search by title, author or ISBN. ISBN-10/13 validated; editions never merge |
| GET | `/api/books/lookup?isbn=` | Local match first, then Open Library. Reports `service_available: false` on outage |
| GET, POST, DELETE | `/api/me/courses` | My Courses per term (`odd`, `even`, `spring`, `summer`, `autumn`, `winter`) |
| POST | `/api/admin/merge` | Admin only. `{type: institution/course/book, source_id, target_id}`, one transaction, audit-logged |

Rules worth knowing: you cannot confirm an entry you added, nobody can confirm twice, and admin-added entries are Verified immediately.

## Phase 3 API

| Method | Path | Notes |
|---|---|---|
| GET | `/api/listings` | Public search. `q` (title, author, ISBN, course code), `institution_id`, `course_id`, `term_season`, `term_year`, `condition` (comma list), `min_price`, `max_price`, `city`, `sort` (`relevance`, `newest`, `price_asc`, `price_desc`), `page`, `per_page` (max 50) |
| POST | `/api/listings` | Verified users. `multipart/form-data` with fields plus 1-4 `photos`. Returns `409 duplicate_listing` unless `confirm_duplicate=true` |
| GET | `/api/listings/<id>` | Guests get a trimmed view (no description, meetup area, extra photos). Never includes contact details |
| PUT | `/api/listings/<id>` | Seller only, active listings only, partial updates |
| DELETE | `/api/listings/<id>` | Withdraw. Open requests on it are declined |
| POST | `/api/listings/<id>/sold` / `/renew` | Sold closes open requests. Renew restarts the 90-day clock |
| POST, DELETE | `/api/listings/<id>/photos[/<photo_id>]` | Max 4 photos, never fewer than 1 |
| GET | `/api/me/listings` | Seller dashboard data, with pending request counts |
| GET | `/uploads/<name>` | Serves photos (only random hash names are accepted) |

Photo handling: the file is decoded and re-encoded with Pillow, its type is judged from its content (not its name), it is saved under a random name, and EXIF data (including GPS location) is stripped. Limit: 2 MB per photo, JPG or PNG.

Listings that are past `expires_at` stay `active` in the database but are hidden from search and flagged `expired` for the seller to renew. The scheduled job and notifications for this arrive in Phase 4.

## Phase 4 API

| Method | Path | Notes |
|---|---|---|
| POST | `/api/listings/<id>/requests` | Verified buyers. Body: `message`, `offered_price`, `share_contact` (`email` or `phone`). One live request per buyer per listing |
| GET | `/api/me/requests` | `{sent, received}` |
| GET | `/api/requests/<id>` | Only the buyer, the seller (and admins) can read it. Includes `actions` the viewer may take, the meetup, safety tips and, once accepted, the other party's chosen contact detail |
| POST | `/api/requests/<id>/accept` | Seller. Body: `share_contact`. Locks the listing, reserves it, queues (or declines) other pending requests |
| POST | `/api/requests/<id>/decline`, `/cancel`, `/reopen`, `/complete` | Decline and reopen and complete: seller. Cancel: buyer (also releases an accepted reservation) |
| POST | `/api/requests/<id>/meetup` | Either party, after acceptance. A second proposal is a counter-proposal |
| POST | `/api/meetups/<id>/confirm` | The party who did not propose it |
| POST | `/api/requests/<id>/rate` | After completion, once per person. Updates the other person's average |
| GET | `/api/me/notifications` | `?unread=1&limit=`. Returns `unread_count` |
| POST | `/api/me/notifications/read` | `{ids: [...]}` or `{all: true}` |

How the guarantees work:
- **Never two accepted requests for one listing.** Accept locks the listing row (`SELECT ... FOR UPDATE`), then the request, in that order, inside one transaction. As a second line of defence a unique index on `(listing_id, accepted_key)` makes the database itself refuse a second accepted request. A test fires two accepts at once from two sessions and checks that exactly one succeeds.
- **Contact details stay private.** They are only returned for an `accepted` request, only to its two parties (admins excepted), and only the detail each person chose to share. They are never put in emails or notifications, and not in listing or request lists.
- **Queue.** By default other pending requests are `queued` when one is accepted. If the accepted buyer cancels, or the seller reopens, queued requests return to `pending` for the seller. Set `QUEUE_PENDING_ON_ACCEPT=false` to decline them instead.

### Background jobs

| Job | What it does |
|---|---|
| expire requests | `pending` requests with no response for 7 days (`REQUEST_EXPIRY_DAYS`) become `expired`; the buyer is told |
| stale reservation | a listing reserved for 14 days (`RESERVATION_REMINDER_DAYS`) without completion prompts the seller, once |
| expired listing | tells the seller once that a listing expired and can be renewed |

They run every 15 minutes (`JOB_INTERVAL_MINUTES`) inside the app process. With several server workers, set `SCHEDULER_ENABLED=false` and run `flask --app backend/run.py run-jobs` from cron instead. All jobs are safe to run repeatedly.

### Upgrading an existing database from Phase 3

Fresh installs get everything from `flask init-db`. If you already have data, run once instead (this keeps your data):

```bash
mysql -u textswap -p textswap < db/migrations/phase4_requests.sql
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
- A listing's course and semester are optional (the PRD lists them as required). Books without a course still sell; the UI encourages adding one.
- One live request per buyer per listing is enforced by a unique key over a generated column, since MySQL has no partial indexes.
