class ObsvError(Exception):
    """Erro base do observatorio."""


class ValidationFailed(ObsvError):
    """YAML de suite/caso/perfil invalido."""


class SuiteVersionConflict(ObsvError):
    """Mesma (suite, version) com conteudo diferente.

    Metodologia so e auditavel se uma versao de suite for imutavel. Quando o
    conteudo muda, a versao precisa ser incrementada explicitamente.
    """


class ProviderError(ObsvError):
    """Falha vinda do gateway/provider."""

    def __init__(self, message: str, *, kind: str = "provider_error", status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.status = status


class BudgetExceeded(ObsvError):
    """Orcamento da execucao estourado."""
