import { createContext, useContext } from "react";

/**
 * { down, attempt, retry } for the "can't reach the server" banner. `attempt` goes up on
 * every Retry; pages and the session check start over when it changes. Without a provider
 * (e.g. a test that renders one page) the server is simply assumed to be up.
 */
export const ServerStatusContext = createContext({ down: false, attempt: 0, retry() {} });

export function useServerStatus() {
  return useContext(ServerStatusContext);
}
