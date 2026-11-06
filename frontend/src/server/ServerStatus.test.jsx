import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../auth/AuthProvider";
import { installFakeBackend } from "../test/fakeBackend";
import { ServerStatusProvider } from "./ServerStatus";

afterEach(() => vi.unstubAllGlobals());

function renderApp(path = "/") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <ServerStatusProvider>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </ServerStatusProvider>
    </MemoryRouter>,
  );
}

/** A backend that can be switched off and on, like stopping and starting it. */
function switchableBackend(options) {
  const working = installFakeBackend(options);
  const state = { down: true };
  vi.stubGlobal("fetch", vi.fn((...args) => (state.down ? Promise.reject(new TypeError("Failed to fetch")) : working(...args))));
  return state;
}

describe("server down", () => {
  it("shows the banner while the server is down and loads the page after Retry once it is back", async () => {
    const backend = switchableBackend({ signedInAs: "user" });
    const user = userEvent.setup();
    renderApp("/");

    expect(await screen.findByRole("alert")).toHaveTextContent("Can't reach the server. Check that it is running, then press Retry.");

    backend.down = false; // the backend is started again
    await user.click(screen.getByRole("button", { name: "Retry" }));

    expect(await screen.findByRole("heading", { name: "Welcome, demo_user" })).toBeInTheDocument();
    expect(screen.queryByText(/Can't reach the server/)).not.toBeInTheDocument();
  });

  it("brings the banner back when Retry finds the server still down", async () => {
    switchableBackend({ signedInAs: "user" });
    const user = userEvent.setup();
    renderApp("/");

    await screen.findByRole("alert");
    await user.click(screen.getByRole("button", { name: "Retry" }));

    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });

  it("treats a bare 502 from a proxy as the server being down", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 502 })));
    renderApp("/");

    expect(await screen.findByRole("alert")).toHaveTextContent("Can't reach the server");
  });

  it("does not sign out someone who is already signed in when the server drops", async () => {
    const backend = switchableBackend({ signedInAs: "user" });
    backend.down = false;
    const user = userEvent.setup();
    renderApp("/");
    expect(await screen.findByRole("heading", { name: "Welcome, demo_user" })).toBeInTheDocument();

    backend.down = true;
    await user.click(screen.getByRole("link", { name: "Settings" }));

    expect(await screen.findByText(/Can't reach the server/)).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Main" })).toBeInTheDocument();
  });
});
