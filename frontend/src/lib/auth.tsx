"use client";

import { createContext, useContext, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { API_URL, getToken } from "@/lib/api";

type User = { id: number; email: string; role: "admin" | "farmer"; village_id?: string | null };
type AuthValue = { user: User | null; loading: boolean; login: (email: string, password: string) => Promise<void>; logout: () => void };
const AuthContext = createContext<AuthValue>({ user: null, loading: true, login: async () => {}, logout: () => {} });

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const token = getToken();
    if (!token) { setLoading(false); return; }
    fetch(`${API_URL}/auth/me`, { headers: { Authorization: `Bearer ${token}` }, cache: "no-store" })
      .then((r) => r.ok ? r.json() : null).then(setUser).catch(() => setUser(null)).finally(() => setLoading(false));
  }, []);
  async function login(email: string, password: string) {
    const response = await fetch(`${API_URL}/auth/login`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password }) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Unable to sign in");
    sessionStorage.setItem("qwater_token", data.access_token);
    setUser({ ...data.user, role: data.user.role || data.role });
  }
  function logout() { sessionStorage.removeItem("qwater_token"); setUser(null); router.push("/"); }
  return <AuthContext.Provider value={{ user, loading, login, logout }}>{children}</AuthContext.Provider>;
}

export function useAuth() { return useContext(AuthContext); }
