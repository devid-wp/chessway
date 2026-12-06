# Authentication

Chessway accounts sign in with **email + password** or **Sign in with Google** (OpenID Connect).
Both methods lead to the same users, profiles, ratings and server-side sessions. There is one
session system, not two. The FastAPI backend is the only source of truth for identity and
sessions. The Next.js app only mirrors what `GET /api/v1/auth/me` returns.

## Configure Google OAuth (one time)

You need a Google Cloud project. Chessway never creates one for you.

1. Open <https://console.cloud.google.com/> and create or select a project.
2. **Google Auth Platform → Branding** (older consoles call this the *OAuth consent screen*):
   - App name: `Chessway`, plus a support email and a developer contact email.
   - Authorized domains: add your production domain when you have one. You don't need one for
     `localhost`.
3. **Audience**: choose *External*. While the app is in *Testing* status, only the Google
   accounts you add under **Test users** can sign in. Publish the app when you go live.
4. **Data Access** (scopes): add `openid`, `.../auth/userinfo.email` and
   `.../auth/userinfo.profile`. These are non-sensitive scopes, so they need no Google review.
5. **Clients → Create client**:
   - Application type: **Web application**.
   - **Authorized JavaScript origins**: `http://localhost:3000`, plus your production origin
     later (e.g. `https://chessway.example`).
   - **Authorized redirect URIs**: `http://localhost:3000/api/v1/auth/google/callback`, plus
     the production equivalent later. The URI must match `PUBLIC_APP_URL` +
     `/api/v1/auth/google/callback` exactly: scheme, host, port and path.
6. Copy the client ID and secret into `.env` (never into frontend code or git):

   ```dotenv
   PUBLIC_APP_URL=http://localhost:3000
   SECRET_KEY=<python3 -c 'import secrets; print(secrets.token_urlsafe(48))'>
   GOOGLE_CLIENT_ID=1234567890-abc.apps.googleusercontent.com
   GOOGLE_CLIENT_SECRET=GOCSPX-...
   ```

7. Restart the backend (`make backend`). `GET /api/v1/auth/providers` should now report
   `{"google": true}`, and the login page enables its Google button.

> The callback goes through the Next.js `/api` proxy (port 3000), **not** straight to
> port 8000. That keeps the session cookie first-party to the web app's origin.

### Production checklist

- `ENVIRONMENT=production`. The backend then refuses to start without a `SECRET_KEY` of at
  least 32 characters or with a non-HTTPS `PUBLIC_APP_URL`. Cookies become `Secure` and the
  session cookie is named `__Host-cw_session`.
- Add the production origin and redirect URI to the Google client.
- Set `CORS_ORIGINS` to the real web origin(s). It also feeds the CSRF origin allow-list.
- Publish the OAuth consent screen (move it from *Testing* to *In production*).

## Configure email delivery (email + password accounts)

Password recovery sends email. Sign-up and login need none. `MAIL_BACKEND` picks the
delivery method:

| `MAIL_BACKEND` | Use                                                                         |
| -------------- | --------------------------------------------------------------------------- |
| `outbox`       | **Development default.** Each message is written as an `.eml` file to `MAIL_OUTBOX_DIR` (default `backend/.mail-outbox/`, git-ignored). Directory `0700`, files `0600`. Nothing leaves the machine. Refused in production. |
| `smtp`         | Real delivery through any SMTP provider. Required for password recovery in production. |
| `disabled`     | No email. Password recovery answers `503 email_unavailable`; sign-up and login still work. **Production default** when `MAIL_BACKEND` is unset, so existing Google-only deployments keep starting. |

### Development: reading the outbox

Every message also has an `X-Chessway-Template:` header (`reset_password`,
`google_account_exists`) to make it easy to find. More commands and the full
local verification procedure are in [DEVELOPMENT.md](DEVELOPMENT.md#verifying-the-database-and-authentication).


```sh
ls -t backend/.mail-outbox | head -1                         # newest message
less "backend/.mail-outbox/$(ls -t backend/.mail-outbox | head -1)"
```

Open the `/reset-password#token=…` link from the message in the
browser. Links are never written to logs. Log lines contain only the template name and the
file name.

### Production: SMTP

Use the SMTP credentials of a transactional email provider (Postmark, Amazon SES, Mailgun,
Brevo, Fastmail, …). Chessway does not ship any credentials.

```dotenv
MAIL_BACKEND=smtp
MAIL_FROM="Chessway <no-reply@your-domain.example>"   # a sender your provider verified
SMTP_HOST=smtp.your-provider.example
SMTP_PORT=587               # 465 with SMTP_SECURITY=ssl
SMTP_SECURITY=starttls      # starttls | ssl (none is refused in production)
SMTP_USERNAME=...
SMTP_PASSWORD=...
```

Also set up SPF, DKIM and DMARC for the sender domain as your provider describes. Otherwise
reset mail lands in spam. Delivery runs after the HTTP response (FastAPI background
task), so a slow or failing SMTP server neither delays nor changes the API's answer. Failures
are logged by exception type only.

### Other settings

| Variable                         | Default | Meaning                                         |
| -------------------------------- | ------- | ----------------------------------------------- |
| `PASSWORD_MIN_LENGTH`            | `10`    | Minimum password length (≥ 8)                   |
| `PASSWORD_RESET_TTL_MINUTES`     | `30`    | Lifetime of a reset link                        |
| `ARGON2_TIME_COST` / `ARGON2_MEMORY_KIB` / `ARGON2_PARALLELISM` | `3` / `65536` / `4` | Argon2id cost (RFC 9106 profile). Values below the OWASP minimum are refused outside tests. |
| `TRUSTED_PROXIES`                | `[]`    | Peers whose `X-Forwarded-For` is trusted, for per-IP rate limits. Keep it empty locally: the Next.js `/api` rewrite forwards a client-supplied `X-Forwarded-For` unchanged and adds none itself (checked against `next start`), so trusting it would let clients choose their IP. In production, set it to the Next.js server's address **only** if an edge proxy (nginx `proxy_add_x_forwarded_for`, Caddy) appends the real client address. |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | `5` / `5` | Database connections per backend process |

## How it works

```
Browser ── GET /api/v1/auth/google?next=/play ──▶ Next proxy ──▶ FastAPI
        ◀─ 303 to accounts.google.com  + Set-Cookie cw_oauth (signed: state, nonce, PKCE verifier)
Browser ── consent at Google ──▶ GET /api/v1/auth/google/callback?code&state
FastAPI:  verify cw_oauth signature + age (10 min) → compare state (constant time)
          → POST code + PKCE verifier + client secret to Google's token endpoint
          → verify ID token: RS256 signature (Google JWKS), iss, aud, azp, exp, iat, nonce
          → find user by (provider="google", sub) or create one
          → new server-side session → Set-Cookie cw_session → 303 to `next` or /onboarding
```

- **Libraries.** Authlib's OAuth 2.0 helpers build the authorization request and the PKCE
  challenge. joserfc (Authlib's JOSE library) verifies the ID token. The token call is a single
  httpx POST.
- **No Google tokens are stored.** The access token is discarded right after the code
  exchange. Only the verified `sub`, email, `email_verified`, name and picture are kept.
- **Errors** never leak details. The callback redirects to `/login?error=<code>` (or
  `/settings?error=<code>` while linking). The frontend maps codes to messages in
  `features/auth/lib/auth-errors.ts`.

### Email + password

```
/register ─ POST /auth/register ─▶ user + password identity + 4 rating pools
                                    ─▶ same create_session() ─▶ Set-Cookie ─▶ /dashboard
/login ─ POST /auth/login ─▶ Argon2id verify ─▶ same create_session() as Google ─▶ Set-Cookie
/forgot-password ─ POST /auth/password/forgot ─▶ reset token ─▶ email
email link /reset-password#token=… ─ POST /auth/password/reset ─▶ new hash, address verified,
                                    every session revoked ─▶ user signs in again
```

- **One session architecture.** Login calls the same `create_session` and
  `set_session_cookie` as the Google callback. The browser then reloads `/auth/me`, so
  `AuthProvider` and `<AuthGuard>` work unchanged.
- **No email verification.** Sign-up signs the user in at once and sends no email. The
  identity's `email_verified` stays `false` until the owner completes a password reset, which
  proves they control the mailbox. Login never checks it.
- **The username is chosen at sign-up**, so these accounts skip `/onboarding`.

### Security decisions

| Topic | Decision |
| ----- | -------- |
| Password hashing | Argon2id (`argon2-cffi`), RFC 9106 "second recommended" profile: t=3, m=64 MiB, p=4, 16-byte salt, 32-byte hash. Runs in a worker thread. At most 4 hashes run at once, which bounds memory under load. Outdated hashes are re-hashed on the next successful login. Passwords are NFKC-normalized first. |
| Password policy | NIST SP 800-63B style: at least `PASSWORD_MIN_LENGTH` (10) and at most 128 characters, no control characters, a blocklist of common passwords, and must not contain the username or the email's local part. No composition rules. |
| Email normalization | `email-validator` syntax check (no DNS lookups), IDNA (ASCII) domain, whole address lower-cased. Gmail dots and `+tags` are kept: they are different addresses elsewhere. |
| Email uniqueness | A password identity's `subject` is the normalized email. The existing `UNIQUE (provider, subject)` makes the address unique per password account. CHECK constraints keep `subject = email` and require a hash exactly for password identities. A concurrent duplicate fails on the constraint and gets the same `409 email_taken` as any duplicate. |
| Tokens | 256-bit `secrets.token_urlsafe`. Only the SHA-256 is stored (`auth_tokens`). Each token is bound to a purpose, an identity and the address it was sent to. Lifetime: 30 min (reset). Issuing a new token supersedes older unused ones. Redemption is one conditional `UPDATE … WHERE consumed_at IS NULL AND expires_at > now`, so a token works exactly once, even under races. |
| Token transport | Links use the URL **fragment** (`#token=`). Browsers never send fragments to servers, so tokens stay out of access logs, proxy logs and `Referer`. The page removes the fragment from the address bar after reading it, and the token pages set `Referrer-Policy: no-referrer`. |
| Enumeration | Forgot-password answers identically whether or not the address exists (Google-only addresses get a `google_account_exists` email). Sign-up can't hide it: because it signs the user in, a taken address answers `409 email_taken`, like a taken username; it is rate limited per IP. Wrong password, unknown address and malformed address give the same `401 invalid_credentials`. Unknown addresses still run a dummy Argon2 verify, and sign-up always hashes first (so a taken username or address costs the same as success), so timing does not tell them apart either. Mail is sent after the response. |
| Rate limiting | Client IP = the TCP peer unless it is in `TRUSTED_PROXIES` (see above). In local development every request arrives from the Next.js server, so per-IP limits are shared by everything on the machine. That is harmless for one developer. `app/core/rate_limit.py`: a `RateLimiter` protocol with an in-memory sliding-window implementation. Login: 30 per IP per 15 min, and 8 *failed* attempts per address per 15 min (unknown addresses are counted too). Sign-up: 10 per IP per hour. Mail-sending endpoints: 10 per IP per hour; mail to one address is capped at 3 per hour and silently skipped beyond that. Token submissions: 30 per IP per 15 min. Over-limit requests get `429` with `Retry-After`. |
| CSRF / Origin | Anonymous POSTs (login, sign-up, recovery) have no session and therefore no synchronizer token. They must pass the same Origin/Referer allow-list as session requests, `Sec-Fetch-Site: cross-site` is refused, and bodies must be JSON (an HTML form can't send that cross-site without a CORS preflight). Login and sign-up revoke any session the browser already had (session fixation). |
| Session revocation | A password reset revokes **all** of the user's sessions. Suspended or deactivated accounts can't log in, request reset links or redeem them, and their existing sessions stop working (unchanged behaviour). |
| Pre-registration squatting | Without verification anyone can sign up with another person's address (the squatter can sign in, and the real owner then gets `409 email_taken` at sign-up). The real owner's password reset proves mailbox ownership: it replaces the squatter's password and marks the address verified. Until then, the unproven sign-up never blocks Google sign-in for that address. Accepted trade-off of frictionless sign-up. |
| Logging | Passwords, tokens and email bodies are never logged. A test asserts that none appear in captured logs during a full flow. |

### Google and email accounts together

- Google identities are still found **only** by `(provider="google", sub)`. Nothing is ever
  merged by email.
- A password sign-up for an address that a Google account already uses (Google-verified) does
  not create a second account (`409 email_taken`).
- A **new** Google sign-in whose verified email belongs to a **verified** password account is
  refused with `email_in_use`. The user signs in with their password and links Google from
  **Settings → Account**, which uses the existing authenticated linking flow. Existing Google
  accounts are unaffected.
- An *unverified* password sign-up (all new ones) never blocks Google sign-in. Google then
  creates its own account, because the sign-up may have been made by someone else.
- Google-only accounts can't add a password yet (see below).

### Accounts and identities

| Table             | Purpose                                                                   |
| ----------------- | ------------------------------------------------------------------------- |
| `users`           | UUID, username (unique, case-insensitive), display name, email, avatar, status, timestamps, `onboarded_at` |
| `auth_identities` | Sign-in methods, unique on `(provider, subject)`: `google` (subject = OIDC `sub`) or `password` (subject = normalized email, plus `password_hash`); a user may have several |
| `auth_tokens`     | SHA-256 of single-use email tokens (`reset_password`; old `verify_email` rows are only cleaned up), expiry, `consumed_at` |
| `user_sessions`   | Server-side sessions (SHA-256 of the cookie token, CSRF token, expiry)    |
| `ratings`         | Glicko-2 state per user and pool; see [RATINGS.md](RATINGS.md)            |

- Accounts are looked up **only** by `(provider, sub)`. They are never merged by email,
  verified or not. Two Google accounts that share an email address remain two Chessway users.
- The unique constraint plus a retry on `IntegrityError` mean concurrent or repeated callbacks
  can't create duplicate accounts.
- **Linking** (`/api/v1/auth/google?intent=link`, from Settings → Account) works only for a
  signed-in user. The flow cookie records that user's ID, and the callback must arrive with
  the same session. An identity that belongs to another user is refused (`identity_in_use`).
- **Registration** with email is described above. With Google, registration is the first Google sign-in. It creates the user with a suggested unique
  username and four unplayed rating pools, then sends them to `/onboarding` to confirm a
  username. Until they do, `<AuthGuard>` keeps them out of the app.
- A non-`active` account status (`suspended`, `deactivated`) blocks sign-in and invalidates
  existing sessions on their next request.

### Sessions

- The cookie holds an opaque 256-bit random token. Only its SHA-256 is stored, so a database
  leak does not yield usable cookies.
- Cookie flags: `HttpOnly`, `SameSite=Lax` and `Path=/`. In production it is also `Secure` and
  uses the `__Host-` prefix, which means no `Domain`.
- Expiry: a sliding idle timeout (`SESSION_IDLE_DAYS`, default 14) capped by an absolute
  lifetime (`SESSION_ABSOLUTE_DAYS`, default 30). Activity extends the idle deadline at most
  every 5 minutes.
- Every sign-in issues a fresh session and revokes the one the browser already had, which
  prevents session fixation.
- There are **no refresh tokens**. The session itself slides, so there is nothing to rotate.
  Logging out revokes the session server-side. `?everywhere=true` revokes every session of the
  user.

### CSRF

State-changing requests (`POST`, `PATCH`, `PUT`, `DELETE`) with a session cookie must pass two
checks:

1. **Synchronizer token.** `GET /auth/me` returns `csrf_token`, which is bound to the session.
   The frontend keeps it in memory and sends it as `X-CSRF-Token`
   (`services/api-client.ts` does this automatically).
2. **Origin check.** If the browser sends `Origin` (or `Referer`), it must be
   `PUBLIC_APP_URL` or one of `CORS_ORIGINS`.

`SameSite=Lax` adds a third layer. The OAuth start is a `GET` and is protected by the
`state`/PKCE binding to the browser's flow cookie, which also prevents login CSRF.
Anonymous email/password POSTs have no session token to check. They get the Origin check plus
JSON-only bodies (see *Security decisions*).

### Frontend

- `src/proxy.ts` (Next 16's renamed middleware) redirects visitors without a session cookie
  from every app route to `/login?next=…`. This check is only optimistic: the cookie is not
  validated there.
- `AuthProvider` (root layout) loads `/auth/me`. `<AuthGuard>` (the `(app)` layout) is the real
  gate. It handles expired or revoked sessions, sends users who haven't finished registration
  to `/onboarding`, and shows a retry screen when the API is down.
- Avatars come only from the provider (an HTTPS `*.googleusercontent.com` URL validated by the
  API) and render with `referrerPolicy="no-referrer"`. Users can switch to initials. Arbitrary
  avatar URLs are rejected.

## API

| Method & path                              | Auth          | Purpose                                     |
| ------------------------------------------ | ------------- | ------------------------------------------- |
| `GET /api/v1/auth/providers`               | —             | `{google, password, email_delivery, password_min_length}` |
| `POST /api/v1/auth/register`               | Origin        | `{email, username, password, password_confirm}` → `201` SessionInfo + cookie (signed in); `409 username_taken` / `email_taken`; `422` field errors |
| `POST /api/v1/auth/login`                  | Origin        | `{email, password}` → `200` SessionInfo + cookie; `401 invalid_credentials`; `403 account_disabled`; `429` |
| `POST /api/v1/auth/password/forgot`        | Origin        | `{email}` → `202` (generic)                 |
| `POST /api/v1/auth/password/reset/check`   | Origin        | `{token}` → `200` if usable (doesn't use it up) |
| `POST /api/v1/auth/password/reset`         | Origin        | `{token, password, password_confirm}` → `200`; revokes all sessions |
| `GET /api/v1/auth/username-availability`   | —             | Public availability check for the sign-up form |
| `GET /api/v1/auth/google?next=&intent=`    | — / session   | Start sign-in (`login`) or linking (`link`) |
| `GET /api/v1/auth/google/callback`         | flow cookie   | OAuth callback; redirects to the app        |
| `GET /api/v1/auth/me`                      | session       | User + CSRF token + expiry, or `401`        |
| `POST /api/v1/auth/logout?everywhere=`     | session, CSRF | Revoke this (or every) session; `204`       |
| `GET /api/v1/users/me`                     | session       | Own profile, ratings, linked identities     |
| `PATCH /api/v1/users/me`                   | session, CSRF | `username`, `display_name`, `avatar` (`provider`/`none`) |
| `GET /api/v1/users/username-availability`  | session       | `{available, reason: invalid/reserved/taken}` |

Usernames are 3–20 characters (letters, digits, `_` or `-`) and start with a letter. They are
unique regardless of case, and a list of reserved names (`admin`, `chessway`, route names, …)
is refused.

## Verifying against PostgreSQL

The unit tests use SQLite. Before relying on a change, run the PostgreSQL layers described in
[DEVELOPMENT.md](DEVELOPMENT.md#verifying-the-database-and-authentication):
`make test-postgres` (migrations, flows and races on a real server), `make smoke` (the running
stack through the Next.js proxy) and the manual browser checklist. Google sign-in in a real
browser additionally needs a Google Cloud OAuth client (top of this page). The automated tests
use a local fake of Google's endpoints.

## Maintenance

Run the token cleanup periodically, from cron or a systemd timer (no background service needed):

```sh
cd backend && .venv/bin/python -m app.modules.auth.maintenance
```

It deletes email tokens that expired or were used more than a day ago. It never deletes
accounts: earlier versions also removed sign-ups left unconfirmed for 7 days, but accounts
are now usable immediately, so that cleanup is gone.

## Not implemented (yet)

- Adding a password to a Google-only account, changing the password while signed in (use the
  reset flow), and changing the email address.
- Unlinking identities and listing active sessions per device.
- "Remember me". Every session uses the same idle/absolute lifetimes.
- A shared rate-limit store. The in-memory limiter is per process, so with several workers
  each one counts separately. Implement `RateLimiter` on Redis or PostgreSQL before scaling
  out, or also limit at the reverse proxy.
- A breached-password check (e.g. a k-anonymity lookup). Only a small built-in blocklist
  exists.
- A periodic purge of expired or revoked `user_sessions` rows. They are harmless, but they
  accumulate.
