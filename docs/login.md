# Login (email code)

## Flow
1. The user enters an email.
2. If the email is in `ALLOWED_EMAILS`, a 6-digit code is sent via Resend. Other emails get the same reply, but no email is sent, so nobody can probe which addresses are allowed.
3. The user enters the code. The app checks it and creates a session.

## Rules
- **Codes:**
  - HMAC-hashed, never stored as plain text;
  - expire after 5 minutes;
  - allow 5 attempts.
- **Rate limits:** 5 code requests per hour per email, 10 per IP, and 60 s between requests.
- **Sessions:** signed cookies with a server-side record, 8-hour lifetime, HttpOnly.
- **Where it's stored:** codes, sessions and rate-limit records are in Neon PostgreSQL (`auth_db.py`). Neon stores **no** datasets or profiles.

## Services
- **Neon:** login data only. The app connects with `DATABASE_URL`, over SSL.
  - Region and plan (from the infrastructure notes): AWS Asia Pacific 1 (Singapore), free plan.
- **Resend:** the test sender only delivers to the Resend account owner's address. To send codes to other users, verify a domain and change the sender address in `auth_service.py`.
- **When the database can't be reached:** the app returns a clear 503 message and logs the real error.

## Rules for changes
- **No local login bypasses,** not even behind a flag.
- **Tests:** login tests must never use `DATABASE_URL` (see `testing.md`).

## Possible later change
Replace email codes with Microsoft sign-in (OIDC). That would remove both Neon and Resend, and sessions would become signed cookies only.
