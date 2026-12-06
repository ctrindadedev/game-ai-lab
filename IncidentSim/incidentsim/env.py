"""IncidentSimEnv, o ambiente do agente de plantão.

Contrato combinado no alinhamento de 05/12 (ver PLANEJAMENTO.md, decisões 1
a 5). As constantes ficam em `incidentsim/contrato.py` e são reexportadas
aqui. O núcleo (relógio, sorteio, recompensa) fica neste arquivo; as regras de
cada lado ficam em `servicos.py` (Software) e `dados.py` (Dados).

Cadeia simulada (cada passo do ambiente é 1 minuto):

    API externa -> gateway -> ingestão -> Bronze -> Silver -> Gold

Episódio
    Duração fixa de DURACAO_EPISODIO minutos. `terminated` é sempre False e
    `truncated` vira True no último minuto. Só um incidente acontece por vez.

Sorteio dos incidentes
    No `reset`, a semente gera de uma vez uma sequência de sorteios (um número
    u, um tipo de incidente e o tempo de volta da API). A cada minuto sem
    incidente, o env consome o próximo sorteio da sequência e, se u <
    PROB_INCIDENTE, começa o incidente sorteado. O índice é o número de minutos
    saudáveis (`Estado.minutos_ok`), não o relógio: assim toda política com a
    mesma semente enfrenta a mesma sequência de incidentes, com os mesmos
    intervalos saudáveis entre eles. Uma política lenta só vê um trecho menor
    da sequência, porque o episódio acaba no minuto 120.

Incidentes (a causa real nunca aparece na observação)
    API_CAIU      sintoma: gateway fora, erro 502/timeout.  Conserto: esperar
                  (a API volta sozinha em 5 a 10 minutos)
    DEPLOY_RUIM   sintoma: gateway fora, erro 500.          Conserto: rollback_gateway
    LOTE_RUIM     sintoma: Silver degradado, erro de validação alto.
                  Conserto: quarentena_lote e depois reprocessar_lote. Reprocessar
                  sem quarentena manda o dado sujo para o Gold
    JOB_FALHOU    sintoma: Silver degradado, erro de validação baixo.
                  Conserto: reiniciar_silver
    Os dois de dados ficam desligados por padrão até `dados.py` ser implementado.

Observação (o "painel de observabilidade"), um dict com:
    "status"            MultiDiscrete([3] * 5): OK, DEGRADADO ou FORA para cada
                        componente de COMPONENTES_OBSERVAVEIS, nessa ordem. A API
                        externa é de outra empresa e não aparece no painel. O Gold
                        aparece DEGRADADO enquanto estiver desatualizado.
    "erro_gateway"      Discrete(3): ERRO_NENHUM, ERRO_502 (timeout/502 vindo da
                        API externa) ou ERRO_500 (erro do próprio gateway)
    "erro_validacao"    Discrete(2): BAIXO ou ALTO (taxa de erros de validação
                        na ingestão)
    "lote_em_quarentena" Discrete(2): 0 ou 1

Ações: Discrete(5), ver ACOES. Cada ação já vem com o seu alvo.

Ordem de um passo
    1. aplica a ação; 2. passa 1 minuto (a API pode voltar); 3. se não há
    incidente, pode começar um; 4. calcula Gold desatualizado e a recompensa.

Recompensa por passo (valores sugeridos, a confirmar pelo lado de Dados, decisão 6):
    CUSTO_MINUTO_GOLD se o Gold está desatualizado neste minuto
  + CUSTO_ACAO[acao]
  + PENALIDADE_DADO_RUIM no minuto em que dado ruim chega no Gold

info (para métricas e para o A*; as políticas realizáveis não podem ler):
    "minuto"             int, minutos já passados no episódio
    "incidente"          Incidente ou None, a causa real em andamento
    "gold_desatualizado" bool
    "dado_ruim_no_gold"  bool, True só no minuto em que o dado ruim chegou
    "custo_acao"         float, o custo da ação deste passo

Opções do reset
    options={"incidente": Incidente.X} força o incidente X já no `reset`, útil
    para testes, para o runbook e para o A*. Ele não consome a sequência de
    sorteios. Atenção: um incidente forçado começa antes do primeiro passo, então
    a API caída custa `volta - 1` minutos de Gold desatualizado, enquanto um
    incidente sorteado no meio do episódio custa `volta` (o minuto em que
    começou também conta).
"""

from __future__ import annotations

import copy
from typing import Any, Iterable, Optional

import gymnasium as gym
import numpy as np
from gymnasium import spaces

from incidentsim import dados, servicos
from incidentsim.contrato import *  # noqa: F401,F403  (reexporta o contrato)
from incidentsim.contrato import (
    ACOES,
    ACOES_DADOS,
    COMPONENTES_OBSERVAVEIS,
    CUSTO_ACAO,
    CUSTO_MINUTO_GOLD,
    DEGRADADO,
    DURACAO_EPISODIO,
    ERRO_NENHUM,
    GOLD,
    INCIDENTES_DADOS,
    INCIDENTES_SERVICO,
    NOMES_ERRO_GATEWAY,
    NOMES_STATUS,
    OK,
    PENALIDADE_DADO_RUIM,
    PROB_INCIDENTE,
    VOLTA_API_MAX,
    VOLTA_API_MIN,
    BAIXO,
    Estado,
    Incidente,
)


class IncidentSimEnv(gym.Env):
    """Plataforma de dados simulada que sofre incidentes sorteados."""

    metadata = {"render_modes": ["ansi"]}

    def __init__(
        self,
        incidentes: Iterable[Incidente] = INCIDENTES_SERVICO,
        duracao: int = DURACAO_EPISODIO,
        prob_incidente: float = PROB_INCIDENTE,
        render_mode: Optional[str] = None,
    ):
        self.incidentes = tuple(Incidente(i) for i in incidentes)
        if not self.incidentes:
            raise ValueError("é preciso pelo menos um tipo de incidente")
        self.duracao = duracao
        self.prob_incidente = prob_incidente
        self.render_mode = render_mode

        self.action_space = spaces.Discrete(len(ACOES))
        self.observation_space = spaces.Dict({
            "status": spaces.MultiDiscrete([3] * len(COMPONENTES_OBSERVAVEIS)),
            "erro_gateway": spaces.Discrete(3),
            "erro_validacao": spaces.Discrete(2),
            "lote_em_quarentena": spaces.Discrete(2),
        })
        self.estado = Estado()

    # ------------------------------------------------------------------
    # API do Gymnasium
    # ------------------------------------------------------------------

    def reset(self, *, seed: Optional[int] = None, options: Optional[dict] = None
              ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Começa um episódio com tudo ok no minuto 0. Devolve (obs, info)."""
        super().reset(seed=seed)  # cria self.np_random a partir da semente
        rng = self.np_random
        self._sorteio_u = rng.random(self.duracao)
        self._sorteio_tipo = rng.integers(len(self.incidentes), size=self.duracao)
        self._sorteio_volta = rng.integers(VOLTA_API_MIN, VOLTA_API_MAX + 1, size=self.duracao)

        self.estado = Estado()
        forcado = (options or {}).get("incidente")
        if forcado is not None:
            self._iniciar(Incidente(forcado), self._sorteio_volta[0])
        self._atualizar_gold()
        return self._obs(), self._info(custo_acao=0.0, dado_ruim=False)

    def step(self, acao: int) -> tuple[dict[str, Any], float, bool, bool, dict[str, Any]]:
        """Aplica a ação, avança 1 minuto e devolve (obs, recompensa, terminated, truncated, info)."""
        if not self.action_space.contains(acao):
            raise ValueError(f"ação inválida: {acao!r}")
        acao = int(acao)
        e = self.estado
        if e.minuto >= self.duracao:
            raise RuntimeError("episódio acabou, chame reset()")

        # 1. ação
        if acao in ACOES_DADOS:
            dado_ruim = dados.aplicar_acao(e, acao)
        else:
            servicos.aplicar_acao(e, acao)
            dado_ruim = False

        # 2. passa 1 minuto
        servicos.avancar(e)
        dado_ruim = dados.avancar(e) or dado_ruim

        # 3. talvez comece um incidente (o sorteio é indexado pelos minutos saudáveis)
        if e.incidente is None:
            k = e.minutos_ok
            e.minutos_ok += 1
            if self._sorteio_u[k] < self.prob_incidente:
                self._iniciar(self.incidentes[self._sorteio_tipo[k]], self._sorteio_volta[k])

        # 4. Gold e recompensa
        self._atualizar_gold()
        custo = CUSTO_ACAO[acao]
        recompensa = (custo
                      + (CUSTO_MINUTO_GOLD if e.gold_desatualizado else 0.0)
                      + (PENALIDADE_DADO_RUIM if dado_ruim else 0.0))

        e.minuto += 1
        truncated = e.minuto >= self.duracao
        return self._obs(), recompensa, False, truncated, self._info(custo, dado_ruim)

    def render(self) -> Optional[str]:
        if self.render_mode != "ansi":
            return None
        e = self.estado
        status = " ".join(f"{nome}:{NOMES_STATUS[s]}"
                          for nome, s in zip(COMPONENTES_OBSERVAVEIS, e.status[1:]))
        return (f"min {e.minuto:3d} | {status} | erro_gateway:{NOMES_ERRO_GATEWAY[e.erro_gateway]}"
                f" | validacao:{'alta' if e.erro_validacao else 'baixa'}"
                f" | quarentena:{int(e.lote_em_quarentena)}")

    def clonar(self) -> "IncidentSimEnv":
        """Cópia independente do ambiente, inclusive do sorteio.

        O A* usa isto para expandir vizinhos: com a semente fixa e a causa
        conhecida, o futuro do clone é igual ao do original.
        """
        return copy.deepcopy(self)

    # ------------------------------------------------------------------
    # Internos
    # ------------------------------------------------------------------

    def _iniciar(self, incidente: Incidente, volta_api: int) -> None:
        if incidente in INCIDENTES_DADOS:
            dados.iniciar(self.estado, incidente)
        else:
            servicos.iniciar(self.estado, incidente, int(volta_api))

    def _atualizar_gold(self) -> None:
        e = self.estado
        e.gold_desatualizado = dados.gold_desatualizado(e)
        e.status[GOLD] = DEGRADADO if e.gold_desatualizado else OK

    def _obs(self) -> dict[str, Any]:
        e = self.estado
        return {
            "status": np.array(e.status[1:], dtype=np.int64),
            "erro_gateway": e.erro_gateway,
            "erro_validacao": e.erro_validacao,
            "lote_em_quarentena": int(e.lote_em_quarentena),
        }

    def _info(self, custo_acao: float, dado_ruim: bool) -> dict[str, Any]:
        e = self.estado
        return {
            "minuto": e.minuto,
            "incidente": e.incidente,
            "gold_desatualizado": e.gold_desatualizado,
            "dado_ruim_no_gold": dado_ruim,
            "custo_acao": custo_acao,
        }


def obs_vazia() -> dict[str, Any]:
    """Painel com tudo ok, útil para stubs e testes antes da integração."""
    return {
        "status": np.zeros(len(COMPONENTES_OBSERVAVEIS), dtype=np.int64),
        "erro_gateway": ERRO_NENHUM,
        "erro_validacao": BAIXO,
        "lote_em_quarentena": 0,
    }
