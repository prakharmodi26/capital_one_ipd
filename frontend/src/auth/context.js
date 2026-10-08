import { createContext, useContext } from "react";

export const AuthContext = createContext(null);

/**
 * { status: "loading" | "authenticated" | "anonymous", user, signIn, signOut }
 * The user object is the API's UserSerializer shape (id, email, username, role, status).
 */
export function useAuth() {
  const value = useContext(AuthContext);
  if (value === null) throw new Error("useAuth must be used inside <AuthProvider>");
  return value;
}

export function hasRole(user, roles) {
  return !roles || roles.length === 0 || (user != null && roles.includes(user.role));
}
