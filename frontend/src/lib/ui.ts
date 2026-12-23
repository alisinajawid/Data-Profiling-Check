/** Shared class names, so buttons and panels look the same everywhere. */

const button =
  "inline-flex items-center justify-center gap-2 rounded-md text-sm font-medium transition-colors disabled:pointer-events-none disabled:opacity-40";

export const ui = {
  primary: `${button} bg-accent px-3.5 py-2 text-white hover:bg-accent-hover`,
  secondary: `${button} border border-line-strong bg-surface px-3.5 py-2 text-ink hover:bg-canvas`,
  ghost: `${button} px-2.5 py-1.5 text-muted hover:bg-canvas hover:text-ink`,
  danger: `${button} border border-fail/30 bg-surface px-3.5 py-2 text-fail hover:bg-fail-soft`,
  small: "px-2.5 py-1 text-xs",
  link: "text-accent underline-offset-2 hover:underline",
  panel: "rounded-lg border border-line bg-surface",
  input:
    "w-full rounded-md border border-line-strong bg-surface px-3 py-2 text-sm text-ink placeholder:text-faint focus:border-accent focus:outline-none",
  label: "text-sm font-medium text-ink",
  hint: "text-xs text-muted",
} as const;

/** "%Y-%m-%d" in a rule reads as "YYYY-MM-DD". */
export function plainFormat(text: string): string {
  const names: Record<string, string> = { "%Y": "YYYY", "%y": "YY", "%m": "MM", "%d": "DD", "%H": "hh", "%M": "mm", "%S": "ss" };
  return text.replace(/%[YymdHMS]/g, (code) => names[code]);
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count.toLocaleString()} ${count === 1 ? one : many}`;
}
