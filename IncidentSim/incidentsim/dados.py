"""Lado dos dados: ingestão, Bronze/Silver/Gold (dono: Dados).

Ganchos que o núcleo do env chama a cada passo. Por enquanto só existe uma
regra provisória de Gold desatualizado, para o env já rodar com os incidentes
de serviço. Os incidentes LOTE_RUIM e JOB_FALHOU ficam desligados por padrão
no `IncidentSimEnv` até estas funções serem implementadas.

Regras que faltam (ver README e PLANEJAMENTO.md):
    LOTE_RUIM   Silver degradado e erro de validação alto. Conserto: quarentena_lote
                e depois reprocessar_lote. Reprocessar sem quarentena manda o dado
                sujo para o Gold (aplicar_acao devolve True nesse minuto).
    JOB_FALHOU  Silver degradado e erro de validação baixo. Conserto: reiniciar_silver.
"""

from __future__ import annotations

from incidentsim.contrato import Estado, Incidente


def iniciar(estado: Estado, incidente: Incidente) -> None:
    """Começa um incidente de dados."""
    raise NotImplementedError("incidentes de dados: Dados, D4")


def aplicar_acao(estado: Estado, acao: int) -> bool:
    """Efeito de reiniciar_silver, quarentena_lote ou reprocessar_lote.

    Devolve True se a ação mandou dado ruim para o Gold neste minuto.
    Sem incidente de dados, essas ações só custam.
    """
    return False


def avancar(estado: Estado) -> bool:
    """Passa 1 minuto do lado dos dados. Devolve True se dado ruim chegou no Gold."""
    return False


def gold_desatualizado(estado: Estado) -> bool:
    """Se o Gold está desatualizado neste minuto.

    Provisório: desatualizado enquanto houver qualquer incidente em andamento.
    """
    return estado.incidente is not None
