"""Roda um episódio de uma política e guarda o que aconteceu a cada minuto.

O histórico é a matéria-prima das métricas e da linha do tempo dos incidentes
(lado de Dados): cada linha tem o minuto, a ação, a recompensa e a causa real.
"""

from __future__ import annotations

from typing import Any, Optional

from incidentsim.contrato import ACOES
from incidentsim.env import IncidentSimEnv
from incidentsim.politicas import Politica


def rodar_episodio(env: IncidentSimEnv, politica: Politica, seed: int,
                   options: Optional[dict] = None) -> list[dict[str, Any]]:
    """Roda um episódio inteiro e devolve uma linha por minuto."""
    obs, info = env.reset(seed=seed, options=options)
    politica.reset()
    historico = []
    truncated = terminated = False
    while not (terminated or truncated):
        incidente_antes = info["incidente"]
        acao = politica.agir(obs)
        obs, recompensa, terminated, truncated, info = env.step(acao)
        historico.append({
            "seed": seed,
            "minuto": info["minuto"] - 1,
            "incidente": incidente_antes.name if incidente_antes is not None else None,
            "acao": ACOES[acao],
            "recompensa": recompensa,
            "custo_acao": info["custo_acao"],
            "gold_desatualizado": info["gold_desatualizado"],
            "dado_ruim_no_gold": info["dado_ruim_no_gold"],
        })
    return historico
