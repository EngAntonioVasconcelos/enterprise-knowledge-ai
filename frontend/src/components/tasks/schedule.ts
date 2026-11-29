import type { TaskFrequency } from "@/lib/api-types";

/** Weekday names from Monday (0), in the interface language. */
export function weekdayNames(locale: string): string[] {
  const format = new Intl.DateTimeFormat(locale, { weekday: "long", timeZone: "UTC" });
  // 30 Nov 2026 is a Monday.
  return Array.from({ length: 7 }, (_, day) => format.format(new Date(Date.UTC(2026, 10, 30 + day))));
}

export function hourLabel(hour: number): string {
  return `${String(hour).padStart(2, "0")}:00`;
}

/** "Semanal: segunda-feira, 08:00" or "Diaria: 08:00". */
export function scheduleText(
  labels: { daily: string; weekly: string },
  locale: string,
  frequency: TaskFrequency,
  weekday: number | null,
  hour: number,
): string {
  if (frequency === "weekly" && weekday !== null) {
    return `${labels.weekly}: ${weekdayNames(locale)[weekday]}, ${hourLabel(hour)}`;
  }
  return `${labels.daily}: ${hourLabel(hour)}`;
}

/** The person's time zone, as the browser knows it. */
export function browserTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "Europe/Lisbon";
  } catch {
    return "Europe/Lisbon";
  }
}
