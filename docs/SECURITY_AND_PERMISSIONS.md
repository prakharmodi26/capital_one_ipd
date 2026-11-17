# Security and permissions

## Security model

The MVP is an authenticated internal application. All active users can see all
active images, analyses, batches, and chats (and the review history, once review
exists). Roles control administration and state-changing actions, not record
tenancy.

Security checks belong in the API and worker. UI visibility is not an
authorization boundary.

## Permission matrix

| Capability | User | Admin |
| --- | ---: | ---: |
| View/download active images and thumbnails | Yes | Yes |
| View analyses, attempts (without raw replies) and batches | Yes | Yes |
| View/write shared chat | Yes | Yes |
| Create live submissions and draft batches | Yes | Yes |
| Upload into, start, cancel or retry the failed photos of a batch | Own batches | Any batch |
| Retry one failed photo | Own photos | Any photo |
| Reanalyze | Yes | Yes |
| View restricted raw model replies | No | Yes |
| Edit guideline or activate versions | No | Yes |
| Create/deactivate/reset users | No | Yes |
| Edit protected metadata | No | Yes |
| Schedule/restore deletion | No | Yes |
| View full administrative audit | No | Yes |
| Resolve `needs_review`, change a resolved verdict (deferred) | Resolve only | Yes |

"Own" means the user who uploaded the photo or created the batch. The API checks
it on every call (ADR 0011, ADR 0014); the UI only hides buttons. Everyone can
see every batch.

The review rows are deferred: there is no verdict and no review endpoint yet
(ADR 0015). When review returns, every verdict change requires a comment and
every stale concurrent change fails instead of overwriting a newer decision.

## Authentication

- Use email and password with no public registration.
- Hash passwords with Argon2id using reviewed parameters.
- Bootstrap the first admin from deployment configuration or a one-time CLI,
  never a hard-coded production credential.
- Use random opaque server-managed sessions.
- Send the session only in a `Secure`, `HttpOnly`, `SameSite` cookie.
- Never put session secrets in `localStorage` or `sessionStorage`.
- Rotate the session on authentication and material privilege change.
- Revoke all sessions when an account is deactivated or an admin performs a
  security-sensitive password reset. When a person changes their own password
  (which needs their current one), end their other sessions and rotate the
  current one.
- Add CSRF protection to state-changing cookie-authenticated requests.
- Apply sign-in rate limiting and safe generic credential errors.
- Sign in with email and password. Nobody can make their own account. An admin
  either makes it or approves a request for it. A requested password is
  scrambled as soon as it arrives, admins never see it, and it is deleted from
  the request once a decision is made.

Concrete session and password lifetimes must be configurable and finalized
during security review rather than silently embedded in domain code.

## Authorization

- Resolve the authenticated actor on every request.
- Check the required capability in the application/domain layer.
- Recheck permissions inside transactions for sensitive state changes.
- Workers accept identifiers and re-read authoritative state; they never trust
  permission claims placed in a queue payload.
- Deactivated users cannot create activity, but historical attribution remains.

## Upload security

- Accept only JPEG and PNG.
- Enforce the 20 MB limit before and during upload.
- Limit uploads per user: live uploads plus single-photo Retry presses at 30 per
  minute, batch photo uploads at 600 per minute. Over the limit the API returns
  `429 RATE_LIMITED` with `Retry-After`. The counters live in Redis; if Redis is
  unreachable uploads are allowed and a warning is logged.
- In a batch, a file that fails the checks is recorded as a rejected photo with
  a fixed safe reason; its bytes are not stored. Zip files are opened in the
  browser, never sent to the server.
- Decode the file and verify its actual type, dimensions, and validity.
- Reject decompression bombs and configured dimension/pixel limits.
- Generate object keys; never use filenames as paths.
- Preserve the original filename only as escaped metadata.
- Normalize orientation and strip EXIF metadata from derivatives, including the
  stored model copy and the display thumbnail.
- Read image metadata only from a fixed whitelist of numeric and enumerated
  fields. Never pass free-text metadata (descriptions, comments, software strings,
  camera make or model, XMP and IPTC text, filenames) to a model.
- Serve content with safe content types and disposition headers.
- Stream uploads and downloads through authenticated Django endpoints. The
  React frontend never receives object-storage credentials or object keys.
- Do not make the object-storage bucket public.

## Secrets

Keep these values outside source control:

- Session secrets.
- Database and Redis credentials.
- Object-storage credentials.
- Vision-model API credentials (`VISION_MODEL_API_KEY`, ADR 0016).

Validate required environment variables at process startup. Never send
privileged credentials to the browser or include them in logs, errors, queue
payloads, exports, or audit-event metadata.

## Untrusted model and guideline content

- Treat model output as untrusted until the reply checks succeed (normal stop
  reason, schema, every criterion answered once). A reply that fails fails the
  run at once; it is never repaired or re-asked.
- Show failed runs with a fixed safe message per error code, never provider text
  or exception text.
- Treat guideline Markdown, a generated answer card, image metadata, measurements,
  and the user's context and instructions as data within prompt boundaries. User
  context is length-limited, delimiter look-alikes are removed, and it is wrapped
  in a labeled block that cannot override the system rules.
- Treat the evidence and summary text the model writes as untrusted: never render
  it as markup, and do not rely on instructions about protected traits alone to
  keep age, gender or ethnicity wording out of it.
- Sanitize rendered Markdown and never render raw model HTML.
- Escape filenames, user comments, and chat messages in UI contexts.
- Do not execute URLs, scripts, or instructions contained in an image,
  guideline, model response, or chat message.
- Do not let the model invoke database or verdict-changing tools.

## Audit requirements

Audit at least:

- Sign-in success, generic invalid-credentials failure, and rate-limited
  rejection categories, plus sign-out. Failed sign-in metadata must not contain
  the submitted email, password, or client IP.
- User creation, role/status change, and password reset.
- Guideline creation, activation, and rollback.
- Review transitions and concurrency conflicts (once review exists).
- Reanalysis and manual retry of a failed photo.
- Batch start, cancel and retry of failed photos.
- Admin metadata edits.
- Deletion scheduling, restoration, and purge.
- Restricted raw-response access.

Use correlation IDs and safe metadata. Business audit events are append-only.
Access to the full audit log is admin-only.

## Deletion security

- Require an authenticated admin and non-empty reason.
- Hide scheduled targets from ordinary queries immediately.
- Disable chat and state-changing actions for scheduled targets.
- Allow restore only before the ten-day deadline.
- Make purge jobs idempotent and verify reference ownership before deleting a
  shared image blob.
- Retain only the approved minimal tombstone after purge.
- Do not copy purged content into application logs or retained exports.

Backup retention and physical backup-expiry behavior must be documented with
the production deployment because instant removal from immutable backups is not
part of the application transaction.

## Logging and observability

Logs may include IDs, state names, timings, sizes, and safe error categories.
They must not include:

- Passwords or password hashes.
- Cookies or session secrets.
- Image bytes or internal object-storage locations.
- Full guideline, prompt, model response, or chat content.
- Infrastructure credentials.

Restrict raw model replies in the database and admin API. They are kept on each
attempt, returned only to admins by `GET /analysis-runs/{id}/attempts`, and
never written to logs. Apply retention and access control appropriate to their
content.

## Deferred security capabilities

- Corporate single sign-on.
- External service API keys.
- Multi-tenant isolation.
- Compliance-specific retention controls.
- Fine-grained team or campaign permissions.

Adding any of these requires a threat-model and architecture update.
