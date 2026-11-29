"use client";

import { Bell } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { DropdownMenu } from "radix-ui";
import { useEffect, useRef, useState } from "react";

import { useI18n } from "@/i18n/client";
import type { Alert } from "@/lib/api-types";

export type AlertLoaders = {
  load: (organizationId: string) => Promise<{ alerts: Alert[]; unread: number } | null>;
  markRead: (organizationId: string) => Promise<void>;
};

const EVERY_MS = 60_000;

// Through this app's own route (/api/alerts), never a server action: see
// that route for why.
export const fetchLoaders: AlertLoaders = {
  async load(organizationId) {
    try {
      const response = await fetch(`/api/alerts?org=${encodeURIComponent(organizationId)}`, { cache: "no-store" });
      return response.ok ? ((await response.json()) as { alerts: Alert[]; unread: number }) : null;
    } catch {
      return null;
    }
  },
  async markRead(organizationId) {
    try {
      await fetch("/api/alerts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ organizationId }),
      });
    } catch {
      // Read again on the next refresh.
    }
  },
};

/**
 * The person's alerts (ADR-009, Phase 2b): a task ran or failed. Each says
 * what happened and where; the answer opens in Tasks, with the person's
 * permissions at that moment.
 */
export function AlertsBell({
  fallback,
  loaders = fetchLoaders,
  tone = "light",
}: {
  fallback: string | null;
  loaders?: AlertLoaders;
  tone?: "light" | "dark";
}) {
  const { locale, t: all } = useI18n();
  const t = all.alerts;
  const organizationId = useSearchParams().get("org") ?? fallback;
  const [state, setState] = useState<{ alerts: Alert[]; unread: number }>({ alerts: [], unread: 0 });

  // The latest loaders, without asking again when the page renders again.
  const current = useRef(loaders);
  useEffect(() => {
    current.current = loaders;
  }, [loaders]);

  // Asked now and every minute, and again only for another organization; a
  // late answer from the previous one is dropped.
  useEffect(() => {
    if (!organizationId) return;
    let live = true;
    const load = () =>
      current.current.load(organizationId).then((loaded) => {
        if (live && loaded) setState(loaded);
      });
    void load();
    const timer = window.setInterval(() => void load(), EVERY_MS);
    return () => {
      live = false;
      window.clearInterval(timer);
    };
  }, [organizationId]);

  if (!organizationId) return null;

  const opened = (open: boolean) => {
    if (open && state.unread) {
      setState((current) => ({ ...current, unread: 0 }));
      void current.current.markRead(organizationId);
    }
  };
  const label = state.unread ? `${t.label}, ${state.unread} ${t.unread}` : t.label;
  const time = new Intl.DateTimeFormat(locale, { dateStyle: "short", timeStyle: "short" });

  return (
    <DropdownMenu.Root onOpenChange={opened}>
      <DropdownMenu.Trigger
        aria-label={label}
        className={
          "relative inline-flex size-9 items-center justify-center rounded-control outline-none transition-colors focus-visible:ring-2 focus-visible:ring-signal " +
          (tone === "dark" ? "text-white/80 hover:bg-rail-raised hover:text-white" : "text-ink-soft hover:bg-surface hover:text-ink")
        }
      >
        <Bell aria-hidden className="size-5" />
        {state.unread ? (
          <span className="absolute top-1 right-1 min-w-4 rounded-full bg-signal px-1 text-center text-[0.6875rem] leading-4 font-semibold text-white">
            {state.unread > 9 ? "9+" : state.unread}
          </span>
        ) : null}
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="end"
          sideOffset={6}
          className="z-50 w-80 rounded-control border border-line bg-surface p-1 shadow-[0_8px_24px_-12px_rgb(23_32_51/0.35)]"
        >
          <DropdownMenu.Label className="px-2.5 pt-2 pb-1.5 text-meta font-semibold text-ink">{t.label}</DropdownMenu.Label>
          {state.alerts.length === 0 ? (
            <p className="px-2.5 pb-2.5 text-meta text-ink-soft">{t.none}</p>
          ) : (
            state.alerts.slice(0, 8).map((alert) => (
              <DropdownMenu.Item key={alert.id} asChild>
                <Link
                  href={`/tarefas?org=${organizationId}${alert.task_id ? `&task=${alert.task_id}` : ""}`}
                  className="block rounded-[4px] px-2.5 py-2 outline-none data-[highlighted]:bg-signal-wash"
                >
                  <span className={"block text-meta font-medium " + (alert.kind === "task_failed" ? "text-caution" : "text-ink")}>
                    {alert.kind === "task_failed" ? t.failed : t.done}
                    {alert.read ? null : <span className="sr-only">, {t.unread}</span>}
                  </span>
                  {alert.question ? <span className="block truncate text-meta text-ink-soft">{alert.question}</span> : null}
                  <span className="block text-[0.75rem] text-ink-faint">{time.format(new Date(alert.created_at))}</span>
                </Link>
              </DropdownMenu.Item>
            ))
          )}
          <DropdownMenu.Separator className="my-1 h-px bg-line" />
          <DropdownMenu.Item asChild>
            <Link
              href={`/tarefas?org=${organizationId}`}
              className="block rounded-[4px] px-2.5 py-2 text-meta font-medium text-signal-deep outline-none data-[highlighted]:bg-signal-wash"
            >
              {t.all}
            </Link>
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
