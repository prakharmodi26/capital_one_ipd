import { useCallback, useEffect, useMemo, useState } from "react";
import { SERVER_DOWN_EVENT, SERVER_UP_EVENT } from "../api/client";
import { ServerStatusContext, useServerStatus } from "./context";

// Tracks whether the API answers. The API client announces a failed or successful call
// (see api/client.js); this turns those announcements into the banner below.
export function ServerStatusProvider({ children }) {
  const [down, setDown] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const markDown = () => setDown(true);
    const markUp = () => setDown(false);
    window.addEventListener(SERVER_DOWN_EVENT, markDown);
    window.addEventListener(SERVER_UP_EVENT, markUp);
    return () => {
      window.removeEventListener(SERVER_DOWN_EVENT, markDown);
      window.removeEventListener(SERVER_UP_EVENT, markUp);
    };
  }, []);

  // Hide the banner and load everything again; if the server is still down it comes back.
  const retry = useCallback(() => {
    setDown(false);
    setAttempt((n) => n + 1);
  }, []);

  const value = useMemo(() => ({ down, attempt, retry }), [down, attempt, retry]);
  return <ServerStatusContext.Provider value={value}>{children}</ServerStatusContext.Provider>;
}

export function ServerBanner() {
  const { down, retry } = useServerStatus();
  if (!down) return null;
  return (
    <div className="server-banner" role="alert">
      <span>Can't reach the server. Check that it is running, then press Retry.</span>
      <button type="button" className="button button-ghost" onClick={retry}>
        Retry
      </button>
    </div>
  );
}
