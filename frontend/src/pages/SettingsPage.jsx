import { useEffect, useState } from "react";
import { ApiError } from "../api/client";
import { changePassword, fetchMe, updateMe } from "../api/me";

export function SettingsPage() {
  const [profile, setProfile] = useState(null);
  const [loadError, setLoadError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    fetchMe()
      .then((me) => {
        if (!cancelled) setProfile(me);
      })
      .catch(() => {
        if (!cancelled) setLoadError("We couldn't load your settings. Try again in a moment.");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <section className="page">
      <header className="page-header">
        <h1>Settings</h1>
        <p className="muted">Your profile and password.</p>
      </header>
      {loadError && (
        <p className="form-error" role="alert">
          {loadError}
        </p>
      )}
      {!profile && !loadError && <p className="muted">Loading settings…</p>}
      {profile && (
        <div className="dashboard-grid">
          <ProfileForm profile={profile} onSaved={setProfile} />
          <PasswordForm />
        </div>
      )}
    </section>
  );
}

function fieldMessage(error, field) {
  return error instanceof ApiError ? error.fieldErrors.find((f) => f.field === field)?.message : undefined;
}

function ProfileForm({ profile, onSaved }) {
  const [name, setName] = useState(profile.name);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState(null);
  const unchanged = name.trim() === profile.name;

  async function handleSubmit(event) {
    event.preventDefault();
    setSaving(true);
    setSaved(false);
    setError(null);
    try {
      const updated = await updateMe({ name: name.trim() });
      onSaved(updated);
      setName(updated.name);
      setSaved(true);
    } catch (err) {
      setError(fieldMessage(err, "name") ?? "We couldn't save your profile. Try again in a moment.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="panel panel-stack" onSubmit={handleSubmit} aria-label="Profile" noValidate>
      <div className="panel-heading">
        <div className="panel-header">
          <h2>Profile</h2>
        </div>
        <p className="muted small">
          Signed in as {profile.email} ({profile.username})
        </p>
      </div>
      <div className="field-group">
        <label className="field">
          <span>Name</span>
          <input
            type="text"
            autoComplete="name"
            maxLength={150}
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              setSaved(false);
            }}
          />
        </label>
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {saved && (
        <p className="form-notice" role="status">
          Profile saved.
        </p>
      )}
      <div className="panel-actions">
        <button type="submit" className="button button-primary" disabled={saving || unchanged}>
          {saving ? "Saving…" : "Save profile"}
        </button>
      </div>
    </form>
  );
}

function PasswordForm() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [errors, setErrors] = useState({});

  const mismatch = confirm !== "" && next !== confirm;

  async function handleSubmit(event) {
    event.preventDefault();
    setSaved(false);
    setErrors({});
    setSaving(true);
    try {
      await changePassword(current, next);
      setCurrent("");
      setNext("");
      setConfirm("");
      setSaved(true);
    } catch (err) {
      const found = {
        current: fieldMessage(err, "current_password"),
        next: fieldMessage(err, "new_password"),
      };
      if (!found.current && !found.next) found.general = "We couldn't change your password. Try again in a moment.";
      setErrors(found);
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="panel" onSubmit={handleSubmit} aria-label="Change password" noValidate>
      <div className="panel-header">
        <h2>Change password</h2>
      </div>
      <div className="field-group">
        <label className="field">
          <span>Current password</span>
          <input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
        </label>
        {errors.current && <span className="field-error">{errors.current}</span>}
      </div>
      <div className="field-group">
        <label className="field">
          <span>New password</span>
          <input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
        </label>
        <span className="field-hint muted small">At least 10 characters.</span>
        {errors.next && <span className="field-error">{errors.next}</span>}
      </div>
      <div className="field-group">
        <label className="field">
          <span>Confirm new password</span>
          <input type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
        </label>
        {mismatch && <span className="field-error">The passwords don't match.</span>}
      </div>
      {errors.general && (
        <p className="form-error" role="alert">
          {errors.general}
        </p>
      )}
      {saved && (
        <p className="form-notice" role="status">
          Password changed. Your other sessions were signed out.
        </p>
      )}
      <div className="panel-actions">
        <button type="submit" className="button button-primary" disabled={saving || !current || !next || next !== confirm}>
          {saving ? "Saving…" : "Change password"}
        </button>
      </div>
    </form>
  );
}
