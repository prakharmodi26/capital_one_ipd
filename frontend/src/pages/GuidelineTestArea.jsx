import { useEffect, useRef, useState } from "react";
import { runGuidelineTest, sendTestMessage } from "../api/guidelineTests";
import { BrandScore } from "./BrandScore";

/**
 * Try the unsaved guideline on one photo. `card` is the editor's answer card, or null while it
 * is missing, out of date or unfinished; tests only run with a card, so they score exactly what
 * would be saved.
 */
export function GuidelineTestArea({ markdown, card, onClose }) {
  const [file, setFile] = useState(null);
  const [test, setTest] = useState(null);
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState(null);
  const request = useRef(null);
  const heading = useRef(null);
  const conversation = useRef(null);

  useEffect(() => {
    heading.current.focus();
    return () => request.current?.abort();
  }, []);

  useEffect(() => {
    window.addEventListener("pagehide", onClose);
    return () => window.removeEventListener("pagehide", onClose);
  }, [onClose]);

  useEffect(() => {
    conversation.current?.scrollTo?.({ top: conversation.current.scrollHeight });
  }, [messages, pending]);

  async function analyze() {
    setError(null);
    setTest(null);
    setMessages([]);
    setQuestion("");
    setPending(true);
    const controller = new AbortController();
    request.current = controller;
    try {
      const result = await runGuidelineTest(markdown, card, file, controller.signal);
      if (!controller.signal.aborted) setTest({ ...result, markdown, card, file });
    } catch (err) {
      if (!controller.signal.aborted) setError(testError(err));
    } finally {
      if (!controller.signal.aborted) setPending(false);
    }
  }

  async function send(event) {
    event.preventDefault();
    if (!question.trim() || pending) return;
    const next = [...messages, { role: "user", content: question.trim() }];
    setError(null);
    setPending(true);
    const controller = new AbortController();
    request.current = controller;
    try {
      const { answer } = await sendTestMessage(test.context, test.file, next, controller.signal);
      if (!controller.signal.aborted) {
        setMessages([...next, { role: "assistant", content: answer }]);
        setQuestion("");
      }
    } catch (err) {
      if (!controller.signal.aborted) setError(testError(err));
    } finally {
      if (!controller.signal.aborted) setPending(false);
    }
  }

  return (
    <section className="temporary-test" aria-labelledby="test-heading">
      <div className="panel-header">
        <h2 id="test-heading" tabIndex={-1} ref={heading}>Test candidate guideline</h2>
        <button type="button" className="button button-ghost" onClick={onClose}>Close test</button>
      </div>
      <p className="muted small">Use an unsaved guideline with a JPEG or PNG. Results and chat are discarded when you close this area, leave, or refresh. Tests stay out of analysis history.</p>
      <label className="field">
        <span>Test image (JPEG or PNG, up to 20 MB)</span>
        <input name="test-image" type="file" accept=".jpg,.jpeg,.png,image/jpeg,image/png" disabled={pending}
          onChange={(event) => {
            const selected = event.target.files[0] ?? null;
            setFile(selected);
            setTest(null);
            setMessages([]);
            setError(selected?.size > 20 * 1024 * 1024 ? "Choose an image of at most 20 MB." : null);
          }} />
      </label>
      <div>
        <button type="button" className="button button-primary" onClick={analyze}
          disabled={pending || !file || file.size > 20 * 1024 * 1024 || !markdown.trim() || !card}>
          {pending && !test ? "Analyzing…" : "Run test analysis"}
        </button>
      </div>
      {!card && <p className="form-notice">Tests use the answer card. Generate an up-to-date card and finish it to run a test.</p>}
      {error && <p className="form-error" role="alert">{error}</p>}
      {pending && <p className="muted" role="status">{test ? "Preparing reply…" : "Analyzing the candidate guideline…"}</p>}
      {test && (
        <>
          <div className="test-result">
            <h3>Temporary analysis result</h3>
            <CardResult result={test.analysis.result} />
            <p className="muted small">{test.analysis.provenance.guideline ?? "Unsaved candidate"} · {test.analysis.provenance.schema_version} · {test.analysis.provenance.returned_model}</p>
            {(markdown !== test.markdown || card !== test.card) && <p className="form-notice">The draft or its answer card has changed. Run another test to use your latest edits. This chat uses the tested candidate.</p>}
          </div>
          <div>
            <h3>Temporary test chat</h3>
            <p className="muted small">Ask about this test result. Chat cannot change the analysis.</p>
            <ol className="test-conversation" aria-label="Temporary test conversation" aria-live="polite" ref={conversation}>
              {messages.map((message, i) => <li key={i} className={`test-message ${message.role}`}>
                <strong>{message.role === "user" ? "You" : "Assistant"}</strong>
                <p>{message.content}</p>
              </li>)}
            </ol>
            {messages.length >= 22 ? <p className="muted">This preview has reached its conversation limit. Run another test to start fresh.</p> : (
              <form onSubmit={send} className="test-chat-form">
                <label className="field"><span>Question about the test</span>
                  <textarea className="reason-input" name="test-question" rows={2} maxLength={4000} value={question} onChange={(e) => setQuestion(e.target.value)} disabled={pending} />
                </label>
                <button className="button button-primary" disabled={pending || !question.trim()}>Send message</button>
              </form>
            )}
          </div>
        </>
      )}
    </section>
  );
}

const ANSWER_LABELS = { cannot_assess: "Can't assess", not_applicable: "N/A" };

/** One row per answer-card criterion: score, confidence, weight, evidence. No overall verdict. */
function CardResult({ result }) {
  const summary = result.photo_summary;
  return <>
    <p className="form-notice">Suggestion only. Each guideline is scored on its own, where 100 matches the guideline. Confidence is how sure the model was and is not calibrated yet.</p>
    <BrandScore score={result.brand_score} />
    {summary && <div className="test-summary">
      <p>{summary.content_description}</p>
      <p className="muted">{summary.vibe_and_mood}</p>
    </div>}
    <ul className="test-characteristics" aria-label="Guideline scores">
      {result.answers.map((answer) => (
        <li key={answer.id}>
          <h4>
            {answer.name}{" "}
            <span className="badge">{ANSWER_LABELS[answer.answer] ?? `${answer.answer} / 100`}</span>
            {answer.confidence != null && <span className="muted small"> · confidence {Math.round(answer.confidence * 100)}%</span>}
          </h4>
          <p className="muted small">{answer.weight} weight{answer.must_pass ? " · must pass" : ""}</p>
          <p>{answer.evidence}</p>
        </li>
      ))}
    </ul>
    {result.mood.length > 0 && <p className="muted small">Mood: {result.mood.map((m) => `${m.positive_word} (${m.answer})`).join(", ")}</p>}
  </>;
}

function testError(error) {
  if (error.status === 413) return "Choose an image of at most 20 MB.";
  if (error.status === 415) return "Choose a valid JPEG or PNG image.";
  if (error.status === 403) return "Only admins can test guidelines. Reload to check your access.";
  if (error.code === "MODEL_INPUT_TOO_LONG") return error.message;
  if (error.code === "INVALID_ANSWER_CARD") return "The answer card does not match this guideline. Generate it again.";
  if (error.code === "NO_ANSWER_CARD") return "This guideline has no answer card yet. Generate one first.";
  if (error.code === "MODEL_BUSY") return "The model is busy right now. Try again in a moment.";
  if (error.status === 400) return "The test input was invalid. Check the image and guideline, or run a new test.";
  return "We couldn't complete the test. Please try again.";
}