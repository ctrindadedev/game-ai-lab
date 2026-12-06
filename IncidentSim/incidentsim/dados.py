"""Ingestão, Bronze, Silver e Gold.

Por enquanto só existe uma regra provisória de Gold desatualizado. LOTE_RUIM e
JOB_FALHOU ficam desligados por padrão no `IncidentSimEnv` até isto ser implementado.

Regras que faltam (especificadas em tests/test_dados.py):
    LOTE_RUIM   Silver degradado e erro de validação alto. Conserto: quarentena_lote
                e depois reprocessar_lote. Reprocessar sem quarentena manda o dado
                sujo para o Gold (aplicar_acao devolve True nesse minuto).
    JOB_FALHOU  Silver degradado e erro de validação baixo. Conserto: reiniciar_silver.
"""

from __future__ import annotations

from incidentsim.contrato import ACOES_DADOS, INCIDENTES_DADOS, Estado, Incidente

INCIDENTES_DO_LADO = INCIDENTES_DADOS
ACOES_DO_LADO = ACOES_DADOS


def iniciar(estado: Estado, incidente: Incidente, duracao: int) -> None:
    raise NotImplementedError("incidentes de dados: Dados, D4")


def aplicar_acao(estado: Estado, acao: int) -> bool:
    return False


def avancar(estado: Estado) -> bool:
    return False


def gold_desatualizado(estado: Estado) -> bool:
    """Provisório: desatualizado enquanto houver qualquer incidente."""
    return estado.incidente is not None
