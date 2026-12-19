"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { KeyRound, LogOut, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassPanel } from "@/components/ui/glass-panel";
import { PortalNavBar } from "@/components/portal/PortalNavBar";
import { ApiError, apiClient, type AuthUserSummary, type SessionItem } from "@/lib/api";

export function ProfileView() {
  const t = useTranslations("profile");
  const router = useRouter();

  const [user, setUser] = React.useState<AuthUserSummary | null>(null);
  const [sessions, setSessions] = React.useState<SessionItem[]>([]);
  const [currentPassword, setCurrentPassword] = React.useState("");
  const [newPassword, setNewPassword] = React.useState("");
  const [notice, setNotice] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  const load = React.useCallback(async () => {
    try {
      const [me, sess] = await Promise.all([apiClient.getMe(), apiClient.listSessions()]);
      setUser(me);
      setSessions(sess.sessions);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.replace("/login?next=/profile");
      }
    }
  }, [router]);

  React.useEffect(() => {
    void load();
  }, [load]);

  async function handleRevoke(sessionId: string) {
    setError(null);
    try {
      await apiClient.revokeSession(sessionId);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not revoke session.");
    }
  }

  async function handleLogoutEverywhere() {
    try {
      await apiClient.logoutEverywhere();
    } catch {
      // Proceed to login cleanly even if the session already expired
    } finally {
      window.location.replace("/login");
    }
  }

  async function handlePasswordChange(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      const res = await apiClient.changePassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      setCurrentPassword("");
      setNewPassword("");
      setNotice(res.detail);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Password update failed.");
    }
  }

  return (
    <div className="relative min-h-screen bg-[#04121F] text-[#ECF6FA]">
      <div className="noise-overlay pointer-events-none fixed inset-0" />
      <PortalNavBar user={user} portalKind="profile" />

      <main className="relative z-10 mx-auto max-w-4xl space-y-8 px-5 py-10 sm:px-8">
        <div className="border-b border-[#8FD6E8]/15 pb-6">
          <h1 className="font-display text-3xl text-[#ECF6FA]">{t("title")}</h1>
          <p className="mt-2 text-sm text-[#A5BED0]">{t("subtitle")}</p>
          {user ? (
            <div className="mt-4 flex flex-wrap gap-2 font-mono-tech text-xs text-[#2DE2E6]">
              <span>{user.full_name}</span>
              <span>•</span>
              <span>role={user.role}</span>
              {user.email ? <span>• {user.email}</span> : null}
              {user.mobile_masked ? <span>• {user.mobile_masked}</span> : null}
            </div>
          ) : null}
        </div>

        {error ? (
          <div role="alert" className="rounded-md border border-[#FFB454]/50 bg-[#FFB454]/15 p-3 text-xs text-[#FFD18C]">
            {error}
          </div>
        ) : null}
        {notice ? (
          <div className="rounded-md border border-[#7BD389]/45 bg-[#7BD389]/12 p-3 text-xs text-[#9FE4AA]">
            {notice}
          </div>
        ) : null}

        <GlassPanel className="p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="font-mono-tech text-xs uppercase tracking-[0.18em] text-[#2DE2E6]">
              {t("activeSessions")}
            </h2>
            <Button type="button" variant="outline" size="sm" onClick={handleLogoutEverywhere}>
              <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{t("logoutEverywhereBtn")}</span>
            </Button>
          </div>
          <div className="mt-4 space-y-3">
            {sessions.map((s) => (
              <div key={s.id} className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[#8FD6E8]/15 bg-[#04121F]/65 p-3 text-xs">
                <div>
                  <p className="font-medium text-[#ECF6FA]">
                    {s.user_agent || "Browser session"}{" "}
                    {s.is_current ? (
                      <span className="ml-2 rounded border border-[#7BD389]/45 bg-[#7BD389]/12 px-2 py-0.5 font-mono-tech text-[10px] text-[#7BD389]">
                        {t("currentBadge")}
                      </span>
                    ) : null}
                  </p>
                  <p className="mt-1 font-mono-tech text-[11px] text-[#9BB4C7]">
                    IP: {s.ip_address || "-"} • Last seen: {new Date(s.last_seen_at).toLocaleString()}
                  </p>
                </div>
                {!s.is_current ? (
                  <Button type="button" size="sm" variant="outline" onClick={() => handleRevoke(s.id)}>
                    <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>{t("revokeBtn")}</span>
                  </Button>
                ) : null}
              </div>
            ))}
          </div>
        </GlassPanel>

        {user && user.role !== "farmer" ? (
          <GlassPanel className="p-6">
            <h2 className="font-mono-tech text-xs uppercase tracking-[0.18em] text-[#FFB454]">
              <KeyRound className="mr-1.5 inline h-3.5 w-3.5" aria-hidden="true" />
              {t("changePasswordHeading")}
            </h2>
            <form onSubmit={handlePasswordChange} className="mt-4 grid gap-4 sm:grid-cols-2">
              <div>
                <label className="block font-mono-tech text-[11px] uppercase text-[#9BB4C7]">
                  {t("currentPassword")}
                </label>
                <input
                  type="password"
                  required
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  className="mt-1.5 w-full rounded-md border border-[#8FD6E8]/22 bg-[#04121F] px-3 py-2 text-sm text-[#ECF6FA]"
                />
              </div>
              <div>
                <label className="block font-mono-tech text-[11px] uppercase text-[#9BB4C7]">
                  {t("newPassword")}
                </label>
                <input
                  type="password"
                  required
                  minLength={12}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="mt-1.5 w-full rounded-md border border-[#8FD6E8]/22 bg-[#04121F] px-3 py-2 text-sm text-[#ECF6FA]"
                />
              </div>
              <div className="sm:col-span-2">
                <Button type="submit" variant="aqua" size="md">
                  {t("updatePasswordBtn")}
                </Button>
              </div>
            </form>
          </GlassPanel>
        ) : null}
      </main>
    </div>
  );
}
