"""Roda as políticas lado a lado, na mesma semente, e expõe o estado para o Prometheus.

    python -m incidentsim.exportador --segundos-por-minuto 1

Cada minuto simulado dura `--segundos-por-minuto` segundos de verdade. Ao fim
de um episódio começa outro, com a semente seguinte.
"""

from __future__ import annotations

import argparse
import time

from prometheus_client import Counter, Gauge, start_http_server

from incidentsim.contrato import ACOES, COMPONENTES, ERRO_500, ERRO_502, Incidente
from incidentsim.demo import POLITICAS
from incidentsim.env import IncidentSimEnv

CODIGO_ERRO_GATEWAY = {ERRO_502: 502, ERRO_500: 500}

STATUS = Gauge("incidentsim_componente_status", "0 = ok, 1 = degradado, 2 = fora",
               ["politica", "componente"])
INCIDENTE = Gauge("incidentsim_incidente_ativo", "1 se é a causa real em andamento",
                  ["politica", "incidente"])
ERRO_GATEWAY = Gauge("incidentsim_erro_gateway", "0, 502 ou 500", ["politica"])
VALIDACAO = Gauge("incidentsim_erro_validacao_alto", "1 se a taxa de erros de validação está alta",
                  ["politica"])
ACAO = Gauge("incidentsim_acao", "Índice da última ação (ver ACOES)", ["politica"])
ACOES_TOTAL = Counter("incidentsim_acoes", "Ações tomadas", ["politica", "acao"])
RECOMPENSA = Gauge("incidentsim_recompensa_acumulada", "Recompensa acumulada no episódio",
                   ["politica"])
GOLD = Gauge("incidentsim_gold_desatualizado", "1 se o Gold está desatualizado", ["politica"])
DADO_RUIM = Counter("incidentsim_dado_ruim_no_gold", "Vezes que dado ruim chegou no Gold",
                    ["politica"])
MINUTO = Gauge("incidentsim_minuto", "Minuto do episódio")
SEMENTE = Gauge("incidentsim_semente", "Semente do episódio")


def publicar(nome: str, env: IncidentSimEnv, acao: int | None, recompensa: float) -> None:
    e = env.estado
    for componente, status in zip(COMPONENTES, e.status):
        STATUS.labels(nome, componente).set(status)
    for incidente in Incidente:
        INCIDENTE.labels(nome, incidente.name).set(int(e.incidente is incidente))
    ERRO_GATEWAY.labels(nome).set(CODIGO_ERRO_GATEWAY.get(e.erro_gateway, 0))
    VALIDACAO.labels(nome).set(e.erro_validacao)
    GOLD.labels(nome).set(int(e.gold_desatualizado))
    RECOMPENSA.labels(nome).set(recompensa)
    if acao is not None:
        ACAO.labels(nome).set(acao)
        ACOES_TOTAL.labels(nome, ACOES[acao]).inc()


def rodar_episodio(nomes: list[str], seed: int, segundos_por_minuto: float) -> None:
    envs = {nome: IncidentSimEnv(incidentes=tuple(Incidente)) for nome in nomes}
    politicas = {nome: POLITICAS[nome](envs[nome], seed) for nome in nomes}
    obs, total = {}, dict.fromkeys(nomes, 0.0)
    for nome in nomes:
        obs[nome], _ = envs[nome].reset(seed=seed)
        politicas[nome].reset()
        DADO_RUIM.labels(nome)
        publicar(nome, envs[nome], None, 0.0)
    SEMENTE.set(seed)

    truncated = False
    while not truncated:
        MINUTO.set(envs[nomes[0]].estado.minuto)
        time.sleep(segundos_por_minuto)
        for nome in nomes:
            acao = politicas[nome].agir(obs[nome])
            obs[nome], recompensa, _, truncated, info = envs[nome].step(acao)
            total[nome] += recompensa
            if info["dado_ruim_no_gold"]:
                DADO_RUIM.labels(nome).inc()
            publicar(nome, envs[nome], acao, total[nome])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--politicas", nargs="+", choices=list(POLITICAS), default=list(POLITICAS))
    parser.add_argument("--segundos-por-minuto", type=float, default=1.0)
    parser.add_argument("--porta", type=int, default=8000)
    args = parser.parse_args()

    start_http_server(args.porta)
    print(f"métricas em http://localhost:{args.porta}/metrics", flush=True)
    seed = args.seed
    while True:
        print(f"episódio com a semente {seed}", flush=True)
        rodar_episodio(args.politicas, seed, args.segundos_por_minuto)
        seed += 1


if __name__ == "__main__":
    main()
