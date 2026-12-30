// How often a recurring transaction repeats: { interval, unit }.
// Limits must match backend/shared/recurrence.py.
export const RECURRENCE_UNITS = ["week", "month", "year"];
export const MAX_INTERVAL = { week: 52, month: 24, year: 10 };
export const DEFAULT_RECURRENCE = { interval: 1, unit: "month" };

export const RECURRENCE_PRESETS = [
  { label: "Weekly", interval: 1, unit: "week" },
  { label: "Every 2 weeks", interval: 2, unit: "week" },
  { label: "Monthly", interval: 1, unit: "month" },
  { label: "Every 2 months", interval: 2, unit: "month" },
  { label: "Quarterly", interval: 3, unit: "month" },
  { label: "Every 6 months", interval: 6, unit: "month" },
  { label: "Yearly", interval: 1, unit: "year" },
];

// Records saved before frequencies existed have recurring=true and no
// recurrence; treat those as monthly.
export function normalizeRecurrence(recurrence) {
  if (!recurrence) return { ...DEFAULT_RECURRENCE };
  return { interval: Number(recurrence.interval), unit: recurrence.unit };
}

export function formatRecurrence(recurrence) {
  const { interval, unit } = normalizeRecurrence(recurrence);
  const preset = RECURRENCE_PRESETS.find((p) => p.interval === interval && p.unit === unit);
  if (preset) return preset.label;
  return `Every ${interval} ${unit}${interval === 1 ? "" : "s"}`;
}

// --- Dates. Mirrors backend/shared/recurrence.py; dates are YYYY-MM-DD in UTC.

const parseISO = (iso) => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d));
};
const toISO = (date) => date.toISOString().slice(0, 10);

export const todayISO = () => toISO(new Date());

export function addDaysISO(iso, days) {
  const d = parseISO(iso);
  d.setUTCDate(d.getUTCDate() + days);
  return toISO(d);
}

// The k-th repeat of a transaction dated anchorISO (k = 0 is the anchor).
// Counted from the anchor, so a series on the 31st returns to the 31st after a
// short month; month steps clamp to the month's last day.
export function occurrenceISO(anchorISO, recurrence, k) {
  const { interval, unit } = normalizeRecurrence(recurrence);
  const anchor = parseISO(anchorISO);
  if (unit === "week") {
    anchor.setUTCDate(anchor.getUTCDate() + 7 * interval * k);
    return toISO(anchor);
  }
  const months = interval * k * (unit === "year" ? 12 : 1);
  const target = new Date(Date.UTC(anchor.getUTCFullYear(), anchor.getUTCMonth() + months, 1));
  const lastDay = new Date(Date.UTC(target.getUTCFullYear(), target.getUTCMonth() + 1, 0)).getUTCDate();
  target.setUTCDate(Math.min(anchor.getUTCDate(), lastDay));
  return toISO(target);
}

// Repeats of a recurring transaction dated between fromISO and untilISO
// (inclusive), never earlier than its nextDue: earlier ones were already added.
export function occurrencesBetween(item, fromISO, untilISO) {
  if (!item.recurring || !item.date) return [];
  const start = item.nextDue && item.nextDue > fromISO ? item.nextDue : fromISO;
  const dates = [];
  for (let k = 1; dates.length < 100; k++) {
    const iso = occurrenceISO(item.date, item.recurrence, k);
    if (iso > untilISO) break;
    if (iso >= start) dates.push(iso);
  }
  return dates;
}

export function formatDateISO(iso, options = { day: "numeric", month: "short", year: "numeric" }) {
  return new Intl.DateTimeFormat("en-GB", { ...options, timeZone: "UTC" }).format(parseISO(iso));
}
