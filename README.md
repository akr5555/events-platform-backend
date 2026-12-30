# Events Platform Backend

A Django REST API where facilitators publish events and seekers find and join them. It has email OTP signup, JWT login, role-based access, event search, enrollments with capacity limits, and scheduled emails.

**Stack:** Python 3.14, Django 5.2 LTS, Django REST Framework, simplejwt, PostgreSQL 17, Docker.

**Public base URL:** https://events-platform-backend-rl11.onrender.com ([health check](https://events-platform-backend-rl11.onrender.com/health)). It runs on a free plan that sleeps when idle, so the first request can take about a minute.

## Quick start with Docker

```bash
docker compose up --build
```

| What | Where |
| --- | --- |
| API | http://localhost:8000 |
| Inbox that catches every outgoing email | http://localhost:8025 |

Migrations run on startup and no `.env` file is needed. To try the whole API, import `postman/events-platform.postman_collection.json` into Postman and run it, or use the command line:

```bash
npx newman run postman/events-platform.postman_collection.json
```

## Local setup without Docker for the app

PostgreSQL is required. The compose file provides one on port 5433.

```bash
docker compose up -d db
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env               # Windows: copy .env.example .env
python manage.py migrate
python manage.py runserver
```

Emails, including the codes, are printed in the console. Run the email scheduler in a second terminal:

```bash
python manage.py send_scheduled_emails --loop 60
```

If you use your own PostgreSQL server, the database user must be allowed to create the `pg_trgm` extension.

### Using Postman with the public URL

Set `baseUrl` to the public URL and clear `mailpitUrl`. Set `seekerEmail` and `facilitatorEmail` to inboxes you can read, then copy each emailed code into the `otp` variable before the verify request.

### Tests

```bash
pytest
```

The tests need the database above. They cover each endpoint, permissions, OTP limits, scheduled emails, and parallel enrollment from several threads.

## Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `SECRET_KEY` | required | Signs tokens and keys the OTP hashes |
| `DATABASE_URL` | required | `postgres://user:password@host:port/name` |
| `DEBUG` | `False` | Django debug mode |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated host names |
| `CSRF_TRUSTED_ORIGINS` | empty | Origins allowed to post to the admin |
| `BEHIND_TLS_PROXY` | `False` | Trust `X-Forwarded-Proto` and use secure cookies |
| `NUM_PROXIES` | `0` | Trusted proxies, used to find the client IP for rate limits |
| `AUTH_THROTTLE_RATE` | `20/min` | Rate limit per IP across the auth endpoints |
| `ACCESS_TOKEN_MINUTES` | `15` | Access token lifetime |
| `REFRESH_TOKEN_DAYS` | `7` | Refresh token lifetime |
| `OTP_TTL_SECONDS` | `300` | How long a code is valid |
| `OTP_MAX_ATTEMPTS` | `5` | Wrong guesses allowed per code |
| `OTP_RESEND_COOLDOWN_SECONDS` | `60` | Minimum time between two codes |
| `EMAIL_BACKEND` | console | Use `django.core.mail.backends.smtp.EmailBackend` for SMTP |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` | `localhost`, `25`, empty, empty, `False` | SMTP connection |
| `DEFAULT_FROM_EMAIL` | `Events <noreply@example.com>` | Sender address |
| `RUN_SCHEDULER` | `false` | Run the email scheduler inside the web container |
| `PORT` | `8000` | Port used by the container |

## API

Send `Authorization: Bearer <access token>` to everything outside `/auth`. Paths have no trailing slash. Times are ISO 8601 and are returned in UTC.

| Method and path | Who | Purpose |
| --- | --- | --- |
| `POST /auth/signup` | public | `{email, password, role}`; role is `seeker` or `facilitator` |
| `POST /auth/verify-email` | public | `{email, otp}` |
| `POST /auth/resend-otp` | public | `{email}` |
| `POST /auth/login` | public | `{email, password}`; returns `access` and `refresh` |
| `POST /auth/refresh` | public | `{refresh}`; returns a new pair |
| `GET /events` | both roles | Search events |
| `GET /events/{id}` | both roles | Event details |
| `POST /events` | facilitator | Create an event |
| `PUT`, `PATCH`, `DELETE /events/{id}` | its creator | Change or delete an event |
| `GET /events/mine` | facilitator | Own events with `total_enrollments` and `available_seats` |
| `POST /events/{id}/enroll` | seeker | Enroll |
| `GET /enrollments/upcoming` | seeker | Enrollments in events that have not ended |
| `GET /enrollments/past` | seeker | Enrollments in events that have ended |
| `POST /enrollments/{id}/cancel` | that seeker | Cancel before the event starts |
| `GET /` | public | API name and a link to these docs |
| `GET /health` | public | Health check |

**Search parameters:** `q` (title and description), `location` (partial match), `language` (exact match), `starts_after`, `starts_before`, `ordering` (`starts_at`, `created_at` or `title`, with `-` for descending), `page`, `page_size` (up to 100). Text matching ignores case.

Lists return `count`, `next`, `previous` and `results`. Errors always look like this:

```json
{ "detail": "This event is full.", "code": "event_full" }
```

## Project structure

```
accounts/   signup, OTP, login, roles and permissions
events/     events, enrollments, search and scheduled emails
common/     error format and pagination
config/     settings and URLs
postman/    API collection
```

Views handle HTTP. Rules that depend on locking or transactions live in each app's `services.py`.

## Design decisions

**Default User model.** Role and verification state live in a one-to-one `Profile`. The lower-cased email is also stored as the username, because Django's default `User` puts a unique constraint on the username and not on the email. This limits emails to 150 characters.

**OTP storage.** Only a keyed hash of the code is stored. Wrong guesses are counted under a row lock, so parallel guesses cannot get past the limit. A new code replaces the old one.

**Signing up again with an unverified email** replaces the earlier password and role. Otherwise anyone could reserve an address they do not own.

**Refresh tokens rotate.** Each one works once and is then blacklisted.

**Roles are read from the database** on each request and not from the token, so a role change applies immediately. It costs one small query.

**No overbooking.** Enrolling locks the event row before counting seats. A partial unique constraint also allows only one active enrollment per seeker and event, while canceled ones remain as history.

**Indexes.** `starts_at` and `(upper(language), starts_at)` are B-tree indexes. Title, description and location use trigram indexes, because a B-tree cannot serve a "contains" search.

**Scheduled emails** are sent by a command that checks the database every minute:

- a follow-up one hour after enrolling
- a reminder one hour before the event starts, or straight away for people who enroll later than that

Each enrollment records what was sent, so restarts are safe. Moving an event to a new time makes its reminder due again.

## Tradeoffs

- **No Celery or Redis.** Two periodic emails do not justify a broker and two more processes. The cost is up to a minute of delay, and emails are sent one at a time. A high volume would need a queue.
- **At-least-once email.** If the process dies between sending an email and recording it, that email is sent again. The alternative is that some are never sent.
- **OTP emails are sent during the request.** Signup waits for the mail server, but the client learns immediately if sending failed.
- **Rate limits are counted in process memory,** so the container runs one process with several threads. Running more processes needs a shared cache.
- **Signup reveals whether an email is registered.** A clear error seemed more useful here. Login and resend do not reveal it.
- **Deleting an event deletes its enrollments,** and seekers are not notified.
- **Events in progress count as upcoming** in enrollment lists, so an enrollment is always in exactly one list.
- **Full events cannot be joined later.** There is no waiting list.

## Deployment

`render.yaml` describes the web service and database for [Render](https://render.com). In Render, choose **New > Blueprint**, select this repository, and enter the SMTP settings when asked.

Limits of Render's free plan that shaped the configuration:

- SMTP ports 25, 465 and 587 are blocked, so the mail provider must accept port 2525.
- There are no background workers, so the scheduler runs inside the web container.
- The service sleeps after 15 minutes without traffic. Scheduled emails wait until it wakes, and a reminder is skipped if its event has started by then.
- The database expires after 30 days.
