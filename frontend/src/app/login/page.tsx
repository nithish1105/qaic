"use client";

import * as React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { ArrowLeft, KeyRound, ShieldAlert, Smartphone, Sprout } from "lucide-react";
import { CustomCursor } from "@/components/custom-cursor";
import { LanguageSwitcher } from "@/components/language-switcher";
import { Button } from "@/components/ui/button";
import { GlassPanel } from "@/components/ui/glass-panel";
import { ApiError, apiClient, type AdminDemoAccountItem, type RegionSummary } from "@/lib/api";
import { loadHierarchy } from "@/lib/geo/hierarchy";

function resolvePostLoginDest(role: string, nextPath: string | null): string {
  const safeNext =
    nextPath && nextPath.startsWith("/") && !nextPath.startsWith("//")
      ? nextPath
      : null;
  if (role === "farmer") {
    return safeNext && safeNext.startsWith("/farmer") ? safeNext : "/farmer";
  }
  return safeNext && !safeNext.startsWith("/farmer") ? safeNext : "/admin";
}

function formatBackendUnavailableMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 404 && /application not found/i.test(err.message)) {
      return "Backend API is not deployed or offline on Railway (404 Application not found). Complete the Railway backend deploy to enable login, demo accounts, and OTP.";
    }
    return err.message;
  }
  const isLocal =
    typeof window !== "undefined" &&
    (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1");
  return isLocal
    ? "Cannot reach Q-WATER AP backend API (port 8000). Start FastAPI with `make api` and retry."
    : "Cannot reach Q-WATER AP backend API service. Ensure the Railway backend service is deployed and running.";
}

function LoginFormContent() {
  const t = useTranslations("auth");
  const navT = useTranslations("nav");
  const searchParams = useSearchParams();
  const nextPath = searchParams.get("next");

  const explicitTab = searchParams.get("tab");
  const initialTab =
    explicitTab === "farmer" || (explicitTab !== "admin" && (nextPath?.startsWith("/farmer") ?? false))
      ? "farmer"
      : "admin";
  const initialPurpose = searchParams.get("purpose") === "register" ? "register" : "login";

  const [tab, setTab] = React.useState<"admin" | "farmer">(initialTab);
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);

  // Admin state
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [totpCode, setTotpCode] = React.useState("");
  const [demoAccounts, setDemoAccounts] = React.useState<AdminDemoAccountItem[]>([]);
  const [demoEnabled, setDemoEnabled] = React.useState(false);
  const [demoBackendError, setDemoBackendError] = React.useState<string | null>(null);
  const [demoLoadingEmail, setDemoLoadingEmail] = React.useState<string | null>(null);

  const loadDemoCapabilities = React.useCallback(async (signal?: { active: boolean }) => {
    setDemoBackendError(null);
    try {
      const res = await apiClient.listDemoAdminAccounts();
      if (signal && !signal.active) return;
      setDemoEnabled(Boolean(res.enabled));
      setDemoAccounts(res.enabled ? (res.accounts ?? []) : []);
    } catch (err) {
      if (signal && !signal.active) return;
      setDemoEnabled(false);
      setDemoAccounts([]);
      setDemoBackendError(formatBackendUnavailableMessage(err));
    }
  }, []);

  React.useEffect(() => {
    const state = { active: true };
    void loadDemoCapabilities(state);
    return () => {
      state.active = false;
    };
  }, [loadDemoCapabilities]);

  // Farmer state
  const [purpose, setPurpose] = React.useState<"login" | "register">(initialPurpose);
  const [mobile, setMobile] = React.useState("");
  const [fullName, setFullName] = React.useState("");
  const [villageQuery, setVillageQuery] = React.useState("");
  const [villages, setVillages] = React.useState<RegionSummary[]>([]);
  const [villagesLoading, setVillagesLoading] = React.useState(false);
  const [villageSource, setVillageSource] = React.useState<"backend" | "local" | null>(null);
  const [villageNotice, setVillageNotice] = React.useState<string | null>(null);
  const [villageLgd, setVillageLgd] = React.useState<number | "">("");
  const [landRef, setLandRef] = React.useState("");
  const [landArea, setLandArea] = React.useState("");
  const [otpSent, setOtpSent] = React.useState(false);
  const [otpCode, setOtpCode] = React.useState("");
  const [otpStatusMsg, setOtpStatusMsg] = React.useState<string | null>(null);
  const [devOtpCode, setDevOtpCode] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (tab !== "farmer" || purpose !== "register") return;
    let active = true;
    setVillagesLoading(true);
    const timer = window.setTimeout(async () => {
      const qTrim = villageQuery.trim().toLowerCase();
      let backendItems: RegionSummary[] | null = null;
      let backendFailed = false;

      try {
        const res = await apiClient.listPublicVillages({
          q: qTrim || undefined,
          limit: 80,
        });
        backendItems = res.items || [];
      } catch {
        backendFailed = true;
      }

      if (!active) return;

      if (backendItems && backendItems.length > 0) {
        setVillages(backendItems);
        setVillageSource("backend");
        setVillageNotice(null);
        setVillageLgd((prev) =>
          prev !== "" && backendItems!.some((v) => v.lgd_code === Number(prev))
            ? prev
            : backendItems![0].lgd_code
        );
        setVillagesLoading(false);
        return;
      }

      // Fall back cleanly to local LGD hierarchy directory (/data/hierarchy.json)
      try {
        const idx = await loadHierarchy();
        if (!active) return;
        const matched = idx.searchEntries
          .filter((entry) => {
            if (entry.level !== "village") return false;
            if (!qTrim) return true;
            return (
              entry.nameEn.toLowerCase().includes(qTrim) ||
              entry.nameTe.toLowerCase().includes(qTrim) ||
              entry.nameHi.toLowerCase().includes(qTrim) ||
              entry.nameTa.toLowerCase().includes(qTrim) ||
              entry.parentPathEn.toLowerCase().includes(qTrim) ||
              String(entry.lgdCode).includes(qTrim)
            );
          })
          .slice(0, 80)
          .map(
            (entry): RegionSummary => ({
              lgd_code: entry.lgdCode,
              name_en: `${entry.nameEn} (${entry.parentPathEn})`,
              name_te: entry.nameTe,
              name_hi: entry.nameHi,
              name_ta: entry.nameTa,
              geometry_quality: entry.approximate ? "approximate_point" : "polygon",
              parent_lgd_code: entry.mandalLgd ?? null,
              district_lgd_code: entry.distLgd ?? null,
            })
          );

        setVillages(matched);
        setVillageSource("local");
        setVillageNotice(
          backendFailed
            ? "Loaded LGD villages from local /data/hierarchy.json. Start FastAPI backend (:8000) to request OTP and register."
            : matched.length > 0
              ? "Loaded LGD directory locally (backend boundaries table returned 0 matches)."
              : "No villages matched this search; you can still enter your numeric LGD code directly below."
        );
        setVillageLgd((prev) =>
          matched.length > 0
            ? prev !== "" && matched.some((v) => v.lgd_code === Number(prev))
              ? prev
              : matched[0].lgd_code
            : prev
        );
      } catch {
        if (!active) return;
        setVillages([]);
        setVillageNotice("Could not load LGD directory; enter your 6-digit LGD code directly below.");
      } finally {
        if (active) setVillagesLoading(false);
      }
    }, 180);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [tab, purpose, villageQuery]);

  async function handleAdminSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const session = await apiClient.adminLogin({
        email: email.trim(),
        password,
        totp_code: totpCode.trim(),
      });
      // Full browser navigation ensures Next.js proxy sees new httpOnly cookies and bypasses stale prefetched redirects
      window.location.replace(resolvePostLoginDest(session.user.role, nextPath));
    } catch (err) {
      setError(formatBackendUnavailableMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleAdminDemoLogin(demoEmail: string) {
    setError(null);
    setBusy(true);
    setDemoLoadingEmail(demoEmail);
    try {
      const session = await apiClient.adminDemoLogin({ email: demoEmail });
      window.location.replace(resolvePostLoginDest(session.user.role, nextPath));
    } catch (err) {
      setError(formatBackendUnavailableMessage(err));
    } finally {
      setDemoLoadingEmail(null);
      setBusy(false);
    }
  }

  async function requestOtpFlow() {
    setError(null);
    setOtpStatusMsg(null);
    setDevOtpCode(null);
    setBusy(true);
    try {
      const resp = await apiClient.requestFarmerOtp({ mobile: mobile.trim(), purpose });
      setOtpSent(true);
      setOtpCode("");
      setDevOtpCode(resp.dev_otp_code ?? null);
      setOtpStatusMsg(
        resp.dev_otp_code
          ? `OTP sent to ${resp.mobile_masked} (valid ${resp.expires_in_seconds}s). Development OTP displayed below.`
          : resp.provider === "console"
            ? `OTP sent to ${resp.mobile_masked} (valid ${resp.expires_in_seconds}s). Check the backend server terminal for [Q-WATER AP DEV OTP].`
            : `OTP sent to ${resp.mobile_masked} (valid ${resp.expires_in_seconds}s).`
      );
    } catch (err) {
      setError(formatBackendUnavailableMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleRequestOtp(e: React.FormEvent) {
    e.preventDefault();
    await requestOtpFlow();
  }

  async function handleVerifyOtp(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const session = await apiClient.verifyFarmerOtp({
        mobile: mobile.trim(),
        otp_code: otpCode.trim(),
        purpose,
        full_name: purpose === "register" ? fullName.trim() : null,
        village_lgd_code: purpose === "register" && villageLgd !== "" ? Number(villageLgd) : null,
        land_parcel_ref: purpose === "register" && landRef.trim() ? landRef.trim() : null,
        land_area_acres: purpose === "register" && landArea.trim() ? Number(landArea) : null,
      });
      window.location.replace(resolvePostLoginDest(session.user.role, nextPath));
    } catch (err) {
      setError(formatBackendUnavailableMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="relative min-h-screen overflow-hidden bg-[#04121F] text-[#ECF6FA]">
      <CustomCursor />
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0"
        style={{
          background:
            "radial-gradient(circle at 80% 18%, rgba(45, 226, 230, 0.14), transparent 45%), radial-gradient(circle at 18% 82%, rgba(123, 211, 137, 0.11), transparent 44%)",
        }}
      />
      <div className="noise-overlay pointer-events-none fixed inset-0" />

      <header className="relative z-10 border-b border-[#8FD6E8]/14 bg-[#04121F]/75 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-[84rem] items-center justify-between gap-4 px-5 sm:h-20 sm:px-8 lg:px-12">
          <Link href="/" className="flex items-center gap-3">
            <span className="grid h-9 w-9 place-items-center rounded-md border border-[#2DE2E6]/45 bg-[#071A2C] font-display text-lg font-semibold text-[#2DE2E6]">
              Q
            </span>
            <span className="font-mono-tech text-xs font-semibold tracking-[0.18em] text-[#ECF6FA]">
              {navT("brand")}
            </span>
          </Link>
          <div className="flex items-center gap-3">
            <Button asChild variant="outline" size="sm" className="border-[#8FD6E8]/25 text-xs">
              <Link href="/">
                <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{t("backHome")}</span>
              </Link>
            </Button>
            <LanguageSwitcher compact />
          </div>
        </div>
      </header>

      <main className="relative z-10 mx-auto max-w-5xl px-5 py-12 sm:px-8 lg:py-16">
        <div className="grid gap-10 lg:grid-cols-12 lg:items-start">
          <div className="lg:col-span-5">
            <p className="font-mono-tech text-[11px] uppercase tracking-[0.2em] text-[#2DE2E6]">
              {t("eyebrow")}
            </p>
            <h1 className="mt-4 font-display text-4xl leading-[1.08] tracking-[-0.02em] text-[#ECF6FA]">
              {t("title")}
            </h1>
            <p className="mt-4 text-sm leading-relaxed text-[#A5BED0] sm:text-base">
              {t("subtitle")}
            </p>
          </div>

          <div className="lg:col-span-7">
            <GlassPanel className="p-6 sm:p-8">
              <div className="grid grid-cols-2 gap-2 rounded-lg border border-[#8FD6E8]/18 bg-[#04121F]/70 p-1">
                <button
                  type="button"
                  onClick={() => {
                    setTab("admin");
                    setError(null);
                  }}
                  className={`flex items-center justify-center gap-2 rounded-md px-3 py-2.5 text-xs font-medium transition-colors ${
                    tab === "admin"
                      ? "bg-[#2DE2E6]/18 text-[#2DE2E6]"
                      : "text-[#9BB4C7] hover:text-[#ECF6FA]"
                  }`}
                >
                  <KeyRound className="h-4 w-4" aria-hidden="true" />
                  <span>{t("adminTab")}</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setTab("farmer");
                    setError(null);
                  }}
                  className={`flex items-center justify-center gap-2 rounded-md px-3 py-2.5 text-xs font-medium transition-colors ${
                    tab === "farmer"
                      ? "bg-[#7BD389]/18 text-[#7BD389]"
                      : "text-[#9BB4C7] hover:text-[#ECF6FA]"
                  }`}
                >
                  <Sprout className="h-4 w-4" aria-hidden="true" />
                  <span>{t("farmerTab")}</span>
                </button>
              </div>

              {error ? (
                <div
                  role="alert"
                  className="mt-5 flex items-start gap-2.5 rounded-md border border-[#FFB454]/45 bg-[#FFB454]/10 p-3 text-xs text-[#FFD18C]"
                >
                  <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{error}</span>
                </div>
              ) : null}

              {tab === "admin" ? (
                <div className="mt-6 space-y-5">
                  <form onSubmit={handleAdminSubmit} className="space-y-4">
                    <div>
                      <label htmlFor="admin-email" className="block font-mono-tech text-[11px] uppercase tracking-wider text-[#9BB4C7]">
                        {t("emailLabel")}
                      </label>
                      <input
                        id="admin-email"
                        type="email"
                        required
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        autoComplete="email"
                        className="mt-1.5 w-full rounded-md border border-[#8FD6E8]/22 bg-[#04121F]/80 px-3.5 py-2.5 text-sm text-[#ECF6FA] outline-none focus:border-[#2DE2E6]"
                      />
                    </div>
                    <div>
                      <label htmlFor="admin-password" className="block font-mono-tech text-[11px] uppercase tracking-wider text-[#9BB4C7]">
                        {t("passwordLabel")}
                      </label>
                      <input
                        id="admin-password"
                        type="password"
                        required
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        autoComplete="current-password"
                        className="mt-1.5 w-full rounded-md border border-[#8FD6E8]/22 bg-[#04121F]/80 px-3.5 py-2.5 text-sm text-[#ECF6FA] outline-none focus:border-[#2DE2E6]"
                      />
                    </div>
                    <div>
                      <label htmlFor="admin-totp" className="block font-mono-tech text-[11px] uppercase tracking-wider text-[#9BB4C7]">
                        {t("totpLabel")}
                      </label>
                      <input
                        id="admin-totp"
                        type="text"
                        inputMode="numeric"
                        required
                        minLength={6}
                        maxLength={8}
                        value={totpCode}
                        onChange={(e) => setTotpCode(e.target.value)}
                        placeholder="123456"
                        className="mt-1.5 w-full rounded-md border border-[#8FD6E8]/22 bg-[#04121F]/80 px-3.5 py-2.5 font-mono-tech text-sm tracking-[0.22em] text-[#ECF6FA] outline-none focus:border-[#2DE2E6]"
                      />
                    </div>
                    <Button type="submit" variant="aqua" size="lg" className="w-full" disabled={busy}>
                      {t("signInAdmin")}
                    </Button>
                  </form>

                  {demoAccounts.length > 0 ? (
                    <div
                      data-testid="admin-demo-login-box"
                      className="rounded-lg border border-[#FFB454]/35 bg-[#04121F]/65 p-4"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#FFB454]">
                          Demo Admin Quick Login (Development Only)
                        </p>
                        <span className="rounded border border-[#FFB454]/40 px-2 py-0.5 font-mono-tech text-[10px] text-[#FFD18C]">
                          is_demo=true
                        </span>
                      </div>
                      <p className="mt-1 text-[11px] text-[#9BB4C7]">
                        Audited one-click session for local seeded demo officials without manual TOTP entry. Disabled outside development.
                      </p>
                      <div className="mt-3 grid gap-2 sm:grid-cols-2">
                        {demoAccounts.map((acc) => (
                          <button
                            key={acc.email}
                            type="button"
                            disabled={busy}
                            data-testid={`demo-login-${acc.role}`}
                            onClick={() => void handleAdminDemoLogin(acc.email)}
                            className="flex flex-col items-start rounded-md border border-[#8FD6E8]/22 bg-[#071A2C]/85 px-3 py-2 text-left transition-colors hover:border-[#2DE2E6]/60 hover:bg-[#0B243B] disabled:opacity-50"
                          >
                            <span className="font-mono-tech text-[10px] uppercase tracking-wider text-[#2DE2E6]">
                              {demoLoadingEmail === acc.email ? "Signing in..." : acc.role}
                            </span>
                            <span className="mt-0.5 text-xs font-medium text-[#ECF6FA]">{acc.full_name}</span>
                            <span className="text-[10px] text-[#9BB4C7]">{acc.email}</span>
                          </button>
                        ))}
                      </div>
                    </div>
                  ) : demoBackendError ? (
                    <div
                      data-testid="admin-demo-backend-error"
                      className="rounded-lg border border-[#FFB454]/35 bg-[#FFB454]/10 p-4 text-xs text-[#FFD18C]"
                    >
                      <p className="font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#FFB454]">
                        Demo Quick Logins Waiting for Backend
                      </p>
                      <p className="mt-1">{demoBackendError}</p>
                      <button
                        type="button"
                        onClick={() => void loadDemoCapabilities()}
                        className="mt-2.5 rounded border border-[#FFB454]/45 px-2.5 py-1 font-mono-tech text-[11px] text-[#FFD18C] hover:bg-[#FFB454]/15"
                      >
                        Retry Backend Connection
                      </button>
                    </div>
                  ) : null}
                </div>
              ) : (
                <div className="mt-6 space-y-5">
                  {demoBackendError ? (
                    <div className="rounded-lg border border-[#FFB454]/35 bg-[#FFB454]/10 p-3 text-xs text-[#FFD18C]">
                      <p>{demoBackendError}</p>
                    </div>
                  ) : null}
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        setPurpose("login");
                        setOtpSent(false);
                        setOtpCode("");
                        setDevOtpCode(null);
                        setOtpStatusMsg(null);
                        setError(null);
                      }}
                      className={`rounded-md border px-3 py-1.5 text-xs ${
                        purpose === "login"
                          ? "border-[#7BD389]/60 bg-[#7BD389]/15 text-[#7BD389]"
                          : "border-[#8FD6E8]/20 text-[#9BB4C7]"
                      }`}
                    >
                      {t("purposeLogin")}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setPurpose("register");
                        setOtpSent(false);
                        setOtpCode("");
                        setDevOtpCode(null);
                        setOtpStatusMsg(null);
                        setError(null);
                      }}
                      className={`rounded-md border px-3 py-1.5 text-xs ${
                        purpose === "register"
                          ? "border-[#7BD389]/60 bg-[#7BD389]/15 text-[#7BD389]"
                          : "border-[#8FD6E8]/20 text-[#9BB4C7]"
                      }`}
                    >
                      {t("purposeRegister")}
                    </button>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[#8FD6E8]/15 bg-[#04121F]/65 px-3 py-2 text-xs text-[#9BB4C7]">
                    <span>{t("mockSmsNotice")}</span>
                    {demoEnabled && purpose === "login" ? (
                      <button
                        type="button"
                        onClick={() => setMobile("+919876543210")}
                        className="shrink-0 rounded border border-[#7BD389]/45 bg-[#7BD389]/12 px-2 py-1 font-mono-tech text-[10px] text-[#7BD389] hover:bg-[#7BD389]/22"
                      >
                        Demo Farmer: +919876543210
                      </button>
                    ) : null}
                  </div>

                  <form onSubmit={otpSent ? handleVerifyOtp : handleRequestOtp} className="space-y-4">
                    <div>
                      <label htmlFor="farmer-mobile" className="block font-mono-tech text-[11px] uppercase tracking-wider text-[#9BB4C7]">
                        {t("mobileLabel")}
                      </label>
                      <div className="mt-1.5 flex items-center gap-2">
                        <Smartphone className="h-4 w-4 text-[#7BD389]" aria-hidden="true" />
                        <input
                          id="farmer-mobile"
                          type="tel"
                          required
                          value={mobile}
                          onChange={(e) => setMobile(e.target.value)}
                          placeholder="+919876543210"
                          className="w-full rounded-md border border-[#8FD6E8]/22 bg-[#04121F]/80 px-3.5 py-2.5 text-sm text-[#ECF6FA] outline-none focus:border-[#7BD389]"
                        />
                      </div>
                    </div>

                    {purpose === "register" ? (
                      <>
                        <div>
                          <label htmlFor="farmer-name" className="block font-mono-tech text-[11px] uppercase tracking-wider text-[#9BB4C7]">
                            {t("fullNameLabel")}
                          </label>
                          <input
                            id="farmer-name"
                            type="text"
                            required
                            value={fullName}
                            onChange={(e) => setFullName(e.target.value)}
                            className="mt-1.5 w-full rounded-md border border-[#8FD6E8]/22 bg-[#04121F]/80 px-3.5 py-2.5 text-sm text-[#ECF6FA] outline-none focus:border-[#7BD389]"
                          />
                        </div>
                        <div>
                          <label htmlFor="farmer-village-search" className="block font-mono-tech text-[11px] uppercase tracking-wider text-[#9BB4C7]">
                            {t("villageLabel")}
                            {villageSource ? (
                              <span className="ml-2 text-[10px] text-[#2DE2E6]">
                                ({villageSource === "backend" ? "API" : "Local LGD"} · {villages.length})
                              </span>
                            ) : null}
                          </label>
                          <input
                            id="farmer-village-search"
                            type="text"
                            value={villageQuery}
                            onChange={(e) => setVillageQuery(e.target.value)}
                            placeholder="Search village name or LGD code (e.g. Pamarru / 589072)..."
                            className="mt-1.5 w-full rounded-md border border-[#8FD6E8]/22 bg-[#04121F]/80 px-3.5 py-2 text-xs text-[#ECF6FA] outline-none focus:border-[#7BD389]"
                          />
                          <select
                            id="farmer-village-select"
                            aria-label={t("villageLabel")}
                            value={villageLgd}
                            onChange={(e) => setVillageLgd(e.target.value ? Number(e.target.value) : "")}
                            required
                            className="mt-2 w-full rounded-md border border-[#8FD6E8]/22 bg-[#04121F]/90 px-3.5 py-2.5 text-sm text-[#ECF6FA] outline-none focus:border-[#7BD389]"
                          >
                            {villagesLoading && villages.length === 0 ? (
                              <option value="">Loading LGD villages...</option>
                            ) : villages.length === 0 ? (
                              <option value="">Select or enter LGD village code...</option>
                            ) : (
                              villages.map((v) => (
                                <option key={v.lgd_code} value={v.lgd_code}>
                                  {v.name_en} (LGD {v.lgd_code})
                                </option>
                              ))
                            )}
                          </select>
                          <div className="mt-2 flex items-center gap-2">
                            <label htmlFor="farmer-village-lgd-direct" className="shrink-0 font-mono-tech text-[10px] text-[#9BB4C7]">
                              Or LGD Code:
                            </label>
                            <input
                              id="farmer-village-lgd-direct"
                              type="number"
                              min={1}
                              value={villageLgd}
                              onChange={(e) => setVillageLgd(e.target.value ? Number(e.target.value) : "")}
                              placeholder="e.g. 589072"
                              className="w-full rounded-md border border-[#8FD6E8]/20 bg-[#04121F]/80 px-2.5 py-1.5 font-mono-tech text-xs text-[#ECF6FA] outline-none focus:border-[#7BD389]"
                            />
                          </div>
                          {villageNotice ? (
                            <p className="mt-1.5 text-[11px] text-[#FFB454]">{villageNotice}</p>
                          ) : null}
                        </div>
                        <div className="grid gap-3 sm:grid-cols-2">
                          <div>
                            <label htmlFor="farmer-land-ref" className="block font-mono-tech text-[11px] uppercase tracking-wider text-[#9BB4C7]">
                              {t("landRefLabel")}
                            </label>
                            <input
                              id="farmer-land-ref"
                              type="text"
                              value={landRef}
                              onChange={(e) => setLandRef(e.target.value)}
                              className="mt-1.5 w-full rounded-md border border-[#8FD6E8]/22 bg-[#04121F]/80 px-3 py-2 text-sm text-[#ECF6FA] outline-none focus:border-[#7BD389]"
                            />
                          </div>
                          <div>
                            <label htmlFor="farmer-land-area" className="block font-mono-tech text-[11px] uppercase tracking-wider text-[#9BB4C7]">
                              {t("landAreaLabel")}
                            </label>
                            <input
                              id="farmer-land-area"
                              type="number"
                              step="0.01"
                              min="0.1"
                              value={landArea}
                              onChange={(e) => setLandArea(e.target.value)}
                              className="mt-1.5 w-full rounded-md border border-[#8FD6E8]/22 bg-[#04121F]/80 px-3 py-2 text-sm text-[#ECF6FA] outline-none focus:border-[#7BD389]"
                            />
                          </div>
                        </div>
                      </>
                    ) : null}

                    {otpSent ? (
                      <div className="space-y-2.5">
                        {otpStatusMsg ? (
                          <div
                            role="status"
                            className="rounded-md border border-[#7BD389]/40 bg-[#7BD389]/10 px-3 py-2 text-xs text-[#7BD389]"
                          >
                            {otpStatusMsg}
                          </div>
                        ) : null}
                        {devOtpCode ? (
                          <div
                            data-testid="dev-otp-box"
                            className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[#2DE2E6]/45 bg-[#071A2C]/90 px-3.5 py-2.5"
                          >
                            <div>
                              <p className="font-mono-tech text-[10px] uppercase tracking-wider text-[#2DE2E6]">
                                Local Dev / Console OTP (Demo Only)
                              </p>
                              <p
                                data-testid="dev-otp-code"
                                className="mt-0.5 font-mono-tech text-lg font-semibold tracking-[0.28em] text-[#ECF6FA]"
                              >
                                {devOtpCode}
                              </p>
                            </div>
                            <button
                              type="button"
                              onClick={() => setOtpCode(devOtpCode)}
                              className="rounded-md border border-[#7BD389]/55 bg-[#7BD389]/15 px-3 py-1.5 font-mono-tech text-[11px] font-medium text-[#7BD389] transition-colors hover:bg-[#7BD389]/25"
                            >
                              Use OTP
                            </button>
                          </div>
                        ) : null}
                        <div className="flex items-center justify-between gap-2">
                          <label htmlFor="farmer-otp" className="block font-mono-tech text-[11px] uppercase tracking-wider text-[#7BD389]">
                            {t("otpLabel")}
                          </label>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void requestOtpFlow()}
                            className="font-mono-tech text-[11px] text-[#2DE2E6] hover:underline disabled:opacity-50"
                          >
                            Resend OTP
                          </button>
                        </div>
                        <input
                          id="farmer-otp"
                          type="text"
                          inputMode="numeric"
                          required
                          minLength={6}
                          maxLength={6}
                          value={otpCode}
                          onChange={(e) => setOtpCode(e.target.value)}
                          placeholder="000000"
                          className="w-full rounded-md border border-[#7BD389]/45 bg-[#04121F]/80 px-3.5 py-2.5 font-mono-tech text-sm tracking-[0.24em] text-[#ECF6FA] outline-none focus:border-[#7BD389]"
                        />
                      </div>
                    ) : null}

                    <Button type="submit" variant="aqua" size="lg" className="w-full" disabled={busy}>
                      {otpSent ? t("verifyOtp") : t("sendOtp")}
                    </Button>
                  </form>
                </div>
              )}
            </GlassPanel>
          </div>
        </div>
      </main>
    </div>
  );
}

export default function LoginPage() {
  return (
    <React.Suspense
      fallback={
        <div className="min-h-screen bg-[#04121F]" />
      }
    >
      <LoginFormContent />
    </React.Suspense>
  );
}
