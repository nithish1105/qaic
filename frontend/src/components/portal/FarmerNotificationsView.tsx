"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { Bell, Check, CheckCheck, MoonStar } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FarmerShell } from "@/components/portal/FarmerShell";
import { ApiError, apiClient, type AuthUserSummary, type NotificationItem, type NotificationPreferencesPayload } from "@/lib/api";

export function FarmerNotificationsView() {
  const t = useTranslations("farmerPortal");
  const router = useRouter();
  const [user, setUser] = React.useState<AuthUserSummary | null>(null);
  const [items, setItems] = React.useState<NotificationItem[]>([]);
  const [unread, setUnread] = React.useState(0);
  const [filterCat, setFilterCat] = React.useState<"all" | "allocation" | "requests">("all");
  const [prefs, setPrefs] = React.useState<NotificationPreferencesPayload>({
    channels: { in_app: true, sms: true, whatsapp: false, push: false },
    quiet_hours: { enabled: true, start_hour: 22, end_hour: 6 },
    opted_out_categories: [],
  });
  const [savedNotice, setSavedNotice] = React.useState<string | null>(null);

  const load = React.useCallback(async () => {
    try {
      const [me, notifs, p] = await Promise.all([
        apiClient.getMe(),
        apiClient.listNotifications(),
        apiClient.getNotificationPrefs().catch(() => null),
      ]);
      if (me.role !== "farmer") {
        router.replace("/admin");
        return;
      }
      setUser(me);
      setItems(notifs.items);
      setUnread(notifs.unread_count);
      if (p) setPrefs(p);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.replace("/login?next=/farmer/notifications");
      }
    }
  }, [router]);

  React.useEffect(() => {
    void load();
  }, [load]);

  async function savePrefs(next: NotificationPreferencesPayload) {
    setPrefs(next);
    setSavedNotice(null);
    await apiClient.updateNotificationPrefs(next);
    setSavedNotice("Preferences updated.");
  }

  const visible = items.filter((n) => {
    if (filterCat === "allocation") return n.category === "allocation";
    if (filterCat === "requests") return n.category.includes("request") || n.category === "soil_report" || n.category === "verification";
    return true;
  });

  return (
    <FarmerShell user={user} unreadCount={unread}>
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h1 className="font-display text-2xl font-semibold text-[#ECF6FA]">{t("notifications.title")}</h1>
          {unread > 0 ? (
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={async () => {
                await apiClient.markAllNotificationsRead();
                await load();
              }}
              className="min-h-[40px]"
            >
              <CheckCheck className="mr-1.5 h-4 w-4" aria-hidden="true" />
              {t("notifications.markAllRead")}
            </Button>
          ) : null}
        </div>

        {/* Category Filter Tabs */}
        <div className="grid grid-cols-3 gap-1.5 rounded-xl bg-[#071A2C] p-1 text-xs">
          {(["all", "allocation", "requests"] as const).map((cat) => (
            <button
              key={cat}
              type="button"
              onClick={() => setFilterCat(cat)}
              className={`min-h-[40px] rounded-lg font-medium capitalize ${
                filterCat === cat ? "bg-[#2DE2E6]/20 text-[#2DE2E6]" : "text-[#A5BED0]"
              }`}
            >
              {cat === "all" ? "All" : cat === "allocation" ? "Water Plan" : "Requests & Soil"}
            </button>
          ))}
        </div>

        {/* Notifications List */}
        <div className="space-y-2.5">
          {visible.length === 0 ? (
            <p className="rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C] p-4 text-sm text-[#9BB4C7]">
              No messages here yet.
            </p>
          ) : (
            visible.map((n) => (
              <div
                key={n.id}
                className={`q-farmer-card rounded-2xl border p-4 text-sm ${
                  n.read_at ? "border-[#8FD6E8]/15 bg-[#071A2C]/75" : "border-[#2DE2E6]/45 bg-[#071A2C]"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Bell className="h-3.5 w-3.5 text-[#2DE2E6]" aria-hidden="true" />
                      <span className="font-semibold text-[#ECF6FA]">{n.title}</span>
                      <span className="rounded bg-[#04121F] px-1.5 py-0.5 font-mono-tech text-[10px] text-[#9BB4C7]">
                        {n.channel} · {n.delivery_status}
                      </span>
                    </div>
                    <p className="mt-1 text-xs leading-relaxed text-[#B7CEDA]">{n.body}</p>
                  </div>
                  {!n.read_at && n.channel === "in_app" ? (
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      aria-label={`Mark ${n.title} as read`}
                      title="Mark as read"
                      onClick={async () => {
                        await apiClient.markNotificationRead(n.id);
                        await load();
                      }}
                      className="min-h-[38px] shrink-0"
                    >
                      <Check className="h-4 w-4" aria-hidden="true" />
                    </Button>
                  ) : null}
                </div>
              </div>
            ))
          )}
        </div>

        {/* Channel Preferences & Quiet Hours */}
        <section className="q-farmer-card space-y-3 rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C] p-4 text-sm">
          <h2 className="font-semibold text-[#2DE2E6]">{t("notifications.channelsTitle")}</h2>
          {savedNotice ? <p className="text-xs text-[#7BD389]">{savedNotice}</p> : null}
          <div className="grid grid-cols-2 gap-2.5">
            {(["sms", "whatsapp", "push"] as const).map((ch) => (
              <label
                key={ch}
                className="flex min-h-[46px] items-center justify-between rounded-xl border border-[#8FD6E8]/20 bg-[#04121F] px-3 text-xs"
              >
                <span className="uppercase">{ch}</span>
                <input
                  type="checkbox"
                  checked={Boolean(prefs.channels?.[ch])}
                  onChange={(e) =>
                    void savePrefs({
                      ...prefs,
                      channels: { ...(prefs.channels || { in_app: true }), [ch]: e.target.checked },
                    })
                  }
                  className="h-5 w-5 accent-[#2DE2E6]"
                />
              </label>
            ))}
          </div>

          <label className="flex min-h-[46px] items-center justify-between rounded-xl border border-[#8FD6E8]/20 bg-[#04121F] px-3 text-xs">
            <span className="flex items-center gap-2">
              <MoonStar className="h-4 w-4 text-[#FFB454]" aria-hidden="true" />
              <span>{t("notifications.quietHoursLabel")}</span>
            </span>
            <input
              type="checkbox"
              checked={Boolean((prefs.quiet_hours as { enabled?: boolean })?.enabled)}
              onChange={(e) =>
                void savePrefs({
                  ...prefs,
                  quiet_hours: { ...(prefs.quiet_hours || { start_hour: 22, end_hour: 6 }), enabled: e.target.checked },
                })
              }
              className="h-5 w-5 accent-[#FFB454]"
            />
          </label>
        </section>
      </div>
    </FarmerShell>
  );
}
