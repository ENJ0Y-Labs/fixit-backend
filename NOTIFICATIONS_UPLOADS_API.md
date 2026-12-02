# Notifications and uploads API

All routes use the `/api/v1` prefix. Cookie-authenticated mutations require `X-CSRF-Token`. The server derives the current account and role from the authenticated session.

## In-app notifications

- `GET /customer/me/notifications?limit=30`
- `PATCH /customer/me/notifications/{notificationId}`
- `GET /provider/me/notifications?limit=30`
- `PATCH /provider/me/notifications/{notificationId}`
- `GET /admin/me/notifications?limit=30`
- `PATCH /admin/me/notifications/{notificationId}`

A feed response is:

```json
{
  "data": {
    "items": [
      {
        "id": "uuid",
        "type": "NEW_BID",
        "title": "You received a new bid",
        "body": "A provider submitted a bid for your job.",
        "url": "/jobs/uuid",
        "read": false,
        "createdAt": "2026-12-02T10:00:00+00:00",
        "emailStatus": "SENT"
      }
    ],
    "unreadCount": 1
  }
}
```

Mark a notification read or unread with `PATCH` and `{ "read": true }`. A user can only read or update their own notifications. The backend currently creates notifications for a new provider bid, accepted bid, completed job, newly submitted review, and provider verification document upload (to active admins).

Email is sent through the existing Mailgun adapter. If Mailgun is not configured in development/test, email delivery is marked `SUPPRESSED`; in production it is marked `FAILED` and logged. Notification persistence is independent of email delivery. Delivery is synchronous in this MVP; a durable retry worker and notification preferences are not yet implemented.

## Uploads

- `POST /uploads` (multipart form: `file`, `purpose`, optional `jobId`)
- `GET /uploads?jobId={jobId}` (optional `purpose` filter)
- `GET /uploads/{uploadId}` (private file download)
- `GET /public/uploads/{uploadId}` (only the currently selected active provider profile image)
- `GET /admin/providers/{providerId}/documents` (admin-only document metadata)

Supported purposes:

| Purpose | Allowed owner | Access |
| --- | --- | --- |
| `PROFILE_IMAGE` | Customer, provider, admin | Owner-only, except current active provider avatar |
| `PROVIDER_DOCUMENT` | Provider | Provider and admin |
| `JOB_IMAGE` | Job customer or accepted provider | Job participants and admin |

The upload response contains the upload ID, purpose, filename, detected content type, byte size, and download URL. Job image uploads require `jobId`. Provider documents do not accept a job ID.

Only PDF, JPEG, PNG, and WebP are accepted. Provider documents must be PDF/JPEG/PNG; profile images must be JPEG/PNG/WebP. The server validates file signatures rather than trusting the browser's MIME declaration, streams the request with a 10 MiB limit, generates an unguessable storage key, and stores files outside the public web root. Private downloads require authentication and ownership or job participation; admins can review provider documents. Responses set `X-Content-Type-Options: nosniff` and private downloads are not cacheable.

### Storage deployment

The current adapter writes to `UPLOAD_STORAGE_DIR` (default `var/private-uploads`) with restrictive file permissions. This is a private local-filesystem MVP, not a managed object-storage service. Production must mount a durable private volume at this path, back it up, restrict host access, and use HTTPS. Multiple API instances need shared storage. Malware scanning, retention/deletion workflows, and a managed object-storage adapter remain future operational work. Never expose this directory through static-file hosting.

Messaging and chat notifications remain excluded until their product requirements are approved.
