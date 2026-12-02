# Production deployment

This guide prepares FixIt for a production host without binding the application to one hosting vendor. The repository does not contain production credentials or a selected hosting account, so provisioning, DNS, secret entry, billing, and live rollout must be completed by an authorized operator.

## Production topology

- One FastAPI service built from this repository's `Dockerfile`.
- PostgreSQL 16 or newer, managed by a database provider.
- Three independently deployed static Vite apps: customer, provider, and admin.
- A private, durable upload volume mounted at `UPLOAD_STORAGE_DIR`.
- HTTPS on every public endpoint.

Use custom domains under the same registrable domain where possible, for example `api.example.com`, `app.example.com`, `provider.example.com`, and `admin.example.com`. This keeps cookie requests same-site while allowing separate origins. Replace every example hostname with domains you control.

## 1. Provision PostgreSQL

Create a production PostgreSQL database (16+). Configure:
- TLS connections and network allow-listing/private networking.
- A dedicated least-privilege application user.
- Automated daily backups and point-in-time recovery where supported.
- A documented retention period and a tested restore procedure.

Set `DATABASE_URL` to the provider's connection string using the `postgresql+psycopg://` SQLAlchemy scheme. Do not commit the URL.

## 2. Configure API environment

Set these values in the hosting provider's encrypted environment/secrets manager:

| Variable | Production setting |
| --- | --- |
| `APP_ENV` | `production` |
| `APP_VERSION` | Keep aligned with the backend release |
| `DEBUG` | `false` |
| `DATABASE_URL` | Production PostgreSQL URL |
| `PUBLIC_API_URL` | Public HTTPS API origin, e.g. `https://api.example.com` |
| `ALLOWED_ORIGINS` | Exact customer, provider, and admin origins, comma-separated, no trailing slash |
| `COOKIE_SECURE` | `true` |
| `COOKIE_SAMESITE` | `lax` for sibling subdomains on the same site; `none` only when genuinely cross-site, and then Secure is mandatory |
| `SESSION_TTL_HOURS` | Approved session lifetime |
| `MAILGUN_API_KEY` | Mailgun secret |
| `MAILGUN_DOMAIN` | Verified Mailgun sending domain |
| `MAILGUN_FROM` | Verified sender identity |
| `UPLOAD_STORAGE_DIR` | Private durable mount, e.g. `/var/lib/fixit/uploads` |

Never use `*` for credentialed CORS. Do not add URL paths or trailing slashes to `ALLOWED_ORIGINS`; entries must be browser origins only. Keep the session cookie HttpOnly. The CSRF cookie remains readable by the browser client by design, and mutations must continue to send `X-CSRF-Token`.

Cross-site cookies can be blocked by browser third-party-cookie policies even with `SameSite=None`. Prefer same-site custom domains rather than relying on unrelated free-host subdomains.

## 3. Build and deploy the API

Build the image from the backend repository root:

```bash
docker build -t fixit-api .
```

Run the service with the production environment and a persistent private upload mount. Configure the platform's health check to:

```text
/api/v1/health/ready
```

The container listens on `0.0.0.0` and uses the platform-provided `PORT` (default 8000). The readiness check returns HTTP 503 when PostgreSQL cannot be reached; `/api/v1/health` is a process-level liveness check.

Run migrations as a one-off release/pre-deploy command, after the database is reachable and before routing traffic to the new application version:

```bash
alembic upgrade head
```

Do not run migrations independently in every web replica at application startup. Keep the previous image available for rollback and take/verify a database backup before schema-changing releases.

## 4. Deploy the three web apps

Deploy each folder as a separate static site. Each has its own `package.json`; there is no root npm workspace.

| App | Project root | Install/build command | Output |
| --- | --- | --- | --- |
| Customer | `fixit-customer` | `npm ci && npm run build` | `dist` |
| Provider | `fixit-provider` | `npm ci && npm run build` | `dist` |
| Admin | `fixit-admin` | `npm ci && npm run build` | `dist` |

Set `VITE_API_BASE_URL=https://api.example.com/api/v1` separately on all three projects. Set the customer/provider cross-app URL variables to their deployed HTTPS origins where the app uses them. Vite variables are public and become part of the browser bundle; never put credentials or private keys in them.

Configure SPA fallback/rewrite rules to serve each app's `index.html` for application routes. The apps use hash-based navigation, but a fallback also protects future path-based routes.

## 5. Build the Android release against production

The debug build retains the Android emulator default for local development. Release builds require an explicit HTTPS API URL:

```bash
FIXIT_API_BASE_URL=https://api.example.com/api/v1/ gradle :app:assembleRelease
```

On PowerShell:

```powershell
$env:FIXIT_API_BASE_URL = "https://api.example.com/api/v1/"
gradle :app:assembleRelease
```

A release APK built without a configured HTTPS API URL must fail rather than silently target an emulator. Configure Android signing credentials in the CI secret store before distributing a signed APK/AAB. Do not commit keystores or signing passwords.

## 6. Production smoke test

After deployment, verify all of the following against the public HTTPS URLs:

1. `GET /api/v1/health` returns HTTP 200.
2. `GET /api/v1/health/ready` returns HTTP 200 while PostgreSQL is reachable and 503 when it is unavailable.
3. `GET /docs` is reachable only if the team has decided to expose interactive API docs publicly; otherwise disable/protect it at the host or application layer before launch.
4. Browser preflight requests from each exact frontend origin return the expected CORS headers with credentials enabled.
5. Register/login, `GET /auth/me`, CSRF-protected mutation, logout, and session-expiry behavior work from customer and provider origins.
6. Admin login rejects non-admin roles; admin endpoints reject unauthorized users.
7. Mailgun verification/reset emails arrive.
8. Upload, private download, ownership checks, and file persistence survive an API restart/redeploy.
9. Customer/provider/admin workflows are tested against the deployed API. Do not treat screens still backed by demo fixtures as production-connected.
10. Android release points to the HTTPS API and can authenticate and make an authenticated mutation.

## 7. Monitoring, backups, and incident response

Enable provider-side uptime/health monitoring for `/api/v1/health/ready`, retain application and database logs, alert on repeated 5xx responses, database connection failures, disk pressure, and backup failures. Never log passwords, session cookies, CSRF tokens, reset tokens, Mailgun keys, or uploaded file contents.

Document an owner and retention period for:
- PostgreSQL automated backups and point-in-time recovery.
- Private upload volume backups.
- A periodic restore drill into an isolated environment.
- Rollback to the last known-good application image.

The application currently stores upload bytes on a private local filesystem. An ephemeral container filesystem is not production-safe. Mount durable storage and ensure it is backed up; multiple API replicas must share the same durable upload store or use a future approved object-storage adapter.

## Operator-owned items still required

The following cannot be completed from repository access alone: choose the hosting/database providers and regions, create paid/free resources, attach custom domains and DNS, enter real secrets, configure billing, turn on provider-managed backups/alerts, run migrations against the production database, and execute the live workflow checks. Record the actual API/web/mobile release URLs and backup/restore evidence before closing the deployment issue.
