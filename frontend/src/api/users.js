import { apiFetch } from "./client";

/** Every account, oldest first. Passwords are never included. */
export async function fetchUsers() {
  const body = await apiFetch("/users?page_size=100");
  return body.data;
}

/** Admin: make a new account. Role defaults to "user" on the server. */
export async function createUser({ email, username, password, role }) {
  const body = await apiFetch("/users", { method: "POST", body: { email, username, password, role } });
  return body.data;
}

/** Admin: change a role ("user" | "admin") and/or status ("active" | "deactivated"). */
export async function updateUser(id, changes) {
  const body = await apiFetch(`/users/${id}`, { method: "PATCH", body: changes });
  return body.data;
}

/** Admin: set a new password. There is no email; the admin tells the person. */
export async function resetPassword(id, password) {
  await apiFetch(`/users/${id}/password-reset`, { method: "POST", body: { password } });
}
