import { useEffect, useState } from "react";
import { api } from "./api.js";

const STORAGE_KEY = "krikbuzz-token";

/** The logged-in fan, remembered between visits. user is null when nobody is logged in. */
export function useAuth() {
  const [token, setToken] = useState(() => localStorage.getItem(STORAGE_KEY));
  const [user, setUser] = useState(null);

  // On page load we may have a saved token but don't know whose it is, or if it still works.
  useEffect(() => {
    if (!token || user) return;
    let current = true;
    api("/auth/me", { token })
      .then((data) => current && setUser(data.user))
      .catch((error) => current && error.status === 401 && logOut());
    return () => {
      current = false;
    };
  }, [token, user]);

  async function enter(path, body) {
    const data = await api(path, { body });
    localStorage.setItem(STORAGE_KEY, data.token);
    setToken(data.token);
    setUser(data.user);
  }

  function logOut() {
    localStorage.removeItem(STORAGE_KEY);
    setToken(null);
    setUser(null);
  }

  return {
    user,
    token,
    logIn: (fields) => enter("/auth/login", fields),
    signUp: (fields) => enter("/auth/signup", fields),
    logOut,
  };
}
