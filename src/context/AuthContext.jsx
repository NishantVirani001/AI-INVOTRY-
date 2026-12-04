import { createContext, useContext, useState, useEffect } from "react";
import authService from "../services/authService";
import { clearApiCache } from "../services/apiClient";

const AuthContext = createContext(null);

// Pre-seeded demo directory metadata (no plaintext passwords stored)
const PRESEEDED_USERS = [
  { name: "Ava Whitfield", email: "admin@stockpilot.io", role: "Admin" },
  { name: "Marcus Reyes", email: "manager@stockpilot.io", role: "Manager" },
  { name: "Priya Nair", email: "employee@stockpilot.io", role: "Employee" },
  { name: "Denver Build Co.", email: "customer@stockpilot.io", role: "Customer" },
];

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => {
    try {
      const stored = typeof window !== "undefined" ? localStorage.getItem("stockpilot-user") : null;
      return stored ? JSON.parse(stored) : null;
    } catch {
      return null;
    }
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  // Initialize registry metadata for role auto-detection on login form
  useEffect(() => {
    try {
      const stored = JSON.parse(localStorage.getItem("stockpilot-registered-users") || "[]");
      let updated = false;
      // Strip any legacy plaintext passwords if previously saved
      const combined = stored.map(({ password: _pw, ...rest }) => {
        if (_pw !== undefined) updated = true;
        return rest;
      });
      for (const pre of PRESEEDED_USERS) {
        if (!combined.some((u) => u.email.toLowerCase() === pre.email.toLowerCase())) {
          combined.push(pre);
          updated = true;
        }
      }
      if (updated || stored.length === 0) {
        localStorage.setItem("stockpilot-registered-users", JSON.stringify(combined));
      }
    } catch {}
  }, []);

  const login = async (email, password, requestedRole = null) => {
    setLoading(true);
    setError(null);
    const cleanEmail = (email || "").trim().toLowerCase();

    let registeredUser = null;
    try {
      const storedUsers = JSON.parse(localStorage.getItem("stockpilot-registered-users") || "[]");
      registeredUser = storedUsers.find((u) => u.email.toLowerCase() === cleanEmail);
    } catch {}

    const targetRole =
      requestedRole ||
      registeredUser?.role ||
      (cleanEmail.includes("cust") ? "Customer" : cleanEmail.includes("manager") ? "Manager" : "Admin");

    try {
      const res = await authService.login(cleanEmail, password);
      if (res && res.access_token && res.user) {
        // Always honor the authoritative role from backend user record
        const finalRole = res.user.role || targetRole;
        const authUser = {
          ...res.user,
          role: finalRole,
          avatarColor: res.user.avatarColor || "#F5C518",
        };

        localStorage.setItem("stockpilot-token", res.access_token);
        localStorage.setItem("stockpilot-user", JSON.stringify(authUser));
        clearApiCache();

        try {
          const stored = JSON.parse(localStorage.getItem("stockpilot-registered-users") || "[]");
          const idx = stored.findIndex((u) => u.email.toLowerCase() === cleanEmail);
          const rec = {
            id: authUser.id,
            name: authUser.name,
            email: cleanEmail,
            role: finalRole,
            avatarColor: authUser.avatarColor,
          };
          if (idx !== -1) stored[idx] = { ...stored[idx], ...rec };
          else stored.push(rec);
          localStorage.setItem("stockpilot-registered-users", JSON.stringify(stored));
        } catch {}

        setUser(authUser);
        setLoading(false);
        return { success: true, user: authUser };
      }
    } catch (err) {
      if (err.status === 401 || err.status === 400) {
        setLoading(false);
        const msg = err.message || "Invalid email or password.";
        setError(msg);
        return { success: false, error: msg };
      }

      // Offline/static hosting fallback ONLY when backend is unreachable (status 0 or 503)
      const isNetworkDown = !err.status || err.status === 0 || err.status === 503;
      if (isNetworkDown && password === "password123") {
        const offlineUser = {
          id: registeredUser?.id || `u_${cleanEmail.replace(/[^a-z0-9]/g, "_")}`,
          name: registeredUser?.name || cleanEmail.split("@")[0].toUpperCase(),
          email: cleanEmail,
          role: registeredUser?.role || targetRole,
          avatarColor: registeredUser?.avatarColor || "#F5C518",
        };
        setUser(offlineUser);
        localStorage.setItem("stockpilot-user", JSON.stringify(offlineUser));
        localStorage.setItem("stockpilot-token", `offline-${offlineUser.id}`);
        clearApiCache();
        setLoading(false);
        return { success: true, user: offlineUser };
      }

      setLoading(false);
      const msg = err.message || "Unable to connect to authentication server.";
      setError(msg);
      return { success: false, error: msg };
    }

    setLoading(false);
    return { success: false, error: "Sign in failed." };
  };

  const signup = async (userData) => {
    setLoading(true);
    setError(null);
    const chosenRole = userData.role || "Admin";
    const cleanEmail = userData.email.trim().toLowerCase();

    try {
      const res = await authService.signup({
        ...userData,
        email: cleanEmail,
        role: chosenRole,
      });

      if (res && res.access_token && res.user) {
        const authUser = {
          ...res.user,
          role: res.user.role || chosenRole,
          avatarColor: res.user.avatarColor || "#F5C518",
        };
        localStorage.setItem("stockpilot-token", res.access_token);
        localStorage.setItem("stockpilot-user", JSON.stringify(authUser));
        clearApiCache();

        try {
          const stored = JSON.parse(localStorage.getItem("stockpilot-registered-users") || "[]");
          const idx = stored.findIndex((u) => u.email.toLowerCase() === cleanEmail);
          const localRecord = {
            id: authUser.id,
            name: authUser.name,
            email: cleanEmail,
            role: authUser.role,
            avatarColor: authUser.avatarColor,
          };
          if (idx !== -1) stored[idx] = { ...stored[idx], ...localRecord };
          else stored.push(localRecord);
          localStorage.setItem("stockpilot-registered-users", JSON.stringify(stored));
        } catch {}

        setUser(authUser);
        setLoading(false);
        return { success: true, user: authUser };
      }
    } catch (err) {
      // Only allow offline demo signup if backend is unreachable, never on 400 validation errors
      const isNetworkDown = !err.status || err.status === 0 || err.status === 503;
      if (!isNetworkDown) {
        setLoading(false);
        const msg = err.message || "Signup failed.";
        setError(msg);
        return { success: false, error: msg };
      }

      const colors = ["#F5C518", "#4C8DFF", "#33C481", "#FF5722", "#9C27B0"];
      const localUser = {
        id: `u_${Date.now().toString(36)}`,
        name: userData.name.trim(),
        email: cleanEmail,
        role: chosenRole,
        avatarColor: colors[Math.floor(Math.random() * colors.length)],
      };
      localStorage.setItem("stockpilot-token", `offline_${localUser.id}`);
      localStorage.setItem("stockpilot-user", JSON.stringify(localUser));
      clearApiCache();
      setUser(localUser);
      setLoading(false);
      return { success: true, user: localUser };
    }

    setLoading(false);
    return { success: false, error: "Signup failed." };
  };

  const logout = () => {
    setUser(null);
    localStorage.removeItem("stockpilot-user");
    localStorage.removeItem("stockpilot-token");
    clearApiCache();
  };

  const switchRole = (newRole) => {
    if (!user) return;
    const updated = { ...user, role: newRole };
    setUser(updated);
    localStorage.setItem("stockpilot-user", JSON.stringify(updated));
    try {
      const stored = JSON.parse(localStorage.getItem("stockpilot-registered-users") || "[]");
      const idx = stored.findIndex((u) => u.email.toLowerCase() === user.email.toLowerCase());
      if (idx !== -1) {
        stored[idx].role = newRole;
        localStorage.setItem("stockpilot-registered-users", JSON.stringify(stored));
      }
    } catch {}
  };

  const hasRole = (...roles) => {
    if (!user) return false;
    const userRole = (user.role || "").toLowerCase();
    return roles.some((r) => r.toLowerCase() === userRole);
  };

  return (
    <AuthContext.Provider
      value={{ user, login, signup, logout, switchRole, loading, error, hasRole }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}

export default AuthContext;
