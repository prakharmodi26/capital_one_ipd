import { cloneElement, useEffect, useId, useState } from "react";
import { ApiError } from "../api/client";
import { createUser, fetchUsers, resetPassword, updateUser } from "../api/users";
import { useAuth } from "../auth/context";

const EMPTY_FORM = { email: "", username: "", password: "", role: "user" };

export function UsersPage() {
  const { user: me } = useAuth();
  const [users, setUsers] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [message, setMessage] = useState(null);
  const [busyId, setBusyId] = useState(null);
  // Row waiting for a second click to confirm deactivation, and row showing the reset form.
  const [confirmingId, setConfirmingId] = useState(null);
  const [resettingId, setResettingId] = useState(null);

  useEffect(() => {
    let cancelled = false;
    fetchUsers()
      .then((all) => {
        if (!cancelled) setUsers(all);
      })
      .catch(() => {
        if (!cancelled) setLoadError("We couldn't load users. Try again in a moment.");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  function replaceUser(updated) {
    setUsers((old) => old.map((u) => (u.id === updated.id ? updated : u)));
  }

  async function change(target, changes, doneText) {
    setBusyId(target.id);
    setMessage(null);
    try {
      replaceUser(await updateUser(target.id, changes));
      setMessage({ kind: "notice", text: doneText });
    } catch (err) {
      setMessage({ kind: "error", text: changeErrorMessage(err) });
    } finally {
      setBusyId(null);
      setConfirmingId(null);
    }
  }

  return (
    <section className="page">
      <header className="page-header">
        <h1>Users</h1>
        <p className="muted">Create accounts, change roles, deactivate users, and reset passwords.</p>
      </header>

      {message && (
        <p className={message.kind === "error" ? "form-error" : "form-notice"} role={message.kind === "error" ? "alert" : "status"}>
          {message.text}
        </p>
      )}

      <CreateUserForm
        onCreated={(created) => {
          setUsers((old) => [...(old ?? []), created]);
          setMessage({ kind: "notice", text: `Created ${created.email}. Tell them their password; there is no email.` });
        }}
      />

      {loadError && (
        <p className="form-error" role="alert">
          {loadError}
        </p>
      )}
      {!users && !loadError && <p className="muted">Loading users…</p>}

      {users?.length > 0 && (
        <div className="table-scroll">
          <table className="user-table" aria-label="Users">
            <thead>
              <tr>
                <th scope="col">User</th>
                <th scope="col">Role</th>
                <th scope="col">Status</th>
                <th scope="col">Created</th>
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => {
                const isMe = u.id === me?.id;
                const active = u.status === "active";
                const busy = busyId !== null;
                return (
                  <tr key={u.id} aria-label={u.email}>
                    <td>
                      <div className="user-cell-email">
                        {u.email}
                        {isMe && <span className="muted small"> (you)</span>}
                      </div>
                      <div className="muted small">{u.username}</div>
                    </td>
                    <td>
                      <span className={u.role === "admin" ? "role-badge role-admin" : "role-badge"}>{u.role}</span>
                    </td>
                    <td>
                      <span className={active ? "status-badge" : "status-badge status-off"}>{active ? "Active" : "Deactivated"}</span>
                    </td>
                    <td className="small">{formatDate(u.created_at)}</td>
                    <td>
                      <div className="row-actions">
                        {u.role === "admin" ? (
                          <button type="button" className="button button-ghost" disabled={busy || isMe}
                            title={isMe ? "You can't remove your own admin role" : undefined}
                            onClick={() => change(u, { role: "user" }, `${u.email} is now a user.`)}>
                            Make user
                          </button>
                        ) : (
                          <button type="button" className="button button-ghost" disabled={busy || !active}
                            onClick={() => change(u, { role: "admin" }, `${u.email} is now an admin.`)}>
                            Make admin
                          </button>
                        )}

                        {!active ? (
                          <button type="button" className="button button-ghost" disabled={busy}
                            onClick={() => change(u, { status: "active" }, `Reactivated ${u.email}. They can sign in again.`)}>
                            Reactivate
                          </button>
                        ) : confirmingId === u.id ? (
                          <>
                            <button type="button" className="button button-danger" disabled={busy}
                              onClick={() => change(u, { status: "deactivated" }, `Deactivated ${u.email} and signed them out everywhere.`)}>
                              {busyId === u.id ? "Working…" : "Confirm deactivate"}
                            </button>
                            <button type="button" className="button button-ghost" disabled={busy} onClick={() => setConfirmingId(null)}>
                              Cancel
                            </button>
                          </>
                        ) : (
                          <button type="button" className="button button-ghost" disabled={busy || isMe}
                            title={isMe ? "You can't deactivate your own account" : undefined}
                            onClick={() => setConfirmingId(u.id)}>
                            Deactivate
                          </button>
                        )}

                        <button type="button" className="button button-ghost" disabled={busy || !active}
                          aria-expanded={resettingId === u.id} onClick={() => setResettingId(resettingId === u.id ? null : u.id)}>
                          Reset password
                        </button>
                      </div>

                      {resettingId === u.id && (
                        <ResetPasswordForm
                          user={u}
                          onDone={(text) => {
                            setResettingId(null);
                            setMessage({ kind: "notice", text });
                          }}
                          onCancel={() => setResettingId(null)}
                        />
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function CreateUserForm({ onCreated }) {
  const [form, setForm] = useState(EMPTY_FORM);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);
  const [fieldErrors, setFieldErrors] = useState({});

  const set = (key) => (e) => setForm((old) => ({ ...old, [key]: e.target.value }));

  async function handleSubmit(e) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setFieldErrors({});
    try {
      onCreated(await createUser(form));
      setForm(EMPTY_FORM);
    } catch (err) {
      const byField = fieldErrorMap(err);
      setFieldErrors(byField);
      if (Object.keys(byField).length === 0) setError(changeErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  const ready = form.email && form.username && form.password.length >= 10;
  return (
    <form className="panel create-user" onSubmit={handleSubmit} noValidate aria-label="Add a user">
      <div className="panel-header">
        <h2>Add a user</h2>
      </div>
      <div className="form-grid">
        <Field label="Email" error={fieldErrors.email}>
          <input type="email" autoComplete="off" value={form.email} onChange={set("email")} required />
        </Field>
        <Field label="Username" error={fieldErrors.username}>
          <input type="text" autoComplete="off" value={form.username} onChange={set("username")} required maxLength={64} />
        </Field>
        <Field label="Password" error={fieldErrors.password} hint="At least 10 characters. You'll share it with them.">
          <input type="password" autoComplete="new-password" value={form.password} onChange={set("password")} required minLength={10} />
        </Field>
        <Field label="Role" error={fieldErrors.role}>
          <select value={form.role} onChange={set("role")}>
            <option value="user">User</option>
            <option value="admin">Admin</option>
          </select>
        </Field>
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="panel-actions">
        <button type="submit" className="button button-primary" disabled={submitting || !ready}>
          {submitting ? "Creating…" : "Create user"}
        </button>
      </div>
    </form>
  );
}

function ResetPasswordForm({ user, onDone, onCancel }) {
  const [password, setPassword] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  async function handleSubmit(e) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await resetPassword(user.id, password);
      onDone(`Set a new password for ${user.email} and signed them out everywhere. Tell them the new password.`);
    } catch (err) {
      setError(fieldErrorMap(err).password ?? changeErrorMessage(err));
      setSaving(false);
    }
  }

  return (
    <form className="inline-form" onSubmit={handleSubmit} noValidate aria-label={`Reset password for ${user.email}`}>
      <Field label="New password" error={error}>
        <input type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} minLength={10} />
      </Field>
      <div className="row-actions">
        <button type="submit" className="button button-primary" disabled={saving || password.length < 10}>
          {saving ? "Saving…" : "Save password"}
        </button>
        <button type="button" className="button button-ghost" disabled={saving} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

/** A labeled input whose hint or error is linked by aria-describedby, not part of the label. */
function Field({ label, error, hint, children }) {
  const id = useId();
  const noteId = `${id}-note`;
  const note = error || hint;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {cloneElement(children, { id, "aria-describedby": note ? noteId : undefined, "aria-invalid": error ? true : undefined })}
      {note && (
        <span id={noteId} className={error ? "field-error small" : "field-hint muted small"}>
          {note}
        </span>
      )}
    </div>
  );
}

/** The API's 400 field_errors as {field: first message}. */
function fieldErrorMap(error) {
  if (!(error instanceof ApiError)) return {};
  return Object.fromEntries(error.fieldErrors.map((f) => [f.field, f.message]));
}

function changeErrorMessage(error) {
  if (error instanceof ApiError) {
    if (error.code === "LAST_ADMIN") return "At least one active admin is required, so this account can't be demoted or deactivated.";
    if (error.code === "FORBIDDEN") return "Only admins can manage users.";
    if (error.code === "NOT_FOUND") return "That user no longer exists. Reload the page.";
  }
  return "We couldn't save that change. Try again in a moment.";
}

function formatDate(iso) {
  return new Date(iso).toLocaleDateString(undefined, { dateStyle: "medium" });
}
