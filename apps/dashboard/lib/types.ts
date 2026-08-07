export type MetricSummary = {
  metric_key: string;
  measurer_type: string;
  higher_is_better: boolean;
  /** Campo de telemetria de origem (cost_usd, latency_ms...), quando houver. */
  unit: string | null;
  n: number;
  mean: number | null;
  stdev: number | null;
  repeat_stdev: number | null;
  scale_min: number | null;
  scale_max: number | null;
  normalized: number | null;
  errors: number;
  pass_rate: number | null;
};

export type LeaderboardEntry = {
  label: string;
  model_slug: string;
  config_hash: string;
  execution_configuration_id: number;
  attempts_ok: number;
  attempts_error: number;
  cost_usd_total: number;
  cost_usd_mean: number | null;
  latency_ms_mean: number | null;
  ttft_ms_mean: number | null;
  metrics: Record<string, MetricSummary>;
  composite: number | null;
  coverage: number | null;
  missing_metrics: string[];
  pareto: boolean;
  cost_per_success: number | null;
};

export type Leaderboard = {
  run_id: number;
  suite: string;
  suite_version: number;
  profile: string | null;
  profile_version: number | null;
  batches_used: Record<string, number>;
  warnings: string[];
  entries: LeaderboardEntry[];
};

export type RunSummary = {
  id: number;
  suite: string;
  suite_version: number;
  suite_sha256: string;
  status: string;
  repeats: number;
  attempts_total: number;
  attempts_ok: number;
  cost_usd: number;
  estimated_cost_usd: number | null;
  pending_review: number;
  created_at: string;
  notes: string | null;
};

export type Profile = {
  slug: string;
  name: string;
  version: number;
  weights: Record<string, number>;
  path: string;
};

export type Health = {
  version: string;
  db: string;
  judge_model: string;
  agent_key_configured: boolean;
  warnings: string[];
};

export type AttemptRow = {
  id: number;
  target: string;
  model_requested: string;
  model_served: string | null;
  provider: string | null;
  case: string;
  tags: string[];
  repeat: number;
  status: string;
  cost_usd: number | null;
  latency_ms: number | null;
  ttft_ms: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  reasoning_tokens: number | null;
  error_type: string | null;
};

export type AttemptMeasurement = {
  metric: string;
  type: string;
  ref: string;
  value: number | null;
  passed: boolean | null;
  justification: string | null;
  evidence: Record<string, unknown>;
  error: string | null;
  batch: number;
  batch_kind: string | null;
  methodology_sha256: string | null;
};

export type AttemptDetail = {
  id: number;
  run_id: number;
  target: string;
  config_hash: string;
  config: Record<string, unknown> & { model?: string };
  case: string;
  case_payload: {
    prompt?: string;
    messages?: { role: string; content: string }[];
    tags?: string[];
  };
  system_prompt: string | null;
  response_text: string | null;
  reasoning_text: string | null;
  response_sha256: string | null;
  artifact_path: string | null;
  request_id: string | null;
  model_served: string | null;
  provider: string | null;
  telemetry: {
    cost_usd: number | null;
    latency_ms: number | null;
    ttft_ms: number | null;
    input_tokens: number | null;
    output_tokens: number | null;
    reasoning_tokens: number | null;
    retries: number;
    finish_reason: string | null;
  };
  measurements: AttemptMeasurement[];
};

export type ReviewTask = {
  task_id: number;
  metric: string;
  case: string;
  case_payload: { prompt?: string; messages?: { role: string; content: string }[] };
  response_text: string | null;
  rubric: string | null;
  scale: { min: number; max: number } | null;
};

export type SourceRow = {
  slug: string;
  name: string;
  brings: string;
  access: string;
  base_url: string | null;
  terms_url: string | null;
  attribution_required: boolean;
  attribution_text: string | null;
  last_fetched_at: string | null;
  last_sha256: string | null;
  last_artifact_path: string | null;
  last_source_url: string | null;
};

export type SourcesResponse = {
  sources: SourceRow[];
  needs_credentials: { slug: string; note: string }[];
};

export type CatalogModel = {
  source: string;
  slug: string;
  name: string | null;
  context_length: number | null;
  price_prompt_usd: number | null;
  price_completion_usd: number | null;
  pricing: Record<string, unknown> & { unit?: string; min?: number; max?: number };
  modalities: { input?: string[] | null; output?: string[] | null; provider?: string | null };
  supported_parameters: string[];
  observed_at: string;
  /** Decisão da política de catálogo — e quem a tomou. */
  incluido: boolean;
  motivo: string;
  origem: "politica" | "marcacao" | "padrao";
  marcacao: "fixado" | "oculto" | null;
};

export type CatalogPolicyInfo = {
  existe: boolean;
  erro: string | null;
  version: number | null;
  descricao: string | null;
  sha256: string | null;
  regras_incluir: number;
  regras_excluir: number;
  monitorados: string[];
  caminho: string;
};

export type CatalogResponse = {
  total: number;
  incluidos: number;
  policy: CatalogPolicyInfo;
  sources: { source: string; models: number; observed_at: string }[];
  models: CatalogModel[];
};

export type MatrixCell = { target: string; case: string; value: number; n: number };

export type MatrixResponse = {
  run_id: number;
  metric: string | null;
  metrics_available: string[];
  scale_min: number | null;
  scale_max: number | null;
  higher_is_better: boolean;
  targets: string[];
  cases: string[];
  cells: MatrixCell[];
};

export type CompareModel = CatalogModel & { motivo: string; incluido: boolean };

export type CompareResponse = {
  models: CompareModel[];
  external: {
    slug: string;
    benchmark: string;
    benchmark_name: string;
    version: string;
    metric: string;
    value: number;
    reasoning_effort: string | null;
    cost_usd_mean: number | null;
    source_model_ref: string;
  }[];
  own: {
    slug: string;
    run_id: number;
    suite: string;
    suite_version: number;
    target: string;
    config_hash: string;
  }[];
};

export type PriceChangeRow = {
  model_slug: string;
  source: string;
  field: string;
  old_value: number | null;
  new_value: number | null;
  pct: number | null;
  old_observed_at: string;
  new_observed_at: string;
};

export type BenchmarkRow = {
  slug: string;
  name: string;
  category: string | null;
  modality: string | null;
  official_url: string | null;
  description: string | null;
  source: string;
  observations: number;
  latest_version: string | null;
  generated_at: string | null;
};

export type BenchmarkObservationRow = {
  source_model_ref: string;
  config_label: string | null;
  harness: string | null;
  reasoning_effort: string | null;
  value: number;
  unit: string | null;
  ci_low: number | null;
  ci_high: number | null;
  sample_count: number | null;
  task_count: number | null;
  runs: number | null;
  cost_usd_mean: number | null;
  cost_usd_median: number | null;
  output_tokens_mean: number | null;
  duration_seconds_mean: number | null;
  agent_steps_mean: number | null;
  /** Sugestão por nome normalizado — não é identidade resolvida. */
  catalog_match: string | null;
  artifact_sha256: string;
  artifact_path: string;
  source_url: string;
};

export type BenchmarkDetail = {
  slug: string;
  name: string;
  category: string | null;
  official_url: string | null;
  source: string;
  attribution_text: string | null;
  version: string;
  generated_at: string | null;
  task_count: number | null;
  methodology: string | null;
  unit_note: string | null;
  metric: string;
  metrics_available: string[];
  observations: BenchmarkObservationRow[];
};

// ------------------------------------------------------------- identidade

export type ModeloResumo = {
  id: number;
  canonical_key: string;
  display_name: string;
  creator: string;
  family: string;
  release: string;
  context_length: number | null;
  open_weight: boolean | null;
  license: string | null;
  aliases: number;
  fontes: string[];
  price_prompt_usd: number | null;
  price_completion_usd: number | null;
  observed_at: string | null;
};

export type ModelosResponse = {
  total: number;
  fila: Record<string, number>;
  models: ModeloResumo[];
};

export type AliasRow = {
  id: number;
  fonte: string;
  alias: string;
  normalizado: string;
  temporal: boolean;
  confianca: number | null;
  metodo: string | null;
  revisao: string;
  revisado_por: string | null;
  revisado_em: string | null;
  /** Esforço, harness, quantização, tier: o que o nome carregava e não é identidade. */
  fora_da_identidade: Record<string, string>;
  id_da_fonte: string | null;
};

export type PerfilModelo = {
  id: number;
  canonical_key: string;
  display_name: string;
  creator: string;
  creator_nome: string;
  family: string;
  family_nome: string;
  release: string;
  release_date: string | null;
  version_label: string | null;
  open_weight: boolean | null;
  license: string | null;
  parameter_count: number | null;
  active_parameter_count: number | null;
  context_length: number | null;
  deprecated_at: string | null;
  criado_por: string;
  criado_em: string;
  aliases: AliasRow[];
  endpoints: EndpointRow[];
  repositorios: RepoRow[];
  catalogo: {
    fonte: string;
    slug: string;
    nome: string | null;
    contexto: number | null;
    entrada_usd: number | null;
    saida_usd: number | null;
    modalidades: { input?: string[] | null; output?: string[] | null };
    observado_em: string;
    artefato: string | null;
  }[];
  externos: {
    benchmark: string;
    benchmark_nome: string;
    versao: string;
    metrica: string;
    valor: number;
    unidade: string | null;
    esforco: string | null;
    harness: string | null;
    custo_medio: number | null;
    nome_na_fonte: string;
    artefato_sha256: string;
    url: string;
  }[];
  proprios: {
    run_id: number;
    suite: string;
    suite_version: number;
    alvo: string;
    config_hash: string;
    modelo_pedido: string;
  }[];
};

export type EndpointRow = {
  id: number;
  provider: string;
  provider_slug: string;
  endpoint_id: string;
  modelo_no_gateway: string;
  /** O modelo que o provider declara servir — às vezes datado. É evidência de identidade. */
  serve: string | null;
  regiao: string | null;
  quantizacao: string | null;
  service_tier: string | null;
  contexto: number | null;
  max_saida: number | null;
  status: number | null;
  cache_implicito: boolean | null;
  parametros: string[];
  preco: Record<string, unknown>;
  entrada_usd: number | null;
  saida_usd: number | null;
  cache_leitura_usd: number | null;
  cache_escrita_usd: number | null;
  uptime_30m: number | null;
  uptime_1d: number | null;
  latencia_ms: number | null;
  throughput_tps: number | null;
  observado_em: string;
};

export type RepoRow = {
  repo_id: string;
  /** Commit SHA. Nunca `main`: `main` de hoje não é o `main` de ontem. */
  revision: string;
  autor: string | null;
  licenca: string | null;
  parametros: number | null;
  downloads: number | null;
  likes: number | null;
  pipeline: string | null;
  biblioteca: string | null;
  idiomas: string[];
  base_model: string[];
  base_model_relation: string | null;
  gated: boolean | null;
  atualizado_em: string | null;
  observado_em: string;
};

export type CandidatoIdentidade = {
  id: number;
  release_id: number | null;
  chave: string | null;
  confianca: number;
  metodo: string;
  justificativa: string | null;
  evidencia: Record<string, unknown>;
  proposto_por: string;
};

export type ItemDaFila = {
  alias_id: number;
  fonte: string;
  alias: string;
  normalizado: string;
  temporal: boolean;
  confianca: number | null;
  metodo: string | null;
  motivo: string | null;
  fora_da_identidade: Record<string, string>;
  candidatos: CandidatoIdentidade[];
};

export type FilaIdentidade = {
  contagem: Record<string, number>;
  itens: ItemDaFila[];
};

// ------------------------------------------------------------ fotografias

export type SnapshotResumo = {
  id: number;
  status: "queued" | "running" | "partial" | "completed" | "failed" | "cancelled" | "published";
  iniciado_por: string;
  coletor: string | null;
  started_at: string;
  finished_at: string | null;
  published_at: string | null;
  fontes_total: number;
  fontes_ok: number;
  fontes_falharam: number;
  fontes_puladas: number;
  mudancas: number;
  notas: string | null;
};

export type SnapshotFonte = {
  fonte: string;
  status: string;
  started_at: string | null;
  finished_at: string | null;
  registros: number;
  inseridos: number;
  mudou: boolean;
  erro: string | null;
  avisos: string[];
};

export type SnapshotDetalhe = SnapshotResumo & {
  fontes: SnapshotFonte[];
  artefatos: number;
  mudancas_por_severidade: Record<string, number>;
  mudancas_por_tipo: Record<string, number>;
};

export type SnapshotsResponse = {
  em_andamento: boolean;
  snapshots: SnapshotResumo[];
};

export type Mudanca = {
  id: number;
  tipo: string;
  chave: string;
  fonte: string | null;
  campo: string | null;
  mudanca: "adicionado" | "removido" | "alterado";
  severidade: "alta" | "media" | "info";
  antes: unknown;
  depois: unknown;
  pct: number | null;
  snapshot_de: number | null;
};

export type FonteSaude = SourceRow & {
  nome: string;
  traz: string | null;
  estado: "ok" | "stale" | "com_erro" | "needs_auth" | "sem_coletor" | "nunca_coletada";
  habilitada: boolean;
  acesso: string | null;
  exige_auth: boolean;
  /** O NOME da variável de ambiente. O valor nunca sai do backend. */
  auth_env_var: string | null;
  auth_configurada: boolean | null;
  cadencia_segundos: number | null;
  stale_apos_segundos: number | null;
  idade_segundos: number | null;
  ultima_tentativa: string | null;
  ultimo_sucesso: string | null;
  ultimo_erro: string | null;
  retry_after: string | null;
  rate_limit: string | null;
  licenca: string | null;
  atribuicao_obrigatoria: boolean;
  atribuicao: string | null;
  termos_url: string | null;
};

export type FontesResponse = {
  sources: FonteSaude[];
  needs_credentials: { slug: string; note: string }[];
};

// ------------------------------------------------------------------ preços

export type ComponenteDePreco = {
  tipo: string;
  unidade: string;
  valor: number;
  moeda: string;
  condicoes: Record<string, unknown>;
};

export type LeituraDePreco = {
  id: number;
  fonte: string | null;
  modelo_na_fonte: string;
  escopo: string;
  provider: string | null;
  endpoint: string | null;
  observado_em: string;
  componentes: ComponenteDePreco[];
};

export type PrecosResponse = {
  atual: LeituraDePreco[];
  historico: {
    observado_em: string;
    fonte: string | null;
    valor: number;
    unidade: string;
    endpoint_id: number | null;
  }[];
};

export type PerfilDeCenario = {
  slug: string;
  nome: string;
  requisicoes_mes: number;
  tokens_entrada: number;
  tokens_saida: number;
  tokens_raciocinio: number;
  fracao_cache_leitura: number;
  imagens_mes: number;
  segundos_video_mes: number;
  minutos_audio_mes: number;
  caracteres_tts_mes: number;
};

export type CustoDeCenario = {
  release_id: number;
  modelo: string;
  chave: string;
  sem_preco: boolean;
  motivo?: string;
  total_usd?: number;
  por_componente?: Record<string, number>;
  /** O que a fonte não publica. Nunca vira zero. */
  faltando?: string[];
  cobertura?: number;
  completo?: boolean;
  fonte?: string | null;
  observado_em?: string;
};

export type CenarioResponse = {
  cenario: string;
  perfil: string | null;
  modelos: CustoDeCenario[];
};

// ------------------------------------------------------- comparador 2–20

export type ModeloComparado = {
  release_id: number;
  chave: string;
  nome: string;
  creator: string;
  contexto: number | null;
  open_weight: boolean | null;
  licenca: string | null;
  parametros: number | null;
  aliases: number;
  fontes: string[];
  componentes: Record<string, ComponenteDePreco>;
  providers: string[];
  endpoints: number;
  quantizacoes: string[];
  externos: PerfilModelo["externos"];
  proprios: PerfilModelo["proprios"];
  repositorios: string[];
  cenarios: Record<string, { total_usd: number; cobertura: number; completo: boolean }>;
};

export type ComparacaoResponse = {
  modelos: ModeloComparado[];
  /** Componentes publicados para TODOS — o modo "só campos comuns". */
  componentes_comuns: string[];
  componentes_todos: string[];
  avisos: string[];
};

// --------------------------------------------------------------------- home

export type HomeResponse = {
  snapshot: SnapshotResumo | null;
  fontes: {
    total: number;
    por_estado: Record<string, number>;
    velhas_ou_com_erro: { slug: string; estado: string; ultimo_erro: string | null }[];
    sem_credencial: { slug: string; variavel: string | null }[];
  };
  catalogo: {
    modelos_canonicos: number;
    fotografias_de_catalogo: number;
    endpoints: number;
    aliases: number;
  };
  mudancas: {
    tipo: string;
    chave: string;
    campo: string | null;
    mudanca: string;
    severidade: string;
    antes: unknown;
    depois: unknown;
    pct: number | null;
  }[];
  filas: { identidade: number; revisao_humana: number };
  execucoes: { id: number; suite: string; status: string; criada_em: string }[];
  gasto_total_usd: number;
};

// ------------------------------------------------------------ leaderboards

export type LeaderboardResumo = {
  slug: string;
  nome: string;
  versao: number;
  categoria: string;
  descricao: string | null;
  origem: "externo" | "catalogo" | "suite";
  maior_e_melhor: boolean;
  unidade: string | null;
};

export type LinhaDeLeaderboard = {
  posicao: number;
  release_id: number | null;
  chave: string | null;
  nome: string;
  configuracao: string | null;
  valor: number;
  unidade: string | null;
  custo: number | null;
  custo_unidade: string | null;
  pareto: boolean;
  /** Grandezas numéricas desta linha — chave ausente = a fonte não publica. */
  eixos: Record<string, number | null>;
  ic_low: number | null;
  ic_high: number | null;
  /** De onde veio o número: fonte, artefato, snapshot ou config_hash. */
  procedencia: Record<string, unknown>;
  detalhe: Record<string, unknown>;
};

export type LeaderboardDetalhe = LeaderboardResumo & {
  custo_unidade: string | null;
  atribuicao: string | null;
  avisos: string[];
  fora: number;
  /** Eixos com dado em pelo menos uma linha. */
  eixos: string[];
  linhas: LinhaDeLeaderboard[];
};
