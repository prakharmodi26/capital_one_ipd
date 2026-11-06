import { Fragment } from "react";
import { Route, Routes } from "react-router";
import { RedirectIfAuthenticated, RequireAuth, RequireRole } from "./auth/guards";
import { AppShell } from "./layout/AppShell";
import { NAV_ITEMS } from "./navigation";
import { GuidelinesPage } from "./pages/GuidelinesPage";
import { LoginPage } from "./pages/LoginPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { OverviewPage } from "./pages/OverviewPage";
import { PlaceholderPage } from "./pages/PlaceholderPage";
import { RequestAccessPage } from "./pages/RequestAccessPage";
import { AccessRequestsPage } from "./pages/AccessRequestsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { UsersPage } from "./pages/UsersPage";
import { useServerStatus } from "./server/context";
import { ServerBanner } from "./server/ServerStatus";

// Which component renders each nav path. Placeholders get replaced as the
// backlog items for each view land.
const PAGES = {
  "/": <OverviewPage />,
  "/analyze": <PlaceholderPage title="Analyze image" description="Upload a JPEG or PNG and check it against the active guidelines." />,
  "/batches": <PlaceholderPage title="Bulk analysis" description="Upload many images at once and track their progress." />,
  "/history": <PlaceholderPage title="History" description="Every submitted image, its status, and its verdict." />,
  "/review": <PlaceholderPage title="Review queue" description="Results the system was unsure about, waiting for a human decision." />,
  "/guidelines": <GuidelinesPage />,
  "/settings": <SettingsPage />,
  "/admin/users": <UsersPage />,
  "/admin/access-requests": <AccessRequestsPage />,
};

function routeFor(item) {
  const route = <Route key={item.path} index={item.path === "/"} path={item.path === "/" ? undefined : item.path} element={PAGES[item.path]} />;
  if (!item.roles) return route;
  return (
    <Route key={item.path} element={<RequireRole roles={item.roles} />}>
      {route}
    </Route>
  );
}
export function AppRoutes() {
  const { attempt } = useServerStatus();
  return (
    <>
      <ServerBanner />
      {/* A new key on Retry restarts the page, so it loads its data again. */}
      <Fragment key={attempt}>
        <Routes>
          <Route element={<RedirectIfAuthenticated />}>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/request-access" element={<RequestAccessPage />} />
          </Route>

          <Route element={<RequireAuth />}>
            <Route path="/" element={<AppShell />}>
              {NAV_ITEMS.map(routeFor)}
              <Route path="*" element={<NotFoundPage />} />
            </Route>
          </Route>
        </Routes>
      </Fragment>
    </>
  );
}