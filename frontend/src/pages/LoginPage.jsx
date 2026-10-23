import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { ApiError } from "../api/client";
import { useAuth } from "../auth/context";
import { Logo } from "../layout/Logo";

export function LoginPage() {
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await signIn(email.trim(), password);
      navigate(location.state?.from?.pathname ?? "/", { replace: true });
    } catch (err) {
      setError(messageFor(err));
      setSubmitting(false);
    }
  }

  return (
    <div className="auth-layout">
      <div className="auth-card">
        <Logo />
        <h1>Sign in</h1>
        <p className="muted">Check your images against the brand guidelines.</p>

        <form onSubmit={handleSubmit} noValidate>
          <label className="field">
            <span>Email</span>
            <input
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              autoFocus
            />
          </label>
          <label className="field">
            <span>Password</span>
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </label>

          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}

          <button type="submit" className="button button-primary button-block" disabled={submitting || !email || !password}>
            {submitting ? "Signing in…" : "Sign in"}
          </button>
        </form>
                <p className="muted small">
          No account? <Link to="/request-access">Request access</Link>
        </p>
      </div>
    </div>
  );
}

function messageFor(error) {
  if (error instanceof ApiError) {
    if (error.code === "INVALID_CREDENTIALS") return "Incorrect email or password.";
    if (error.code === "VALIDATION_ERROR") return "Enter a valid email address and password.";
    if (error.code === "RATE_LIMITED") return "Too many sign-in attempts. Wait a few minutes and try again.";
  }
  return "We couldn't reach the server. Try again in a moment.";
}