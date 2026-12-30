# Events Platform Backend

Live at https://events-platform-backend-rl11.onrender.com

This is a small events API in Django REST Framework. Facilitators publish events, and seekers search for them and enroll. Accounts are verified with a code sent by email, and login uses JWTs.

The live server is on Render's free plan and goes to sleep when nobody uses it, so your first request may take about a minute. `/health` is an easy way to wake it up. Everything except `/`, `/health` and `/auth` needs a token, so opening `/events` in a browser gives a 401.

To look around the data, log in at https://events-platform-backend-rl11.onrender.com/admin/ with username `admin` and password `admin`. That account can view events, enrollments and profiles but can't change anything. It does show the email addresses people signed up with, so use a throwaway one if that bothers you. This login only exists on the live server. Locally, create an admin with `python manage.py createsuperuser`.

Built with Python 3.14, Django 5.2, simplejwt and PostgreSQL 17.

## Running it with Docker

```bash
docker compose up --build
```

The API is then on http://localhost:8000. Outgoing mail isn't really sent; it lands in a Mailpit inbox at http://localhost:8025, which is where you'll find the OTP codes. You don't need a `.env` file, and migrations run on startup.

There's a Postman collection in `postman/`. Import it and run the folders in order, or run it from the terminal:

```bash
npx newman run postman/events-platform.postman_collection.json
```

### Against the live server

In the collection variables, set `baseUrl` to the live URL and clear `mailpitUrl`. Use addresses you can read for `seekerEmail` and `facilitatorEmail`. After each signup, paste the code you were emailed into `otp` before sending the verify request.

## Running it without Docker

You still need PostgreSQL. This uses the one from the compose file, on port 5433:

```bash
docker compose up -d db
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env               # Windows: copy .env.example .env
python manage.py migrate
python manage.py runserver
```

Emails are printed in the `runserver` console. The follow-up and reminder emails come from a separate process:

```bash
python manage.py send_scheduled_emails --loop 60
```

If you'd rather use your own PostgreSQL server, the user has to be able to create the `pg_trgm` extension.

## Tests

```bash
pytest
```

They run against PostgreSQL, so start the database first. One of them has several threads enrolling in the same event at once to check that it never goes over capacity.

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

Send the access token as `Authorization: Bearer <token>`. Paths have no trailing slash. Dates are ISO 8601 and come back in UTC.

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

`GET /events` takes these query parameters:

- `q` searches the title and description
- `location` matches any part of the location, `language` has to match in full (both ignore case)
- `starts_after` and `starts_before`
- `ordering` by `starts_at`, `created_at` or `title`, with a `-` in front for descending. The default is upcoming events first
- `page` and `page_size` (100 at most)

Lists return `count`, `next`, `previous` and `results`. Errors look like this:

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

The code that needs locks or transactions is in `services.py` in each app, which keeps the views short.

## Design decisions

The assignment says to keep Django's default `User`, so the role and verification date are in a separate `Profile` table. `User` only enforces uniqueness on the username, not the email, so I store the lower-cased email as the username too. That caps emails at 150 characters.

OTP codes are stored as keyed hashes. Wrong guesses are counted while holding a row lock, otherwise someone could send many guesses in parallel and get around the limit. If you sign up again with an email that was never verified, the new password and role replace the old ones. Without that, anyone could block an address that isn't theirs.

A refresh token works once and is then blacklisted. The role is looked up in the database on every request instead of being read from the token. It's one extra query, but a role change takes effect right away.

Enrolling locks the event row before counting seats, so two people can't take the last one. There's also a partial unique constraint that allows one active enrollment per seeker and event. Canceled enrollments stay in the table, and you can enroll again after canceling.

`starts_at` and `language` have normal B-tree indexes. Title, description and location are searched with "contains", which a B-tree can't help with, so those have trigram indexes.

The scheduled emails are a management command that checks the database every minute. Seekers get a follow-up an hour after enrolling and a reminder an hour before the event. If they enroll with less than an hour to go, the reminder goes out straight away. Each enrollment records what has been sent, so restarting the process doesn't send anything twice. If a facilitator moves the event, the reminder is sent again for the new time.

## Tradeoffs

I didn't use Celery. For two emails it would mean adding a broker and more processes to run. The downside is that emails can be up to a minute late and go out one at a time, so this would need a proper queue at higher volume. If the process dies right after sending an email but before saving that it did, that person gets it twice. I preferred that to someone not getting it at all.

OTP emails are sent during the signup request. It makes signup a bit slower, but the client finds out immediately if the email failed.

Rate limits are counted in memory, so the container runs a single gunicorn process with threads. Running more than one would need a shared cache such as Redis.

Some behavior to know about:

- Signup tells you if an email is already registered. Login and resend don't.
- Deleting an event also deletes its enrollments, and nobody is notified.
- An event that is in progress is listed under upcoming enrollments until it ends.
- There's no waiting list. If an event is full, you can only get in after someone cancels.

## Deployment

The live server runs on [Render](https://render.com) from `render.yaml`. To deploy your own copy, go to New > Blueprint in Render, pick the repo and fill in the SMTP settings.

A few things to know about the free plan:

- It blocks SMTP ports 25, 465 and 587. Use a mail provider that accepts 2525 (I used Brevo). Brevo also blocks unknown IPs, so add the ranges from the service's Connect > Outbound tab in Render to its authorized IPs.
- It has no background workers, so `RUN_SCHEDULER=true` runs the email scheduler inside the web container.
- The service sleeps after 15 minutes without traffic, and scheduled emails wait until it wakes up. If the event has already started by then, the reminder is skipped.
- The database expires after 30 days.
