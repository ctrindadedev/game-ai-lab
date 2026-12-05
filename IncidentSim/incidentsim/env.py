"""Contrato do IncidentSimEnv, o ambiente do agente de plantão.

Este arquivo fecha a interface combinada no alinhamento de 05/12 (ver
PLANEJAMENTO.md, decisões 1 a 5). A dinâmica (`reset` e `step`) ainda não
existe: Software implementa o núcleo e o lado dos serviços, Dados implementa
Bronze/Silver/Gold e a regra do dado ruim. Até a integração, cada lado pode
testar contra este contrato com stubs.

Cadeia simulada (cada passo do ambiente é 1 minuto):

    API externa -> gateway -> ingestão -> Bronze -> Silver -> Gold

Episódio
    Duração fixa de DURACAO_EPISODIO minutos. `terminated` é sempre False e
    `truncated` vira True no último minuto. Com tudo ok, a cada minuto há
    PROB_INCIDENTE de começar um incidente. Só um incidente acontece por vez.
    A semente passada ao `reset` fixa todos os sorteios, então políticas
    diferentes enfrentam os mesmos incidentes nos mesmos minutos.

Incidentes (a causa real nunca aparece na observação)
    API_CAIU      sintoma: gateway fora, erro 502/timeout.  Conserto: esperar
                  (a API volta sozinha em 5 a 10 minutos)
    DEPLOY_RUIM   sintoma: gateway fora, erro 500.          Conserto: rollback_gateway
    LOTE_RUIM     sintoma: Silver degradado, erro de validação alto.
                  Conserto: quarentena_lote e depois reprocessar_lote. Reprocessar
                  sem quarentena manda o dado sujo para o Gold
    JOB_FALHOU    sintoma: Silver degradado, erro de validação baixo.
                  Conserto: reiniciar_silver

Observação (o "painel de observabilidade"), um dict com:
    "status"            MultiDiscrete([3] * 5): OK, DEGRADADO ou FORA para cada
                        componente de COMPONENTES_OBSERVAVEIS, nessa ordem. A API
                        externa é de outra empresa e não aparece no painel.
    "erro_gateway"      Discrete(3): ERRO_NENHUM, ERRO_502 (timeout/502 vindo da
                        API externa) ou ERRO_500 (erro do próprio gateway)
    "erro_validacao"    Discrete(2): BAIXO ou ALTO (taxa de erros de validação
                        na ingestão)
    "lote_em_quarentena" Discrete(2): 0 ou 1

Ações: Discrete(5), ver ACOES. Cada ação já vem com o seu alvo.

Recompensa por passo (valores sugeridos, a confirmar pelo lado de Dados, decisão 6):
    CUSTO_MINUTO_GOLD por minuto com o Gold desatualizado
  + CUSTO_ACAO[acao]
  + PENALIDADE_DADO_RUIM no minuto em que dado ruim chega no Gold

info (para métricas e para o A*; as políticas realizáveis não podem ler):
    "minuto"             int, minuto atual do episódio
    "incidente"          Incidente ou None, a causa real em andamento
    "gold_desatualizado" bool
    "dado_ruim_no_gold"  bool, True só no minuto em que o dado ruim chegou
    "custo_acao"         float, o custo da ação deste passo
"""

from __future__ import annotations

import copy
from enum import IntEnum
from typing import Any, Optional

import gymnasium as gym
import numpy as np
from gymnasium import spaces


# ---------------------------------------------------------------------------
# Componentes e estados
# ---------------------------------------------------------------------------

COMPONENTES = ("api_externa", "gateway", "ingestao", "bronze", "silver", "gold")
COMPONENTES_OBSERVAVEIS = COMPONENTES[1:]

OK, DEGRADADO, FORA = 0, 1, 2
NOMES_STATUS = {OK: "ok", DEGRADADO: "degradado", FORA: "fora"}

ERRO_NENHUM, ERRO_502, ERRO_500 = 0, 1, 2
BAIXO, ALTO = 0, 1


class Incidente(IntEnum):
    API_CAIU = 0
    DEPLOY_RUIM = 1
    LOTE_RUIM = 2
    JOB_FALHOU = 3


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
# Ambiente
# ---------------------------------------------------------------------------

class IncidentSimEnv(gym.Env):
    """Plataforma de dados simulada que sofre incidentes sorteados."""

    metadata = {"render_modes": ["ansi"]}

    def __init__(self, render_mode: Optional[str] = None):
        self.render_mode = render_mode
        self.action_space = spaces.Discrete(len(ACOES))
        self.observation_space = spaces.Dict({
            "status": spaces.MultiDiscrete([3] * len(COMPONENTES_OBSERVAVEIS)),
            "erro_gateway": spaces.Discrete(3),
            "erro_validacao": spaces.Discrete(2),
            "lote_em_quarentena": spaces.Discrete(2),
        })

    def reset(self, *, seed: Optional[int] = None, options: Optional[dict] = None
              ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Começa um episódio com tudo ok no minuto 0. Devolve (obs, info)."""
        super().reset(seed=seed)  # cria self.np_random a partir da semente
        raise NotImplementedError("núcleo do env: Software, D3")

    def step(self, acao: int) -> tuple[dict[str, Any], float, bool, bool, dict[str, Any]]:
        """Aplica a ação, avança 1 minuto e devolve (obs, recompensa, terminated, truncated, info)."""
        raise NotImplementedError("dinâmica: Software (serviços) e Dados (Bronze/Silver/Gold), D3-D4")

    def clonar(self) -> "IncidentSimEnv":
        """Cópia independente do ambiente, inclusive do gerador aleatório.

        O A* usa isto para expandir vizinhos: com a semente fixa e a causa
        conhecida, o futuro do clone é igual ao do original.
        """
        return copy.deepcopy(self)


def obs_vazia() -> dict[str, Any]:
    """Painel com tudo ok, útil para stubs e testes antes da integração."""
    return {
        "status": np.zeros(len(COMPONENTES_OBSERVAVEIS), dtype=np.int64),
        "erro_gateway": ERRO_NENHUM,
        "erro_validacao": BAIXO,
        "lote_em_quarentena": 0,
    }
