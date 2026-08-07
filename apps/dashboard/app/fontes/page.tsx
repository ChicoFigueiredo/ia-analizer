"use client";

import { useQuery } from "@tanstack/react-query";

import { useFilters } from "@/app/providers";
import { Card, Empty, Mono, Scroll, Tag } from "@/components/ui";
import { api, keys } from "@/lib/api";
import type { FonteSaude } from "@/lib/types";

const TH = "px-3 py-2 text-left text-xs font-semibold text-[var(--text-muted)] whitespace-nowrap";
const TD = "px-3 py-2 border-t border-[var(--border)] align-top";

const ESTADOS: Record<string, { rotulo: string; icone: string; cor: string }> = {
  ok: { rotulo: "em dia", icone: "✓", cor: "var(--status-good)" },
  stale: { rotulo: "velho", icone: "◐", cor: "var(--status-warning)" },
  com_erro: { rotulo: "com erro", icone: "✕", cor: "var(--status-critical)" },
  needs_auth: { rotulo: "precisa de chave", icone: "🔒", cor: "var(--status-warning)" },
  sem_coletor: { rotulo: "sem coletor", icone: "○", cor: "var(--text-muted)" },
  nunca_coletada: { rotulo: "nunca coletada", icone: "○", cor: "var(--text-muted)" },
};

function idade(segundos: number | null): string {
  if (segundos === null) return "—";
  const horas = segundos / 3600;
  if (horas < 1) return `${Math.round(segundos / 60)} min`;
  if (horas < 48) return `${Math.round(horas)} h`;
  return `${Math.round(horas / 24)} dias`;
}

function Linha({ fonte }: { fonte: FonteSaude }) {
  const estado = ESTADOS[fonte.estado] ?? {
    rotulo: fonte.estado,
    icone: "·",
    cor: "var(--text-primary)",
  };
  return (
    <tr>
      <td className={TD}>
        <div className="font-medium">{fonte.nome}</div>
        <Mono>{fonte.slug}</Mono>
      </td>
      <td className={TD}>
        <span className="inline-flex items-center gap-1 text-sm" style={{ color: estado.cor }}>
          <span aria-hidden>{estado.icone}</span>
          {estado.rotulo}
        </span>
      </td>
      <td className={`${TD} text-xs`}>{fonte.traz ?? "—"}</td>
      <td className={TD}>
        <Tag>{fonte.acesso ?? "—"}</Tag>
      </td>
      <td className={`${TD} text-xs`}>
        {fonte.exige_auth ? (
          <>
            <Mono>{fonte.auth_env_var}</Mono>
            <div style={{ color: fonte.auth_configurada ? "var(--status-good)" : undefined }}>
              {fonte.auth_configurada ? "configurada" : "não configurada"}
            </div>
          </>
        ) : (
          "não precisa"
        )}
      </td>
      <td className={`${TD} tnum text-right text-xs`}>
        {fonte.ultimo_sucesso ? (
          <>
            <div>{fonte.ultimo_sucesso.slice(0, 19)}</div>
            <div className="text-[var(--text-muted)]">há {idade(fonte.idade_segundos)}</div>
          </>
        ) : (
          "nunca"
        )}
      </td>
      <td className={`${TD} text-xs`}>
        {fonte.ultimo_erro ? (
          <span style={{ color: "var(--status-critical)" }}>{fonte.ultimo_erro.slice(0, 120)}</span>
        ) : (
          "—"
        )}
      </td>
      <td className={`${TD} text-xs`}>
        {fonte.atribuicao_obrigatoria ? (
          <>
            <div>{fonte.attribution_text ?? "obrigatória"}</div>
            {fonte.terms_url ? (
              <a href={fonte.terms_url} target="_blank" rel="noreferrer" className="underline">
                termos
              </a>
            ) : null}
          </>
        ) : (
          "—"
        )}
      </td>
    </tr>
  );
}

export default function FontesPage() {
  const { apiOffline } = useFilters();
  const fontes = useQuery({ queryKey: keys.fontes, queryFn: () => api.fontes() });

  if (apiOffline) return null;
  const linhas = fontes.data?.sources ?? [];
  const faltando = linhas.filter(
    (f) => f.estado === "needs_auth" || f.estado === "sem_coletor",
  );

  return (
    <div className="grid gap-6">
      <Card
        title="Fontes"
        subtitle={
          <>
            Toda fonte conhecida aparece aqui, inclusive as que ainda não dá para coletar. Uma
            lista que esconde o que falta parece completa — e não é.
          </>
        }
      >
        {linhas.length === 0 ? (
          <Empty>Nenhuma fonte registrada.</Empty>
        ) : (
          <Scroll>
            <table className="w-full text-sm">
              <thead>
                <tr>
                  <th className={TH}>fonte</th>
                  <th className={TH}>estado</th>
                  <th className={TH}>o que traz</th>
                  <th className={TH}>acesso</th>
                  <th className={TH}>credencial</th>
                  <th className={`${TH} text-right`}>último sucesso</th>
                  <th className={TH}>último erro</th>
                  <th className={TH}>atribuição</th>
                </tr>
              </thead>
              <tbody>
                {linhas.map((f) => (
                  <Linha key={f.slug} fonte={f} />
                ))}
              </tbody>
            </table>
          </Scroll>
        )}
      </Card>

      {faltando.length > 0 ? (
        <Card
          title="O que falta para cobrir todas as fontes"
          subtitle="Nenhuma destas é coletada hoje. O motivo fica explícito para que a ausência não passe por cobertura."
        >
          <ul className="grid gap-2 text-sm">
            {faltando.map((f) => (
              <li key={f.slug} className="flex flex-wrap items-baseline gap-2">
                <Mono>{f.slug}</Mono>
                <span className="text-[var(--text-secondary)]">
                  {f.estado === "needs_auth" ? (
                    <>
                      exige a variável <Mono>{f.auth_env_var}</Mono> no <Mono>.env</Mono>
                    </>
                  ) : (
                    "coletor ainda não implementado"
                  )}
                </span>
                {f.terms_url ? (
                  <a
                    href={f.terms_url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-xs underline"
                  >
                    documentação
                  </a>
                ) : null}
              </li>
            ))}
          </ul>
          <p className="mt-4 text-xs text-[var(--text-muted)]">
            O painel nunca recebe o valor de uma credencial — só o nome da variável e se ela
            existe.
          </p>
        </Card>
      ) : null}
    </div>
  );
}
