# Phase 9: Testing and security audit

## Automated coverage

The backend CI pipeline runs Ruff, applies the complete Alembic migration chain against PostgreSQL 16, and runs the pytest suite. The suite includes API-level tests for customer/provider/admin workflows, authentication, resource ownership, notification and upload authorization, database schema, and fail-closed payment behaviour.

The Phase 9 security tests add explicit checks for anonymous access, role escalation, CSRF token enforcement, origin validation, session revocation, database role constraints, and the unconfigured payment gateway. A repeated health-request smoke test detects basic regressions. `tests/load/marketplace_smoke.js` provides a k6 profile that ramps to 10 virtual users and checks health/category discovery with p95 under 500 ms and failed requests under 1%; run it against a production-like deployment before treating those targets as measured.

The frontend CI matrix runs Vitest, ESLint, and production builds independently for customer, provider, and admin. Android CI runs JVM unit tests and assembles the debug APK. UI instrumentation tests require an emulator runner and are not represented as having run in the current hosted workflow.

## Security checks

Backend CI runs Bandit against application code and pip-audit against the pinned/resolved requirements set. Frontend CI runs npm audit against production dependencies. Dependabot is configured to keep Python, npm, Gradle, and GitHub Actions dependencies current.

## Explicit limitations and risk register

| Area | Current evidence | Remaining work |
| --- | --- | --- |
| Authentication | Argon2id password hashing, hashed session/token persistence, HttpOnly session cookie, CSRF checks for browser-origin mutations, role and ownership tests | Add rate limiting for login, password reset and verification endpoints; add session rotation/re-authentication policy |
| Authorization | Customer/provider/admin API integration and cross-role checks | Expand negative tests to every mutating route and every resource relationship |
| Database | PostgreSQL 16 migrations run in CI; schema and workflow tests run | Run concurrency/transaction stress tests on a production-like PostgreSQL instance |
| Payments | No live gateway or payment lifecycle is configured; gateway intentionally returns 503 and webhook verification fails closed | Select and approve a provider, then add signature, replay, idempotency, amount-integrity, refund and reconciliation tests before enabling payments |
| Uploads | Type/signature, size, storage isolation and owner-access tests | Malware scanning, durable object storage, retention/deletion, and signed-download policy |
| Load/performance | Repeated health smoke test and bounded API pagination | Execute the included k6 profile against a production-like deployment, then expand it to authenticated workflows, realistic data volumes, concurrency and saturation testing |
| Operations | CI dependency/static analysis and migration checks | Add centralized logs, alerting, backup/restore drills, incident response and secret rotation |

## Running checks locally

Backend:
```bash
ruff check .
ruff format --check .
alembic upgrade head
bandit -q -r app
pip-audit -r requirements.txt
pytest -q
```

Frontend, from each app directory:
```bash
npm ci
npm run test -- --run
npm run lint
npm run build
npm audit --omit=dev --audit-level=high
```

Android:
```bash
gradle :app:testDebugUnitTest :app:assembleDebug
```

Do not interpret a passing CI suite as a formal penetration test, compliance assessment, production load test, or proof that payment processing is secure. Those require an approved live architecture and dedicated test environment.
