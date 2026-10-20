import { useState } from "react";
import { Link } from "react-router";
import { submitAccessRequest } from "../api/accessRequests";
import { ApiError } from "../api/client";
import { Logo } from "../layout/Logo";

const EMPTY_FORM = { email: "", username: "", password: "", reason: "" };

export function RequestAccessPage() {
  const [form, setForm] = useState(EMPTY_FORM);
  const [error, setError] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [sent, setSent] = useState(false);

  // One change handler for every field, e.g. update("email").
  function update(field) {
    return (event) => setForm((old) => ({ ...old, [field]: event.target.value }));
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError(null);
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
      setError(requestErrorMessage(err));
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
          </label>
          <label className="field">
            <span>Username</span>
            <input autoComplete="username" maxLength={64} value={form.username} onChange={update("username")} required />
          </label>
          <label className="field">
            <span>Password</span>
            <input type="password" autoComplete="new-password" value={form.password} onChange={update("password")} required />
            <small className="muted field-hint">At least 10 characters. The admin never sees it.</small>
          </label>
          <label className="field">
            <span>Why do you need access?</span>
            <textarea className="reason-input" rows={3} maxLength={500} value={form.reason} onChange={update("reason")} required />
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

function requestErrorMessage(error) {
  // The server explains exactly what's wrong per field, e.g. "This username is taken."
  if (error instanceof ApiError && error.fieldErrors.length > 0) {
    return error.fieldErrors.map((e) => e.message).join(" ");
  }
  return "We couldn't send your request. Try again in a moment.";
}