import { useState } from "react";
import { useNavigate } from "react-router";
import { uploadPhoto } from "../api/analysis";
import { MAX_CONTEXT_CHARS, MAX_PHOTO_BYTES, actionErrorMessage } from "../analysisStatus";
import { OUTDATED, OUTDATED_MESSAGE } from "../rulesCard";

/** Live upload: one JPEG or PNG and optional context, checked against the active guideline. */
export function AnalyzePage() {
  const navigate = useNavigate();
  const [file, setFile] = useState(null);
  const [context, setContext] = useState("");
  const [fileError, setFileError] = useState(null);
  const [submitError, setSubmitError] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  function choose(event) {
    const chosen = event.target.files[0] ?? null;
    setFile(chosen);
    setSubmitError(null);
    setFileError(chosen && chosen.size > MAX_PHOTO_BYTES ? "Choose an image of at most 20 MB." : null);
  }

  async function submit(event) {
    event.preventDefault();
    setSubmitting(true);
    setSubmitError(null);
    try {
      const { run_id: runId } = await uploadPhoto(file, context);
      navigate(`/analyze/${runId}`);
    } catch (err) {
      setSubmitError(err.code === OUTDATED
        ? { notice: true, text: OUTDATED_MESSAGE }
        : { notice: false, text: actionErrorMessage(err) });
      setSubmitting(false);
    }
  }

  const ready = file && !fileError && !submitting;
  return (
    <section className="page">
      <header className="page-header">
        <h1>Analyze image</h1>
        <p className="muted">Upload a JPEG or PNG and check it against the active guidelines.</p>
      </header>
      <form className="panel" onSubmit={submit} aria-label="Analyze an image">
        <label className="field">
          <span>Photo (JPEG or PNG, up to 20 MB)</span>
          <input name="photo" type="file" accept=".jpg,.jpeg,.png,image/jpeg,image/png" disabled={submitting} onChange={choose} />
          {fileError && <span className="field-error">{fileError}</span>}
        </label>
        <label className="field">
          <span>Context (optional)</span>
          <textarea
            className="reason-input"
            name="context"
            rows={3}
            maxLength={MAX_CONTEXT_CHARS}
            value={context}
            disabled={submitting}
            placeholder="Anything the analysis should know, or a question about this photo."
            onChange={(event) => setContext(event.target.value)}
          />
          <span className="field-hint">
            {context.length} of {MAX_CONTEXT_CHARS} characters. It is stored with the analysis, given to the model with every rule and answered in the photo summary.
          </span>
        </label>
        {submitError && (
          <p className={submitError.notice ? "form-notice" : "form-error"} role={submitError.notice ? "status" : "alert"}>
            {submitError.text}
          </p>
        )}
        <div className="panel-actions">
          <button type="submit" className="button button-primary" disabled={!ready}>
            {submitting ? "Uploading…" : "Analyze"}
          </button>
        </div>
      </form>
    </section>
  );
}
