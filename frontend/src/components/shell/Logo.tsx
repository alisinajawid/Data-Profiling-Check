import Link from "next/link";

import { PRODUCT } from "@/lib/brand";

/** A 3×3 grid of cells with one selected: the product works cell by cell. */
export function LogoMark({ size = 20 }: { size?: number }) {
  const cell = 5;
  const gap = 1.5;
  return (
    <svg width={size} height={size} viewBox="0 0 18 18" aria-hidden>
      {[0, 1, 2].flatMap((row) =>
        [0, 1, 2].map((col) => {
          const selected = row === 1 && col === 2;
          return (
            <rect
              key={`${row}-${col}`}
              x={col * (cell + gap)}
              y={row * (cell + gap)}
              width={cell}
              height={cell}
              rx={1}
              fill={selected ? "var(--color-accent)" : "var(--color-line-strong)"}
            />
          );
        }),
      )}
    </svg>
  );
}

export default function Logo({ href = "/" }: { href?: string }) {
  return (
    <Link href={href} className="inline-flex items-center gap-2 text-[15px] font-semibold tracking-tight text-ink">
      <LogoMark />
      {PRODUCT.name}
    </Link>
  );
}
