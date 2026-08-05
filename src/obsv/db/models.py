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

    __table_args__ = (
        UniqueConstraint("source", "model_slug", "observed_at", name="uq_catalog_obs"),
        Index("ix_catalog_slug_time", "model_slug", "observed_at"),
    )
