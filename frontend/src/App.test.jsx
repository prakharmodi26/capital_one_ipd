import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "./App";
import { UNAUTHORIZED_EVENT } from "./api/client";
import { AuthProvider } from "./auth/AuthProvider";
import { BLOCKED_EMAIL, installFakeBackend } from "./test/fakeBackend";

function renderApp(path) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>,
  );
}

const mainNav = () => screen.getByRole("navigation", { name: "Main" });

afterEach(() => vi.unstubAllGlobals());

describe("without a session", () => {
  it.each(["/", "/history", "/review", "/guidelines", "/admin/users", "/does-not-exist"])(
    "keeps %s inaccessible and shows the sign-in page",
    async (path) => {
      installFakeBackend({ signedInAs: null });
      renderApp(path);

      expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
      expect(screen.queryByRole("navigation", { name: "Main" })).not.toBeInTheDocument();
    },
  );

  it("treats an unreachable API as signed out", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    renderApp("/history");

    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("signs in and returns to the page that was requested", async () => {
    installFakeBackend({ signedInAs: null });
    const user = userEvent.setup();
    renderApp("/history");

    await user.type(await screen.findByLabelText("Email"), "user@example.com");
    await user.type(screen.getByLabelText("Password"), "password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("heading", { name: "History" })).toBeInTheDocument();
    expect(mainNav()).toBeInTheDocument();
  });

  it("shows a generic error for wrong credentials", async () => {
    installFakeBackend({ signedInAs: null });
    const user = userEvent.setup();
    renderApp("/");

    await user.type(await screen.findByLabelText("Email"), "user@example.com");
    await user.type(screen.getByLabelText("Password"), "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password.");
    expect(screen.queryByRole("navigation", { name: "Main" })).not.toBeInTheDocument();
  });
  it("explains when sign-in is blocked after too many attempts", async () => {
    installFakeBackend({ signedInAs: null });
    const user = userEvent.setup();
    renderApp("/");

    await user.type(await screen.findByLabelText("Email"), BLOCKED_EMAIL);
    await user.type(screen.getByLabelText("Password"), "password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Too many sign-in attempts.");
    expect(screen.queryByRole("navigation", { name: "Main" })).not.toBeInTheDocument();
  });
});

describe("signed in as a regular user", () => {
  it("loads the navigation with the permitted views only", async () => {
    installFakeBackend({ signedInAs: "user" });
    renderApp("/");

    expect(await screen.findByRole("heading", { name: /welcome, demo_user/i })).toBeInTheDocument();
    const nav = within(mainNav());
    for (const label of ["Overview", "Analyze image", "Bulk analysis", "History", "Review queue", "Brand guidelines"]) {
      expect(nav.getByRole("link", { name: label })).toBeInTheDocument();
    }
    expect(nav.queryByRole("link", { name: "Users" })).not.toBeInTheDocument();
  });

  it("opens permitted views from the navigation", async () => {
    installFakeBackend({ signedInAs: "user" });
    const user = userEvent.setup();
    renderApp("/");

    await user.click(within(await screen.findByRole("navigation", { name: "Main" })).getByRole("link", { name: "Review queue" }));
    expect(screen.getByRole("heading", { name: "Review queue" })).toBeInTheDocument();
  });

  it("blocks admin-only views", async () => {
    installFakeBackend({ signedInAs: "user" });
    renderApp("/admin/users");

    expect(await screen.findByRole("heading", { name: /don't have access/i })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Users" })).not.toBeInTheDocument();
  });

  it("does not show the sign-in page once signed in", async () => {
    installFakeBackend({ signedInAs: "user" });
    renderApp("/login");

    expect(await screen.findByRole("heading", { name: /welcome/i })).toBeInTheDocument();
  });

  it("signs out with the CSRF token and locks the app again", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "user" });
    const user = userEvent.setup();
    renderApp("/history");

    await user.click(await screen.findByRole("button", { name: "Sign out" }));

    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    const logoutCall = fetchMock.mock.calls.find(([url]) => url === "/api/v1/auth/logout");
    expect(logoutCall[1].headers["X-CSRFToken"]).toBe("test-csrf-token");
    expect(logoutCall[1].credentials).toBe("include");
  });

  it("returns to sign-in when any API call reports the session ended", async () => {
    installFakeBackend({ signedInAs: "user" });
    renderApp("/history");
    await screen.findByRole("heading", { name: "History" });

    act(() => window.dispatchEvent(new Event(UNAUTHORIZED_EVENT)));

    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });
});

describe("signed in as an admin", () => {
  it("loads the navigation including administration views", async () => {
    installFakeBackend({ signedInAs: "admin" });
    renderApp("/admin/users");

    expect(await screen.findByRole("heading", { name: "Users" })).toBeInTheDocument();
    expect(within(mainNav()).getByRole("link", { name: "Users" })).toBeInTheDocument();
  });
});
