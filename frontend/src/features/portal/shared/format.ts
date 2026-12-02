import { usd } from "../../../ui/format";

/** "$900 to $1,400": a range in dollars, or one amount when both ends match. */
export function usdRange(low: number, high: number): string {
  return Math.round(low) === Math.round(high) ? usd(low) : `${usd(low)} to ${usd(high)}`;
}

/** A whole percent for a 0..1 share ("43%"). */
export const wholePct = (rate: number) => `${Math.round(rate * 100)}%`;

/** "A", "A and B", "A, B and C": names read out in a sentence. */
export function nameList(names: string[]): string {
  if (names.length <= 1) return names[0] ?? "";
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/** "1 Dec": a short date, never an ISO stamp. */
export function dayLabel(iso: string): string {
  return new Date(`${iso.slice(0, 10)}T12:00:00Z`).toLocaleDateString("en", { day: "numeric", month: "short", timeZone: "UTC" });
}
