"""Ingestão, Bronze, Silver e Gold.

    LOTE_RUIM   chegou um lote sujo: o Silver fica degradado e a taxa de erros de
                validação na ingestão fica alta. Conserto: quarentena_lote e depois
                reprocessar_lote. Reprocessar sem quarentena empurra o lote sujo
                até o Gold: o pipeline volta a andar, mas com dado ruim (aplicar_acao
                devolve True nesse minuto e o env cobra PENALIDADE_DADO_RUIM).
    JOB_FALHOU  o job do Silver caiu: Silver degradado, validação baixa.
                Conserto: reiniciar_silver.

Nenhum dos dois se resolve sozinho. Ações fora de hora (reiniciar no lote ruim,
quarentena sem lote ruim, reprocessar sem incidente) não mudam nada, só custam
a ação.

Gold desatualizado
    O Gold só recebe dado novo se toda a cadeia antes dele estiver ok. Qualquer
    componente de API_EXTERNA a SILVER fora de OK deixa o Gold desatualizado
    naquele minuto; quando a cadeia volta, o Gold se atualiza no mesmo minuto.
"""

from __future__ import annotations

from incidentsim.contrato import (
    ACOES_DADOS,
    ALTO,
    BAIXO,
    DEGRADADO,
    GOLD,
    INCIDENTES_DADOS,
    OK,
    QUARENTENA_LOTE,
    REINICIAR_SILVER,
    REPROCESSAR_LOTE,
    SILVER,
    Estado,
    Incidente,
)

INCIDENTES_DO_LADO = INCIDENTES_DADOS
ACOES_DO_LADO = ACOES_DADOS


def iniciar(estado: Estado, incidente: Incidente, duracao: int) -> None:
    """`duracao` não é usada: incidentes de dados não se resolvem sozinhos."""
    if incidente not in INCIDENTES_DADOS:
        raise ValueError(f"{incidente!r} não é um incidente de dados")
    estado.incidente = incidente
    estado.status[SILVER] = DEGRADADO
    estado.erro_validacao = ALTO if incidente is Incidente.LOTE_RUIM else BAIXO
    estado.lote_em_quarentena = False


def aplicar_acao(estado: Estado, acao: int) -> bool:
    if estado.incidente is Incidente.JOB_FALHOU:
        if acao == REINICIAR_SILVER:
            resolver(estado)
        return False

    if estado.incidente is Incidente.LOTE_RUIM:
        if acao == QUARENTENA_LOTE:
            estado.lote_em_quarentena = True
        elif acao == REPROCESSAR_LOTE:
            sujo = not estado.lote_em_quarentena
            resolver(estado)
            return sujo
    return False


def avancar(estado: Estado) -> bool:
    return False


def resolver(estado: Estado) -> None:
    estado.incidente = None
    estado.status[SILVER] = OK
    estado.erro_validacao = BAIXO
    estado.lote_em_quarentena = False


def gold_desatualizado(estado: Estado) -> bool:
    return any(s != OK for s in estado.status[:GOLD])
