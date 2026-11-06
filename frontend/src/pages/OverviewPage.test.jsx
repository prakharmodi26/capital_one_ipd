import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../auth/AuthProvider";
import { installFakeBackend } from "../test/fakeBackend";

afterEach(() => vi.unstubAllGlobals());

describe("dashboard", () => {
  it("shows recent analyses and the active guideline", async () => {
    installFakeBackend({ signedInAs: "user" });
    render(
      <MemoryRouter initialEntries={["/"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );
    const recent = await screen.findByLabelText("Recent analyses");
    expect(within(recent).getByText("harbor.png")).toBeInTheDocument();
    expect(within(recent).getByText("storefront.png")).toBeInTheDocument();
    expect(within(recent).getAllByText("Analyzed")).toHaveLength(2);
    expect(within(recent).getByRole("link", { name: "harbor.png" })).toHaveAttribute("href", expect.stringMatching(/^\/analyze\/run-/));
    expect(screen.queryByLabelText("Waiting for review")).not.toBeInTheDocument();
    expect(within(screen.getByLabelText("Active guideline")).getByText("Version 1")).toBeInTheDocument();
  });
});
