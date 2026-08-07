"use client";

import { Empty } from "./ui";

export type Bar = {
  key: string;
  label: string;
  sub?: string;
  value: number;
  display: string;
  highlight?: boolean;
};

/**
 * Barras horizontais, uma série só.
 *
 * Marca fina (10px), ponta arredondada em 4px e quadrada na linha de base, com
 * 2px de respiro entre vizinhas — o branco é que separa, nunca um contorno.
 * Rótulo de valor na ponta, nunca dentro da barra: dentro ele seria cortado
 * pelas barras curtas.
 */
export function BarList({
  bars,
  empty = "Sem dados.",
  maxOverride,
}: {
  bars: Bar[];
  empty?: string;
  maxOverride?: number;
}) {
  if (bars.length === 0) return <Empty>{empty}</Empty>;

  const max = maxOverride ?? Math.max(...bars.map((b) => b.value), 0);

  return (
    <div className="grid gap-[2px]">
      {bars.map((bar) => {
        const pct = max > 0 ? (bar.value / max) * 100 : 0;
        return (
          <div key={bar.key} className="grid grid-cols-[minmax(9rem,15rem)_1fr_auto] items-center gap-3">
            <div className="min-w-0">
              <div className="truncate text-sm">{bar.label}</div>
              {bar.sub ? (
                <div className="truncate text-xs text-[var(--text-muted)]">{bar.sub}</div>
              ) : null}
            </div>
            <div className="h-[10px] w-full">
              <div
                className="h-full"
                style={{
                  width: `${Math.max(pct, 0.6)}%`,
                  background: bar.highlight ? "var(--series-1)" : "var(--dominated)",
                  opacity: bar.highlight ? 1 : 0.55,
                  borderRadius: "0 4px 4px 0",
                }}
              />
            </div>
            <div className="tnum text-right text-sm">{bar.display}</div>
          </div>
        );
      })}
    </div>
  );
}
