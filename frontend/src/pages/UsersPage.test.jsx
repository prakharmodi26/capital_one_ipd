import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../auth/AuthProvider";
import { USERS, installFakeBackend } from "../test/fakeBackend";

function openUsers() {
  render(
    <MemoryRouter initialEntries={["/admin/users"]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>,
  );
}

const rowFor = (email) => screen.findByRole("row", { name: email });
const addForm = () => screen.getByRole("form", { name: "Add a user" });

afterEach(() => vi.unstubAllGlobals());

describe("as a regular user", () => {
  it("cannot open the users page", async () => {
    installFakeBackend({ signedInAs: "user" });
    openUsers();

    expect(await screen.findByRole("heading", { name: "You don't have access to this page" })).toBeInTheDocument();
    expect(screen.queryByRole("table", { name: "Users" })).not.toBeInTheDocument();
  });
});

describe("as an admin", () => {
  it("lists every account and protects the admin's own row", async () => {
    installFakeBackend({ signedInAs: "admin" });
    openUsers();

    const mine = await rowFor(USERS.admin.email);
    expect(mine).toHaveTextContent("(you)");
    expect(within(mine).getByRole("button", { name: "Make user" })).toBeDisabled();
    expect(within(mine).getByRole("button", { name: "Deactivate" })).toBeDisabled();

    const other = await rowFor(USERS.user.email);
    expect(within(other).getByText("Active")).toBeInTheDocument();
    expect(within(other).getByRole("button", { name: "Make admin" })).toBeEnabled();
  });

  it("creates a user who then appears in the list", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openUsers();
    await rowFor(USERS.user.email);

    const form = addForm();
    await user.type(within(form).getByLabelText("Email"), "new.person@example.com");
    await user.type(within(form).getByLabelText("Username"), "new_person");
    await user.type(within(form).getByLabelText("Password"), "a-long-enough-pass");
    await user.selectOptions(within(form).getByLabelText("Role"), "admin");
    await user.click(within(form).getByRole("button", { name: "Create user" }));

    const created = await rowFor("new.person@example.com");
    expect(within(created).getByText("admin")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Created new.person@example.com");
    expect(within(form).getByLabelText("Email")).toHaveValue("");
  });

  it("shows the server's reason next to the field when creation fails", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openUsers();
    await rowFor(USERS.user.email);

    const form = addForm();
    await user.type(within(form).getByLabelText("Email"), USERS.user.email);
    await user.type(within(form).getByLabelText("Username"), "someone_else");
    await user.type(within(form).getByLabelText("Password"), "a-long-enough-pass");
    await user.click(within(form).getByRole("button", { name: "Create user" }));

    expect(await within(form).findByText("A user with this email already exists.")).toBeInTheDocument();
    expect(within(form).getByLabelText(/Email/)).toHaveValue(USERS.user.email);
  });

  it("changes a user's role both ways", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openUsers();

    let row = await rowFor(USERS.user.email);
    await user.click(within(row).getByRole("button", { name: "Make admin" }));
    row = await rowFor(USERS.user.email);
    expect(await within(row).findByText("admin")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(`${USERS.user.email} is now an admin.`);

    await user.click(within(row).getByRole("button", { name: "Make user" }));
    expect(await within(row).findByText("user")).toBeInTheDocument();
  });

  it("deactivates only after confirming, and can reactivate", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openUsers();

    const row = await rowFor(USERS.user.email);
    await user.click(within(row).getByRole("button", { name: "Deactivate" }));
    await user.click(within(row).getByRole("button", { name: "Cancel" }));
    expect(within(row).getByText("Active")).toBeInTheDocument();

    await user.click(within(row).getByRole("button", { name: "Deactivate" }));
    await user.click(within(row).getByRole("button", { name: "Confirm deactivate" }));
    expect(await within(row).findByText("Deactivated")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("signed them out everywhere");
    expect(within(row).getByRole("button", { name: "Reset password" })).toBeDisabled();

    await user.click(within(row).getByRole("button", { name: "Reactivate" }));
    expect(await within(row).findByText("Active")).toBeInTheDocument();
  });

  it("resets a password", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openUsers();

    const row = await rowFor(USERS.user.email);
    await user.click(within(row).getByRole("button", { name: "Reset password" }));
    const form = within(row).getByRole("form", { name: `Reset password for ${USERS.user.email}` });
    await user.type(within(form).getByLabelText("New password"), "another-long-pass");
    await user.click(within(form).getByRole("button", { name: "Save password" }));

    expect(await screen.findByRole("status")).toHaveTextContent(`Set a new password for ${USERS.user.email}`);
    expect(within(row).queryByRole("form")).not.toBeInTheDocument();
  });
});
