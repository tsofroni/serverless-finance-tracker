import { useEffect, useRef, useState } from "react";
import {
  MAX_INTERVAL,
  RECURRENCE_PRESETS,
  RECURRENCE_UNITS,
  formatRecurrence,
  normalizeRecurrence,
} from "../constants/recurrence";
import styles from "./RecurrenceModal.module.css";

const CUSTOM = "custom";

function presetIndexOf({ interval, unit }) {
  return RECURRENCE_PRESETS.findIndex((p) => p.interval === interval && p.unit === unit);
}

// The date one period after `isoDate` (YYYY-MM-DD). Month/year steps clamp to
// the last day of the target month, so 31 Jan + 1 month is 28/29 Feb.
function nextOccurrence(isoDate, { interval, unit }) {
  if (!isoDate || !interval) return null;
  const [y, m, d] = isoDate.split("-").map(Number);
  if (unit === "week") return new Date(Date.UTC(y, m - 1, d + 7 * interval));
  const months = unit === "year" ? 12 * interval : interval;
  const target = new Date(Date.UTC(y, m - 1 + months, 1));
  const lastDay = new Date(Date.UTC(target.getUTCFullYear(), target.getUTCMonth() + 1, 0)).getUTCDate();
  target.setUTCDate(Math.min(d, lastDay));
  return target;
}

function formatDate(date) {
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }).format(date);
}

/**
 * Modal dialog for choosing how often a transaction repeats.
 *
 * Props:
 *  open        whether the dialog is shown
 *  kind        "expense" | "income" (wording only)
 *  accent      accent colour for the selected option and Save button
 *  recurrence  the current { interval, unit }, or null if not recurring
 *  startDate   the transaction's date, used to preview the next occurrence
 *  onSave      called with the chosen { interval, unit }
 *  onRemove    called when the user turns repeating off
 *  onClose     called when the dialog is dismissed without changes
 */
function RecurrenceModal({ open, kind, accent, recurrence, startDate, onSave, onRemove, onClose }) {
  const dialogRef = useRef(null);
  const pressedBackdrop = useRef(false);
  const [choice, setChoice] = useState(0);
  const [custom, setCustom] = useState({ interval: "1", unit: "month" });

  // Reset the selection to the saved value every time the dialog opens.
  useEffect(() => {
    if (!open) return;
    const current = normalizeRecurrence(recurrence);
    const index = presetIndexOf(current);
    setChoice(index >= 0 ? index : CUSTOM);
    setCustom({ interval: String(current.interval), unit: current.unit });
  }, [open, recurrence]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  const customInterval = Number(custom.interval);
  const customValid =
    Number.isInteger(customInterval) && customInterval >= 1 && customInterval <= MAX_INTERVAL[custom.unit];
  const selected =
    choice === CUSTOM
      ? customValid ? { interval: customInterval, unit: custom.unit } : null
      : { interval: RECURRENCE_PRESETS[choice].interval, unit: RECURRENCE_PRESETS[choice].unit };
  const next = selected && nextOccurrence(startDate, selected);

  function handleSave() {
    if (selected) onSave(selected);
  }

  // Close on a click that both starts and ends on the backdrop, so dragging a
  // text selection out of the dialog does not dismiss it.
  function handlePointerDown(e) {
    pressedBackdrop.current = e.target === dialogRef.current;
  }
  function handleClick(e) {
    if (pressedBackdrop.current && e.target === dialogRef.current) onClose();
    pressedBackdrop.current = false;
  }

  return (
    <dialog
      ref={dialogRef}
      className={styles.dialog}
      style={{ "--accent": accent }}
      aria-labelledby="recurrence-title"
      onCancel={(e) => {
        e.preventDefault(); // Escape: let the parent decide, keeping state in sync
        onClose();
      }}
      onPointerDown={handlePointerDown}
      onClick={handleClick}
    >
      <div className={styles.panel}>
        <header className={styles.header}>
          <h3 id="recurrence-title">🔁 Repeat this {kind}</h3>
          <button type="button" className={styles.closeBtn} onClick={onClose} aria-label="Close">
            ×
          </button>
        </header>

        <p className={styles.hint}>How often does this {kind} come back?</p>

        <div className={styles.options} role="radiogroup" aria-label="Frequency">
          {RECURRENCE_PRESETS.map((preset, i) => (
            <button
              key={preset.label}
              type="button"
              role="radio"
              aria-checked={choice === i}
              className={`${styles.option} ${choice === i ? styles.selected : ""}`}
              onClick={() => setChoice(i)}
            >
              {preset.label}
            </button>
          ))}
          <button
            type="button"
            role="radio"
            aria-checked={choice === CUSTOM}
            className={`${styles.option} ${choice === CUSTOM ? styles.selected : ""}`}
            onClick={() => setChoice(CUSTOM)}
          >
            Custom…
          </button>
        </div>

        {choice === CUSTOM && (
          <div className={styles.custom}>
            <span>Every</span>
            <input
              type="number"
              min="1"
              max={MAX_INTERVAL[custom.unit]}
              step="1"
              value={custom.interval}
              onChange={(e) => setCustom((c) => ({ ...c, interval: e.target.value }))}
              aria-label="Interval"
              autoFocus
            />
            <select
              value={custom.unit}
              onChange={(e) => setCustom((c) => ({ ...c, unit: e.target.value }))}
              aria-label="Unit"
            >
              {RECURRENCE_UNITS.map((u) => (
                <option key={u} value={u}>
                  {u}
                  {customInterval === 1 ? "" : "s"}
                </option>
              ))}
            </select>
            {!customValid && (
              <span className={styles.invalid}>Enter 1–{MAX_INTERVAL[custom.unit]}</span>
            )}
          </div>
        )}

        <p className={styles.summary}>
          {selected ? (
            <>
              <strong>{formatRecurrence(selected)}</strong>
              {next && <> · next on {formatDate(next)}</>}
            </>
          ) : (
            "Choose a valid frequency"
          )}
        </p>

        <footer className={styles.footer}>
          {recurrence && (
            <button type="button" className={styles.removeBtn} onClick={onRemove}>
              Stop repeating
            </button>
          )}
          <div className={styles.footerRight}>
            <button type="button" className={styles.cancelBtn} onClick={onClose}>
              Cancel
            </button>
            <button type="button" className={styles.saveBtn} onClick={handleSave} disabled={!selected}>
              Save
            </button>
          </div>
        </footer>
      </div>
    </dialog>
  );
}

export default RecurrenceModal;
