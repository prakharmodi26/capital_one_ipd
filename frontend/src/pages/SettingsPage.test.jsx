import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../auth/AuthProvider";
import { installFakeBackend } from "../test/fakeBackend";

afterEach(() => vi.unstubAllGlobals());

function openSettings() {
  render(
    <MemoryRouter initialEntries={["/settings"]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>,
  );
}

async function fillPassword(user, form, { current, next, confirm }) {
  await user.type(within(form).getByLabelText("Current password"), current);
  await user.type(within(form).getByLabelText("New password"), next);
  await user.type(within(form).getByLabelText("Confirm new password"), confirm);
}

describe("settings", () => {
  it("saves a new name and shows that it saved", async () => {
    installFakeBackend({ signedInAs: "user" });
    const user = userEvent.setup();
    openSettings();
    const form = await screen.findByRole("form", { name: "Profile" });
    await user.type(within(form).getByLabelText("Name"), "Ada Lovelace");
    await user.click(within(form).getByRole("button", { name: "Save profile" }));
    expect(await within(form).findByText("Profile saved.")).toBeInTheDocument();
    expect(within(form).getByLabelText("Name")).toHaveValue("Ada Lovelace");
  });

  it("changes the password and shows that it saved", async () => {
    installFakeBackend({ signedInAs: "user" });
    const user = userEvent.setup();
    openSettings();
    const form = await screen.findByRole("form", { name: "Change password" });
    await fillPassword(user, form, { current: "password", next: "a-new-long-password", confirm: "a-new-long-password" });
    await user.click(within(form).getByRole("button", { name: "Change password" }));
    expect(await within(form).findByText(/Password changed/)).toBeInTheDocument();
    expect(within(form).getByLabelText("Current password")).toHaveValue("");
  });

  it("shows the server's message for a wrong current password", async () => {
    installFakeBackend({ signedInAs: "user" });
    const user = userEvent.setup();
    openSettings();
    const form = await screen.findByRole("form", { name: "Change password" });
    await fillPassword(user, form, { current: "wrong", next: "a-new-long-password", confirm: "a-new-long-password" });
    await user.click(within(form).getByRole("button", { name: "Change password" }));
    expect(await within(form).findByText("Your current password is not correct.")).toBeInTheDocument();
    expect(within(form).queryByText(/Password changed/)).not.toBeInTheDocument();
  });

  it("won't submit when the confirmation differs", async () => {
    installFakeBackend({ signedInAs: "user" });
    const user = userEvent.setup();
    openSettings();
    const form = await screen.findByRole("form", { name: "Change password" });
    await fillPassword(user, form, { current: "password", next: "a-new-long-password", confirm: "different-password" });
    expect(within(form).getByText("The passwords don't match.")).toBeInTheDocument();
    expect(within(form).getByRole("button", { name: "Change password" })).toBeDisabled();
  });
});
