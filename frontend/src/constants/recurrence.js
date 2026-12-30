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
