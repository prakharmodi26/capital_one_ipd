# Product specification

## Document status

- **Status:** Approved for MVP implementation.
- **Audience:** Product, design, engineering, QA, and coding agents.
- **Product scope:** One company and one brand deployment.
- **Language:** English only.

This document defines required behavior. The guideline grammar, the decision
policy that would turn scores into a verdict, and the detailed model-output
schema remain evolving contracts. The team will version them and refine them
during implementation. Open questions are listed in
`research/answer-card-research.md`; they are not decisions.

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
card, a list of criteria generated from the guideline text and reviewed by an
admin; every photo is scored on every criterion. The platform stores the image
and structured analysis, displays the result in shared history, can route
uncertain cases to a shared human-review queue once a decision policy exists,
and provides a shared chat for follow-up questions.

The platform advises and records. It does not publish images, approve external
campaigns, or trigger downstream actions.

## Goals

- Give users a consistent, explainable assessment of brand alignment: a score
  and a reason for each criterion of the guideline, and a short description of
  the photo.
- Minimize harmful false approvals by routing uncertainty to human review.
  Experiments show the model approves most photos that break a rule, so scores
  are advice and triage until calibration data exists.
- Support interactive single-image work and durable bulk processing.
- Preserve complete provenance for guideline, model, prompt, schema, and human
  decisions.
- Let administrators safely test, activate, and roll back brand guidelines.
- Keep every shared record understandable and auditable over time.
- Establish an architecture that can scale without complicating the MVP.

## Non-goals

- Hosting, tuning, or operating the Qwen model.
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
- Webhooks, ZIP uploads, or bulk verdict overrides.

## Terminology

| Term | Meaning |
| --- | --- |
| Guideline | Versioned Markdown instructions that define brand expectations. |
| Answer card | The reviewed list of criteria, mood words and fixed photo summary generated from one guideline version and saved with it. |
| Criterion | One brand quality scored for an image: one entry of the answer card. Earlier drafts called it a characteristic. |
| Score | A criterion's answer: 100, 75, 50, 25 or 0 percent (100 is the desired condition), or "Can't assess" or "N/A", which are never scores. |
| Weight | How much a criterion counts: high, medium or low. Replaces the earlier word importance. |
| Must pass | A separate flag on a criterion that is a hard requirement. |
| Photo summary | The fixed, unscored description of every photo: content, vibe and mood, sentiment, mood words. |
| Context | Instructions and information a user gives with a submission. |
| Analysis run | One attempt to analyze one submission with pinned versions. |
| Computed verdict | Backend-derived `aligned`, `not_aligned`, or `needs_review`. |
| Current verdict | Latest valid human decision, or computed verdict if none exists. |
| Submission | A live or batch record that owns independent history and deletion. |
| Review event | Immutable human transition from one verdict to another. |
| Primary run | Latest successful analysis run for a submission. |
| Shared chat | Conversation attached to one analysis run and visible to all users. |

## Roles

### User

A user can:

- Sign in and sign out.
- Upload live images and create bulk batches.
- See and download every active image.
- See every analysis, current verdict, and visible review trail.
- Ask questions in the shared chat.
- Reanalyze an image.
- Resolve an item whose current verdict is `needs_review`.
- Retry analyses they are allowed to view.

A user cannot:

- Change `aligned` or `not_aligned` after a human has resolved it.
- Edit image or batch metadata reserved for administrators.
- Manage users or guidelines.
- Delete records.

### Admin

An admin has all user capabilities and can:

- Create, deactivate, and reset passwords for users.
- Edit, test, activate, export, import, and roll back guidelines.
- Edit allowed image and batch metadata.
- Change any verdict, including returning it to `needs_review`.
- View complete administrative audit information and raw model responses.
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
- An admin edits Markdown in the browser or imports a Markdown file.
- The editor supports exporting Markdown for portability.
- Unsaved edits and tests are temporary.
- The admin can test a candidate with an uploaded JPEG or PNG and a temporary
  chat without adding it to ordinary history.
- Closing or refreshing the editor discards temporary test results and chat.
- `Save and use` creates an immutable version and activates it atomically.
- Concurrent stale saves fail with a conflict warning.
- An admin can reactivate an older immutable version.
- Every activation and rollback is audited.
- Guideline changes never reprocess existing submissions automatically.
- Every analysis displays the guideline version it used.
- Every guideline version carries an answer card. An admin generates it from
  the Markdown (it takes minutes and shows progress), reviews and edits it, and
  saves it together with the guideline. Saving fails when there is no card, the
  card is invalid, or it was generated from different guideline text. Editing
  the text after generating makes the card stale and it must be generated again.
- The admin can edit each criterion's name, weight, must-pass flag, definition
  and the five score descriptions, add or remove criteria, and edit the mood
  words. The fixed photo summary cannot be removed or edited.
- A guideline can state weights, must-pass flags, rule IDs and score
  descriptions to make the card more predictable; plain prose also works and
  needs more review.
- A card is never regenerated silently. A guideline version cannot be used
  without its approved card.

The final Markdown grammar is not fixed. It must eventually express the
criteria, model instructions, and backend decision policy without requiring
database schema changes for every criterion change.

## Live analysis

1. An authenticated user selects one JPEG or PNG of at most 20 MB and may add
   instructions and context (see Instructions and context).
2. The system validates and stores the image.
3. The system creates an asynchronous, high-priority analysis job and pins the
   active guideline version at submission time.
4. The UI displays durable progress and polls or subscribes for completion.
5. The worker calls the provided Qwen API, validates the result, and retries an
   invalid response up to two times.
6. The backend computes and stores the verdict.
7. The UI opens the result and its shared chat, which opens with the analysis
   and the answer to the user's instructions (see Shared chat).

If all attempts fail, the run becomes `failed` and remains manually retryable.
A partial or invalid analysis never becomes a successful result.

## Bulk analysis

- A batch accepts up to 1,000 JPEG/PNG files, each at most 20 MB.
- Browser multi-select is supported; ZIP upload is deferred.
- A draft batch can accept more images.
- Once processing starts, membership is fixed.
- Users can rename a batch, edit its notes, retry failed items, and cancel
  pending items according to their permissions. Admins control protected
  metadata.
- Invalid files become per-item failures and do not block valid files.
- Live jobs have priority over queued bulk jobs but never interrupt running
  inference.
- Cancelling a batch cancels pending work; running analyses finish.
- The batch reports aggregate and per-item progress.
- Results support filtering plus flattened CSV and lossless JSON export.
- Email completion notification is a stretch feature, not an MVP requirement.

## Instructions and context

- A user can give instructions and context with a submission: in live mode for
  that one image, in batch mode for every image in the batch.
- The analysis receives them as clearly delimited user-provided context in every
  model call and returns a short response to the user, addressing what they
  asked. They guide what the analysis looks at and can explain circumstances such
  as a live event; they never change the guideline version, the answer card,
  criterion definitions, output schema, or verdict policy, and they do not replace
  what is visible.
- The text is optional, at most 2,000 characters, stored with the analysis
  provenance, and shown with the result.

## Analysis result

Every successful analysis includes:

- The photo summary: what is in the picture, its vibe and mood, a sentiment label
  with a short analysis, and mood words. It is descriptive and never a gate.
- A short response to the user when instructions or context were given.
- One answer for each criterion of the pinned answer card: a score (100, 75, 50,
  25 or 0 percent) or "Can't assess" or "N/A", the criterion's weight and
  must-pass flag, and one evidence sentence that refers to people, objects,
  locations, or whole-image qualities by description. The UI may show one small
  uncalibrated confidence number per answer.
- Mood words: for each word pair of the guideline, present, absent or unclear.
- The photo's file facts (format, size, whether it has camera data or a color
  profile), shown plainly, with "none" when absent.
- No overall verdict until a decision policy is decided. Results show scores and
  weights only.
- Complete provenance described in `AI_INTEGRATION.md`.

Measurements computed in code are stored with the run. Whether to show them is an
open question. The MVP does not require bounding boxes or coordinate annotations.

The exact criteria come from each guideline's card and the decision rules are
evolving. The stable outer envelope and version discriminator must allow old and
new results to be read together.

## Human review

This section applies once a decision policy produces verdicts. Until then there is
no `needs_review` queue.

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
- Retrying a failed run uses its original pinned versions.
- Reanalyzing with current settings creates a new run using the current active
  guideline and current prompt/schema versions.
- Each run has its own review events and shared chat.
- Human decisions never transfer between runs.
- The latest successful run becomes primary and supplies the displayed current
  verdict.
- A newer failed run remains in history but does not replace the previous
  successful primary run.
- Users can open older runs, their verdict histories, and their chats.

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

- Every user can see every non-deleted submission, batch, analysis, verdict,
  and shared chat.
- History uses server-side pagination.
- Filters include filename, current verdict, processing status, uploader, date
  range, batch, guideline version, and failed criterion.
- Users can download original images.
- Users cannot edit image metadata; admins may edit supported display metadata.
- All timestamps are stored in UTC and rendered in the user's local timezone.

## Duplicate handling

- Duplicate detection initially uses SHA-256 of exact original file bytes.
- Recompressed or otherwise byte-different photographs are not duplicates.
- Result reuse requires matching image hash, guideline version, model version,
  prompt-template version, output-schema version, decision-policy version, and
  measurement-pack version.
- The UI identifies a reused analysis in technical metadata.
- Each upload still creates an independent submission, analysis record, chat,
  review history, and deletion lifecycle.
- A reused analysis records its origin but does not share mutable records.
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
  generates an inference derivative and display thumbnail, and strips EXIF
  metadata from derivatives.
- It preserves the original for viewing and download until permanent deletion.
- It preserves the original filename as metadata and uses generated storage
  keys internally.

## Error handling

- Failed uploads and jobs have stable error categories and safe user messages.
- Users may retry failed analysis jobs.
- Retrying does not mutate the failed attempt.
- Queue and worker retries must be idempotent at the run-attempt level.
- Model timeouts and malformed output must not create successful or partial
  analyses.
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
- ZIP uploads and campaign metadata.
- Bulk human verdict changes.
- Multi-company or multi-brand tenancy.

