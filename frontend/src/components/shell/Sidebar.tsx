"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import { listDatasets } from "@/lib/api";
import { onDatasetsChanged } from "@/lib/events";
import { signOut } from "@/lib/session";
import type { Dataset } from "@/lib/types";

import Logo from "./Logo";
import ServerDot from "./ServerDot";

const NAV = [
  { href: "/app", label: "Datasets", icon: GridIcon, exact: true },
  { href: "/app/upload", label: "Upload a file", icon: UploadIcon },
  { href: "/app/ai", label: "AI providers", icon: SparkIcon },
];

export default function Sidebar({ email, devMode, onNavigate }: { email?: string; devMode: boolean; onNavigate?: () => void }) {
  const pathname = usePathname();
  const [recent, setRecent] = useState<Dataset[]>([]);

  useEffect(() => {
    const load = () =>
      listDatasets()
        .then(({ data }) => setRecent(data.items.slice(0, 6)))
        .catch(() => undefined); // the sidebar list is a shortcut; pages show their own errors
    void load();
    return onDatasetsChanged(load);
  }, []);

  const active = (href: string, exact?: boolean) =>
    exact ? pathname === href || pathname.startsWith("/app/datasets") : pathname.startsWith(href);

  return (
    <nav className="flex h-full flex-col gap-6 px-3 py-4" aria-label="Main">
      <div className="px-2">
        <Logo href="/app" />
      </div>

      <ul className="flex flex-col gap-0.5">
        {NAV.map(({ href, label, icon: Icon, exact }) => {
          const on = active(href, exact);
          return (
            <li key={href}>
              <Link
                href={href}
                onClick={onNavigate}
                aria-current={on ? "page" : undefined}
                className={`flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm ${
                  on ? "bg-surface font-medium text-ink shadow-[0_0_0_1px_var(--color-line)]" : "text-ink-2 hover:bg-line/50"
                }`}
              >
                <Icon />
                {label}
              </Link>
            </li>
          );
        })}
      </ul>

      {recent.length > 0 && (
        <div className="flex min-h-0 flex-col gap-1">
          <p className="px-2 text-xs font-medium text-faint">Recent</p>
          <ul className="flex flex-col gap-0.5 overflow-y-auto">
            {recent.map((dataset) => {
              const href = `/app/datasets/${dataset.id}`;
              const on = pathname.startsWith(href);
              return (
                <li key={dataset.id}>
                  <Link
                    href={href}
                    onClick={onNavigate}
                    className={`block truncate rounded-md px-2 py-1 font-mono text-[12.5px] ${
                      on ? "bg-accent-soft text-accent" : "text-ink-2 hover:bg-line/50"
                    }`}
                    title={dataset.file_name}
                  >
                    {dataset.file_name}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      <div className="mt-auto flex flex-col gap-3 border-t border-line px-2 pt-4">
        <ServerDot />
        {devMode ? (
          <p className="text-xs leading-5 text-muted">
            Dev mode: sign-in is off (no Supabase keys in <span className="font-mono">.env.local</span>).
          </p>
        ) : (
          <div className="flex flex-col gap-1">
            <span className="truncate text-sm text-ink" title={email}>
              {email}
            </span>
            <button type="button" onClick={() => void signOut()} className="self-start text-xs text-muted hover:text-ink">
              Sign out
            </button>
          </div>
        )}
      </div>
    </nav>
  );
}

function GridIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" aria-hidden>
      <rect x="2" y="2" width="12" height="12" rx="1.5" />
      <path d="M2 6.5h12M2 10.5h12M6.5 2v12" />
    </svg>
  );
}

function UploadIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" aria-hidden>
      <path d="M8 10.5V2.5M4.5 6 8 2.5 11.5 6M2.5 10.5v2a1 1 0 0 0 1 1h9a1 1 0 0 0 1-1v-2" />
    </svg>
  );
}

function SparkIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" aria-hidden>
      <path d="M8 2v3M8 11v3M2 8h3M11 8h3M4 4l1.8 1.8M10.2 10.2 12 12M12 4l-1.8 1.8M5.8 10.2 4 12" />
    </svg>
  );
}
