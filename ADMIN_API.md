# Admin API

All routes are prefixed with `/api/v1`. Admin endpoints require an authenticated session whose user role is exactly `admin`. The backend never trusts frontend visibility checks.

## Authentication and mutations

- Authenticate using the existing `POST /auth/login` flow. Admin accounts are provisioned by an authorized operator; public registration cannot create admins.
- Reads require a valid active session.
- Cookie-authenticated mutations validate the configured CSRF cookie/header pair and the request origin when an Origin header is present.
- A non-admin receives `403 FORBIDDEN`; an absent/expired session receives `401`.
- Mutations return the canonical persisted record and write an audit event in the same database transaction.

## Response and pagination

Success responses use `{"data": ...}`. Lists return `{"data":{"items":[],"total":0,"nextCursor":null}}`.

List endpoints accept `limit` (bounded to 1–100) and opaque `cursor`. The current cursor encodes an offset; clients must treat it as an opaque string and not construct it. Changing a filter starts a new pagination sequence, so clients should clear the previous cursor.

Errors use FastAPI's `detail` object with stable `code` and `message` fields. Common statuses are 401 unauthenticated, 403 forbidden, 404 unavailable resource, 409 state conflict, and 422 invalid input.

## Dashboard and accounts

| Method | Route | Behavior |
| --- | --- | --- |
| GET | `/admin/dashboard` | Live account, job, verification, open-case, and category counts |
| GET | `/admin/customers` | Search by name/email/phone; filter `status=active|suspended`; cursor pagination |
| GET | `/admin/customers/{customerId}` | Read one customer and their job count |
| PATCH | `/admin/customers/{customerId}` | Change `isActive` with a required reason |
| GET | `/admin/providers` | Search/filter providers by account status and verification status |
| GET | `/admin/providers/{providerId}` | Read provider account, service area, category, and verification state |
| PATCH | `/admin/providers/{providerId}` | Change `isActive` with a required reason |

Account update body:

```json
{"isActive": false, "reason": "Repeated policy violations"}
```

Only customer/provider account status can be changed through these routes. Admin accounts are not manageable through customer/provider endpoints. Admins cannot deactivate their own session through these account controls.

## Provider verification

| Method | Route | Behavior |
| --- | --- | --- |
| GET | `/admin/verifications` | List providers and current verification status; supports search/status filters |
| POST | `/admin/verifications/{providerId}/decision` | Persist a review decision, reviewer, timestamp, and reason |

Decision body:

```json
{"decision": "APPROVED", "reason": "Identity reviewed by operations"}
```

Allowed decisions: `APPROVED`, `REJECTED`, `NEEDS_INFORMATION`. Providers without a verification record appear as `PENDING_REVIEW`.

**Evidence limitation:** this phase does not accept, store, or retrieve identity documents. The current provider model and upload contract do not define an approved private-document storage workflow. A decision therefore records the admin's review outcome and reason only; do not treat the API as proof that documents were uploaded or independently verified.

## Jobs

| Method | Route | Behavior |
| --- | --- | --- |
| GET | `/admin/jobs` | Search by title/description/location; filter by status/category; paginate |
| GET | `/admin/jobs/{jobId}` | Read job and associated customer/provider contact context |
| PATCH | `/admin/jobs/{jobId}` | Cancel a job that is still `AWAITING_BIDS` |

Cancellation body:

```json
{"status": "CANCELLED", "reason": "Customer safety report"}
```

Cancellation also declines pending bids. Jobs already in progress, completed, or cancelled cannot be force-transitioned through this endpoint. Payment/refund actions are not available.

## Disputes and support

| Method | Route | Behavior |
| --- | --- | --- |
| GET | `/admin/disputes` | List/filter dispute cases |
| GET | `/admin/disputes/{disputeId}` | Read a dispute and its message history |
| PATCH | `/admin/disputes/{disputeId}` | Change status, priority, or assignment |
| GET | `/admin/support-cases` | List/filter support cases |
| POST | `/admin/support-cases/{caseId}/messages` | Append an admin response |

Case update body:

```json
{
  "status": "UNDER_REVIEW",
  "priority": "HIGH",
  "assignedToMe": true,
  "reason": "Assigned for investigation"
}
```

Allowed statuses: `OPEN`, `UNDER_REVIEW`, `WAITING_CUSTOMER`, `WAITING_PROVIDER`, `RESOLVED`, `CLOSED`. Priorities: `LOW`, `NORMAL`, `HIGH`, `URGENT`.

Support reply body:

```json
{"message": "We are reviewing the reported issue."}
```

Replies are stored as admin-authored case messages and audited. This phase provides admin case operations; customer/provider case-intake endpoints and outbound message delivery are not included. Refunds and payment decisions are not implied by resolving a case.

## Categories

| Method | Route | Behavior |
| --- | --- | --- |
| GET | `/admin/categories` | Search and filter active/inactive categories |
| POST | `/admin/categories` | Create category |
| PATCH | `/admin/categories/{categoryId}` | Update category fields |
| DELETE | `/admin/categories/{categoryId}` | Soft-deactivate category |

Create body:

```json
{
  "name": "Electrical",
  "slug": "electrical",
  "description": "Electrical repairs",
  "parentId": null,
  "sortOrder": 10
}
```

Delete is deliberately a soft deactivation. Existing services and historical jobs keep their category references. Category parent IDs are validated and hierarchy cycles are rejected.

## Analytics and settings

| Method | Route | Behavior |
| --- | --- | --- |
| GET | `/admin/analytics?days=7` | Reporting period, registrations, job activity/status/category breakdown |
| GET | `/admin/analytics?days=30` | Same report for 30 days |
| GET | `/admin/analytics?days=90` | Same report for 90 days |
| GET | `/admin/settings` | Read persisted platform settings |
| PATCH | `/admin/settings` | Replace the settings object |

Settings update body:

```json
{
  "settings": {
    "supportEmail": "support@example.test",
    "defaultRegion": "NG"
  }
}
```

Analytics returns `estimatedRequestedBudgetKobo`, explicitly labelled as customer-requested job budgets. It is not revenue, paid volume, provider earnings, or cash collected. Payment processing is not implemented.

## Audit history

| Method | Route | Behavior |
| --- | --- | --- |
| GET | `/admin/audit-events` | Search audit history by `resource_type` and/or `action`; paginate |

Each event records actor ID, action, resource type/ID, before/after snapshots, reason, request IP, and timestamp. There are no update/delete endpoints for audit records. Database operators remain trusted infrastructure administrators; application immutability is not a substitute for database-level tamper-evident storage.

## Operational limits

- All admin reads and writes are server-authorized.
- All mutations are CSRF-protected for cookie sessions.
- Money values remain integer kobo.
- No public admin registration, account editor, document upload/storage, refund, payment operation, or support-case intake is introduced by this phase.
- Existing React and Android admin API clients already declare the corresponding routes. Their screens still use local demo fixtures until a separate frontend/mobile integration task connects them to this backend.
