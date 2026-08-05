"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const LINKS = [
  { href: "/", label: "Meus benchmarks" },
  { href: "/execucoes", label: "Execuções" },
  { href: "/revisao", label: "Revisão humana" },
  { href: "/externos", label: "Benchmarks externos" },
  { href: "/catalogo", label: "Catálogo" },
];

export function Nav() {
  const pathname = usePathname();
  return (
    <nav className="flex gap-1" aria-label="Seções">
      {LINKS.map((link) => {
        const active = pathname === link.href;
        return (
          <Link
            key={link.href}
            href={link.href}
            aria-current={active ? "page" : undefined}
            className="rounded-lg px-3 py-1.5 text-sm"
            style={{
              color: active ? "var(--series-1)" : "var(--text-secondary)",
              background: active
                ? "color-mix(in srgb, var(--series-1) 10%, transparent)"
                : "transparent",
            }}
          >
            {link.label}
          </Link>
        );
      })}
    </nav>
  );
}
