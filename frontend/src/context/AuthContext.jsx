import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import api, { tokenStore } from "../api/client.js";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(Boolean(tokenStore.get()));
  const [unreachable, setUnreachable] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!tokenStore.get()) return;
    setLoading(true);
    setUnreachable(false);
    api
      .get("/auth/me")
      .then((res) => setUser(res.data.user))
      .catch((err) => {
        // Only a rejected token ends the session. A cold-starting or briefly unavailable API must not log people out.
        if (err.response?.status === 401) tokenStore.clear();
        else setUnreachable(true);
      })
      .finally(() => setLoading(false));
  }, [attempt]);

  const authenticate = useCallback(async (path, email, password) => {
    const res = await api.post(`/auth/${path}`, { email, password });
    tokenStore.set(res.data.token);
    setUser(res.data.user);
  }, []);

  const value = useMemo(
    () => ({
      user,
      loading,
      unreachable,
      retry: () => setAttempt((n) => n + 1),
      login: (email, password) => authenticate("login", email, password),
      register: (email, password) => authenticate("register", email, password),
      logout: () => {
        tokenStore.clear();
        setUser(null);
      },
    }),
    [user, loading, unreachable, authenticate]
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);
