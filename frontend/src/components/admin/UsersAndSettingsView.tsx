"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useTranslations } from "next-intl";
import { z } from "zod";
import {
  BellRing,
  KeyRound,
  LogOut,
  ServerCrash,
  Settings,
  Sliders,
  UserCheck,
  UserPlus,
  Users,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { apiClient, type AuthUserSummary, type TwoFactorResetResponse } from "@/lib/api";
import { useAdminPortal } from "./AdminPortalContext";
import {
  AdminErrorState,
  AdminLoadingSkeleton,
  AdminPermissionDenied,
} from "./AdminUiPrimitives";

const createUserSchema = z.object({
  full_name: z.string().trim().min(2).max(120),
  email: z.string().email(),
  password: z.string().min(12),
  role_id: z.enum(["super_admin", "water_admin", "analyst", "auditor"]),
  district_lgd: z.string().optional(),
});

type CreateUserValues = z.infer<typeof createUserSchema>;

export function UsersAndSettingsView() {
  const { user, districts } = useAdminPortal();
  const t = useTranslations("adminPortal");
  const queryClient = useQueryClient();

  const [tab, setTab] = React.useState<"users" | "parameters" | "alerts" | "jobs">("users");
  const [userSearch, setUserSearch] = React.useState("");
  const [feedback, setFeedback] = React.useState<string | null>(null);
  const [totpReveal, setTotpReveal] = React.useState<TwoFactorResetResponse | null>(null);
  const [createdUri, setCreatedUri] = React.useState<string | null>(null);

  const isSuperAdmin = user?.role === "super_admin";
  const canVerifyFarmers = isSuperAdmin || user?.role === "water_admin";
  const [onlyPendingFarmers, setOnlyPendingFarmers] = React.useState(false);

  const usersQuery = useQuery({
    queryKey: ["super-users"],
    queryFn: () => apiClient.listUsers(),
    enabled: canVerifyFarmers,
  });

  const deliveryStatsQuery = useQuery({
    queryKey: ["notif-delivery-stats"],
    queryFn: () => apiClient.getNotificationDeliveryStats().catch(() => null),
    enabled: canVerifyFarmers,
  });

  const settingsQuery = useQuery({
    queryKey: ["super-settings"],
    queryFn: () => apiClient.listSystemSettings(),
    enabled: isSuperAdmin,
  });

  const rulesQuery = useQuery({
    queryKey: ["super-alert-rules"],
    queryFn: () => apiClient.listAlertRules(),
    enabled: isSuperAdmin,
  });

  const failedJobsQuery = useQuery({
    queryKey: ["super-failed-jobs"],
    queryFn: () => apiClient.listFailedJobs(),
    enabled: isSuperAdmin,
  });

  const form = useForm<CreateUserValues>({
    resolver: zodResolver(createUserSchema),
    defaultValues: {
      full_name: "",
      email: "",
      password: "",
      role_id: "analyst",
      district_lgd: "",
    },
  });

  const createMut = useMutation({
    mutationFn: (vals: CreateUserValues) =>
      apiClient.createUser({
        full_name: vals.full_name,
        email: vals.email,
        password: vals.password,
        role_id: vals.role_id,
        district_scopes: vals.district_lgd ? [Number(vals.district_lgd)] : [],
        is_active: true,
        is_demo: true,
      }),
    onSuccess: async (res) => {
      setCreatedUri(res.totp_provisioning_uri || null);
      setFeedback(t("settings.userCreated", { email: res.user.email || res.user.full_name }));
      form.reset({ full_name: "", email: "", password: "", role_id: "analyst", district_lgd: "" });
      await queryClient.invalidateQueries({ queryKey: ["super-users"] });
    },
  });

  const statusMut = useMutation({
    mutationFn: ({ id, active }: { id: string; active: boolean }) =>
      apiClient.updateUserStatus(id, {
        is_active: active,
        reason: active ? "Re-enabled by super_admin" : "Disabled by super_admin",
      }),
    onSuccess: async (u) => {
      setFeedback(`${u.full_name}: ${u.is_active ? "enabled" : "disabled"}`);
      await queryClient.invalidateQueries({ queryKey: ["super-users"] });
    },
  });

  const reset2faMut = useMutation({
    mutationFn: (id: string) => apiClient.resetUser2fa(id),
    onSuccess: (res) => {
      setTotpReveal(res);
      setFeedback(t("settings.twoFaResetDone", { email: res.email || res.user_id }));
    },
  });

  const signoutMut = useMutation({
    mutationFn: (id: string) => apiClient.forceSignoutUser(id),
    onSuccess: (res) => setFeedback(res.detail),
  });

  const verifyFarmerMut = useMutation({
    mutationFn: ({ id, decision }: { id: string; decision: "verified" | "rejected" }) =>
      apiClient.verifyFarmer(id, decision, `Farmer ${decision} by division officer`),
    onSuccess: async (u) => {
      setFeedback(`${u.verification_status}: farmer ${u.full_name}`);
      await queryClient.invalidateQueries({ queryKey: ["super-users"] });
    },
  });

  const retryNotifsMut = useMutation({
    mutationFn: () => apiClient.retryFailedNotifications(),
    onSuccess: async (res) => {
      setFeedback(`Retried ${res.retried_count} notification delivery record(s).`);
      await queryClient.invalidateQueries({ queryKey: ["notif-delivery-stats"] });
    },
  });

  const updateSettingMut = useMutation({
    mutationFn: ({ key, value }: { key: string; value: Record<string, unknown> }) =>
      apiClient.updateSystemSetting(key, value),
    onSuccess: async (s) => {
      setFeedback(t("settings.settingSaved", { key: s.key }));
      await queryClient.invalidateQueries({ queryKey: ["super-settings"] });
    },
  });

  const updateRuleMut = useMutation({
    mutationFn: (rule: {
      id: string;
      threshold_value: number;
      is_enabled: boolean;
      severity: "info" | "warning" | "critical";
      email_enabled: boolean;
      sms_enabled: boolean;
    }) =>
      apiClient.updateAlertRule(rule.id, {
        threshold_value: rule.threshold_value,
        is_enabled: rule.is_enabled,
        severity: rule.severity,
        email_enabled: rule.email_enabled,
        sms_enabled: rule.sms_enabled,
      }),
    onSuccess: async (r) => {
      setFeedback(t("settings.ruleSaved", { code: r.code }));
      await queryClient.invalidateQueries({ queryKey: ["super-alert-rules"] });
    },
  });

  const evalMut = useMutation({
    mutationFn: () => apiClient.evaluateAlertRules(),
    onSuccess: (res) =>
      setFeedback(t("notifications.evaluatedCount", { count: res.alerts_triggered.length })),
  });

  if (!canVerifyFarmers) {
    return <AdminPermissionDenied role={user?.role || "unknown"} section={t("nav.settings")} />;
  }

  if (usersQuery.isLoading || (isSuperAdmin && (settingsQuery.isLoading || rulesQuery.isLoading))) {
    return <AdminLoadingSkeleton rows={5} />;
  }
  if (usersQuery.isError) {
    return (
      <AdminErrorState
        error={(usersQuery.error as Error).message}
        onRetry={() => void usersQuery.refetch()}
      />
    );
  }

  const users = (usersQuery.data?.users || []).filter((u: AuthUserSummary) => {
    if (onlyPendingFarmers && !(u.role === "farmer" && u.verification_status !== "verified")) {
      return false;
    }
    const q = userSearch.trim().toLowerCase();
    if (!q) return true;
    return (
      u.full_name.toLowerCase().includes(q) ||
      (u.email || "").toLowerCase().includes(q) ||
      (u.village_name_en || "").toLowerCase().includes(q) ||
      u.role.toLowerCase().includes(q)
    );
  });
  const pendingFarmersCount = (usersQuery.data?.users || []).filter(
    (u) => u.role === "farmer" && u.verification_status !== "verified"
  ).length;

  return (
    <div className="mx-auto max-w-[92rem] space-y-6">
      <div>
        <h1 className="font-display text-2xl font-semibold text-[#ECF6FA]">{t("settings.title")}</h1>
        <p className="mt-1 text-sm text-[#9BB4C7]">{t("settings.subtitle")}</p>
      </div>

      <div className="flex flex-wrap gap-2 border-b border-[#8FD6E8]/15 pb-3">
        {(
          [
            { id: "users", icon: Users, label: isSuperAdmin ? t("settings.tabs.users") : "Farmer Verification", visible: canVerifyFarmers },
            { id: "parameters", icon: Sliders, label: t("settings.tabs.parameters"), visible: isSuperAdmin },
            { id: "alerts", icon: BellRing, label: t("settings.tabs.alerts"), visible: canVerifyFarmers },
            { id: "jobs", icon: ServerCrash, label: t("settings.tabs.failedJobs"), visible: isSuperAdmin },
          ] as const
        )
          .filter((x) => x.visible)
          .map((item) => {
          const IconComp = item.icon;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id)}
              className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-medium ${
                tab === item.id
                  ? "bg-[#2DE2E6]/15 text-[#2DE2E6]"
                  : "text-[#9BB4C7] hover:text-[#ECF6FA]"
              }`}
            >
              <IconComp className="h-4 w-4" aria-hidden="true" />
              <span>{item.label}</span>
            </button>
          );
        })}
      </div>

      {feedback ? (
        <div className="rounded-xl border border-[#7BD389]/40 bg-[#7BD389]/10 px-4 py-2.5 text-xs text-[#7BD389]">
          {feedback}
        </div>
      ) : null}

      {totpReveal ? (
        <div className="rounded-xl border border-[#FFB454]/45 bg-[#FFB454]/10 p-4 text-xs">
          <p className="font-semibold text-[#ECF6FA]">
            {t("settings.newTotpTitle", { email: totpReveal.email || totpReveal.user_id })}
          </p>
          <p className="mt-1 font-mono-tech text-[#FFB454]">Secret: {totpReveal.totp_secret}</p>
          <p className="mt-1 break-all font-mono-tech text-[10px] text-[#9BB4C7]">
            URI: {totpReveal.totp_provisioning_uri}
          </p>
        </div>
      ) : null}

      {tab === "users" ? (
        <div className="grid gap-5 lg:grid-cols-12">
          <div className="q-panel space-y-4 rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5 lg:col-span-8">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-display text-lg font-medium text-[#ECF6FA]">
                {t("settings.rosterTitle")} ({users.length})
              </h2>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant={onlyPendingFarmers ? "aqua" : "outline"}
                  onClick={() => setOnlyPendingFarmers((p) => !p)}
                >
                  Pending Farmers ({pendingFarmersCount})
                </Button>
                <input
                  type="search"
                  value={userSearch}
                  onChange={(e) => setUserSearch(e.target.value)}
                  placeholder={t("settings.searchUsersPlaceholder")}
                  aria-label={t("settings.searchUsersPlaceholder")}
                  className="w-56 rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-1.5 text-xs text-[#ECF6FA]"
                />
              </div>
            </div>

            <div className="space-y-2.5">
              {users.map((u) => (
                <div
                  key={u.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/65 p-3.5 text-xs"
                >
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-[#ECF6FA]">{u.full_name}</span>
                      <span className="rounded-full bg-[#2DE2E6]/15 px-2 py-0.5 font-mono-tech text-[10px] text-[#2DE2E6]">
                        {u.role}
                      </span>
                      {!u.is_active ? (
                        <span className="rounded-full bg-red-500/20 px-2 py-0.5 font-mono-tech text-[10px] text-red-300">
                          DISABLED
                        </span>
                      ) : null}
                    </div>
                    <p className="mt-0.5 font-mono-tech text-[10px] text-[#9BB4C7]">
                      {u.email || u.mobile_masked} ·{" "}
                      {u.role === "farmer"
                        ? `${u.village_name_en || `Village ${u.village_lgd_code ?? "N/A"}`} · Parcel ${u.land_parcel_ref || "N/A"} (${u.land_area_acres ?? "—"} ac) · ${u.verification_status}`
                        : (u.district_scopes ?? []).length > 0
                          ? `Districts: ${(u.district_scopes ?? []).join(", ")}`
                          : "Statewide"}
                    </p>
                  </div>

                  <div className="flex flex-wrap gap-1.5">
                    {u.role === "farmer" && u.verification_status !== "verified" ? (
                      <>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => verifyFarmerMut.mutate({ id: u.id, decision: "verified" })}
                        >
                          <UserCheck className="mr-1 h-3 w-3" aria-hidden="true" />
                          Verify
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => verifyFarmerMut.mutate({ id: u.id, decision: "rejected" })}
                        >
                          Reject
                        </Button>
                      </>
                    ) : null}
                    {u.role !== "farmer" && isSuperAdmin ? (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => reset2faMut.mutate(u.id)}
                      >
                        <KeyRound className="mr-1 h-3 w-3" aria-hidden="true" />
                        {t("settings.reset2faBtn")}
                      </Button>
                    ) : null}
                    {isSuperAdmin ? (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => signoutMut.mutate(u.id)}
                      >
                        <LogOut className="mr-1 h-3 w-3" aria-hidden="true" />
                        {t("settings.forceSignoutBtn")}
                      </Button>
                    ) : null}
                    {isSuperAdmin && u.id !== user?.id ? (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => statusMut.mutate({ id: u.id, active: !u.is_active })}
                      >
                        {u.is_active ? t("settings.disableBtn") : t("settings.enableBtn")}
                      </Button>
                    ) : null}
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Invite / Provision Official User */}
          {isSuperAdmin ? (
          <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5 lg:col-span-4">
            <div className="flex items-center gap-2 text-[#2DE2E6]">
              <UserPlus className="h-5 w-5" aria-hidden="true" />
              <h2 className="font-display text-lg font-medium text-[#ECF6FA]">
                {t("settings.inviteTitle")}
              </h2>
            </div>
            <form
              onSubmit={form.handleSubmit((vals) => createMut.mutate(vals))}
              className="mt-4 space-y-3 text-xs"
            >
              <div>
                <label htmlFor="cu-name" className="block text-[#9BB4C7]">
                  {t("settings.fullNameLabel")}
                </label>
                <input
                  id="cu-name"
                  type="text"
                  {...form.register("full_name")}
                  className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-[#ECF6FA]"
                />
              </div>
              <div>
                <label htmlFor="cu-email" className="block text-[#9BB4C7]">
                  {t("settings.emailLabel")}
                </label>
                <input
                  id="cu-email"
                  type="email"
                  {...form.register("email")}
                  className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-[#ECF6FA]"
                />
              </div>
              <div>
                <label htmlFor="cu-pw" className="block text-[#9BB4C7]">
                  {t("settings.passwordLabel")}
                </label>
                <input
                  id="cu-pw"
                  type="password"
                  {...form.register("password")}
                  className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-[#ECF6FA]"
                />
              </div>
              <div>
                <label htmlFor="cu-role" className="block text-[#9BB4C7]">
                  {t("settings.roleLabel")}
                </label>
                <select
                  id="cu-role"
                  {...form.register("role_id")}
                  className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-[#ECF6FA]"
                >
                  <option value="analyst">analyst</option>
                  <option value="water_admin">water_admin</option>
                  <option value="auditor">auditor</option>
                  <option value="super_admin">super_admin</option>
                </select>
              </div>
              <div>
                <label htmlFor="cu-dist" className="block text-[#9BB4C7]">
                  {t("settings.districtScopeLabel")}
                </label>
                <select
                  id="cu-dist"
                  {...form.register("district_lgd")}
                  className="mt-1 w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-[#ECF6FA]"
                >
                  <option value="">Statewide</option>
                  {districts.map((d) => (
                    <option key={d.lgd_code} value={String(d.lgd_code)}>
                      {d.name_en} ({d.lgd_code})
                    </option>
                  ))}
                </select>
              </div>
              {createdUri ? (
                <p className="break-all rounded bg-[#04121F] p-2 font-mono-tech text-[10px] text-[#7BD389]">
                  {createdUri}
                </p>
              ) : null}
              <Button type="submit" disabled={createMut.isPending} className="w-full">
                {createMut.isPending ? t("actions.saving") : t("settings.createOfficialBtn")}
              </Button>
            </form>
          </div>
          ) : null}
        </div>
      ) : null}

      {tab === "parameters" && isSuperAdmin ? (
        <div className="grid gap-4 md:grid-cols-2">
          {(settingsQuery.data || []).map((st) => {
            const firstEntry = Object.entries(st.value || {})[0] || ["value", ""];
            const [valKey, valRaw] = firstEntry;
            return (
              <SettingEditorCard
                key={st.key}
                settingKey={st.key}
                category={st.category}
                description={st.description}
                fieldKey={valKey}
                initialValue={String(valRaw)}
                saving={updateSettingMut.isPending}
                onSave={(parsedVal) =>
                  updateSettingMut.mutate({ key: st.key, value: { [valKey]: parsedVal } })
                }
              />
            );
          })}
        </div>
      ) : null}

      {tab === "alerts" ? (
        <div className="space-y-4">
          {/* Multi-Channel Delivery Telemetry + Retry */}
          {deliveryStatsQuery.data ? (
            <div className="q-panel flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#2DE2E6]/25 bg-[#071A2C]/85 p-4 text-xs">
              <div>
                <h3 className="font-semibold text-[#2DE2E6]">
                  Farmer Multi-Channel Delivery Health ({deliveryStatsQuery.data.total_dispatched} sent)
                </h3>
                <div className="mt-1.5 flex flex-wrap gap-3 font-mono-tech text-[11px] text-[#B7CEDA]">
                  {Object.entries(deliveryStatsQuery.data.by_channel || {}).map(([ch, st]) => (
                    <span key={ch}>
                      {ch.toUpperCase()}: {st.delivered ?? 0}/{st.total ?? 0} delivered · {st.deferred_quiet_hours ?? 0} quiet ·{" "}
                      {st.failed ?? 0} failed
                    </span>
                  ))}
                </div>
              </div>
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={retryNotifsMut.isPending}
                onClick={() => retryNotifsMut.mutate()}
              >
                Retry Held / Failed
              </Button>
            </div>
          ) : null}

          <div className="flex justify-end">
            <Button
              type="button"
              size="sm"
              disabled={evalMut.isPending}
              onClick={() => evalMut.mutate()}
            >
              <Settings className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
              {t("notifications.evaluateNow")}
            </Button>
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            {(rulesQuery.data || []).map((rule) => (
              <div
                key={rule.id}
                className="q-panel flex flex-col justify-between rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5 text-xs"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono-tech text-[#2DE2E6]">{rule.code}</span>
                    <span className="rounded-full border border-[#FFB454]/45 px-2 py-0.5 font-mono-tech text-[10px] uppercase text-[#FFB454]">
                      {rule.severity}
                    </span>
                  </div>
                  <h3 className="mt-1 font-display text-base font-medium text-[#ECF6FA]">
                    {rule.name}
                  </h3>
                  <p className="mt-1 font-mono-tech text-[11px] text-[#9BB4C7]">
                    {rule.rule_type} · Threshold: {rule.threshold_value} · Roles:{" "}
                    {rule.notify_roles.join(", ")}
                  </p>
                </div>
                <div className="mt-4 flex flex-wrap gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() =>
                      updateRuleMut.mutate({
                        id: rule.id,
                        threshold_value: rule.threshold_value,
                        is_enabled: !rule.is_enabled,
                        severity: (rule.severity as "info" | "warning" | "critical") || "warning",
                        email_enabled: rule.email_enabled,
                        sms_enabled: rule.sms_enabled,
                      })
                    }
                  >
                    {rule.is_enabled ? t("settings.disableRuleBtn") : t("settings.enableRuleBtn")}
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {tab === "jobs" && isSuperAdmin ? (
        <div className="space-y-4">
          <div className="grid gap-4 md:grid-cols-3">
            <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5">
              <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">Failed Optimizer Runs</p>
              <p className="mt-1 font-display text-2xl text-[#ECF6FA]">
                {failedJobsQuery.data?.failed_optimizer_runs.length ?? 0}
              </p>
            </div>
            <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5">
              <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">Failed Demand Jobs</p>
              <p className="mt-1 font-display text-2xl text-[#ECF6FA]">
                {failedJobsQuery.data?.failed_demand_jobs.length ?? 0}
              </p>
            </div>
            <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5">
              <p className="font-mono-tech text-[10px] uppercase text-[#9BB4C7]">IoT Dead-Letter Frames</p>
              <p className="mt-1 font-display text-2xl text-[#FFB454]">
                {failedJobsQuery.data?.iot_dead_letters.length ?? 0}
              </p>
            </div>
          </div>

          <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5">
            <h2 className="font-display text-base font-medium text-[#ECF6FA]">
              Dead-Letter & Failed Background Task Ledger
            </h2>
            {(failedJobsQuery.data?.failed_optimizer_runs.length ?? 0) === 0 &&
            (failedJobsQuery.data?.failed_demand_jobs.length ?? 0) === 0 &&
            (failedJobsQuery.data?.iot_dead_letters.length ?? 0) === 0 ? (
              <p className="mt-3 text-xs text-[#7BD389]">
                No failed background jobs or IoT dead-letter frames recorded.
              </p>
            ) : (
              <div className="mt-3 space-y-2 text-xs">
                {failedJobsQuery.data?.failed_optimizer_runs.map((r) => (
                  <div key={r.id} className="rounded-lg border border-[#FF6B6B]/30 bg-[#04121F]/70 p-3">
                    <span className="font-mono-tech text-[#FF8C8C]">[OPTIMIZER] {r.run_code}</span> · {r.title}
                    <p className="mt-1 text-[#9BB4C7]">{r.error_message || "Failed without error detail"}</p>
                  </div>
                ))}
                {failedJobsQuery.data?.failed_demand_jobs.map((j) => (
                  <div key={j.id} className="rounded-lg border border-[#FF6B6B]/30 bg-[#04121F]/70 p-3">
                    <span className="font-mono-tech text-[#FF8C8C]">[DEMAND] {j.job_type}</span> ({j.season})
                    <p className="mt-1 text-[#9BB4C7]">{j.error_message || "Failed without error detail"}</p>
                  </div>
                ))}
                {failedJobsQuery.data?.iot_dead_letters.map((d) => (
                  <div key={d.id} className="rounded-lg border border-[#FFB454]/30 bg-[#04121F]/70 p-3">
                    <span className="font-mono-tech text-[#FFB454]">[IOT DLQ] {d.device_code}</span> · {d.reason}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}

function SettingEditorCard({
  settingKey,
  category,
  description,
  fieldKey,
  initialValue,
  saving,
  onSave,
}: {
  settingKey: string;
  category: string;
  description: string;
  fieldKey: string;
  initialValue: string;
  saving: boolean;
  onSave: (val: string | number) => void;
}) {
  const t = useTranslations("adminPortal");
  const [val, setVal] = React.useState(initialValue);

  React.useEffect(() => {
    setVal(initialValue);
  }, [initialValue]);

  return (
    <div className="q-panel rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/85 p-5 text-xs">
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono-tech font-semibold text-[#2DE2E6]">{settingKey}</span>
        <span className="rounded-full bg-[#04121F] px-2 py-0.5 font-mono-tech text-[10px] uppercase text-[#9BB4C7]">
          {category}
        </span>
      </div>
      <p className="mt-1 text-[#9BB4C7]">{description}</p>
      <div className="mt-3 flex items-center gap-2">
        <input
          type="text"
          value={val}
          onChange={(e) => setVal(e.target.value)}
          aria-label={settingKey}
          className="flex-1 rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-1.5 font-mono-tech text-[#ECF6FA]"
        />
        <Button
          type="button"
          size="sm"
          disabled={saving}
          onClick={() => {
            const num = Number(val);
            onSave(!Number.isNaN(num) && val.trim() !== "" && fieldKey !== "metric" && fieldKey !== "locale" ? num : val);
          }}
        >
          {t("actions.save")}
        </Button>
      </div>
    </div>
  );
}
