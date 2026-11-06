import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import { AppRoutes } from "./App";
import { AuthProvider } from "./auth/AuthProvider";
import { ServerStatusProvider } from "./server/ServerStatus";
import "./styles.css";

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <BrowserRouter>
      <ServerStatusProvider>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </ServerStatusProvider>
    </BrowserRouter>
  </StrictMode>,
);
