import { useCallback, useEffect, useMemo, useState } from "react";
import { fetchSession, login, logout } from "../api/auth";
import { UNAUTHORIZED_EVENT } from "../api/client";
import { useServerStatus } from "../server/context";
import { AuthContext } from "./context";

// The server session is the source of truth. We only mirror the current user in
// memory; a page refresh asks the API again via GET /auth/session.
export function AuthProvider({ children }) {
  const [state, setState] = useState({ status: "loading", user: null, error: null });

  // Pressing Retry on the server banner asks the API about the session again.
  const { attempt } = useServerStatus();

  useEffect(() => {
    let cancelled = false;
    fetchSession()
      .then((user) => {
        if (!cancelled) setState({ status: user ? "authenticated" : "anonymous", user, error: null });
      })
      .catch((error) => {
        // API unreachable: treat as signed out so protected views stay closed. Someone who
        // is already signed in stays signed in; a dead server doesn't end their session.
        if (!cancelled) {
          setState((prev) => (prev.status === "authenticated" ? prev : { status: "anonymous", user: null, error }));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  // Any API call that comes back 401 means the session ended (expired,
  // deactivated, signed out elsewhere). Drop the user so guards redirect.
  useEffect(() => {
    const onUnauthorized = () => setState({ status: "anonymous", user: null, error: null });
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, []);

  const signIn = useCallback(async (email, password) => {
    const user = await login(email, password);
    setState({ status: "authenticated", user, error: null });
    return user;
  }, []);

  const signOut = useCallback(async () => {
    try {
      await logout();
    } finally {
      setState({ status: "anonymous", user: null, error: null });
    }
  }, []);

  const value = useMemo(() => ({ ...state, signIn, signOut }), [state, signIn, signOut]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
