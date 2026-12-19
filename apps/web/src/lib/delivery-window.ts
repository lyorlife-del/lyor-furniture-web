import type { DeliveryWindow } from "./types";

const india = "Asia/Kolkata";
const day = new Intl.DateTimeFormat("en-GB", { timeZone: india, year: "numeric", month: "2-digit", day: "2-digit" });
const start = new Intl.DateTimeFormat("en-IN", { timeZone: india, dateStyle: "medium", timeStyle: "short" });
const end = new Intl.DateTimeFormat("en-IN", { timeZone: india, timeStyle: "short" });

export function deliveryRange(pin: string) {
  const now = Date.now();
  const isoDate = (instant: number) => {
    const parts = Object.fromEntries(day.formatToParts(instant).map(part => [part.type, part.value]));
    return [parts.year, parts.month, parts.day].join("-");
  };
  return new URLSearchParams({ pincode: pin, from: isoDate(now), to: isoDate(now + 13 * 86400000) });
}

export function deliveryWindowLabel(window: DeliveryWindow) {
  const from = new Date(window.startsAt);
  const to = new Date(window.endsAt);
  const endLabel = day.format(from) === day.format(to) ? end.format(to) : start.format(to);
  return `${start.format(from)} to ${endLabel} IST`;
}
