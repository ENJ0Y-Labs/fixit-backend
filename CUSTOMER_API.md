# Customer API contract

All routes are relative to `/api/v1` and require a valid session cookie. Customer routes enforce the `customer` role and scope every job/favorite query to the authenticated user. Mutating requests use the existing CSRF cookie/header validation when an Origin header is supplied.

## Profile

- `GET /customer/me`
- `PATCH /customer/me`

Editable fields: `displayName`, `defaultCity`, and `defaultState`. Email, phone, role, verification and account status are read-only. Responses use `{ "data": { ... } }`.

## Jobs

- `GET /customer/me/jobs?limit=50&cursor=<opaque>`
- `POST /customer/me/jobs`
- `GET /customer/me/jobs/{jobId}`
- `PATCH /customer/me/jobs/{jobId}`
- `POST /customer/me/jobs/{jobId}/cancel`
- `GET /customer/me/jobs/{jobId}/bids`
- `POST /customer/me/jobs/{jobId}/bids/{bidId}/accept`

Create/update fields: `title`, `category` (active category UUID, slug, or case-insensitive category name), `description`, `urgency` (`LOW`, `NORMAL`, `HIGH`, `URGENT`; the current customer form's `normal`, `urgent`, and `asap` values are normalized), `preferredDate`/`date`, `preferredTime`/`time`, `serviceLocation`/`location`, and `budget`. The current customer form submits budget in naira as a decimal number with at most two decimal places. The API converts it to integer kobo before persistence; responses include `budget` as a two-decimal naira string and `budgetKobo` as the canonical integer. No floating-point amount is stored.

New jobs start as `AWAITING_BIDS`. Only jobs in that state can be edited or cancelled. The backend exposes `cancel` and `edit` in `availableActions` only for that state. Cancellation changes the status to `CANCELLED`.

List responses use `{ "data": { "items": [], "nextCursor": null } }`. Cursor pagination sorts by creation time and UUID descending. Single-resource responses use `{ "data": { ... } }`.

## Bids and acceptance

Bids are stored in the canonical `bids` table with integer `amount_kobo`, provider identity, message, estimated days, and `PENDING`, `ACCEPTED`, or `DECLINED` status. The customer can only list bids for a job they own. A bid can be accepted only while its job is `AWAITING_BIDS` and the bid is pending and belongs to that job.

Acceptance runs in a transaction while locking the job row: the job becomes `IN_PROGRESS`, the selected bid becomes `ACCEPTED`, the provider and agreed kobo amount are recorded, and competing pending bids become `DECLINED`. This prevents accepting multiple bids for one job. Provider bid submission is intentionally not part of this customer phase; the provider phase must write to this same bid contract.

## Reviews

- `POST /customer/me/jobs/{jobId}/review`

Reviews are allowed only for a job owned by the authenticated customer when its status is `COMPLETED` and an accepted provider is recorded. A job may receive one review. Request:

```json
{ "rating": 5, "comment": "Excellent work.", "anonymous": false }
```

Rating must be an integer from 1 to 5. Comment is optional and limited to 2,000 characters. Anonymous reviews display as “Anonymous customer”; the customer identity remains stored for authorization and moderation. The response contains the review ID, job ID/title, rating, comment, anonymity flag, and creation timestamp. Photo uploads are not supported.

## Payment placeholder

- `POST /customer/me/jobs/{jobId}/payment-intents`

This route verifies customer ownership and then returns HTTP 503 with `PAYMENT_PROVIDER_UNCONFIGURED`. It creates no transaction and must not be presented as a successful checkout. A provider, collection timing, escrow/release model, commission, and refund rules must be approved before this endpoint can initialize a real payment.

## Notifications and uploads

- `GET /customer/me/notifications`
- `PATCH /customer/me/notifications/{notificationId}` with `{ "read": true }` or `{ "read": false }`.
- `POST /uploads` multipart with `purpose=PROFILE_IMAGE` or `purpose=JOB_IMAGE`; job images require `jobId`.
- `GET /uploads?jobId={jobId}` lists authorized job attachments; `GET /uploads/{uploadId}` downloads an owned/participating private file.

Customer profile responses include `avatarUrl`. Customer profile images remain private to the owner. See [Notifications and uploads API](./NOTIFICATIONS_UPLOADS_API.md) for validation and access rules.

## Favorites

- `GET /customer/me/favorites`
- `PUT /customer/me/favorites/{providerId}`
- `DELETE /customer/me/favorites/{providerId}`

Only active provider accounts with a provider profile can be favorited. Repeated PUT requests are idempotent. DELETE succeeds when the favorite is already absent. The database enforces one favorite per customer/provider pair.

## Errors and privacy

Errors use FastAPI's existing `detail.code` and `detail.message` format. Not-found responses intentionally conceal resources that do not belong to the current customer. No customer or provider contact details are returned in job, bid, or favorite summaries. Live payment processing, escrow, and messaging remain unavailable. Review creation and role-scoped notifications/uploads are implemented.
