import { apiFetch } from "./client";

/** Your own profile: the public user fields plus name, team and preferences. */
export async function fetchMe() {
  const body = await apiFetch("/me");
  return body.data;
}

/** Change your display name. Only the fields sent change. */
export async function updateMe(changes) {
  const body = await apiFetch("/me", { method: "PATCH", body: changes });
  return body.data;
}

/** Change your password. A wrong current password is a 400 on `current_password`. */
export async function changePassword(currentPassword, newPassword) {
  await apiFetch("/me/password", {
    method: "POST",
    body: { current_password: currentPassword, new_password: newPassword },
  });
}
