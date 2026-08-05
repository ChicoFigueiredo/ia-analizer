"use client";

import { useMemo, useState } from "react";

import { money, num, shortHash } from "@/lib/format";
import type { LeaderboardEntry } from "@/lib/types";
import { Empty } from "./ui";

const W = 960;
const H = 380;
const PAD = { top: 24, right: 40, bottom: 52, left: 64 };

const PLOT_W = W - PAD.left - PAD.right;
const PLOT_H = H - PAD.top - PAD.bottom;

type Point = {
  entry: LeaderboardEntry;
  x: number;
  y: number;
  cost: number;
  score: number;
};

function niceTicks(min: number, max: number, count = 4): number[] {
  if (!Number.isFinite(min) || !Number.isFinite(max) || min === max) return [min];
  const step = (max - min) / (count - 1);
  return Array.from({ length: count }, (_, i) => min + i * step);
}

export function ScatterQualityCost({
  entries,
  logScale,
  hasProfile,
}: {
  entries: LeaderboardEntry[];
  logScale: boolean;
  hasProfile: boolean;
}) {
  const [active, setActive] = useState<number | null>(null);

  const plotted = useMemo(
    () =>
      entries.filter(
        (e) => e.composite !== null && e.cost_usd_mean !== null && e.cost_usd_mean > 0,
      ),
    [entries],
  );

  const { points, xTicks } = useMemo(() => {
    if (plotted.length === 0) return { points: [] as Point[], xTicks: [] as number[] };

    const tx = (v: number) => (logScale ? Math.log10(v) : v);
    const raw = plotted.map((e) => tx(e.cost_usd_mean as number));
    let lo = Math.min(...raw);
    let hi = Math.max(...raw);
    if (lo === hi) {
      lo -= logScale ? 0.5 : Math.max(lo * 0.5, 1e-6);
      hi += logScale ? 0.5 : Math.max(hi * 0.5, 1e-6);
    }
    const pad = (hi - lo) * 0.12;
    lo -= pad;
    hi += pad;

    const xOf = (v: number) => PAD.left + ((tx(v) - lo) / (hi - lo)) * PLOT_W;
    const yOf = (v: number) => PAD.top + (1 - v) * PLOT_H;

    return {
      points: plotted.map((entry) => ({
        entry,
        cost: entry.cost_usd_mean as number,
        score: entry.composite as number,
        x: xOf(entry.cost_usd_mean as number),
        y: yOf(entry.composite as number),
      })),
      xTicks: niceTicks(lo, hi).map((t) => (logScale ? Math.pow(10, t) : t)),
    };
  }, [plotted, logScale]);

  // Configuracoes do mesmo modelo ligadas por uma linha: e assim que se le
  // "esforco de raciocinio alto compensa o custo?".
  const connectors = useMemo(() => {
    const byModel = new Map<string, Point[]>();
    for (const p of points) {
      const list = byModel.get(p.entry.model_slug) ?? [];
      list.push(p);
      byModel.set(p.entry.model_slug, list);
    }
    return [...byModel.values()]
      .filter((group) => group.length > 1)
      .map((group) =>
        [...group].sort((a, b) => a.cost - b.cost).map((p) => `${p.x},${p.y}`).join(" "),
      );
  }, [points]);

  if (!hasProfile) {
    return (
      <Empty>
        Escolha um perfil de pesos para posicionar os alvos no eixo de qualidade. Sem
        perfil não existe score composto — e ordenar sem pesos declarados seria inventar
        um ranking.
      </Empty>
    );
  }
  if (points.length === 0) {
    return <Empty>Nenhum alvo tem score e custo medidos ainda.</Empty>;
  }

  const activePoint = active === null ? null : points[active];
  const labelAll = points.length <= 8;

  return (
    // O tooltip se posiciona em % desta caixa, entao svg e caixa
    // precisam ter exatamente a mesma largura.
    <div className="relative mx-auto" style={{ maxWidth: 1040 }}>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        width="100%"
        role="img"
        aria-label={`Dispersão de qualidade por custo com ${points.length} alvos. Os valores exatos estão na tabela de ranking abaixo.`}
        style={{ overflow: "visible" }}
      >
        {/* grade: hairline solida, recessiva */}
        {[0, 0.25, 0.5, 0.75, 1].map((v) => {
          const y = PAD.top + (1 - v) * PLOT_H;
          return (
            <g key={v}>
              <line
                x1={PAD.left}
                y1={y}
                x2={PAD.left + PLOT_W}
                y2={y}
                stroke="var(--gridline)"
                strokeWidth={1}
              />
              <text
                x={PAD.left - 12}
                y={y + 4}
                textAnchor="end"
                fill="var(--text-muted)"
                fontSize={11}
                className="tnum"
              >
                {v.toFixed(2)}
              </text>
            </g>
          );
        })}

        <line
          x1={PAD.left}
          y1={PAD.top + PLOT_H}
          x2={PAD.left + PLOT_W}
          y2={PAD.top + PLOT_H}
          stroke="var(--axis)"
          strokeWidth={1}
        />

        {xTicks.map((value, i) => (
          <text
            key={i}
            x={PAD.left + (i / (xTicks.length - 1)) * PLOT_W}
            y={H - PAD.bottom + 22}
            textAnchor={i === 0 ? "start" : i === xTicks.length - 1 ? "end" : "middle"}
            fill="var(--text-muted)"
            fontSize={11}
            className="tnum"
          >
            {money(value)}
          </text>
        ))}

        {connectors.map((pts, i) => (
          <polyline
            key={i}
            points={pts}
            fill="none"
            stroke="var(--series-1)"
            strokeWidth={2}
            strokeOpacity={0.35}
            strokeLinecap="round"
          />
        ))}

        {points.map((p, i) => {
          const isPareto = p.entry.pareto;
          const flipLabel = p.x > PAD.left + PLOT_W * 0.78;
          return (
            <g
              key={p.entry.config_hash}
              tabIndex={0}
              role="button"
              aria-label={`${p.entry.label}, modelo ${p.entry.model_slug}, score ${num(
                p.score,
              )}, custo médio ${money(p.cost)}${isPareto ? ", na fronteira de Pareto" : ""}`}
              onMouseEnter={() => setActive(i)}
              onMouseLeave={() => setActive(null)}
              onFocus={() => setActive(i)}
              onBlur={() => setActive(null)}
              style={{ cursor: "pointer" }}
            >
              {/* alvo de hover generoso: o ponto tem 14px, a area util tem 28px */}
              <circle cx={p.x} cy={p.y} r={14} fill="transparent" />
              <circle
                cx={p.x}
                cy={p.y}
                r={isPareto ? 7 : 5.5}
                fill={isPareto ? "var(--series-1)" : "var(--dominated)"}
                fillOpacity={isPareto ? 1 : 0.65}
                stroke="var(--surface-1)"
                strokeWidth={2}
              />
              {(labelAll || isPareto) && (
                <text
                  x={flipLabel ? p.x - 13 : p.x + 13}
                  y={p.y + 4}
                  textAnchor={flipLabel ? "end" : "start"}
                  fill="var(--text-secondary)"
                  fontSize={11}
                >
                  {p.entry.label}
                </text>
              )}
            </g>
          );
        })}

        <text x={PAD.left} y={14} fill="var(--text-muted)" fontSize={11}>
          ↑ melhor qualidade
        </text>
        <text x={W - PAD.right} y={H - 8} textAnchor="end" fill="var(--text-muted)" fontSize={11}>
          custo médio por resposta →
        </text>
      </svg>

      {/* legenda: dois estados visuais, entao a identidade nunca depende so da cor */}
      <div className="mt-2 flex flex-wrap gap-4 text-xs text-[var(--text-secondary)]">
        <span className="flex items-center gap-2">
          <svg width="14" height="14" aria-hidden>
            <circle cx="7" cy="7" r="5.5" fill="var(--series-1)" />
          </svg>
          fronteira de Pareto
        </span>
        <span className="flex items-center gap-2">
          <svg width="14" height="14" aria-hidden>
            <circle cx="7" cy="7" r="4.5" fill="var(--dominated)" fillOpacity={0.65} />
          </svg>
          dominado (existe alternativa igual ou melhor por menos)
        </span>
        {connectors.length > 0 ? (
          <span className="flex items-center gap-2">
            <svg width="20" height="14" aria-hidden>
              <line
                x1="1"
                y1="7"
                x2="19"
                y2="7"
                stroke="var(--series-1)"
                strokeWidth="2"
                strokeOpacity="0.35"
              />
            </svg>
            configurações do mesmo modelo
          </span>
        ) : null}
      </div>

      {activePoint ? (
        <div
          className="card pointer-events-none absolute z-10 min-w-56 p-3 text-xs shadow-lg"
          style={{
            left: `${(activePoint.x / W) * 100}%`,
            top: `${(activePoint.y / H) * 100}%`,
            transform: `translate(${activePoint.x > W * 0.6 ? "calc(-100% - 18px)" : "18px"}, -50%)`,
          }}
        >
          <div className="font-semibold">{activePoint.entry.label}</div>
          <div className="mt-1 font-[family-name:var(--font-mono)] text-[var(--text-muted)]">
            {activePoint.entry.model_slug}
          </div>
          <dl className="tnum mt-2 grid grid-cols-2 gap-x-3 gap-y-1">
            <dt className="text-[var(--text-secondary)]">score</dt>
            <dd className="text-right">{num(activePoint.score)}</dd>
            <dt className="text-[var(--text-secondary)]">custo médio</dt>
            <dd className="text-right">{money(activePoint.cost)}</dd>
            <dt className="text-[var(--text-secondary)]">cobertura</dt>
            <dd className="text-right">
              {activePoint.entry.coverage === null
                ? "—"
                : `${Math.round(activePoint.entry.coverage * 100)}%`}
            </dd>
          </dl>
          <div className="mt-2 font-[family-name:var(--font-mono)] text-[10px] text-[var(--text-muted)]">
            config {shortHash(activePoint.entry.config_hash)}
          </div>
        </div>
      ) : null}
    </div>
  );
}
