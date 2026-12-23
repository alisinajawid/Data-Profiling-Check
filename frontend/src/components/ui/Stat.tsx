import Link from "next/link";

import { ui } from "@/lib/ui";

const TONES = { fail: "text-fail", warn: "text-warn", pass: "text-pass", neutral: "text-ink" };

/** One number with its label. With an href, the tile opens the page that explains it. */
export default function Stat({
  label,
  value,
  note,
  tone = "neutral",
  href,
}: {
  label: string;
  value: string;
  note?: string;
  tone?: keyof typeof TONES;
  href?: string;
}) {
  const body = (
    <>
      <span className="text-sm text-muted">{label}</span>
      <span className={`tabular text-2xl font-semibold tracking-tight ${TONES[tone]}`}>{value}</span>
      {note && <span className="text-[13px] text-muted">{note}</span>}
    </>
  );
  const box = `${ui.panel} flex flex-col gap-0.5 px-4 py-3.5`;
  return href ? (
    <Link href={href} className={`${box} transition-colors hover:border-accent/50`}>
      {body}
    </Link>
  ) : (
    <div className={box}>{body}</div>
  );
}
