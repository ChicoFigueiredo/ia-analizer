const EMPTY = "—";

export function num(value: number | null | undefined, digits = 3): string {
  return value === null || value === undefined ? EMPTY : value.toFixed(digits);
}

export function money(value: number | null | undefined, digits = 5): string {
  return value === null || value === undefined ? EMPTY : `$${value.toFixed(digits)}`;
}

export function seconds(ms: number | null | undefined): string {
  return ms === null || ms === undefined ? EMPTY : `${(ms / 1000).toFixed(1)}s`;
}

export function percent(value: number | null | undefined): string {
  return value === null || value === undefined ? EMPTY : `${Math.round(value * 100)}%`;
}

export function shortHash(hash: string | null | undefined, size = 12): string {
  return hash ? hash.slice(0, size) : EMPTY;
}

export function caseText(payload: {
  prompt?: string;
  messages?: { role: string; content: string }[];
}): string {
  if (payload.prompt) return payload.prompt;
  return (payload.messages ?? [])
    .map((m) => `[${m.role.toUpperCase()}]\n${m.content}`)
    .join("\n\n");
}

const INT = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 });

/**
 * Formata pela unidade de origem. Milissegundo cru numa tabela ("3691.229")
 * e um numero que ninguem le - vira "3,7s".
 */
export function byUnit(value: number | null, unit: string | null | undefined): string {
  if (value === null) return "—";
  switch (unit) {
    case "cost_usd":
      return money(value, 5);
    case "latency_ms":
    case "ttft_ms":
      return seconds(value);
    case "input_tokens":
    case "output_tokens":
    case "reasoning_tokens":
    case "total_tokens":
      return INT.format(value);
    case "retries":
      return INT.format(value);
    default:
      return num(value);
  }
}

export function stdevByUnit(value: number, unit: string | null | undefined): string {
  if (unit === "latency_ms" || unit === "ttft_ms") return `±${(value / 1000).toFixed(1)}s`;
  if (unit === "cost_usd") return `±${value.toFixed(5)}`;
  if (unit && unit.endsWith("tokens")) return `±${INT.format(value)}`;
  return `±${value.toFixed(2)}`;
}

/**
 * Dinheiro em eixo que cruza ordens de grandeza.
 *
 * Casas fixas colapsam a ponta baixa: com o domínio indo de $0,01 a $150, duas
 * casas transformam os três primeiros ticks em "$0.00".
 */
export function moneyAuto(value: number): string {
  const abs = Math.abs(value);
  if (abs === 0) return "$0";
  if (abs >= 100) return `$${value.toFixed(0)}`;
  if (abs >= 1) return `$${value.toFixed(2)}`;
  if (abs >= 0.01) return `$${value.toFixed(3)}`;
  if (abs >= 0.0001) return `$${value.toFixed(5)}`;
  return `$${value.toExponential(1)}`;
}
