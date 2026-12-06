"""Lado dos serviços: API externa, gateway e deploy (dono: Software).

Incidentes
    API_CAIU     a API externa fica fora e o gateway também, com erro 502/timeout.
                 Volta sozinha depois de `api_volta_em` minutos; nenhuma ação acelera.
    DEPLOY_RUIM  o gateway fica fora com erro 500 até alguém fazer rollback.

Fazer rollback durante API_CAIU não conserta nada, só custa a ação.
"""

from __future__ import annotations

from incidentsim.contrato import (
    API_EXTERNA,
    ERRO_500,
    ERRO_502,
    ERRO_NENHUM,
    FORA,
    GATEWAY,
    OK,
    ROLLBACK_GATEWAY,
    Estado,
    Incidente,
)


def iniciar(estado: Estado, incidente: Incidente, volta_api: int) -> None:
    """Começa um incidente de serviço."""
    estado.incidente = incidente
    estado.status[GATEWAY] = FORA
    if incidente is Incidente.API_CAIU:
        estado.status[API_EXTERNA] = FORA
        estado.erro_gateway = ERRO_502
        estado.api_volta_em = volta_api
    elif incidente is Incidente.DEPLOY_RUIM:
        estado.erro_gateway = ERRO_500
    else:
        raise ValueError(f"{incidente!r} não é um incidente de serviço")


def aplicar_acao(estado: Estado, acao: int) -> None:
    """Efeito de uma ação de serviço (esperar ou rollback)."""
    if acao == ROLLBACK_GATEWAY and estado.incidente is Incidente.DEPLOY_RUIM:
        resolver(estado)


def avancar(estado: Estado) -> None:
    """Passa 1 minuto do lado dos serviços: a API externa caída se aproxima da volta."""
    if estado.incidente is Incidente.API_CAIU:
        estado.api_volta_em -= 1
        if estado.api_volta_em <= 0:
            resolver(estado)


def resolver(estado: Estado) -> None:
    estado.incidente = None
    estado.status[API_EXTERNA] = OK
    estado.status[GATEWAY] = OK
    estado.erro_gateway = ERRO_NENHUM
    estado.api_volta_em = 0
