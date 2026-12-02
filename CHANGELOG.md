# Changelog

All notable changes to this project are documented here.

## [0.11.0] - 2026-12-02

### Added
- Production Docker image with a non-root runtime, health check, and runtime-only dependencies.
- Database-aware readiness endpoint for deployment health checks.
- Configurable SameSite session and CSRF cookie attributes for HTTPS deployments.
- Provider-neutral deployment, migration, secret-management, upload-persistence, monitoring, and backup runbook.

## [0.10.0] - 2026-12-02

### Added
- Phase 9 authentication, authorization, CSRF, session-revocation, database-constraint, payment fail-closed, and API smoke regression tests.
- Bandit static security analysis and pip-audit dependency vulnerability checks in backend CI.
- Cross-platform testing and security audit report with explicit payment and load-testing limitations.

### Security
- CI now fails on reported application-code security findings or known vulnerable Python dependencies.

## [0.9.0] - 2026-12-02

### Added
- Persistent customer/provider in-app notifications with recipient-scoped read state and unread counts.
- Mailgun email notifications for new bids, accepted bids, completed jobs, and new reviews.
- Multipart uploads for profile images, provider verification documents, and job images.
- Private file downloads with ownership/job-participant/admin authorization, MIME signature validation, random storage keys, and a 10 MiB request limit.
- Public serving of only the currently selected active provider profile image.
- Admin listing of provider verification documents and upload/notification API documentation.

### Security and operations
- Files are stored outside the public web root with restrictive permissions; production must mount a durable private volume at `UPLOAD_STORAGE_DIR`.
- Email delivery failure does not roll back the persisted in-app notification.
- Malware scanning, retention/deletion automation, managed object storage, email retry workers, and notification preferences remain future operational work.


## [0.7.0] - 2026-11-28

### Added
- Admin-only dashboard and date-filtered analytics backed by PostgreSQL records.
- Searchable, paginated customer and provider administration with guarded account suspension/reactivation.
- Provider verification decisions with reviewer, timestamp, reason, and persistent status.
- Admin job oversight with safe cancellation of jobs that are still awaiting bids.
- Persistent dispute/support case queues, case status/priority/assignment management, and auditable support replies.
- Service category administration with soft deactivation to preserve historical references.
- Persistent platform settings and append-only administrative audit events.
- Admin API tests, PostgreSQL migration, and documented authorization/operational limits.

### Security
- All admin routes require an authenticated admin role; cookie-authenticated mutations enforce CSRF.
- Admin actions record actor, target, before/after values, reason, and request IP in the audit log.
- Admin users cannot suspend their own account through customer/provider account controls.
- Category deletion is implemented as soft deactivation; historical job/category references remain intact.

### Limitations
- Provider document upload/retrieval and evidence review remain unavailable until an approved storage contract exists.
- Payment refunds are not exposed because payment processing is not implemented.
- Support-case intake from customer/provider applications is not part of this admin API phase.


## [0.6.0] - 2026-11-27

### Added
- Provider profile read/update with server-side role and ownership enforcement.
- Provider service listing management against the canonical service catalogue.
- Persisted weekly availability schedules using an explicit IANA timezone.
- Eligible open-job discovery with privacy-safe location fields, filters, sorting, and cursor pagination.
- Provider bid submission and bid history with duplicate protection and optional proposed schedules.
- Accepted-job listing and optimistic-concurrency checks for completion transitions.
- Provider earnings summaries that separate pending quotes from agreed job amounts.

### Security
- Provider endpoints require an authenticated provider session and CSRF validation for mutations.
- Job discovery hides customer contact details and exact service addresses before a bid is accepted.
- Provider resource reads and mutations are scoped to the authenticated provider.

### Notes
- Payment records, payouts, withdrawals, and messaging remain outside this phase.

## [0.5.0] - 2026-11-27

### Added
- Database-backed service catalogue linked to service categories.
- Starter catalogue records for plumbing, electrical, cleaning, carpentry, and painting.
- Public service discovery with text/category filters and cursor pagination.
- Provider service-listing persistence linked to canonical catalogue service IDs.
- Public provider service data and provider directory filtering by service ID.

### Security
- Hide inactive catalogue services, inactive categories, and inactive provider listings from public discovery.

## [0.4.0] - 2026-11-27

### Added
- Public active service-category discovery with text and parent-category filtering.
- Public provider directory with search, category and location filters, and cursor pagination.
- Public provider profiles with a restricted allowlist of profile fields.
- Public marketplace API documentation and privacy/pagination tests.

### Security
- Conceal inactive, non-provider, and profile-less accounts from public provider lookup.
- Exclude private account, authentication, and verification evidence from public responses.

## [0.3.0] - 2026-11-27

### Added
- Customer and provider registration with Argon2id password hashing.
- Persistent, revocable PostgreSQL sessions and HttpOnly session cookies.
- Login, logout, and authenticated identity endpoint.
- Single-use email verification and password reset tokens stored as hashes.
- Mailgun email adapter with safe development/test suppression.
- Operator-only admin provisioning remains the only supported admin creation path.
- Authentication schema migration and configuration examples.

## [0.2.0] - 2026-11-27

### Added
- PostgreSQL connection configuration using SQLAlchemy 2 and psycopg 3.
- Initial user, customer, provider, admin, and service-category models.
- Alembic migration environment and initial schema migration.
- PostgreSQL-backed migration and schema checks in CI.
