"""Roda um episódio com a mesma semente para cada política e mostra a linha do tempo.

    python -m incidentsim.demo --seed 7
    python -m incidentsim.demo --seed 7 --politica arvore --tudo

Por padrão só aparecem os minutos com incidente em andamento.
"""

from __future__ import annotations

import argparse
from typing import Any, Callable

from incidentsim.contrato import ACOES, COMPONENTES_OBSERVAVEIS, NOMES_ERRO_GATEWAY, NOMES_STATUS, Incidente
from incidentsim.env import IncidentSimEnv
from incidentsim.politicas import Politica
from incidentsim.politicas.aleatoria import Aleatoria
from incidentsim.politicas.arvore import ArvoreComportamento
from incidentsim.politicas.astar import AEstrela
from incidentsim.politicas.qlearning import QLearning

POLITICAS: dict[str, Callable[[IncidentSimEnv, int], Politica]] = {
    "aleatoria": lambda env, seed: Aleatoria(seed=seed),
    "arvore": lambda env, seed: ArvoreComportamento(),
    "astar": lambda env, seed: AEstrela(env),
    "qlearning": lambda env, seed: QLearning(),
}


def painel(obs: dict[str, Any]) -> str:
    quebrados = [f"{nome}:{NOMES_STATUS[s]}" for nome, s in zip(COMPONENTES_OBSERVAVEIS, obs["status"])
                 if s != 0 and nome != "gold"]
    erro = NOMES_ERRO_GATEWAY[obs["erro_gateway"]]
    val = "alta" if obs["erro_validacao"] else "baixa"
    return f"{' '.join(quebrados) or 'tudo ok':<24} erro:{erro:<3} val:{val:<5} q:{obs['lote_em_quarentena']}"


def rodar(nome: str, seed: int, tudo: bool = False) -> dict:
    env = IncidentSimEnv(incidentes=tuple(Incidente))
    politica = POLITICAS[nome](env, seed)
    obs, info = env.reset(seed=seed)
    politica.reset()

    print(f"\n=== {nome} (seed {seed}) ===")
    total = custo = 0.0
    gold = dado_ruim = incidentes = 0
    truncated = False
    while not truncated:
        incidente = info["incidente"]
        minutos_ok = env.estado.minutos_ok
        linha = f"min {info['minuto']:3d}  {painel(obs)}"
        acao = politica.agir(obs)
        obs, recompensa, _, truncated, info = env.step(acao)
        if tudo or incidente is not None:
            causa = incidente.name if incidente is not None else "-"
            print(f"{linha}  causa:{causa:<11} -> {ACOES[acao]:<16} {recompensa:+.1f}")
        if env.estado.minutos_ok > minutos_ok and info["incidente"] is not None:
            incidentes += 1
        total += recompensa
        custo += info["custo_acao"]
        gold += info["gold_desatualizado"]
        dado_ruim += info["dado_ruim_no_gold"]

    return {"politica": nome, "recompensa": total, "incidentes": incidentes,
            "min_gold_desatualizado": gold, "custo_acoes": custo, "dado_ruim_no_gold": dado_ruim}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--politica", choices=[*POLITICAS, "todas"], default="todas")
    parser.add_argument("--tudo", action="store_true", help="mostra também os minutos sem incidente")
    args = parser.parse_args()

    nomes = list(POLITICAS) if args.politica == "todas" else [args.politica]
    resumos = [rodar(nome, args.seed, args.tudo) for nome in nomes]

    print(f"\n{'política':<10} {'recompensa':>10} {'incidentes':>10} {'min Gold':>9} "
          f"{'custo ações':>11} {'dado ruim':>9}")
    for r in resumos:
        print(f"{r['politica']:<10} {r['recompensa']:>10.1f} {r['incidentes']:>10} "
              f"{r['min_gold_desatualizado']:>9} {r['custo_acoes']:>11.1f} {r['dado_ruim_no_gold']:>9}")


if __name__ == "__main__":
    main()
