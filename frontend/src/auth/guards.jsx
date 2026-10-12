import { Navigate, Outlet, useLocation } from "react-router";
import { hasRole, useAuth } from "./context";
import { ForbiddenPage } from "../pages/ForbiddenPage";

// These guards only shape the UI. The API enforces every permission on its own
// (docs/SECURITY_AND_PERMISSIONS.md), so hiding a view is never the boundary.

export function FullPageLoader() {
  return (
    <div className="full-page-center" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      <span className="sr-only">Checking your session…</span>
    </div>
  );
}

/** Renders child routes only with a session; otherwise sends the user to /login. */
export function RequireAuth() {
  const { status } = useAuth();
  const location = useLocation();

  if (status === "loading") return <FullPageLoader />;
  if (status !== "authenticated") {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }
  return <Outlet />;
}

/** Renders child routes only for the given roles; otherwise shows a 403 view. */
export function RequireRole({ roles }) {
  const { user } = useAuth();
  if (!hasRole(user, roles)) return <ForbiddenPage />;
  return <Outlet />;
}

/** For /login: a signed-in user has no reason to see it. */
export function RedirectIfAuthenticated() {
  const { status } = useAuth();
  const location = useLocation();

  if (status === "loading") return <FullPageLoader />;
  if (status === "authenticated") {
    const target = location.state?.from?.pathname ?? "/";
    return <Navigate to={target} replace />;
  }
  return <Outlet />;
}
