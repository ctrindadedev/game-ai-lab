"""A*: o gabarito, com informação perfeita (decisão 8).

Uma busca por incidente, do minuto em que ele começa até ser resolvido. O nó
guarda uma cópia do env (`clonar()`), e cada vizinho é um `step` nessa cópia:
com a semente fixa e a causa conhecida, o futuro é determinístico.

    custo       -recompensa do passo (nunca negativo)
    objetivo    o incidente do início foi resolvido: `minutos_ok` aumentou,
                o que só acontece num minuto que termina sem incidente
                (mesmo que outro comece nesse minuto), ou o episódio acabou
    heurística  API_CAIU: minutos até a API voltar, menos o minuto em que ela volta
                demais: ações de conserto que faltam × o custo de uma ação
"""

from __future__ import annotations

import dataclasses
import heapq
import math
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

from incidentsim.contrato import ACOES, CUSTO_ACAO, ESPERAR, Estado, Incidente
from incidentsim.env import IncidentSimEnv

HeuristicaFn = Callable[[Estado], float]


def heuristica_nula(estado: Estado) -> float:
    """h = 0: o A* vira busca de custo uniforme."""
    return 0.0


CUSTO_MIN_CONSERTO = min(-c for a, c in CUSTO_ACAO.items() if a != ESPERAR)


def heuristica_causa(estado: Estado) -> float:
    custo_acao = CUSTO_MIN_CONSERTO
    incidente = estado.incidente
    if incidente is None:
        return 0.0
    if incidente is Incidente.API_CAIU:
        return float(max(estado.api_volta_em - 1, 0))
    if incidente is Incidente.LOTE_RUIM and not estado.lote_em_quarentena:
        return 2 * custo_acao
    return custo_acao


def chave(estado: Estado) -> tuple:
    """Identidade do nó no conjunto fechado. O relógio fica de fora."""
    return tuple(
        tuple(v) if isinstance(v, list) else v
        for nome, v in dataclasses.asdict(estado).items()
        if nome != "minuto"
    )


@dataclass
class Node:
    env: IncidentSimEnv
    pai: Optional["Node"]
    acao: Optional[int]
    g: float
    fim: bool = False


@dataclass
class Resultado:
    acoes: list[int]
    custo: float
    expandidos: int
    gerados: int
    tempo_ms: float

    def metricas(self) -> dict[str, Any]:
        return {
            "custo": self.custo,
            "passos": len(self.acoes),
            "expandidos": self.expandidos,
            "gerados": self.gerados,
            "tempo_ms": round(self.tempo_ms, 3),
        }


def reconstruir(no: Node) -> list[int]:
    acoes = []
    while no.acao is not None:
        acoes.append(no.acao)
        no = no.pai
    return acoes[::-1]


def a_star(env: IncidentSimEnv, heuristica_fn: HeuristicaFn = heuristica_causa,
           horizonte: int = 30) -> Resultado:
    """Sequência de ações de menor custo até resolver o incidente em andamento.

    Não mexe no `env` recebido. `horizonte` limita a profundidade em minutos.
    """
    if env.estado.incidente is None:
        raise ValueError("não há incidente em andamento")

    t0 = time.perf_counter()
    minutos_ok_inicio = env.estado.minutos_ok
    minuto_inicio = env.estado.minuto
    contador = 0
    raiz = Node(env.clonar(), None, None, 0.0)
    h0 = heuristica_fn(raiz.env.estado)
    abertos = [(h0, h0, contador, raiz)]
    melhor_g = {chave(raiz.env.estado): 0.0}
    expandidos, gerados = 0, 1

    while abertos:
        _, _, _, no = heapq.heappop(abertos)
        if no.fim:
            return Resultado(reconstruir(no), no.g, expandidos, gerados,
                             (time.perf_counter() - t0) * 1000)
        estado = no.env.estado
        if no.g > melhor_g[chave(estado)]:
            continue

        expandidos += 1
        if estado.minuto - minuto_inicio >= horizonte:
            continue
        for acao in ACOES:
            filho_env = no.env.clonar()
            _, recompensa, _, truncated, _ = filho_env.step(acao)
            g = no.g - recompensa
            fim = truncated or filho_env.estado.minutos_ok > minutos_ok_inicio
            if not fim:
                k = chave(filho_env.estado)
                if g >= melhor_g.get(k, math.inf):
                    continue
                melhor_g[k] = g
            h = 0.0 if fim else heuristica_fn(filho_env.estado)
            contador += 1
            heapq.heappush(abertos, (g + h, h, contador, Node(filho_env, no, acao, g, fim)))
            gerados += 1

    raise RuntimeError(f"nenhum plano em {horizonte} minutos")


class AEstrela:
    """O A* como política. Lê o env (a causa real), não o painel."""

    def __init__(self, env: IncidentSimEnv, heuristica_fn: HeuristicaFn = heuristica_causa):
        self.env = env
        self.heuristica_fn = heuristica_fn
        self.plano: list[int] = []
        self.resultados: list[Resultado] = []

    def reset(self) -> None:
        self.plano = []
        self.resultados = []

    def agir(self, obs: dict[str, Any]) -> int:
        if self.env.estado.incidente is None:
            self.plano = []
            return ESPERAR
        if not self.plano:
            resultado = a_star(self.env, self.heuristica_fn)
            self.resultados.append(resultado)
            self.plano = list(resultado.acoes)
        return self.plano.pop(0)
