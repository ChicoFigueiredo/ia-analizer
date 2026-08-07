"use client";

import { useMemo, useState } from "react";

import { Empty } from "./ui";

export type ScatterPoint = {
  key: string;
  label: string;
  /** Pontos do mesmo grupo são ligados por linha (ex.: mesmo modelo). */
  group?: string | null;
  x: number;
  y: number;
  /** Intervalo de confiança em Y, quando a fonte publica. Nunca inventado. */
  yLow?: number | null;
  yHigh?: number | null;
  highlight?: boolean;
  sub?: string;
  detail?: { label: string; value: string }[];
};

const W = 960;
const H = 380;
const PAD = { top: 24, right: 40, bottom: 52, left: 64 };
const PLOT_W = W - PAD.left - PAD.right;
const PLOT_H = H - PAD.top - PAD.bottom;

/**
 * Fronteira de Pareto: um ponto sobrevive se nenhum outro custa igual ou menos
 * E entrega igual ou mais.
 */
export function markPareto<T extends { x: number; y: number }>(points: T[]): boolean[] {
  return points.map((p) =>
    points.every(
      (other) =>
        other === p ||
        !(other.x <= p.x && other.y >= p.y && (other.x < p.x || other.y > p.y)),
    ),
  );
}

/**
 * Dispersão custo × qualidade.
 *
 * Uma cor de série só: os pontos em destaque usam a cor, os dominados ficam em
 * cinza recessivo. Gastar oito matizes com identidade que a legenda já carrega
 * quebraria a separação sob daltonismo — e a tabela abaixo é o table view,
 * então nenhum valor depende do gráfico.
 */
export function ScatterPlot({
  points,
  logScale = false,
  logY = false,
  yDomain = "auto",
  formatX,
  formatY,
  highlightLabel = "fronteira de Pareto",
  mutedLabel = "dominado",
  groupLabel = "configurações do mesmo modelo",
  xAxisLabel = "custo →",
  yAxisLabel = "↑ melhor",
  empty = "Sem pontos para desenhar.",
}: {
  points: ScatterPoint[];
  logScale?: boolean;
  logY?: boolean;
  /** `"auto"` calcula pelo dado; um par fixa a escala (útil para 0–1). */
  yDomain?: [number, number] | "auto";
  formatX: (value: number) => string;
  formatY: (value: number) => string;
  highlightLabel?: string;
  mutedLabel?: string;
  groupLabel?: string;
  xAxisLabel?: string;
  yAxisLabel?: string;
  empty?: string;
}) {
  const [active, setActive] = useState<number | null>(null);

  // Zero nao existe em escala log. Em vez de empurrar esses pontos para o
  // minimo - o que esticaria o eixo por doze decadas por causa deles -, eles
  // saem da vista e sao contados embaixo.
  const foraDaEscala =
    (logScale ? points.filter((p) => p.x <= 0).length : 0) +
    (logY ? points.filter((p) => p.y <= 0 && p.x > 0).length : 0);
  const visiveis = useMemo(
    () => points.filter((p) => (!logScale || p.x > 0) && (!logY || p.y > 0)),
    [points, logScale, logY],
  );

  const { placed, xTicks, yTicks, xAt, yAt } = useMemo(() => {
    const points = visiveis;
    if (points.length === 0) {
      return {
        placed: [],
        xTicks: [] as number[],
        yTicks: [] as number[],
        xAt: () => PAD.left,
        yAt: () => PAD.top,
      };
    }

    /** Domínio + ticks de um eixo. Em log, sempre por década. */
    function escala(valores: number[], log: boolean, fixo?: [number, number]) {
      const tx = (v: number) => (log ? Math.log10(v) : v);
      let lo: number;
      let hi: number;
      if (fixo) {
        [lo, hi] = [tx(fixo[0]), tx(fixo[1])];
      } else {
        lo = Math.min(...valores.map(tx));
        hi = Math.max(...valores.map(tx));
      }
      if (lo === hi) {
        const bump = log ? 0.5 : Math.max(Math.abs(lo) * 0.5, 1e-6);
        lo -= bump;
        hi += bump;
      }
      let ticks: number[];
      if (log) {
        // Eixo log só é legível com ticks por década. Espaçar uniformemente no
        // log produz números arbitrários que não ajudam ninguém a se localizar.
        lo = Math.floor(lo);
        hi = Math.ceil(hi);
        const passo = Math.max(1, Math.ceil((hi - lo) / 5));
        ticks = [];
        for (let e = lo; e <= hi; e += passo) ticks.push(Math.pow(10, e));
      } else {
        if (!fixo) {
          const pad = (hi - lo) * 0.12;
          lo -= pad;
          hi += pad;
          // Grandeza física negativa não existe aqui: o respiro nunca atravessa
          // o zero, senão o eixo anuncia um valor impossível.
          if (Math.min(...valores) >= 0) lo = Math.max(lo, 0);
        }
        ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => lo + f * (hi - lo));
      }
      return { lo, hi, ticks, tx };
    }

    const ex = escala(
      points.map((p) => p.x),
      logScale,
    );
    const ey = escala(
      points.flatMap((p) => [p.y, p.yLow ?? p.y, p.yHigh ?? p.y]),
      logY,
      yDomain === "auto" ? undefined : yDomain,
    );

    const xOf = (v: number) => PAD.left + ((ex.tx(v) - ex.lo) / (ex.hi - ex.lo)) * PLOT_W;
    const yOf = (v: number) => PAD.top + (1 - (ey.tx(v) - ey.lo) / (ey.hi - ey.lo)) * PLOT_H;

    return {
      placed: points.map((p) => ({ ...p, cx: xOf(p.x), cy: yOf(p.y) })),
      xAt: xOf,
      yAt: yOf,
      xTicks: logScale ? ex.ticks : [0, 1 / 3, 2 / 3, 1].map((f) => ex.lo + f * (ex.hi - ex.lo)),
      yTicks: ey.ticks,
    };
  }, [visiveis, logScale, logY, yDomain]);

  const connectors = useMemo(() => {
    const groups = new Map<string, typeof placed>();
    for (const p of placed) {
      if (!p.group) continue;
      const list = groups.get(p.group) ?? [];
      list.push(p);
      groups.set(p.group, list);
    }
    return [...groups.values()]
      .filter((g) => g.length > 1)
      .map((g) =>
        [...g]
          .sort((a, b) => a.x - b.x)
          .map((p) => `${p.cx},${p.cy}`)
          .join(" "),
      );
  }, [placed]);

  if (visiveis.length === 0) return <Empty>{empty}</Empty>;

  const activePoint = active === null ? null : placed[active];

  // Rotulo direto so funciona enquanto e escasso. Numa nuvem densa qualquer
  // rotulo cai em cima de outro ponto, e rotulo colidido e pior que rotulo
  // nenhum: acima de 10 pontos, quem carrega a identidade e o tooltip e a
  // tabela abaixo - onde todo valor ja esta.
  const labelled = new Set<string>();
  if (placed.length <= 10) {
    const taken: { cx: number; cy: number }[] = [];
    for (const p of [...placed].sort((a, b) => b.y - a.y)) {
      if (taken.some((t) => Math.abs(t.cy - p.cy) < 14 && Math.abs(t.cx - p.cx) < 150)) continue;
      taken.push({ cx: p.cx, cy: p.cy });
      labelled.add(p.key);
    }
  }

  return (
    // O tooltip se posiciona em % desta caixa, então svg e caixa precisam ter
    // exatamente a mesma largura.
    <div className="relative mx-auto" style={{ maxWidth: 1040 }}>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        width="100%"
        role="img"
        aria-label={`Dispersão com ${points.length} pontos. Os valores exatos estão na tabela abaixo.`}
        style={{ overflow: "visible" }}
      >
        {yTicks.map((value, i) => {
          const y = yAt(value);
          return (
            <g key={i}>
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
                {formatY(value)}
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
            x={xAt(value)}
            y={H - PAD.bottom + 22}
            textAnchor={i === 0 ? "start" : i === xTicks.length - 1 ? "end" : "middle"}
            fill="var(--text-muted)"
            fontSize={11}
            className="tnum"
          >
            {formatX(value)}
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

        {/* Intervalo de confiança: só quando a fonte publica. Ausência de barra
            é ausência de IC, nunca IC zero. */}
        {placed
          .filter((p) => p.yLow != null && p.yHigh != null)
          .map((p) => (
            <line
              key={`ic-${p.key}`}
              x1={p.cx}
              x2={p.cx}
              y1={yAt(p.yHigh as number)}
              y2={yAt(p.yLow as number)}
              stroke={p.highlight ? "var(--series-1)" : "var(--dominated)"}
              strokeOpacity={0.5}
              strokeWidth={2}
              strokeLinecap="round"
            />
          ))}

        {placed.map((p, i) => {
          return (
            <g
              key={p.key}
              tabIndex={0}
              role="button"
              aria-label={`${p.label}${p.sub ? `, ${p.sub}` : ""}, ${formatY(p.y)}, ${formatX(p.x)}${
                p.highlight ? `, ${highlightLabel}` : ""
              }`}
              onMouseEnter={() => setActive(i)}
              onMouseLeave={() => setActive(null)}
              onFocus={() => setActive(i)}
              onBlur={() => setActive(null)}
              style={{ cursor: "pointer" }}
            >
              {/* alvo de hover generoso: o ponto tem 14px, a área útil 28px */}
              <circle cx={p.cx} cy={p.cy} r={14} fill="transparent" />
              <circle
                cx={p.cx}
                cy={p.cy}
                r={p.highlight ? 7 : 5.5}
                fill={p.highlight ? "var(--series-1)" : "var(--dominated)"}
                fillOpacity={p.highlight ? 1 : 0.6}
                stroke="var(--surface-1)"
                strokeWidth={2}
              />
            </g>
          );
        })}

        {/* rotulos por ultimo: nenhum fica escondido sob um circulo */}
        {placed
          .filter((p) => labelled.has(p.key))
          .map((p) => {
            const flip = p.cx > PAD.left + PLOT_W * 0.78;
            return (
              <text
                key={`label-${p.key}`}
                x={flip ? p.cx - 13 : p.cx + 13}
                y={p.cy + 4}
                textAnchor={flip ? "end" : "start"}
                fill="var(--text-secondary)"
                fontSize={11}
                pointerEvents="none"
              >
                {p.label}
              </text>
            );
          })}

        <text x={PAD.left} y={14} fill="var(--text-muted)" fontSize={11}>
          {yAxisLabel}
        </text>
        <text x={W - PAD.right} y={H - 8} textAnchor="end" fill="var(--text-muted)" fontSize={11}>
          {xAxisLabel}
        </text>
      </svg>

      {/* legenda: dois estados visuais, então a identidade nunca depende só da cor */}
      <div className="mt-2 flex flex-wrap gap-4 text-xs text-[var(--text-secondary)]">
        <span className="flex items-center gap-2">
          <svg width="14" height="14" aria-hidden>
            <circle cx="7" cy="7" r="5.5" fill="var(--series-1)" />
          </svg>
          {highlightLabel}
        </span>
        <span className="flex items-center gap-2">
          <svg width="14" height="14" aria-hidden>
            <circle cx="7" cy="7" r="4.5" fill="var(--dominated)" fillOpacity={0.6} />
          </svg>
          {mutedLabel}
        </span>
        {placed.some((p) => p.yLow != null) ? (
          <span className="flex items-center gap-2">
            <svg width="14" height="14" aria-hidden>
              <line x1="7" y1="1" x2="7" y2="13" stroke="var(--series-1)" strokeWidth="2" strokeOpacity="0.5" />
            </svg>
            intervalo de confiança publicado pela fonte
          </span>
        ) : null}
        {foraDaEscala > 0 ? (
          <span className="text-[var(--text-muted)]">
            {foraDaEscala} ponto(s) com valor zero ficam fora da escala log
          </span>
        ) : null}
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
            {groupLabel}
          </span>
        ) : null}
      </div>

      {activePoint ? (
        <div
          className="card pointer-events-none absolute z-10 min-w-56 p-3 text-xs shadow-lg"
          style={{
            left: `${(activePoint.cx / W) * 100}%`,
            top: `${(activePoint.cy / H) * 100}%`,
            transform: `translate(${activePoint.cx > W * 0.6 ? "calc(-100% - 18px)" : "18px"}, -50%)`,
          }}
        >
          <div className="font-semibold">{activePoint.label}</div>
          {activePoint.sub ? (
            <div className="mt-1 font-[family-name:var(--font-mono)] text-[var(--text-muted)]">
              {activePoint.sub}
            </div>
          ) : null}
          <dl className="tnum mt-2 grid grid-cols-2 gap-x-3 gap-y-1">
            {(activePoint.detail ?? []).map((row) => (
              <div key={row.label} className="contents">
                <dt className="text-[var(--text-secondary)]">{row.label}</dt>
                <dd className="text-right">{row.value}</dd>
              </div>
            ))}
          </dl>
        </div>
      ) : null}
    </div>
  );
}
