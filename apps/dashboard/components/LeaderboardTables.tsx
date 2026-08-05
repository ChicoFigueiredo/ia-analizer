"use client";

import { byUnit, money, num, percent, seconds, shortHash, stdevByUnit } from "@/lib/format";
import type { Leaderboard } from "@/lib/types";
import { Scroll, Tag } from "./ui";

const TH = "px-3 py-2 text-left text-xs font-semibold text-[var(--text-muted)] whitespace-nowrap";
const TD = "px-3 py-2 border-t border-[var(--border)] whitespace-nowrap";

/** A tabela e o "table view" do scatter: todo valor do grafico esta aqui. */
export function LeaderboardTable({ board }: { board: Leaderboard }) {
  return (
    <Scroll>
      <table className="tnum w-full text-sm">
        <thead>
          <tr>
            <th className={TH}>#</th>
            <th className={TH}>alvo</th>
            <th className={TH}>modelo</th>
            <th className={`${TH} text-right`}>score</th>
            <th className={`${TH} text-right`}>cobertura</th>
            <th className={`${TH} text-right`}>custo médio</th>
            <th className={`${TH} text-right`}>latência</th>
            <th className={`${TH} text-right`}>ok/erro</th>
            <th className={TH}>Pareto</th>
            <th className={TH}>config_hash</th>
          </tr>
        </thead>
        <tbody>
          {board.entries.map((entry, i) => (
            <tr key={entry.config_hash}>
              <td className={TD}>{i + 1}</td>
              <td className={TD}>{entry.label}</td>
              <td className={`${TD} font-[family-name:var(--font-mono)] text-xs`}>
                {entry.model_slug}
              </td>
              <td className={`${TD} text-right`}>{num(entry.composite)}</td>
              <td
                className={`${TD} text-right`}
                style={
                  entry.coverage !== null && entry.coverage < 1
                    ? { color: "var(--status-warning)" }
                    : undefined
                }
              >
                {percent(entry.coverage)}
              </td>
              <td className={`${TD} text-right`}>{money(entry.cost_usd_mean)}</td>
              <td className={`${TD} text-right`}>{seconds(entry.latency_ms_mean)}</td>
              <td className={`${TD} text-right`}>
                {entry.attempts_ok}/
                <span style={entry.attempts_error ? { color: "var(--status-critical)" } : undefined}>
                  {entry.attempts_error}
                </span>
              </td>
              <td className={TD}>{entry.pareto ? "sim" : ""}</td>
              <td className={`${TD} font-[family-name:var(--font-mono)] text-xs text-[var(--text-muted)]`}>
                {shortHash(entry.config_hash)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Scroll>
  );
}

export function DimensionsTable({ board }: { board: Leaderboard }) {
  const keys = [...new Set(board.entries.flatMap((e) => Object.keys(e.metrics)))].sort();
  if (keys.length === 0) return null;

  return (
    <Scroll>
      <table className="tnum w-full text-sm">
        <thead>
          <tr>
            <th className={TH}>métrica</th>
            <th className={TH}>tipo</th>
            {board.entries.map((entry) => (
              <th key={entry.config_hash} className={`${TH} text-right`}>
                {entry.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {keys.map((key) => {
            const sample = board.entries.map((e) => e.metrics[key]).find(Boolean);
            return (
              <tr key={key}>
                <td className={TD}>{key}</td>
                <td className={TD}>
                  <Tag>{sample?.measurer_type ?? ""}</Tag>
                </td>
                {board.entries.map((entry) => {
                  const metric = entry.metrics[key];
                  if (!metric || metric.mean === null) {
                    return (
                      <td
                        key={entry.config_hash}
                        className={`${TD} text-right text-[var(--text-muted)]`}
                      >
                        sem dado
                      </td>
                    );
                  }
                  return (
                    <td key={entry.config_hash} className={`${TD} text-right`}>
                      {byUnit(metric.mean, metric.unit)}
                      {metric.repeat_stdev ? (
                        <span className="text-[var(--text-muted)]">
                          {" "}
                          {stdevByUnit(metric.repeat_stdev, metric.unit)}
                        </span>
                      ) : null}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </Scroll>
  );
}
