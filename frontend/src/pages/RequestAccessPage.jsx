import { useState } from "react";
import { Link } from "react-router";
import { submitAccessRequest } from "../api/accessRequests";
import { ApiError } from "../api/client";
import { Logo } from "../layout/Logo";

const EMPTY_FORM = { email: "", username: "", password: "", reason: "" };

export function RequestAccessPage() {
  const [form, setForm] = useState(EMPTY_FORM);
  const [error, setError] = useState(null);
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitting, setSubmitting] = useState(false);
  const [sent, setSent] = useState(false);

  // One change handler for every field, e.g. update("email").
  function update(field) {
    return (event) => setForm((old) => ({ ...old, [field]: event.target.value }));
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError(null);
    setFieldErrors({});
    setSubmitting(true);
    try {
      await submitAccessRequest({
        email: form.email.trim(),
        username: form.username.trim(),
        password: form.password,
        reason: form.reason.trim(),
      });
      setSent(true);
    } catch (err) {
      const { byField, general } = splitErrors(err);
      setFieldErrors(byField);
      setError(general);
      setSubmitting(false);
    }
  }

  const incomplete = Object.values(form).some((value) => value.trim() === "");

  if (sent) {
    return (
      <div className="auth-layout">
        <div className="auth-card">
          <Logo />
          <h1>Request sent</h1>
          <p className="muted">
            An admin will review it. Once it's approved, sign in with the email and password you just chose.
          </p>
          <Link className="button button-primary button-block" to="/login">
            Back to sign in
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="auth-layout">
      <div className="auth-card">
        <Logo />
        <h1>Request access</h1>
        <p className="muted">An admin will approve your request before you can sign in.</p>

        <form onSubmit={handleSubmit} noValidate>
          <label className="field">
            <span>Email</span>
            <input type="email" autoComplete="email" value={form.email} onChange={update("email")} required autoFocus />
            <FieldError message={fieldErrors.email} />
          </label>
          <label className="field">
            <span>Username</span>
            <input autoComplete="username" maxLength={64} value={form.username} onChange={update("username")} required />
            <FieldError message={fieldErrors.username} />
          </label>
          <label className="field">
            <span>Password</span>
            <input type="password" autoComplete="new-password" value={form.password} onChange={update("password")} required />
            <small className="muted field-hint">At least 10 characters. The admin never sees it.</small>
            <FieldError message={fieldErrors.password} />
          </label>
          <label className="field">
            <span>Why do you need access?</span>
            <textarea className="reason-input" rows={3} maxLength={500} value={form.reason} onChange={update("reason")} required />
            <FieldError message={fieldErrors.reason} />
          </label>

          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}

          <button type="submit" className="button button-primary button-block" disabled={submitting || incomplete}>
            {submitting ? "Sending…" : "Send request"}
          </button>
        </form>
        <p className="muted small">
          Already have an account? <Link to="/login">Sign in</Link>
        </p>
      </div>
    </div>
  );
}

function FieldError({ message }) {
  if (!message) return null;
  return (
    <small className="field-error" role="alert">
      {message}
    </small>
  );
}

const FORM_FIELDS = Object.keys(EMPTY_FORM);

// The server explains exactly what's wrong per field, e.g. "This username is taken."
// Errors for a form field show under that field; anything else goes in the general message.
function splitErrors(error) {
  const byField = {};
  const other = [];
  if (error instanceof ApiError) {
    for (const { field, message } of error.fieldErrors) {
      if (FORM_FIELDS.includes(field)) {
        byField[field] = byField[field] ? `${byField[field]} ${message}` : message;
      } else {
        other.push(message);
      }
    }
  }
  const hasDetails = Object.keys(byField).length > 0 || other.length > 0;
  const general = hasDetails
    ? other.join(" ") || null
    : "We couldn't send your request. Try again in a moment.";
  return { byField, general };
}