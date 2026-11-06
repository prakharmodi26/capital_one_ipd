// Words and rules shared by the screens that show analysis runs: Analyze, History, Bulk analysis
// and the Overview. There is no verdict, so a photo is waiting, being analyzed, analyzed, failed
// or cancelled.

export const STATUS_LABELS = {
  pending_upload: "Not started",
  queued: "Queued",
  processing: "Analyzing",
  succeeded: "Analyzed",
  failed: "Failed",
  cancelled: "Cancelled",
};

export const BATCH_STATUS_LABELS = {
  draft: "Draft",
  queued: "Queued",
  processing: "Processing",
  cancelling: "Cancelling",
  completed: "Completed",
};

// How often the open run and the open batch ask for their status, in milliseconds.
export const RUN_POLL_MS = 2000;
export const BATCH_POLL_MS = 3000;

export const MAX_PHOTO_BYTES = 20 * 1024 * 1024;
export const MAX_CONTEXT_CHARS = 2000;

export const statusLabel = (status) => STATUS_LABELS[status] ?? status;
export const batchStatusLabel = (status) => BATCH_STATUS_LABELS[status] ?? status;

/** "3 of 4 analyzed, 1 failed": the batch's progress counts in one line. */
export function batchProgressText(progress) {
  const parts = [`${progress.succeeded} of ${progress.accepted} analyzed`];
  if (progress.failed) parts.push(`${progress.failed} failed`);
  if (progress.cancelled) parts.push(`${progress.cancelled} cancelled`);
  if (progress.rejected) parts.push(`${progress.rejected} rejected`);
  return parts.join(", ");
}

/** A run in one of these states changes only when someone presses Retry. */
export const isFinished = (status) => status === "succeeded" || status === "failed" || status === "cancelled";

/** The status badge class: the red variant for a failure. */
export const statusBadgeClass = (status) => (status === "failed" ? "status-badge status-off" : "status-badge");

export function formatDate(iso) {
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** One line for a run that is waiting or working: "Try 2 of 3" and, while it waits, when it goes again. */
export function progressText(run) {
  if (run.status === "processing") return `Analyzing (try ${run.try_count} of ${run.max_tries})`;
  if (run.status === "queued" && run.retry_at) {
    const at = new Date(run.retry_at).toLocaleTimeString(undefined, { timeStyle: "medium" });
    return `Waiting to try again at ${at} (next is try ${run.try_count + 1} of ${run.max_tries})`;
  }
  if (run.status === "queued") return "Queued, waiting for a free worker";
  return statusLabel(run.status);
}

/** The sentence for a 429, with the wait when the API said how long. */
export function rateLimitMessage(error) {
  const wait = error.retryAfter ? ` Try again in ${error.retryAfter} second${error.retryAfter === 1 ? "" : "s"}.` : " Try again in a moment.";
  return `You are sending photos too quickly.${wait}`;
}

/** What went wrong with an upload or a Retry press, in words for the person who did it. */
export function actionErrorMessage(error) {
  switch (error.code) {
    case "RATE_LIMITED":
      return rateLimitMessage(error);
    case "NO_ACTIVE_GUIDELINE":
      return "No guideline has been saved yet. An admin needs to save one before photos can be analyzed.";
    case "NO_ANSWER_CARD":
      return "The active guideline has no answer card. An admin needs to save the guideline again with its answer card.";
    case "FORBIDDEN":
      return "Only the person who uploaded this photo or an admin can do that.";
    case "RUN_NOT_FAILED":
      return "This photo is not failed any more. The page now shows where it is.";
    case "BATCH_CANCELLING":
      return "The batch is still cancelling. Try again when it has finished.";
    case "BATCH_NOT_DRAFT":
      return "This batch has already started, so photos can't be added.";
    case "BATCH_FULL":
      return "This batch is full. Start it, or begin a new batch for more photos.";
    case "BATCH_EMPTY":
      return "Add at least one photo the server accepted before starting.";
    case "BATCH_NOT_STARTED":
      return "This batch has not started yet.";
    case "BATCH_NOT_CANCELLABLE":
      return "This batch has finished or is already cancelling.";
    case "NOTHING_TO_RETRY":
      return "This batch has no failed photos.";
    case "STORAGE_UNAVAILABLE":
      return "The photo could not be stored right now. Try again in a moment.";
    default:
      break;
  }
  if (error.status === 413) return "Choose an image of at most 20 MB.";
  if (error.status === 415) return "Choose a valid JPEG or PNG image.";
  if (error.status === 400) return error.message || "The request was not valid. Check the photo and the context.";
  return error.message || "Something went wrong. Try again in a moment.";
}
