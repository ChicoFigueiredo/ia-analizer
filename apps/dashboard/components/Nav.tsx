"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";

const LINKS = [
  { href: "/", label: "Início", hint: "última fotografia, filas e alertas" },
  { href: "/meus-benchmarks", label: "Meus benchmarks", hint: "suites próprias, ranking e dimensões" },
  { href: "/execucoes", label: "Execuções", hint: "resposta, notas e procedência" },
  { href: "/revisao", label: "Revisão humana", hint: "fila às cegas" },
  { href: "/leaderboards", label: "Leaderboards", hint: "recortes com metodologia declarada" },
  { href: "/externos", label: "Benchmarks externos", hint: "DeepSWE e outras fontes" },
  { href: "/catalogo", label: "Catálogo", hint: "modelos coletados e política" },
  { href: "/modelos", label: "Modelos", hint: "identidade canônica, um por modelo" },
  { href: "/identidade", label: "Identidade", hint: "fila de nomes ambíguos" },
  { href: "/comparar", label: "Comparar modelos", hint: "specs lado a lado" },
  { href: "/snapshots", label: "Fotografias", hint: "atualizar e ver o que mudou" },
  { href: "/fontes", label: "Fontes", hint: "saúde, credenciais e atribuição" },
];

export function Nav() {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const painel = useRef<HTMLDivElement>(null);
  const botao = useRef<HTMLButtonElement>(null);

  const atual = LINKS.find((l) => l.href === pathname);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        botao.current?.focus();
      }
    };
    const onClick = (e: MouseEvent) => {
      const alvo = e.target as Node;
      if (!painel.current?.contains(alvo) && !botao.current?.contains(alvo)) setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onClick);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onClick);
    };
  }, [open]);

  return (
    <div className="relative">
      <button
        ref={botao}
        type="button"
        className="field flex cursor-pointer items-center gap-2"
        aria-expanded={open}
        aria-haspopup="menu"
        aria-controls="menu-secoes"
        onClick={() => setOpen((v) => !v)}
      >
        <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden>
          {[4, 8, 12].map((y) => (
            <line
              key={y}
              x1="1"
              y1={y}
              x2="15"
              y2={y}
              stroke="currentColor"
              strokeWidth="1.6"
              strokeLinecap="round"
            />
          ))}
        </svg>
        <span>{atual?.label ?? "Seções"}</span>
      </button>

      {open ? (
        <div
          ref={painel}
          id="menu-secoes"
          role="menu"
          className="card absolute top-full left-0 z-30 mt-2 w-72 overflow-hidden p-1 shadow-xl"
        >
          {LINKS.map((link) => {
            const ativo = link.href === pathname;
            return (
              <Link
                key={link.href}
                href={link.href}
                role="menuitem"
                aria-current={ativo ? "page" : undefined}
                onClick={() => setOpen(false)}
                className="block rounded-lg px-3 py-2"
                style={{
                  background: ativo
                    ? "color-mix(in srgb, var(--series-1) 10%, transparent)"
                    : "transparent",
                }}
              >
                <span
                  className="block text-sm"
                  style={{ color: ativo ? "var(--series-1)" : "var(--text-primary)" }}
                >
                  {link.label}
                </span>
                <span className="block text-xs text-[var(--text-muted)]">{link.hint}</span>
              </Link>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}
