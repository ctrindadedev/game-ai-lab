"""Transforma o painel (o `Dict` do env) num único inteiro, para a Q-table (decisão 7).

Todos os campos do painel já são discretos, então não há faixas para escolher:
cada campo vira um dígito de um número em base mista, com as raízes tiradas do
`observation_space`. Com o painel atual:

    status (3 níveis × 5 componentes) · erro_gateway (3) · erro_validacao (2)
    · lote_em_quarentena (2)  =  3⁵ · 3 · 2 · 2  =  2916 estados

O primeiro dígito é o menos significativo, então o painel com tudo ok vira 0.
Com um incidente por vez, só 6 desses estados acontecem de verdade: tudo ok,
API caiu (502), deploy ruim (500), job falhou, lote ruim e lote ruim em
quarentena (medido com a política aleatória em 2000 episódios). A Q-table
continua com 2916 linhas porque é pequena e não depende dessa contagem.

Dois jeitos de usar:
    `CodificadorPainel`  dentro de uma política que recebe o painel cru
                         (como o `rodar_episodio` entrega)
    `PainelDiscreto`     wrapper do Gymnasium, para o laço de treino
"""

from __future__ import annotations

from typing import Any

import gymnasium as gym
import numpy as np
from gymnasium import spaces

# Ordem fixa dos campos: o `spaces.Dict` ordena as chaves sozinho, e a
# codificação não pode depender disso.
CAMPOS = ("status", "erro_gateway", "erro_validacao", "lote_em_quarentena")


def _raizes_do_campo(espaco: spaces.Space) -> list[int]:
    if isinstance(espaco, spaces.Discrete):
        if espaco.start != 0:
            raise ValueError("Discrete precisa começar em 0")
        return [int(espaco.n)]
    if isinstance(espaco, spaces.MultiDiscrete):
        if espaco.nvec.ndim != 1 or np.any(espaco.start != 0):
            raise ValueError("MultiDiscrete precisa ser 1D e começar em 0")
        return [int(n) for n in espaco.nvec]
    raise TypeError(f"campo do painel não é discreto: {espaco!r}")


class CodificadorPainel:
    """Codifica e decodifica o painel em base mista."""

    def __init__(self, observation_space: spaces.Dict):
        if set(observation_space.spaces) != set(CAMPOS):
            raise ValueError(f"o painel precisa ter os campos {CAMPOS}, "
                             f"veio {tuple(observation_space.spaces)}")
        self.observation_space = observation_space
        self.tamanhos = {c: len(_raizes_do_campo(observation_space[c])) for c in CAMPOS}
        self.raizes = np.array([r for c in CAMPOS for r in _raizes_do_campo(observation_space[c])],
                               dtype=np.int64)
        self.pesos = np.concatenate(([1], np.cumprod(self.raizes[:-1]))).astype(np.int64)
        self.n_estados = int(np.prod(self.raizes))

    def digitos(self, obs: dict[str, Any]) -> np.ndarray:
        return np.concatenate([np.atleast_1d(np.asarray(obs[c], dtype=np.int64)) for c in CAMPOS])

    def codificar(self, obs: dict[str, Any]) -> int:
        d = self.digitos(obs)
        if d.shape != self.raizes.shape or np.any(d < 0) or np.any(d >= self.raizes):
            raise ValueError(f"painel fora do observation_space: {obs!r}")
        return int(d @ self.pesos)

    def decodificar(self, estado: int) -> dict[str, Any]:
        """Inverso de `codificar`, útil para ler a Q-table na análise."""
        if not 0 <= estado < self.n_estados:
            raise ValueError(f"estado fora de 0..{self.n_estados - 1}: {estado}")
        d = (estado // self.pesos) % self.raizes
        obs, i = {}, 0
        for c in CAMPOS:
            n = self.tamanhos[c]
            if isinstance(self.observation_space[c], spaces.MultiDiscrete):
                obs[c] = d[i:i + n].copy()
            else:
                obs[c] = int(d[i])
            i += n
        return obs


class PainelDiscreto(gym.ObservationWrapper):
    """O env com o painel já codificado: `observation_space` vira `Discrete(n_estados)`."""

    def __init__(self, env: gym.Env):
        super().__init__(env)
        self.codificador = CodificadorPainel(env.observation_space)
        self.observation_space = spaces.Discrete(self.codificador.n_estados)

    def observation(self, observation: dict[str, Any]) -> int:
        return self.codificador.codificar(observation)
