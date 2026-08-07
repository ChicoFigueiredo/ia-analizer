import type { ReactNode } from "react";

export function Card({
  title,
  subtitle,
  children,
  controls,
  className = "",
}: {
  title?: string;
  subtitle?: ReactNode;
  children: ReactNode;
  /** Controles de VISUALIZACAO deste grafico (escala, metrica) - nunca filtros
   *  de dado, que moram na barra unica do topo. */
  controls?: ReactNode;
  className?: string;
}) {
  return (
    <section className={`card p-5 ${className}`}>
      {title || controls ? (
        <div className="mb-1 flex flex-wrap items-start justify-between gap-3">
          {title ? <h2 className="eyebrow">{title}</h2> : <span />}
          {controls ? <div className="flex flex-wrap items-center gap-3">{controls}</div> : null}
        </div>
      ) : null}
      {subtitle ? (
        <p className="mb-4 text-xs text-[var(--text-secondary)]">{subtitle}</p>
      ) : null}
      {children}
    </section>
  );
}

/** Alternador de escala do eixo de custo, por grafico. */
export function LogToggle({
  value,
  onChange,
  label = "escala log no custo",
}: {
  value: boolean;
  onChange: (on: boolean) => void;
  label?: string;
}) {
  return (
    <label className="flex items-center gap-2 text-xs text-[var(--text-secondary)]">
      <input type="checkbox" checked={value} onChange={(e) => onChange(e.target.checked)} />
      {label}
    </label>
  );
}

/** Aviso do backend. Cor de status nunca vem sozinha: sempre com icone e rotulo. */
export function Warning({ children }: { children: ReactNode }) {
  return (
    <div
      className="flex gap-2 rounded-r-lg border-l-[3px] px-3 py-2 text-sm"
      style={{
        borderColor: "var(--status-warning)",
        background: "color-mix(in srgb, var(--status-warning) 7%, transparent)",
      }}
    >
      <span aria-hidden>⚠</span>
      <span>
        <span className="sr-only">Aviso: </span>
        {children}
      </span>
    </div>
  );
}

export function Tag({ children }: { children: ReactNode }) {
  return (
    <span className="inline-block rounded-full border border-[var(--border)] px-2 py-[1px] text-[11px] text-[var(--text-muted)]">
      {children}
    </span>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-6 text-sm text-[var(--text-muted)]">{children}</p>;
}

export function Mono({ children }: { children: ReactNode }) {
  return (
    <span className="font-[family-name:var(--font-mono)] text-xs text-[var(--text-muted)]">
      {children}
    </span>
  );
}

export function Scroll({ children }: { children: ReactNode }) {
  return <div className="overflow-x-auto">{children}</div>;
}
