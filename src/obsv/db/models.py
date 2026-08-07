"""Modelo de dados do motor de benchmarks.

A separacao que carrega o design todo:

  attempt      = o que aconteceu (resposta + telemetria). Custa dinheiro.
  measurement  = o que aquilo vale (nota de uma metrica). Nao custa nada
                 com o modelo candidato, e pode ser refeito quantas vezes
                 voce quiser sem re-executar.
"""

from __future__ import annotations

from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------- autoria


class SuiteVersion(Base):
    """Versao imutavel de uma suite.

    `spec_sha256` cobre suite.yaml + todos os casos + rubricas + system prompts.
    Mudou qualquer um deles, mudou a metodologia.
    """

    __tablename__ = "suite_version"

    id: Mapped[int] = mapped_column(primary_key=True)
    suite_slug: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    spec_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    spec_path: Mapped[str] = mapped_column(Text, nullable=False)
    file_manifest_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    defaults_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)

    cases: Mapped[list[CaseVersion]] = relationship(back_populates="suite_version")
    metrics: Mapped[list[MetricDef]] = relationship(back_populates="suite_version")

    __table_args__ = (
        UniqueConstraint("suite_slug", "version", name="uq_suite_version"),
        UniqueConstraint("suite_slug", "spec_sha256", name="uq_suite_sha"),
    )


class CaseVersion(Base):
    __tablename__ = "case_version"

    id: Mapped[int] = mapped_column(primary_key=True)
    suite_version_id: Mapped[int] = mapped_column(
        ForeignKey("suite_version.id", ondelete="CASCADE"), nullable=False
    )
    case_key: Mapped[str] = mapped_column(String(200), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    tags_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    source_path: Mapped[str | None] = mapped_column(Text)

    suite_version: Mapped[SuiteVersion] = relationship(back_populates="cases")

    __table_args__ = (UniqueConstraint("suite_version_id", "case_key", name="uq_case_key"),)


class MetricDef(Base):
    __tablename__ = "metric_def"

    id: Mapped[int] = mapped_column(primary_key=True)
    suite_version_id: Mapped[int] = mapped_column(
        ForeignKey("suite_version.id", ondelete="CASCADE"), nullable=False
    )
    metric_key: Mapped[str] = mapped_column(String(120), nullable=False)
    metric_type: Mapped[str] = mapped_column(String(40), nullable=False)
    label: Mapped[str | None] = mapped_column(String(240))
    higher_is_better: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    scale_min: Mapped[float | None] = mapped_column(Float)
    scale_max: Mapped[float | None] = mapped_column(Float)
    spec_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    methodology_sha256: Mapped[str] = mapped_column(String(64), nullable=False)

    suite_version: Mapped[SuiteVersion] = relationship(back_populates="metrics")

    __table_args__ = (UniqueConstraint("suite_version_id", "metric_key", name="uq_metric_key"),)


# ------------------------------------------------------------ configuracao


class ExecutionConfiguration(Base):
    """O alvo de uma avaliacao.

    Nao e "o modelo": e modelo + roteamento + sampling + reasoning + limites +
    system prompt. `claude-opus-5 high` e `claude-opus-5 max` sao duas linhas
    diferentes aqui, e por isso viram dois pontos diferentes no grafico.
    """

    __tablename__ = "execution_configuration"

    id: Mapped[int] = mapped_column(primary_key=True)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    model_slug: Mapped[str] = mapped_column(String(200), nullable=False)
    adapter: Mapped[str] = mapped_column(String(60), nullable=False, default="openrouter")
    adapter_version: Mapped[str] = mapped_column(String(40), nullable=False)
    modality: Mapped[str] = mapped_column(String(40), nullable=False, default="text")
    system_prompt_sha256: Mapped[str | None] = mapped_column(String(64))
    # Guardado fora do hash de proposito: o hash usa o sha256, o texto fica aqui
    # so para que a execucao seja reproduzivel sem depender do arquivo original.
    system_prompt_text: Mapped[str | None] = mapped_column(Text)
    config_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)

    # Nulos enquanto identidade e endpoint nao foram resolvidos. As telas
    # continuam funcionando por `model_slug`; isto e enriquecimento, nao
    # substituicao.
    model_release_id: Mapped[int | None] = mapped_column(ForeignKey("model_release.id"))
    provider_endpoint_id: Mapped[int | None] = mapped_column(ForeignKey("provider_endpoint.id"))


# ---------------------------------------------------------------- execucao


class Run(Base):
    __tablename__ = "run"

    id: Mapped[int] = mapped_column(primary_key=True)
    suite_version_id: Mapped[int] = mapped_column(ForeignKey("suite_version.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="planned")
    repeats: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    budget_usd: Mapped[float | None] = mapped_column(Float)
    estimated_cost_usd: Mapped[float | None] = mapped_column(Float)
    runner_version: Mapped[str] = mapped_column(String(60), nullable=False)
    initiated_by: Mapped[str] = mapped_column(String(120), nullable=False, default="cli")
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    started_at: Mapped[str | None] = mapped_column(String(40))
    finished_at: Mapped[str | None] = mapped_column(String(40))

    suite_version: Mapped[SuiteVersion] = relationship()
    targets: Mapped[list[RunTarget]] = relationship(back_populates="run")


class RunTarget(Base):
    __tablename__ = "run_target"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("run.id", ondelete="CASCADE"), nullable=False)
    execution_configuration_id: Mapped[int] = mapped_column(
        ForeignKey("execution_configuration.id"), nullable=False
    )

    run: Mapped[Run] = relationship(back_populates="targets")
    execution_configuration: Mapped[ExecutionConfiguration] = relationship()

    __table_args__ = (
        UniqueConstraint("run_id", "execution_configuration_id", name="uq_run_target"),
    )


class Attempt(Base):
    """Uma execucao concreta.

    O UNIQUE abaixo e o mecanismo de retomada: `obsv run` so executa attempts
    com status 'pending', entao repetir o comando nunca duplica gasto.
    """

    __tablename__ = "attempt"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("run.id", ondelete="CASCADE"), nullable=False)
    case_version_id: Mapped[int] = mapped_column(ForeignKey("case_version.id"), nullable=False)
    execution_configuration_id: Mapped[int] = mapped_column(
        ForeignKey("execution_configuration.id"), nullable=False
    )
    repeat_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")

    started_at: Mapped[str | None] = mapped_column(String(40))
    finished_at: Mapped[str | None] = mapped_column(String(40))

    # identidade do que REALMENTE serviu a requisicao
    request_id: Mapped[str | None] = mapped_column(String(120))
    served_model: Mapped[str | None] = mapped_column(String(200))
    provider_name: Mapped[str | None] = mapped_column(String(120))
    finish_reason: Mapped[str | None] = mapped_column(String(60))

    # telemetria
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    reasoning_tokens: Mapped[int | None] = mapped_column(Integer)
    cache_read_tokens: Mapped[int | None] = mapped_column(Integer)
    cache_write_tokens: Mapped[int | None] = mapped_column(Integer)
    cost_usd: Mapped[float | None] = mapped_column(Float)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    ttft_ms: Mapped[float | None] = mapped_column(Float)
    retries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # resultado
    response_text: Mapped[str | None] = mapped_column(Text)
    reasoning_text: Mapped[str | None] = mapped_column(Text)
    response_sha256: Mapped[str | None] = mapped_column(String(64))
    artifact_path: Mapped[str | None] = mapped_column(Text)
    error_type: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)

    provider_endpoint_id: Mapped[int | None] = mapped_column(ForeignKey("provider_endpoint.id"))

    case_version: Mapped[CaseVersion] = relationship()
    execution_configuration: Mapped[ExecutionConfiguration] = relationship()

    __table_args__ = (
        UniqueConstraint(
            "run_id",
            "case_version_id",
            "execution_configuration_id",
            "repeat_index",
            name="uq_attempt_cell",
        ),
        Index("ix_attempt_run_status", "run_id", "status"),
    )


# ----------------------------------------------------------------- medicao


class MeasurementBatch(Base):
    """Uma passada de medicao sobre os attempts de uma run.

    Trocar a rubrica gera um batch novo. Os dois coexistem, entao comparar
    rubrica velha x nova e uma query - e nenhum modelo candidato foi chamado
    de novo.
    """

    __tablename__ = "measurement_batch"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("run.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    methodology_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    config_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (Index("ix_batch_run_kind", "run_id", "kind"),)


class Measurement(Base):
    __tablename__ = "measurement"

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(
        ForeignKey("measurement_batch.id", ondelete="CASCADE"), nullable=False
    )
    attempt_id: Mapped[int] = mapped_column(
        ForeignKey("attempt.id", ondelete="CASCADE"), nullable=False
    )
    metric_key: Mapped[str] = mapped_column(String(120), nullable=False)
    measurer_type: Mapped[str] = mapped_column(String(40), nullable=False)
    measurer_ref: Mapped[str] = mapped_column(String(200), nullable=False)

    value_raw: Mapped[float | None] = mapped_column(Float)
    value_text: Mapped[str | None] = mapped_column(Text)
    passed: Mapped[bool | None] = mapped_column(Boolean)
    scale_min: Mapped[float | None] = mapped_column(Float)
    scale_max: Mapped[float | None] = mapped_column(Float)
    higher_is_better: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    justification: Mapped[str | None] = mapped_column(Text)
    evidence_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    cost_usd: Mapped[float | None] = mapped_column(Float)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)

    attempt: Mapped[Attempt] = relationship()

    __table_args__ = (
        UniqueConstraint(
            "batch_id", "attempt_id", "metric_key", "measurer_ref", name="uq_measurement_cell"
        ),
        Index("ix_measurement_attempt", "attempt_id", "metric_key"),
    )


class HumanReviewTask(Base):
    __tablename__ = "human_review_task"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("run.id", ondelete="CASCADE"), nullable=False)
    attempt_id: Mapped[int] = mapped_column(
        ForeignKey("attempt.id", ondelete="CASCADE"), nullable=False
    )
    metric_key: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    reviewer: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    completed_at: Mapped[str | None] = mapped_column(String(40))

    attempt: Mapped[Attempt] = relationship()

    __table_args__ = (
        UniqueConstraint("attempt_id", "metric_key", name="uq_review_task"),
        Index("ix_review_run_status", "run_id", "status"),
    )


# ---------------------------------------------------------------- pontuacao


class ScoreProfileVersion(Base):
    """Pesos versionados. Trocar peso nunca reescreve historico: cria versao."""

    __tablename__ = "score_profile_version"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_slug: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    weights_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    spec_path: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (
        UniqueConstraint("profile_slug", "version", name="uq_profile_version"),
        UniqueConstraint("profile_slug", "sha256", name="uq_profile_sha"),
    )


# ----------------------------------------------------------------- catalogo


class CatalogModelSnapshot(Base):
    """Fotografia minima do catalogo do gateway.

    Serve para estimar custo ANTES de rodar e para saber contexto/modalidade.
    O custo real de cada attempt vem da telemetria, nao daqui.
    """

    __tablename__ = "catalog_model_snapshot"

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(60), nullable=False, default="openrouter")
    model_slug: Mapped[str] = mapped_column(String(200), nullable=False)
    name: Mapped[str | None] = mapped_column(String(300))
    context_length: Mapped[int | None] = mapped_column(Integer)
    price_prompt_usd: Mapped[float | None] = mapped_column(Float)
    price_completion_usd: Mapped[float | None] = mapped_column(Float)
    pricing_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    modalities_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    supported_parameters_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    observed_at: Mapped[str] = mapped_column(String(40), nullable=False)
    artifact_path: Mapped[str | None] = mapped_column(Text)

    model_release_id: Mapped[int | None] = mapped_column(ForeignKey("model_release.id"))
    source_entity_id: Mapped[int | None] = mapped_column(ForeignKey("source_entity.id"))

    # Bitemporalidade: `observed_at` e quando o observatorio viu; `valid_from` /
    # `valid_to` e desde quando o valor vale; `snapshot_id` e em qual fotografia
    # ele apareceu. Sao tres perguntas diferentes.
    snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("snapshot_run.id"))
    valid_from: Mapped[str | None] = mapped_column(String(40))
    valid_to: Mapped[str | None] = mapped_column(String(40))

    __table_args__ = (
        UniqueConstraint("source", "model_slug", "observed_at", name="uq_catalog_obs"),
        Index("ix_catalog_slug_time", "model_slug", "observed_at"),
    )


# ------------------------------------------------------- fontes externas


class ExternalSource(Base):
    """Uma fonte publica de dados.

    Guardar termos e atribuicao junto do dado nao e burocracia: varias fontes
    exigem credito visivel, e sem isso o painel viraria uso indevido.
    """

    __tablename__ = "external_source"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    base_url: Mapped[str | None] = mapped_column(Text)
    terms_url: Mapped[str | None] = mapped_column(Text)
    attribution_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    attribution_text: Mapped[str | None] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[str | None] = mapped_column(Text)

    # Como se coleta, e com qual credencial. Uma fonte sem chave aparece como
    # NEEDS_AUTH em vez de sumir da lista - ausencia silenciosa e o que faz
    # alguem achar que o observatorio ja cobre tudo.
    access_method: Mapped[str | None] = mapped_column(String(40))
    requires_auth: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    auth_env_var: Mapped[str | None] = mapped_column(String(80))
    license: Mapped[str | None] = mapped_column(String(120))
    rate_limit_note: Mapped[str | None] = mapped_column(Text)

    # Saude: uma fonte que falhou nao pode apagar o que ela ja trouxe, mas
    # tambem nao pode fingir que o dado e de agora.
    cadence_seconds: Mapped[int | None] = mapped_column(Integer)
    stale_after_seconds: Mapped[int | None] = mapped_column(Integer)
    last_attempt_at: Mapped[str | None] = mapped_column(String(40))
    last_success_at: Mapped[str | None] = mapped_column(String(40))
    last_error: Mapped[str | None] = mapped_column(Text)
    retry_after: Mapped[str | None] = mapped_column(String(40))


class SourceArtifact(Base):
    """O payload bruto exatamente como veio, com hash.

    Todo numero vindo de fora aponta para uma destas linhas. Sem isso, "de onde
    veio esse valor?" nao tem resposta.
    """

    __tablename__ = "source_artifact"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("external_source.id"), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    fetched_at: Mapped[str] = mapped_column(String(40), nullable=False)
    published_at: Mapped[str | None] = mapped_column(String(40))
    http_status: Mapped[int | None] = mapped_column(Integer)
    etag: Mapped[str | None] = mapped_column(String(200))
    last_modified: Mapped[str | None] = mapped_column(String(200))
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    mime_type: Mapped[str | None] = mapped_column(String(120))
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    parser_version: Mapped[str | None] = mapped_column(String(60))
    snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("snapshot_run.id"))
    license: Mapped[str | None] = mapped_column(String(120))

    source: Mapped[ExternalSource] = relationship()

    __table_args__ = (
        # Conteudo identico nao vira artefato novo: `collect` e idempotente.
        UniqueConstraint("source_id", "sha256", name="uq_artifact_sha"),
    )


class Benchmark(Base):
    __tablename__ = "benchmark"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("external_source.id"), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    category: Mapped[str | None] = mapped_column(String(80))
    modality: Mapped[str | None] = mapped_column(String(40))
    official_url: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)

    source: Mapped[ExternalSource] = relationship()


class BenchmarkVersion(Base):
    __tablename__ = "benchmark_version"

    id: Mapped[int] = mapped_column(primary_key=True)
    benchmark_id: Mapped[int] = mapped_column(ForeignKey("benchmark.id"), nullable=False)
    version_label: Mapped[str] = mapped_column(String(80), nullable=False)
    methodology: Mapped[str | None] = mapped_column(Text)
    unit_note: Mapped[str | None] = mapped_column(Text)
    task_count: Mapped[int | None] = mapped_column(Integer)
    generated_at: Mapped[str | None] = mapped_column(String(40))

    benchmark: Mapped[Benchmark] = relationship()

    __table_args__ = (
        UniqueConstraint("benchmark_id", "version_label", name="uq_benchmark_version"),
    )


class BenchmarkObservation(Base):
    """Um numero publicado por uma fonte externa.

    `source_model_ref` guarda o identificador da FONTE, sem traducao. Nao existe
    nomenclatura universal entre sites, e reconciliar identidade sem evidencia e
    exatamente como se fabrica comparacao errada. O casamento com o catalogo
    local, quando existe, e sugestao rotulada - nunca verdade.
    """

    __tablename__ = "benchmark_observation"

    id: Mapped[int] = mapped_column(primary_key=True)
    benchmark_version_id: Mapped[int] = mapped_column(
        ForeignKey("benchmark_version.id", ondelete="CASCADE"), nullable=False
    )
    source_artifact_id: Mapped[int] = mapped_column(
        ForeignKey("source_artifact.id"), nullable=False
    )

    source_model_ref: Mapped[str] = mapped_column(String(240), nullable=False)
    normalized_ref: Mapped[str] = mapped_column(String(240), nullable=False)
    config_label: Mapped[str | None] = mapped_column(String(240))
    harness: Mapped[str | None] = mapped_column(String(120))
    reasoning_effort: Mapped[str | None] = mapped_column(String(40))

    metric_name: Mapped[str] = mapped_column(String(80), nullable=False)
    metric_value: Mapped[float] = mapped_column(Float, nullable=False)
    metric_unit: Mapped[str | None] = mapped_column(String(40))
    higher_is_better: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    ci_low: Mapped[float | None] = mapped_column(Float)
    ci_high: Mapped[float | None] = mapped_column(Float)
    ci_method: Mapped[str | None] = mapped_column(Text)
    sample_count: Mapped[int | None] = mapped_column(Integer)
    task_count: Mapped[int | None] = mapped_column(Integer)
    runs: Mapped[int | None] = mapped_column(Integer)

    cost_usd_mean: Mapped[float | None] = mapped_column(Float)
    cost_usd_median: Mapped[float | None] = mapped_column(Float)
    input_tokens_mean: Mapped[float | None] = mapped_column(Float)
    output_tokens_mean: Mapped[float | None] = mapped_column(Float)
    duration_seconds_mean: Mapped[float | None] = mapped_column(Float)
    agent_steps_mean: Mapped[float | None] = mapped_column(Float)

    reported_by: Mapped[str | None] = mapped_column(String(120))
    verification_status: Mapped[str | None] = mapped_column(String(40))
    extra_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    observed_at: Mapped[str] = mapped_column(String(40), nullable=False)

    model_release_id: Mapped[int | None] = mapped_column(ForeignKey("model_release.id"))
    source_entity_id: Mapped[int | None] = mapped_column(ForeignKey("source_entity.id"))
    execution_configuration_id: Mapped[int | None] = mapped_column(
        ForeignKey("execution_configuration.id")
    )
    provider_endpoint_id: Mapped[int | None] = mapped_column(ForeignKey("provider_endpoint.id"))
    snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("snapshot_run.id"))
    source_published_at: Mapped[str | None] = mapped_column(String(40))

    benchmark_version: Mapped[BenchmarkVersion] = relationship()
    artifact: Mapped[SourceArtifact] = relationship()

    __table_args__ = (
        UniqueConstraint(
            "source_artifact_id",
            "config_label",
            "metric_name",
            name="uq_observation_cell",
        ),
        Index("ix_observation_version", "benchmark_version_id", "metric_name"),
        Index("ix_observation_ref", "normalized_ref"),
    )


class ModelCreator(Base):
    """Quem fez o modelo. Anthropic, OpenAI, Google, DeepSeek..."""

    __tablename__ = "model_creator"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    homepage: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)


class ModelFamily(Base):
    """Familia conceitual: Claude Opus, GPT, Gemini, Qwen, Flux."""

    __tablename__ = "model_family"

    id: Mapped[int] = mapped_column(primary_key=True)
    creator_id: Mapped[int] = mapped_column(ForeignKey("model_creator.id"), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)

    creator: Mapped[ModelCreator] = relationship()

    __table_args__ = (UniqueConstraint("creator_id", "slug", name="uq_family_slug"),)


class ModelRelease(Base):
    """A versao. E ESTA a identidade canonica interna.

    `canonical_key` = creator/family/release. Nunca e derivada de um nome de
    exibicao: so nasce de um identificador estruturado de fonte (o slug
    `autor/modelo` do gateway) ou de uma decisao humana na fila de revisao.
    """

    __tablename__ = "model_release"

    id: Mapped[int] = mapped_column(primary_key=True)
    family_id: Mapped[int] = mapped_column(ForeignKey("model_family.id"), nullable=False)
    canonical_key: Mapped[str] = mapped_column(String(240), nullable=False, unique=True)
    release_slug: Mapped[str] = mapped_column(String(120), nullable=False)
    display_name: Mapped[str] = mapped_column(String(300), nullable=False)
    release_date: Mapped[str | None] = mapped_column(String(40))
    version_label: Mapped[str | None] = mapped_column(String(80))
    immutable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    open_weight: Mapped[bool | None] = mapped_column(Boolean)
    license: Mapped[str | None] = mapped_column(String(120))
    parameter_count: Mapped[int | None] = mapped_column(Integer)
    active_parameter_count: Mapped[int | None] = mapped_column(Integer)
    context_length: Mapped[int | None] = mapped_column(Integer)
    deprecated_at: Mapped[str | None] = mapped_column(String(40))
    created_by: Mapped[str] = mapped_column(String(60), nullable=False, default="backfill")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)

    family: Mapped[ModelFamily] = relationship()

    __table_args__ = (UniqueConstraint("family_id", "release_slug", name="uq_release_slug"),)


class ModelVariant(Base):
    """Variante tecnica de um release: base, instruct, reasoning, quantizada..."""

    __tablename__ = "model_variant"

    id: Mapped[int] = mapped_column(primary_key=True)
    model_release_id: Mapped[int] = mapped_column(
        ForeignKey("model_release.id", ondelete="CASCADE"), nullable=False
    )
    slug: Mapped[str] = mapped_column(String(80), nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (UniqueConstraint("model_release_id", "slug", name="uq_variant_slug"),)


class ModelRelation(Base):
    """Linhagem entre releases: finetune, merge, distilacao, quantizacao.

    Sempre com evidencia: sem artefato, a relacao e palpite - e palpite nao
    entra em tabela canonica.
    """

    __tablename__ = "model_relation"

    id: Mapped[int] = mapped_column(primary_key=True)
    from_release_id: Mapped[int] = mapped_column(ForeignKey("model_release.id"), nullable=False)
    to_release_id: Mapped[int] = mapped_column(ForeignKey("model_release.id"), nullable=False)
    relation_type: Mapped[str] = mapped_column(String(40), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("external_source.id"))
    evidence_artifact_id: Mapped[int | None] = mapped_column(ForeignKey("source_artifact.id"))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "from_release_id", "to_release_id", "relation_type", name="uq_model_relation"
        ),
    )


class SourceEntity(Base):
    """A entidade COMO A FONTE a chama, com o id dela.

    A Artificial Analysis manda usar `model id` e `creator id` como chave
    primaria da fonte porque nome e slug mudam. Guardar isso separado do nosso
    canonico e o que permite reconciliar depois sem perder o original.
    """

    __tablename__ = "source_entity"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("external_source.id"), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False, default="model")
    entity_id: Mapped[str] = mapped_column(String(300), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(300))
    payload_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    first_seen_at: Mapped[str] = mapped_column(String(40), nullable=False)
    last_seen_at: Mapped[str] = mapped_column(String(40), nullable=False)

    source: Mapped[ExternalSource] = relationship()

    __table_args__ = (
        UniqueConstraint("source_id", "entity_type", "entity_id", name="uq_source_entity"),
    )


class ModelAlias(Base):
    """Todo nome que ja foi usado para se referir a um modelo, por fonte.

    `alias_text` guarda o texto EXATO da fonte e nunca e reescrito. O vinculo
    com o release canonico pode ser nulo: enquanto nao houver evidencia, o alias
    existe sozinho e aparece na fila de revisao - o que e melhor do que um
    casamento errado apresentado como verdade.
    """

    __tablename__ = "model_alias"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("external_source.id"), nullable=False)
    source_entity_id: Mapped[int | None] = mapped_column(ForeignKey("source_entity.id"))
    alias_text: Mapped[str] = mapped_column(String(300), nullable=False)
    normalized_alias: Mapped[str] = mapped_column(String(300), nullable=False)

    model_release_id: Mapped[int | None] = mapped_column(ForeignKey("model_release.id"))
    provider_endpoint_id: Mapped[int | None] = mapped_column(Integer)
    execution_configuration_id: Mapped[int | None] = mapped_column(
        ForeignKey("execution_configuration.id")
    )

    # `latest` e alias temporal: aponta para releases diferentes ao longo do
    # tempo e por isso nunca pode virar release canonico.
    is_temporal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    valid_from: Mapped[str | None] = mapped_column(String(40))
    valid_to: Mapped[str | None] = mapped_column(String(40))

    confidence: Mapped[float | None] = mapped_column(Float)
    match_method: Mapped[str | None] = mapped_column(String(60))
    review_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    reviewed_by: Mapped[str | None] = mapped_column(String(120))
    reviewed_at: Mapped[str | None] = mapped_column(String(40))
    evidence_artifact_id: Mapped[int | None] = mapped_column(ForeignKey("source_artifact.id"))

    # O que o texto carregava mas NAO e identidade do modelo: esforco de
    # raciocinio, harness, quantizacao, tier. Fica registrado para virar
    # configuracao/endpoint depois, em vez de sumir.
    hints_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)

    source: Mapped[ExternalSource] = relationship()
    release: Mapped[ModelRelease | None] = relationship()
    entity: Mapped[SourceEntity | None] = relationship()

    __table_args__ = (
        UniqueConstraint("source_id", "alias_text", name="uq_alias_por_fonte"),
        Index("ix_alias_normalized", "normalized_alias"),
        Index("ix_alias_status", "review_status"),
    )


class IdentityCandidate(Base):
    """Uma proposta de casamento, com justificativa e evidencia.

    Proposta nao e decisao. O agente pode criar linhas aqui; nao pode tocar em
    `model_alias.model_release_id` nem em `model_release`.
    """

    __tablename__ = "identity_candidate"

    id: Mapped[int] = mapped_column(primary_key=True)
    alias_id: Mapped[int] = mapped_column(
        ForeignKey("model_alias.id", ondelete="CASCADE"), nullable=False
    )
    model_release_id: Mapped[int | None] = mapped_column(ForeignKey("model_release.id"))
    proposed_key: Mapped[str | None] = mapped_column(String(240))
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    match_method: Mapped[str] = mapped_column(String(60), nullable=False)
    rationale: Mapped[str | None] = mapped_column(Text)
    evidence_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    proposed_by: Mapped[str] = mapped_column(String(60), nullable=False, default="deterministico")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)

    release: Mapped[ModelRelease | None] = relationship()

    __table_args__ = (
        UniqueConstraint("alias_id", "match_method", "proposed_key", name="uq_candidate_cell"),
        Index("ix_candidate_alias", "alias_id"),
    )


class IdentityReview(Base):
    """Log append-only das decisoes humanas sobre identidade."""

    __tablename__ = "identity_review"

    id: Mapped[int] = mapped_column(primary_key=True)
    alias_id: Mapped[int] = mapped_column(
        ForeignKey("model_alias.id", ondelete="CASCADE"), nullable=False
    )
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    model_release_id: Mapped[int | None] = mapped_column(ForeignKey("model_release.id"))
    candidate_id: Mapped[int | None] = mapped_column(ForeignKey("identity_candidate.id"))
    reviewer: Mapped[str] = mapped_column(String(120), nullable=False, default="local")
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (Index("ix_review_alias", "alias_id"),)


class SnapshotRun(Base):
    """Uma fotografia do mercado inteiro.

    E a unidade que o botao ATUALIZAR FOTOGRAFIA cria. Sem ela, cada coleta era
    um evento solto: nao dava para perguntar "o que mudou desde a semana
    passada" nem "quais fontes falharam nesta rodada".
    """

    __tablename__ = "snapshot_run"

    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    initiated_by: Mapped[str] = mapped_column(String(120), nullable=False, default="cli")
    collector_version: Mapped[str | None] = mapped_column(String(60))
    started_at: Mapped[str] = mapped_column(String(40), nullable=False)
    finished_at: Mapped[str | None] = mapped_column(String(40))
    published_at: Mapped[str | None] = mapped_column(String(40))
    sources_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sources_ok: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sources_failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sources_skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    changes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    notes: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (Index("ix_snapshot_status", "status", "started_at"),)


class SnapshotSourceRun(Base):
    """O que aconteceu com UMA fonte dentro de uma fotografia.

    Uma fonte que falhou nao apaga o dado anterior: ela vira uma linha com
    status `failed` e motivo, e a fotografia inteira vira `partial`.
    """

    __tablename__ = "snapshot_source_run"

    id: Mapped[int] = mapped_column(primary_key=True)
    snapshot_id: Mapped[int] = mapped_column(
        ForeignKey("snapshot_run.id", ondelete="CASCADE"), nullable=False
    )
    source_id: Mapped[int | None] = mapped_column(ForeignKey("external_source.id"))
    source_slug: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    started_at: Mapped[str | None] = mapped_column(String(40))
    finished_at: Mapped[str | None] = mapped_column(String(40))
    source_artifact_id: Mapped[int | None] = mapped_column(ForeignKey("source_artifact.id"))
    changed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    inserted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    warnings_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    __table_args__ = (
        UniqueConstraint("snapshot_id", "source_slug", name="uq_snapshot_source"),
        Index("ix_snapshot_source", "snapshot_id", "status"),
    )


class SnapshotChange(Base):
    """O que mudou de uma fotografia para a outra.

    `old_value_json` e `new_value_json` guardam o valor inteiro, nao so o texto:
    e o que permite reconstruir a mudanca sem reabrir os dois snapshots.
    """

    __tablename__ = "snapshot_change"

    id: Mapped[int] = mapped_column(primary_key=True)
    snapshot_id: Mapped[int] = mapped_column(
        ForeignKey("snapshot_run.id", ondelete="CASCADE"), nullable=False
    )
    snapshot_from: Mapped[int | None] = mapped_column(ForeignKey("snapshot_run.id"))

    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_key: Mapped[str] = mapped_column(String(300), nullable=False)
    entity_id: Mapped[int | None] = mapped_column(Integer)
    source_slug: Mapped[str | None] = mapped_column(String(80))
    field_path: Mapped[str | None] = mapped_column(String(120))

    change_type: Mapped[str] = mapped_column(String(20), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="info")
    old_value_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    new_value_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    pct: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (
        Index("ix_change_snapshot", "snapshot_id", "entity_type"),
        Index("ix_change_severity", "snapshot_id", "severity"),
    )


class Provider(Base):
    """Quem SERVE o modelo. Nao e o fabricante e nao entra na familia.

    O mesmo `claude-opus-5` sai da Anthropic, da Amazon Bedrock, do Google
    Vertex e do Azure - com precos, regioes e disponibilidade diferentes. Sem
    esta tabela, "qual endpoint serve melhor" nao tem como ser perguntado.
    """

    __tablename__ = "provider"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)


class ProviderEndpoint(Base):
    """Uma implementacao servida: provider + tag + regiao + quantizacao + tier."""

    __tablename__ = "provider_endpoint"

    id: Mapped[int] = mapped_column(primary_key=True)
    provider_id: Mapped[int] = mapped_column(ForeignKey("provider.id"), nullable=False)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("external_source.id"))
    model_release_id: Mapped[int | None] = mapped_column(ForeignKey("model_release.id"))

    # Identificador do endpoint NA FONTE, sem traducao (no OpenRouter, o `tag`).
    source_endpoint_id: Mapped[str] = mapped_column(String(240), nullable=False)
    model_slug: Mapped[str] = mapped_column(String(240), nullable=False)
    # O modelo que o provider realmente serve - as vezes datado, e essa e uma
    # evidencia util para resolver identidade.
    served_model_ref: Mapped[str | None] = mapped_column(String(300))
    region: Mapped[str | None] = mapped_column(String(80))
    quantization: Mapped[str | None] = mapped_column(String(40))
    service_tier: Mapped[str | None] = mapped_column(String(40))

    first_seen_at: Mapped[str] = mapped_column(String(40), nullable=False)
    last_seen_at: Mapped[str] = mapped_column(String(40), nullable=False)

    provider: Mapped[Provider] = relationship()

    __table_args__ = (
        UniqueConstraint(
            "provider_id", "model_slug", "source_endpoint_id", name="uq_provider_endpoint"
        ),
        Index("ix_endpoint_model", "model_slug"),
        Index("ix_endpoint_release", "model_release_id"),
    )


class EndpointAlias(Base):
    """Como cada fonte nomeia este endpoint. Mesma regra dos aliases de modelo."""

    __tablename__ = "endpoint_alias"

    id: Mapped[int] = mapped_column(primary_key=True)
    provider_endpoint_id: Mapped[int] = mapped_column(
        ForeignKey("provider_endpoint.id", ondelete="CASCADE"), nullable=False
    )
    source_id: Mapped[int] = mapped_column(ForeignKey("external_source.id"), nullable=False)
    alias_text: Mapped[str] = mapped_column(String(300), nullable=False)
    normalized_alias: Mapped[str] = mapped_column(String(300), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (UniqueConstraint("source_id", "alias_text", name="uq_endpoint_alias"),)


class EndpointCapabilitySnapshot(Base):
    """O que o endpoint aceitava, com preco, na data da coleta."""

    __tablename__ = "endpoint_capability_snapshot"

    id: Mapped[int] = mapped_column(primary_key=True)
    provider_endpoint_id: Mapped[int] = mapped_column(
        ForeignKey("provider_endpoint.id", ondelete="CASCADE"), nullable=False
    )
    source_artifact_id: Mapped[int | None] = mapped_column(ForeignKey("source_artifact.id"))
    observed_at: Mapped[str] = mapped_column(String(40), nullable=False)

    context_length: Mapped[int | None] = mapped_column(Integer)
    max_prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    max_completion_tokens: Mapped[int | None] = mapped_column(Integer)
    quantization: Mapped[str | None] = mapped_column(String(40))
    supports_implicit_caching: Mapped[bool | None] = mapped_column(Boolean)
    status: Mapped[int | None] = mapped_column(Integer)
    supported_parameters_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    # Preco COMO A FONTE PUBLICA, sem conversao. A normalizacao por unidade e um
    # subsistema proprio (`price_component`); ate la, o bruto fica guardado.
    pricing_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    __table_args__ = (
        UniqueConstraint("provider_endpoint_id", "observed_at", name="uq_capability_obs"),
        Index("ix_capability_endpoint", "provider_endpoint_id", "observed_at"),
    )


class EndpointPerformanceSnapshot(Base):
    """Latencia, throughput e uptime medidos pela fonte.

    Campos ficam nulos quando a fonte nao publica o percentil - inventar media
    onde o dado nao existe seria pior do que a lacuna.
    """

    __tablename__ = "endpoint_performance_snapshot"

    id: Mapped[int] = mapped_column(primary_key=True)
    provider_endpoint_id: Mapped[int] = mapped_column(
        ForeignKey("provider_endpoint.id", ondelete="CASCADE"), nullable=False
    )
    source_artifact_id: Mapped[int | None] = mapped_column(ForeignKey("source_artifact.id"))
    observed_at: Mapped[str] = mapped_column(String(40), nullable=False)
    window_label: Mapped[str | None] = mapped_column(String(40))

    latency_ms: Mapped[float | None] = mapped_column(Float)
    throughput_tps: Mapped[float | None] = mapped_column(Float)
    uptime_5m: Mapped[float | None] = mapped_column(Float)
    uptime_30m: Mapped[float | None] = mapped_column(Float)
    uptime_1d: Mapped[float | None] = mapped_column(Float)
    extra_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    __table_args__ = (
        UniqueConstraint("provider_endpoint_id", "observed_at", name="uq_performance_obs"),
        Index("ix_performance_endpoint", "provider_endpoint_id", "observed_at"),
    )


class RepoSnapshot(Base):
    """Fotografia de um repositorio de pesos abertos (Hugging Face).

    `revision` guarda o commit SHA. A especificacao e explicita: nunca usar
    apenas `main` como referencia historica - `main` de hoje nao e o `main` de
    ontem, e um numero atribuido ao commit errado e um numero errado.
    """

    __tablename__ = "repo_snapshot"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("external_source.id"), nullable=False)
    source_artifact_id: Mapped[int | None] = mapped_column(ForeignKey("source_artifact.id"))
    snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("snapshot_run.id"))
    model_release_id: Mapped[int | None] = mapped_column(ForeignKey("model_release.id"))

    repo_id: Mapped[str] = mapped_column(String(240), nullable=False)
    revision: Mapped[str] = mapped_column(String(64), nullable=False)
    author: Mapped[str | None] = mapped_column(String(160))
    created_at_source: Mapped[str | None] = mapped_column(String(40))
    last_modified: Mapped[str | None] = mapped_column(String(40))

    downloads: Mapped[int | None] = mapped_column(Integer)
    likes: Mapped[int | None] = mapped_column(Integer)
    pipeline_tag: Mapped[str | None] = mapped_column(String(80))
    library: Mapped[str | None] = mapped_column(String(80))
    license: Mapped[str | None] = mapped_column(String(120))
    gated: Mapped[bool | None] = mapped_column(Boolean)
    private: Mapped[bool | None] = mapped_column(Boolean)

    parameter_count: Mapped[int | None] = mapped_column(Integer)
    languages_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    datasets_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    tags_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    dtypes_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    base_model_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    base_model_relation: Mapped[str | None] = mapped_column(String(40))
    card_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    observed_at: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (
        UniqueConstraint("repo_id", "revision", "observed_at", name="uq_repo_obs"),
        Index("ix_repo_release", "model_release_id", "observed_at"),
        Index("ix_repo_id", "repo_id"),
    )


class PriceSnapshot(Base):
    """Uma leitura de preco: quem cobra, por qual modelo, quando.

    Os valores ficam em `price_component`, um por unidade. Isso existe porque
    "preco de entrada e preco de saida" so descreve texto: imagem cobra por
    imagem, video por segundo, TTS por caractere, GPU por hora e algumas
    plataformas por credito. Forcar tudo em duas colunas de token produziria
    numero inventado.
    """

    __tablename__ = "price_snapshot"

    id: Mapped[int] = mapped_column(primary_key=True)
    snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("snapshot_run.id"))
    source_id: Mapped[int | None] = mapped_column(ForeignKey("external_source.id"))
    source_artifact_id: Mapped[int | None] = mapped_column(ForeignKey("source_artifact.id"))
    provider_endpoint_id: Mapped[int | None] = mapped_column(ForeignKey("provider_endpoint.id"))
    model_release_id: Mapped[int | None] = mapped_column(ForeignKey("model_release.id"))

    # O identificador como a fonte publica, sem traducao.
    model_ref: Mapped[str] = mapped_column(String(300), nullable=False)
    scope: Mapped[str] = mapped_column(String(30), nullable=False, default="modelo")
    observed_at: Mapped[str] = mapped_column(String(40), nullable=False)
    valid_from: Mapped[str | None] = mapped_column(String(40))
    valid_to: Mapped[str | None] = mapped_column(String(40))
    notes: Mapped[str | None] = mapped_column(Text)

    components: Mapped[list[PriceComponent]] = relationship(
        back_populates="price_snapshot", cascade="all, delete-orphan"
    )
    source: Mapped[ExternalSource | None] = relationship()

    __table_args__ = (
        UniqueConstraint(
            "source_id", "model_ref", "provider_endpoint_id", "observed_at", name="uq_price_obs"
        ),
        Index("ix_price_release", "model_release_id", "observed_at"),
        Index("ix_price_ref", "model_ref"),
    )


class PriceComponent(Base):
    """Um preco com unidade declarada. A unidade NUNCA e convertida a forca."""

    __tablename__ = "price_component"

    id: Mapped[int] = mapped_column(primary_key=True)
    price_snapshot_id: Mapped[int] = mapped_column(
        ForeignKey("price_snapshot.id", ondelete="CASCADE"), nullable=False
    )
    component_type: Mapped[str] = mapped_column(String(40), nullable=False)
    unit: Mapped[str] = mapped_column(String(40), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), nullable=False, default="USD")
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    minimum_charge: Mapped[float | None] = mapped_column(Float)
    billing_increment: Mapped[float | None] = mapped_column(Float)
    conditions_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    price_snapshot: Mapped[PriceSnapshot] = relationship(back_populates="components")

    __table_args__ = (
        UniqueConstraint(
            "price_snapshot_id", "component_type", "unit", "currency", name="uq_price_component"
        ),
    )


class PricingPlan(Base):
    """Plano de assinatura, para plataformas que cobram em credito."""

    __tablename__ = "pricing_plan"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("external_source.id"))
    source_artifact_id: Mapped[int | None] = mapped_column(ForeignKey("source_artifact.id"))
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    price_usd: Mapped[float | None] = mapped_column(Float)
    period: Mapped[str | None] = mapped_column(String(30))
    credits: Mapped[float | None] = mapped_column(Float)
    observed_at: Mapped[str] = mapped_column(String(40), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (UniqueConstraint("source_id", "slug", "observed_at", name="uq_plan_obs"),)


class CreditConversionSnapshot(Base):
    """Quanto vale um credito, NAQUELE plano e NAQUELA data.

    Credito nao tem valor fixo fora do plano: converter sem registrar plano e
    formula seria fabricar um preco.
    """

    __tablename__ = "credit_conversion_snapshot"

    id: Mapped[int] = mapped_column(primary_key=True)
    pricing_plan_id: Mapped[int] = mapped_column(ForeignKey("pricing_plan.id"), nullable=False)
    source_artifact_id: Mapped[int | None] = mapped_column(ForeignKey("source_artifact.id"))
    credits: Mapped[float] = mapped_column(Float, nullable=False)
    usd: Mapped[float] = mapped_column(Float, nullable=False)
    effective_usd_per_credit: Mapped[float] = mapped_column(Float, nullable=False)
    observed_at: Mapped[str] = mapped_column(String(40), nullable=False)
    formula: Mapped[str | None] = mapped_column(Text)


class ExchangeRateSnapshot(Base):
    __tablename__ = "exchange_rate_snapshot"

    id: Mapped[int] = mapped_column(primary_key=True)
    base_currency: Mapped[str] = mapped_column(String(10), nullable=False)
    quote_currency: Mapped[str] = mapped_column(String(10), nullable=False)
    rate: Mapped[float] = mapped_column(Float, nullable=False)
    observed_at: Mapped[str] = mapped_column(String(40), nullable=False)
    source: Mapped[str | None] = mapped_column(String(120))

    __table_args__ = (
        UniqueConstraint("base_currency", "quote_currency", "observed_at", name="uq_exchange_obs"),
    )


class CatalogPin(Base):
    """Marcacao manual de um modelo do catalogo.

    Fica subordinada a politica em YAML e sempre aparece como "marcacao" na
    explicacao da decisao - para que uma escolha feita num clique nunca se
    disfarce de criterio.
    """

    __tablename__ = "catalog_pin"

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(60), nullable=False)
    model_slug: Mapped[str] = mapped_column(String(200), nullable=False)
    state: Mapped[str] = mapped_column(String(20), nullable=False)  # fixado | oculto
    note: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (UniqueConstraint("source", "model_slug", name="uq_catalog_pin"),)
