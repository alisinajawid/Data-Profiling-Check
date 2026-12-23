export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** Server times are UTC. A time without a zone (SQLite in dev) is read as UTC, not as local time. */
export function parseServerTime(iso: string): Date {
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`);
}

export function formatDateTime(iso: string): string {
  return parseServerTime(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** "Dec 18, 3:58 PM": for tables, where the year is rarely needed. */
export function formatShort(iso: string): string {
  const date = parseServerTime(iso);
  const sameYear = date.getFullYear() === new Date().getFullYear();
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    ...(sameYear ? {} : { year: "numeric" }),
    hour: "numeric",
    minute: "2-digit",
  });
}
