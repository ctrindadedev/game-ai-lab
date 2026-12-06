"""Constantes e estado interno do IncidentSim, compartilhados por todos os módulos.

A explicação do contrato está na docstring de `incidentsim/env.py`. Este
arquivo existe para que `servicos.py` e `dados.py` importem as constantes sem
import circular com o `env.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Optional


# ---------------------------------------------------------------------------
# Componentes e estados
# ---------------------------------------------------------------------------

COMPONENTES = ("api_externa", "gateway", "ingestao", "bronze", "silver", "gold")
API_EXTERNA, GATEWAY, INGESTAO, BRONZE, SILVER, GOLD = range(len(COMPONENTES))
COMPONENTES_OBSERVAVEIS = COMPONENTES[1:]

OK, DEGRADADO, FORA = 0, 1, 2
NOMES_STATUS = {OK: "ok", DEGRADADO: "degradado", FORA: "fora"}

ERRO_NENHUM, ERRO_502, ERRO_500 = 0, 1, 2
NOMES_ERRO_GATEWAY = {ERRO_NENHUM: "-", ERRO_502: "502", ERRO_500: "500"}
BAIXO, ALTO = 0, 1


class Incidente(IntEnum):
    API_CAIU = 0
    DEPLOY_RUIM = 1
    LOTE_RUIM = 2
    JOB_FALHOU = 3


INCIDENTES_SERVICO = (Incidente.API_CAIU, Incidente.DEPLOY_RUIM)
INCIDENTES_DADOS = (Incidente.LOTE_RUIM, Incidente.JOB_FALHOU)


# ---------------------------------------------------------------------------
# Ações (decisão 1: cada ação já vem com o seu alvo)
# ---------------------------------------------------------------------------

ESPERAR, ROLLBACK_GATEWAY, REINICIAR_SILVER, QUARENTENA_LOTE, REPROCESSAR_LOTE = range(5)
ACOES = {
    ESPERAR: "esperar",
    ROLLBACK_GATEWAY: "rollback_gateway",
    REINICIAR_SILVER: "reiniciar_silver",
    QUARENTENA_LOTE: "quarentena_lote",
    REPROCESSAR_LOTE: "reprocessar_lote",
}
ACOES_DADOS = (REINICIAR_SILVER, QUARENTENA_LOTE, REPROCESSAR_LOTE)

# Conserto certo de cada incidente, para testes e para o runbook.
CONSERTO = {
    Incidente.API_CAIU: (ESPERAR,),
    Incidente.DEPLOY_RUIM: (ROLLBACK_GATEWAY,),
    Incidente.LOTE_RUIM: (QUARENTENA_LOTE, REPROCESSAR_LOTE),
    Incidente.JOB_FALHOU: (REINICIAR_SILVER,),
}


# ---------------------------------------------------------------------------
# Parâmetros do episódio e da recompensa
# ---------------------------------------------------------------------------

DURACAO_EPISODIO = 120          # minutos (decisão 4)
PROB_INCIDENTE = 0.05           # chance por minuto com tudo ok
VOLTA_API_MIN, VOLTA_API_MAX = 5, 10  # minutos até a API externa voltar sozinha

# Decisão 6, dono: Dados. Valores sugeridos no planejamento.
CUSTO_MINUTO_GOLD = -1.0
CUSTO_ACAO = {
    ESPERAR: 0.0,
    ROLLBACK_GATEWAY: -0.5,
    REINICIAR_SILVER: -0.5,
    QUARENTENA_LOTE: -0.5,
    REPROCESSAR_LOTE: -0.5,
}
PENALIDADE_DADO_RUIM = -50.0


# ---------------------------------------------------------------------------
# Estado interno (inclui a causa real, que a observação esconde)
# ---------------------------------------------------------------------------

@dataclass
class Estado:
    minuto: int = 0
    status: list[int] = field(default_factory=lambda: [OK] * len(COMPONENTES))
    incidente: Optional[Incidente] = None
    gold_desatualizado: bool = False
    minutos_ok: int = 0         # minutos sem incidente até agora; indexa o sorteio

    # Lado dos serviços
    erro_gateway: int = ERRO_NENHUM
    api_volta_em: int = 0       # minutos até a API externa voltar (só em API_CAIU)

    # Lado dos dados (Dados pode acrescentar campos aqui)
    erro_validacao: int = BAIXO
    lote_em_quarentena: bool = False
