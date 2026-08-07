from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv


def _project_root() -> Path:
    """Onde moram os arquivos versionados: suites, politica, leaderboards.

    Em desenvolvimento e a raiz do repositorio, deduzida do proprio arquivo. Num
    container o pacote esta instalado em site-packages e essa deducao aponta
    para o lugar errado - por isso `OBSV_ROOT` existe e tem prioridade.
    """
    declarada = os.getenv("OBSV_ROOT")
    if declarada:
        return Path(declarada).resolve()
    return Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Settings:
    root: Path
    data_dir: Path
    db_url: str
    base_url: str
    candidate_api_key: str | None
    agent_api_key: str | None
    judge_model: str
    report_model: str
    concurrency: int
    http_timeout: float
    referer: str
    app_title: str
    _warnings: tuple[str, ...] = field(default=())

    @property
    def runs_dir(self) -> Path:
        return self.data_dir / "runs"

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.runs_dir, self.raw_dir, self.exports_dir):
            d.mkdir(parents=True, exist_ok=True)

    def warnings(self) -> list[str]:
        return list(self._warnings)


def _resolve(root: Path, value: str) -> Path:
    p = Path(value)
    return p if p.is_absolute() else root / p


def load_settings() -> Settings:
    # `.env` do diretorio atual tambem conta: e assim que o docker-compose e o
    # `bun run dev` acham a mesma configuracao sem duplicar arquivo.
    load_dotenv(Path.cwd() / ".env")
    root = _project_root()
    load_dotenv(root / ".env")

    data_dir = _resolve(root, os.getenv("OBSV_DATA_DIR", "data"))
    db_url = os.getenv("OBSV_DB_URL") or f"sqlite+pysqlite:///{data_dir / 'observatory.sqlite'}"

    candidate = os.getenv("OPENROUTER_API_KEY") or None
    agent = os.getenv("OBSV_AGENT_API_KEY") or None

    warnings: list[str] = []
    if agent is None and candidate is not None:
        # Nao herdamos a chave silenciosamente: o isolamento de custo entre
        # juiz e candidato e uma garantia do design, nao um detalhe.
        warnings.append(
            "OBSV_AGENT_API_KEY nao definida. Metricas llm_judge ficam indisponiveis "
            "ate voce criar uma chave OpenRouter dedicada para o agente."
        )
    elif agent is not None and agent == candidate:
        warnings.append(
            "OBSV_AGENT_API_KEY e igual a OPENROUTER_API_KEY. O custo do juiz vai "
            "aparecer misturado ao custo dos candidatos no painel do OpenRouter."
        )

    return Settings(
        root=root,
        data_dir=data_dir,
        db_url=db_url,
        base_url=os.getenv("OBSV_BASE_URL", "https://openrouter.ai/api/v1"),
        candidate_api_key=candidate,
        agent_api_key=agent,
        judge_model=os.getenv("OBSV_JUDGE_MODEL", "deepseek/deepseek-v4-flash-0731"),
        report_model=os.getenv("OBSV_REPORT_MODEL", "deepseek/deepseek-v4-flash-0731"),
        concurrency=int(os.getenv("OBSV_CONCURRENCY", "4")),
        http_timeout=float(os.getenv("OBSV_HTTP_TIMEOUT", "600")),
        referer=os.getenv("OBSV_REFERER", "https://github.com/local/ia-analizer"),
        app_title=os.getenv("OBSV_APP_TITLE", "obsv"),
        _warnings=tuple(warnings),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()
