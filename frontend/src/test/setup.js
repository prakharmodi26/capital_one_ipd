import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { afterEach } from "vitest";

// The 1 s default wait for findBy and waitFor is too short on a busy machine.
configure({ asyncUtilTimeout: 10000 });

// CodeMirror measures text ranges. jsdom has no layout engine.
Range.prototype.getClientRects ??= () => [];

afterEach(() => {
  cleanup();
  document.cookie = "csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
});
