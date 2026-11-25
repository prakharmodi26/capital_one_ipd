import { Fragment, lazy, Suspense } from "react";
import { Route, Routes } from "react-router";
import { RedirectIfAuthenticated, RequireAuth, RequireRole } from "./auth/guards";
import { AppShell } from "./layout/AppShell";
import { NAV_ITEMS } from "./navigation";
import { AnalyzePage } from "./pages/AnalyzePage";
import { BatchPage } from "./pages/BatchPage";
import { BatchesPage } from "./pages/BatchesPage";
import { HistoryPage } from "./pages/HistoryPage";
import { LoginPage } from "./pages/LoginPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { OverviewPage } from "./pages/OverviewPage";
import { RequestAccessPage } from "./pages/RequestAccessPage";
import { RunPage } from "./pages/RunPage";
import { AccessRequestsPage } from "./pages/AccessRequestsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { UsersPage } from "./pages/UsersPage";
import { useServerStatus } from "./server/context";
import { ServerBanner } from "./server/ServerStatus";

const GuidelinesPage = lazy(async () => {
  const { GuidelinesPage } = await import("./pages/GuidelinesPage");
  return { default: GuidelinesPage };
});

// Which component renders each nav path.
const PAGES = {
  "/": <OverviewPage />,
  "/analyze": <AnalyzePage />,
  "/batches": <BatchesPage />,
  "/history": <HistoryPage />,
  "/guidelines": (
    <Suspense fallback={<p className="muted">Loading guidelines…</p>}>
      <GuidelinesPage />
    </Suspense>
  ),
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
              {/* Detail views reached from the lists above; they have no nav entry of their own. */}
              <Route path="analyze/:runId" element={<RunPage />} />
              <Route path="batches/:batchId" element={<BatchPage />} />
              <Route path="*" element={<NotFoundPage />} />
            </Route>
          </Route>
        </Routes>
      </Fragment>
    </>
  );
}
