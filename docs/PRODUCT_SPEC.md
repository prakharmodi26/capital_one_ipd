# Product specification

## Document status

- **Status:** Approved for MVP implementation.
- **Audience:** Product, design, engineering, QA, and coding agents.
- **Product scope:** One company and one brand deployment.
- **Language:** English only.

This document defines required behavior. The guideline grammar, the decision
policy that would turn rule levels into a verdict, and the detailed model-output
schema remain evolving contracts. The team will version them and refine them
during implementation. Open questions are listed in
`research/answer-card-research.md`; they are not decisions.

**Current scope.** The product ends at one validated level and justification per
rule of the answer card (`decisions/0019-rule-levels-one-rule-per-call.md`): no
overall score, no verdict, no per-rule Passed/Failed, and no human-review queue
for now (`decisions/0015-verdict-human-review-and-measurements-deferred.md`).
Sections marked *deferred* describe the target for when verdicts and review
return. Pixel measurements are built last.

## Reference prototype

`prototype/` is the prototype built for this product. It runs the whole
guideline-to-answer-card and photo-analysis flow end to end against the real
model, and it is the reference for the application: every capability listed in
`prototype/README.md` must exist in the application (`backend/` and
`frontend/`). Where this document and the prototype differ, this document wins
and the difference is recorded as a decision or an open question.

## Product summary

The Brand Image Alignment Platform accepts photographs and evaluates them
against the active brand guideline. Each guideline version carries an answer
card, the brand's photo rules, written by an admin (or built from the guideline
text); every photo is judged on every rule as meets, mixed or misses. The platform stores the image
and structured analysis, displays the result in shared history, and provides a
shared chat for follow-up questions. Once a decision policy exists it can route
uncertain cases to a shared human-review queue (deferred).

The platform advises and records. It does not publish images, approve external
campaigns, or trigger downstream actions.

## Goals

- Give users a consistent, explainable assessment of brand alignment: a level
  and a reason for each rule of the guideline.
- Minimize harmful false approvals. Experiments show the model still misses
  some photos that break a rule, so levels are advice until calibration data exists;
  routing uncertainty to human review is deferred with the verdict.
- Support interactive single-image work and durable bulk processing.
- Preserve complete provenance for guideline, model, prompt, schema, and human
  decisions.
- Let administrators safely test, activate, and roll back brand guidelines.
- Keep every shared record understandable and auditable over time.
- Establish an architecture that can scale without complicating the MVP.

## Non-goals

- Hosting, tuning, or operating the vision model.
- Managing evaluation or training datasets in the application database.
- Fine-tuning a model.
- Supporting multiple companies or brands in one deployment.
- Publishing images or integrating with a content-publishing workflow.
- Corporate single sign-on or external machine clients in the MVP.
- Private chats, coordinate annotations, videos, PDFs, GIFs, or HEIC files.
- Judgments that need more than one image: campaign-level color rhythm and
  representation of customers. Image sourcing and licensing cannot be seen in
  pixels. The live-event exception and similar circumstances are handled through
  the context a user gives with an image.
- Inferring protected traits such as race, gender, or age from faces.
- Email or Slack notifications in the MVP.
- Webhooks, server-side ZIP uploads (a zip is opened in the browser), or bulk
  verdict overrides.

## Terminology

| Term | Meaning |
| --- | --- |
| Guideline | Versioned Markdown instructions that define brand expectations. |
| Answer card | The versioned rules saved with a guideline version (`card-meta-4`). The admin writes them, builds them from Markdown in the suggested format, or reviews an AI draft. |
| Rule | One brand quality judged for an image: one entry of the answer card, with a name, the kind of photo it applies to, and Meets, Misses, Mixed and Not a fault points. Earlier drafts called it a criterion, field or characteristic. |
| Level | A rule's answer: meets, mixed or misses, or "Can't assess" or "Not applicable". Always with a justification. |
| Photo summary | The fixed, unscored description of every photo: content, vibe and mood, sentiment, mood words. Display only; it never changes a rule's level. |
| Older format | Results scored 0 to 100 per criterion (`result-1`) and cards with scores, weights or "what to look for" lines (`card-meta-2`, `card-meta-3`). They stay stored and readable, never rewritten. |
| Context | Instructions and information a user gives with a submission. |
| Analysis run | One analysis of one submission with pinned versions. It has one or more tries. |
| Attempt | One try of a run: its outcome, error code, latency and raw model replies. Never edited. |
| Computed verdict | Backend-derived `aligned`, `not_aligned`, or `needs_review`. Deferred. |
| Current verdict | Latest valid human decision, or computed verdict if none exists. Deferred. |
| Submission | A live or batch record that owns independent history and deletion. |
| Review event | Immutable human transition from one verdict to another. Deferred. |
| Rejected photo | A file sent to a draft batch that failed the upload checks; recorded with its reason, nothing stored. |
| Primary run | Latest successful analysis run for a submission. |
| Shared chat | Conversation attached to one analysis run and visible to all users. |

## Roles

### User

A user can:

- Sign in and sign out.
- Upload live images and create bulk batches.
- See and download every active image.
- See every analysis and every batch.
- Ask questions in the shared chat.
- Reanalyze an image.
- Retry a failed photo they uploaded.
- Start, cancel and retry the failed photos of a batch they created, and upload
  into their own draft batch.
- Resolve an item whose current verdict is `needs_review` (deferred).

A user cannot:

- Change `aligned` or `not_aligned` after a human has resolved it (deferred).
- Retry a failed photo or change a batch that someone else made.
- Edit image or batch metadata reserved for administrators.
- Manage users or guidelines.
- Delete records.

### Admin

An admin has all user capabilities and can:

- Create, deactivate, and reset passwords for users.
- Edit, test, activate, export, import, and roll back guidelines.
- Edit allowed image and batch metadata.
- Retry any failed photo and upload into, start, cancel or retry any batch.
- Change any verdict, including returning it to `needs_review` (deferred).
- View complete administrative audit information and raw model replies.
- Schedule deletion, restore records during the grace period, and manage the
  recently deleted view.

## Authentication and accounts

- Accounts use unique email addresses and immutable usernames.
- There is no public sign-up.
- Deployment configuration creates the initial admin.
- Admins create and deactivate subsequent accounts.
- Browser authentication uses server-managed secure cookies.
- Without email integration, an admin performs password resets.
- Deactivation preserves the user's historical uploads, messages, reviews, and
  immutable username attribution.
- Anyone can ask for an account, but it only exists once an admin approves it.
- Deployment configuration creates the first admin.
- After that, admins make, approve, and turn off accounts.
## Guideline management

- There is exactly one active guideline version at a time.
- An admin edits or imports Markdown in a syntax-highlighted code editor.
  **Start from template** inserts the recommended format: a title, one `##`
  heading per rule, an optional `Applies to:` line (every photo when absent),
  and labelled bullets: `- Meets:` and `- Misses:` (one or more each),
  `- Mixed:` and `- Not a fault:` (optional). The template's worked examples are
  Capital One rules. Markdown can use any format when saved.
- The editor supports exporting Markdown for portability.
- Unsaved edits and tests are temporary.
- The admin can test a candidate with an uploaded JPEG or PNG and a temporary
  chat without adding it to ordinary history. The test judges the rules in the
  editor, which must be valid to run it.
- Closing or refreshing the editor discards temporary test results and chat.
- `Save and use` creates an immutable version and activates it atomically.
- Concurrent stale saves fail with a conflict warning.
- An admin can reactivate an older immutable version.
- Every activation and rollback is audited.
- Guideline changes never reprocess existing submissions automatically.
- Every analysis displays the guideline version it used.
- Every newly saved version carries its rules. The admin writes them in a form
  (one box per point, rules collapsible to a summary line) or edits the same
  rules as JSON. The editor derives a hidden internal ID from the name when a
  rule is created and keeps it on rename. Markdown is optional. **Build rules
  from guideline** fills the rules from the recommended format by plain code,
  with no model, and lists any text it could not place. The editor says which
  rule lacks a name, a Meets point or a Misses point, or shares its name with
  another rule (names are compared ignoring case and surrounding spaces).
- As a secondary path, **draft rules from the guideline with AI** asks the model
  for rules in the same format; the draft fills the same editor for review.
  Rules are never regenerated silently.
- A version whose rules are in an older format stays readable and can be
  reactivated, but photos cannot be analyzed with it until an admin saves its
  rules again; uploads and batch starts say so.

The Markdown format is a suggestion, never enforced. Rule changes never require
database schema changes.

## Live analysis

1. An authenticated user selects one JPEG or PNG of at most 20 MB and may add
   instructions and context (see Instructions and context).
2. The system validates and stores the image.
3. The system creates an asynchronous, high-priority analysis job and pins the
   active guideline version at submission time. It refuses the upload when the
   active version has no answer card (`NO_ANSWER_CARD`), its card is in an older
   format (`ANSWER_CARD_OUTDATED`), or the user is over the
   upload rate limit (30 live uploads and retries per minute).
4. The UI displays durable progress and polls for completion.
5. The worker calls the provided vision model once per rule, all at once, plus
   one "what kind of picture is this" check when a rule applies to a kind of
   photo, plus one photo summary call, and checks every reply. A broken or cut-off reply fails
   the run at once; there is no automatic repair. A connection error, timeout,
   429/5xx or a full model-call cap puts the run back on the queue with a retry
   time, up to 3 tries in total.
6. The UI opens the result and its shared chat, which opens with the analysis
   and the answer to the user's instructions (see Shared chat).

If the run fails, it becomes `failed` with a stable error code, a safe message
and whether a retry is likely to help, and the uploader or an admin can retry it. A
partial or invalid analysis never becomes a successful result.

## Bulk analysis

- A batch is a draft that takes up to 1,000 photo records. The browser uploads
  one photo per request, a few at a time, and opens zip files itself; the server
  never accepts a zip.
- A photo is accepted when it is a real JPEG or PNG, at most 20 MB and 40 MP,
  that decodes. Any other file is recorded on the batch as a rejected photo with
  its reason, so it still shows after a refresh. Invalid files never block valid
  ones.
- Start, with optional context, pins the active guideline, locks membership and
  queues every accepted photo. It is refused when there are no accepted photos
  or the active guideline has no answer card or one in an older format.
- Batch photos share the workers fairly between users: round-robin, oldest batch
  first within a user. Live jobs have priority over queued batch jobs but never
  interrupt running inference.
- While the model is down, batch photos wait without using up their tries and
  the batch says it is waiting for the model.
- Cancelling a batch cancels queued and waiting photos at once; running analyses
  finish. The creator or an admin can retry the failed photos, which go back
  through the fair rotation.
- Everyone can see every batch. Only the creator or an admin can upload into,
  start, cancel or retry a batch.
- The batch reports progress derived from the photos' durable states (queued,
  processing, succeeded, failed, cancelled) and lists its photos with their
  status. A batch is completed when no photo is queued or processing (every
  photo is succeeded, failed, cancelled or rejected).
- Batch lists are newest first and can be filtered by creator and status.
- Renaming a batch, editing its notes, and CSV and JSON export come later.
- Email completion notification is a stretch feature, not an MVP requirement.

## Instructions and context

- A user can give instructions and context with a submission: in live mode for
  that one image, in batch mode for every image in the batch.
- The analysis receives them as clearly delimited user-provided context in every
  rule call and in the photo summary call, which returns a short response to the
  user, addressing what they asked. They guide what the analysis looks at and can
  explain circumstances such as a live event; they never change the guideline
  version, the rules, output schema, or verdict policy, and they do not replace
  what is visible.
- The text is optional, at most 2,000 characters, stored with each analysis run
  and shown with the result. A reply to the user answers from what is visible
  and never judges pass or fail.

## Analysis result

Every successful analysis includes:

- The photo summary: what is in the picture, its vibe and mood, a sentiment label
  with a short analysis, and mood words. It is descriptive and never a gate: it
  comes from its own model call and never changes a rule's level. A run saved
  without one shows no summary.
- A short response to the user when instructions or context were given.
- One answer for each rule of the pinned answer card: meets, mixed or misses, or
  "Can't assess" (the photo does not show enough) or "Not applicable", with a
  justification that refers to people, objects, locations, or whole-image
  qualities by description. A rule for a kind of photo the photo is not is shown
  as not applicable with that reason. The result groups the rules by level:
  misses first, then mixed, meets, can't assess and not applicable.
- No overall score, weight, must-pass flag, confidence, percentage or mood word
  pairs. Raw model output may be stored for analysis and is never shown
  outside the admin's raw replies.
- The photo's file facts (format, size, whether it has camera data or a color
  profile), shown plainly, with "none" when absent.
- No overall verdict until a decision policy is decided.
- A result saved in the older format shows its stored answers plainly, with a note
  that it was scored out of 100 in an older format.
- Complete provenance described in `AI_INTEGRATION.md`.
- A failed run shows its error code, a safe message, the try it reached and
  whether a retry is likely to help, and everyone can see its attempts. Raw model
  replies are shown to admins only.

Pixel measurements computed in code are built last, after a separate go-ahead
(ADR 0015). When they exist they are stored with the run, returned for optional
display, and never sent to the model; until then the fields are empty. The MVP
does not require bounding boxes or coordinate annotations.

The exact rules come from each guideline's card and the decision rules are
evolving. The stable outer envelope and version discriminator must allow old and
new results to be read together.

## Human review (deferred)

This section applies once a decision policy produces verdicts. Until then there is
no `needs_review` queue, no review endpoints and no review screens
(`decisions/0015-verdict-human-review-and-measurements-deferred.md`).

- Live and bulk results with current verdict `needs_review` enter one shared
  review tab.
- Filters include date, uploader, batch, guideline version, and criterion.
- Any user, including the uploader, may resolve an unclaimed item.
- There is no assignment workflow in the MVP.
- Resolution requires `aligned` or `not_aligned` plus a non-empty comment.
- The authenticated immutable username and timestamp act as the signature.
- The first concurrent valid update wins. Stale updates receive a conflict.
- After a regular user resolves an item, only an admin may change it.
- An admin may change any verdict and must supply a comment.
- If an admin returns a verdict to `needs_review`, any user may resolve it.
- Every change is an append-only review event. Review events are never edited
  or deleted individually.
- Resolved items disappear from the active review queue immediately.
- All users can see the verdict history; only admins see the complete system
  audit log and restricted technical details.

## Reanalysis and run history

- Any user may explicitly reanalyze an accessible submission.
- Retrying a failed run uses its original pinned versions and the same run. Only
  the photo's uploader or an admin may retry it, it goes to the live queue, and
  it counts against the live upload rate limit. A run that is not failed, or a
  second press, is refused.
- Reanalyzing with current settings creates a new run using the current active
  guideline and current prompt/schema versions.
- Each run has its own shared chat (and its own review events, once review
  exists).
- Human decisions never transfer between runs.
- The latest successful run becomes primary and supplies the displayed result
  (and the current verdict, once verdicts exist).
- A newer failed run remains in history but does not replace the previous
  successful primary run.
- Users can open older runs, their attempts, and their chats.

## Shared chat

- Every analysis run has one shared chat visible to all users.
- In live mode the result opens a live chat with the AI agent about the picture.
  Its first message is the analysis plus the answer to whatever the user asked
  in their instructions and context; the chat then continues as a normal
  conversation about the image.
- Messages show immutable username and timestamp.
- Users cannot edit, delete, or clear individual messages.
- Chat receives the original image, structured analysis, guideline version, and
  relevant prior messages as context.
- The system may summarize older context for the model while preserving every
  original message in PostgreSQL.
- Streaming is used when the model API supports it; otherwise the UI shows a
  pending state.
- Chat answers are explanatory and non-authoritative.
- Chat can never change the stored analysis or current verdict.
- Reanalysis requires an explicit action outside chat.
- Chat is disabled while its parent submission is scheduled for deletion.

## History and search

- Every user can see every non-deleted submission, batch, analysis, and shared
  chat.
- History comes from the database, newest first, with server-side pagination.
  Each row shows who uploaded it.
- Filters are filename contains, processing status, uploader, date range, batch,
  guideline version, and live or batch. Verdict and failed-criterion filters wait
  for verdicts.
- Users can download original images.
- Users cannot edit image metadata; admins may edit supported display metadata.
- All timestamps are stored in UTC and rendered in the user's local timezone.

## Duplicate handling

- Duplicate detection of the stored file uses SHA-256 of exact original file
  bytes, so storage can keep one physical object.
- Recompressed or otherwise byte-different photographs are not duplicates.
- A result is never reused. Every upload, retry and reanalysis calls the model
  (`decisions/0013-no-duplicate-result-reuse.md`).
- Each upload creates an independent submission, analysis record, chat, and
  deletion lifecycle (and review history, once review exists).
- The storage layer may keep one physical image object while active records
  reference it. It removes the object only when no retained record needs it.

## Deletion and retention

- Records remain indefinitely unless an admin schedules deletion.
- Deletion requires a reason.
- A scheduled record immediately disappears from normal user views.
- Admins can view and restore it from Recently Deleted for ten days.
- Deleting a batch schedules all of that batch's submissions, analyses, review
  events, and chats together.
- Restoring a batch restores the group together.
- Deleting one duplicate submission never deletes another submission.
- After ten days, the system permanently removes image bytes, analysis text,
  chat content, and identifying metadata that no other retained record needs.
- A minimal tombstone remains: internal IDs, deletion reason, actor, scheduled
  timestamp, and purge timestamp.

## Input processing

- Supported types are JPEG and PNG.
- Maximum size is 20 MB per image.
- The system verifies decoded content rather than trusting extension or MIME
  headers.
- It reads whitelisted metadata from the original, normalizes orientation,
  generates an inference derivative and a display thumbnail (about 320 px, made
  at upload), and strips EXIF metadata from derivatives. One shared image-prep
  step feeds the analysis worker and the admin guideline test.
- It preserves the original for viewing and download until permanent deletion.
- It preserves the original filename as metadata and uses generated storage
  keys internally.

## Error handling

- Failed uploads and jobs have stable error categories and safe user messages.
  A failed run carries one of ten error codes (for example `model_busy`,
  `model_output_too_long`, `image_missing`), a fixed safe message, and whether a
  retry is likely to help (`can_retry`,
  `decisions/0011-analysis-worker-pipeline.md`).
- The uploader or an admin may retry any failed photo. `can_retry` only decides
  whether the UI offers Retry.
- Retrying does not mutate the failed attempt.
- Queue and worker retries must be idempotent at the run-attempt level; only the
  worker that holds a run's claim may save its result.
- Model timeouts and malformed output must not create successful or partial
  analyses. Malformed or cut-off output fails the run at once; it is not
  repaired.
- Uploads over a per-user rate limit return `429 RATE_LIMITED` with `Retry-After`.
- Stale concurrent writes return conflicts rather than overwrite newer state.

## Deferred capabilities

- Perspective assessment (pending evaluation).
- A specialist subject-detector cross-check and AI-provenance (C2PA) reading.
- Development-side evaluation assets and scripts.
- Training or fine-tuning exports.
- Corporate single sign-on.
- External service authentication and programmatic clients.
- Idempotency keys for external callers.
- Email completion notifications.
- Webhooks and Slack notifications.
- Server-side ZIP uploads and campaign metadata.
- The decision policy, the verdict and human review (queue, review events,
  verdict filters), and bulk human verdict changes.
- Pixel measurements (built last, after a separate go-ahead).
- Batch rename, notes editing and CSV/JSON export.
- Multi-company or multi-brand tenancy.

