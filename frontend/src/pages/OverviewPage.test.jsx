import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../auth/AuthProvider";
import { installFakeBackend } from "../test/fakeBackend";

afterEach(() => vi.unstubAllGlobals());

describe("dashboard", () => {
  it("shows recent analyses, the review count and the active guideline", async () => {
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
    expect(screen.getByLabelText("Items waiting for review")).toHaveTextContent("1");
    expect(within(screen.getByLabelText("Active guideline")).getByText("Version 1")).toBeInTheDocument();
  });
});
