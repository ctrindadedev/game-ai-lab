"""Pipeline dos experimentos (decisão 9), em camadas Bronze, Silver e Gold.

    python -m incidentsim.experimentos                 # protocolo completo
    python -m incidentsim.experimentos --rapido        # versão curta, para testar

Etapas
    1. Treino do Q-learning: `sementes_agente` agentes × `episodios_treino`,
       com teste guloso a cada `freq_teste` episódios.
    2. Avaliação: as 4 políticas no mesmo bloco SEMENTES_AVALIACAO, com o env
       criado com os 4 incidentes. O Q-learning é avaliado uma vez para cada
       agente treinado, então a variação entre treinos também aparece.

Saídas, em `--saida` (padrão `resultados/`)
    bronze/minutos.csv.gz         uma linha por minuto de cada episódio avaliado
                                  (o que a política viu, fez e pagou)
    silver/episodios.csv          uma linha por episódio avaliado
    silver/incidentes.csv         uma linha por incidente: começo, fim, minutos de
                                  Gold desatualizado, ações e dado ruim
    silver/treino_retornos.csv    retorno de cada episódio de treino
    silver/treino_validacao.csv   validação gulosa a cada `freq_teste` episódios
    gold/resumo_politicas.csv     média ± desvio padrão por política
    gold/por_incidente.csv        política × tipo de incidente (tempo até resolver etc.)
    gold/qlearning_por_agente.csv avaliação de cada agente treinado
    gold/curva_aprendizado.csv    média ± desvio padrão da validação entre agentes
    qtables/agente_<k>.npz        Q-table de cada agente
    config.json                   parâmetros usados

Como um incidente é contado
    Um incidente começa no minuto em que o env o sorteia e termina no minuto em
    que a ação ou o tempo o resolve (`minutos_ok` aumenta nesse passo, mesmo que
    outro incidente comece logo em seguida). O minuto do Gold desatualizado vai
    para o incidente em andamento no fim do minuto; a ação e o dado ruim vão para
    o incidente que estava em andamento quando a política agiu.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd

from incidentsim.contrato import ACOES, CONSERTO, ESPERAR, Incidente
from incidentsim.discretizacao import CodificadorPainel
from incidentsim.env import IncidentSimEnv
from incidentsim.politicas import Politica
from incidentsim.politicas.aleatoria import Aleatoria
from incidentsim.politicas.arvore import ArvoreComportamento
from incidentsim.politicas.astar import AEstrela
from incidentsim.politicas.qlearning import (
    SEMENTES_AVALIACAO,
    Config,
    QLearning,
    salvar,
    treinar_sementes,
)

POLITICAS = ("aleatoria", "arvore", "astar", "qlearning")
TODOS = tuple(Incidente)


@dataclass(frozen=True)
class Protocolo:
    sementes_agente: int = 5
    episodios_treino: int = 5000
    freq_teste: int = 25
    sementes_avaliacao: tuple[int, ...] = tuple(SEMENTES_AVALIACAO)
    cfg: Config = field(default_factory=Config)

    def cfg_treino(self) -> Config:
        return Config(**{**asdict(self.cfg), "episodios": self.episodios_treino,
                         "freq_teste": self.freq_teste})


PROTOCOLO_RAPIDO = Protocolo(sementes_agente=2, episodios_treino=200,
                             sementes_avaliacao=tuple(SEMENTES_AVALIACAO)[:20])


# --- um episódio ----------------------------------------------------------

def criar_politica(nome: str, env: IncidentSimEnv, seed: int,
                   q_table: Optional[np.ndarray] = None) -> Politica:
    if nome == "aleatoria":
        return Aleatoria(seed=seed)
    if nome == "arvore":
        return ArvoreComportamento()
    if nome == "astar":
        return AEstrela(env)
    if nome == "qlearning":
        return QLearning(q_table)
    raise ValueError(f"política desconhecida: {nome}")


def rodar_episodio_detalhado(env: IncidentSimEnv, politica: Politica, seed: int
                             ) -> tuple[list[dict], list[dict]]:
    """Roda um episódio e devolve (linhas por minuto, linhas por incidente)."""
    codificador = CodificadorPainel(env.observation_space)
    obs, info = env.reset(seed=seed)
    politica.reset()
    minutos, incidentes = [], []
    aberto: Optional[dict[str, Any]] = None

    def abrir(incidente: Incidente, minuto: int) -> dict[str, Any]:
        return {"incidente": incidente.name, "inicio": minuto, "fim": None, "resolvido": False,
                "min_gold_desatualizado": 0, "acoes": 0, "custo_acoes": 0.0,
                "dado_ruim_no_gold": 0, "primeira_acao": None}

    if info["incidente"] is not None:
        aberto = abrir(info["incidente"], 0)

    truncated = terminated = False
    while not (terminated or truncated):
        minuto = env.estado.minuto
        antes = info["incidente"]
        ok_antes = env.estado.minutos_ok
        estado = codificador.codificar(obs)

        acao = politica.agir(obs)
        obs, recompensa, terminated, truncated, info = env.step(acao)
        depois = info["incidente"]
        terminou = antes is not None and (depois is None or env.estado.minutos_ok > ok_antes)
        comecou = depois is not None and (antes is None or terminou)

        minutos.append({
            "seed": seed, "minuto": minuto, "estado": estado,
            "incidente": antes.name if antes is not None else None,
            "acao": ACOES[acao], "recompensa": recompensa, "custo_acao": info["custo_acao"],
            "gold_desatualizado": info["gold_desatualizado"],
            "dado_ruim_no_gold": info["dado_ruim_no_gold"],
        })

        if aberto is not None:
            if aberto["primeira_acao"] is None:
                aberto["primeira_acao"] = ACOES[acao]
            if acao != ESPERAR:
                aberto["acoes"] += 1
            aberto["custo_acoes"] += info["custo_acao"]
            aberto["dado_ruim_no_gold"] += int(info["dado_ruim_no_gold"])
        if terminou:
            aberto.update(fim=minuto, resolvido=True)
            incidentes.append(aberto)
            aberto = None
        if comecou:
            aberto = abrir(depois, minuto)
        if aberto is not None and info["gold_desatualizado"]:
            aberto["min_gold_desatualizado"] += 1

    if aberto is not None:
        aberto["fim"] = env.estado.minuto - 1
        incidentes.append(aberto)
    for i in incidentes:
        i["seed"] = seed
    return minutos, incidentes


def resumo_episodio(minutos: list[dict], incidentes: list[dict]) -> dict[str, Any]:
    return {
        "seed": minutos[0]["seed"],
        "recompensa": sum(m["recompensa"] for m in minutos),
        "incidentes": len(incidentes),
        "resolvidos": sum(i["resolvido"] for i in incidentes),
        "min_gold_desatualizado": sum(m["gold_desatualizado"] for m in minutos),
        "acoes": sum(m["acao"] != ACOES[ESPERAR] for m in minutos),
        "custo_acoes": sum(m["custo_acao"] for m in minutos),
        "dado_ruim_no_gold": sum(m["dado_ruim_no_gold"] for m in minutos),
    }


# --- avaliação --------------------------------------------------------------

def _avaliar(tarefa) -> tuple[list[dict], list[dict], list[dict]]:
    nome, agente, q_table, sementes = tarefa
    marca = {"politica": nome, "agente": agente}
    minutos, episodios, incidentes = [], [], []
    for seed in sementes:
        env = IncidentSimEnv(incidentes=TODOS)
        m, i = rodar_episodio_detalhado(env, criar_politica(nome, env, seed, q_table), seed)
        minutos += [{**marca, **x} for x in m]
        incidentes += [{**marca, **x} for x in i]
        episodios.append({**marca, **resumo_episodio(m, i)})
    return minutos, episodios, incidentes


def avaliar_politicas(q_tables: list[np.ndarray], sementes, processos: Optional[int] = None,
                      blocos: int = 4) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Roda as 4 políticas nas mesmas sementes. Devolve (minutos, episodios, incidentes)."""
    sementes = list(sementes)
    partes = [sementes[i::blocos] for i in range(blocos) if sementes[i::blocos]]
    tarefas = []
    for nome in POLITICAS:
        agentes = list(enumerate(q_tables)) if nome == "qlearning" else [(-1, None)]
        for agente, q in agentes:
            tarefas += [(nome, agente, q, parte) for parte in partes]

    minutos, episodios, incidentes = [], [], []
    with ProcessPoolExecutor(max_workers=processos) as pool:
        for m, e, i in pool.map(_avaliar, tarefas):
            minutos += m
            episodios += e
            incidentes += i
    chave = ["politica", "agente", "seed"]
    return (pd.DataFrame(minutos).sort_values(chave + ["minuto"], kind="stable", ignore_index=True),
            pd.DataFrame(episodios).sort_values(chave, kind="stable", ignore_index=True),
            pd.DataFrame(incidentes).sort_values(chave + ["inicio"], kind="stable",
                                                 ignore_index=True))


# --- treino -----------------------------------------------------------------

def tabelas_de_treino(resultados: list[dict], freq_teste: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    retornos, validacao = [], []
    for r in resultados:
        n = len(r["retornos"])
        retornos.append(pd.DataFrame({"agente": r["seed"], "episodio": np.arange(1, n + 1),
                                      "retorno": r["retornos"], "epsilon": r["epsilon"]}))
        k = len(r["aval"])
        validacao.append(pd.DataFrame({"agente": r["seed"],
                                       "episodio": np.arange(1, k + 1) * freq_teste,
                                       "recompensa_gulosa": r["aval"], "trocas": r["trocas"],
                                       "alpha_medio": r["alpha_medio"]}))
    return pd.concat(retornos, ignore_index=True), pd.concat(validacao, ignore_index=True)


# --- gold -------------------------------------------------------------------

def _media_dp(df: pd.DataFrame, por: list[str], colunas: list[str]) -> pd.DataFrame:
    g = df.groupby(por)[colunas].agg(["mean", "std"])
    g.columns = [f"{c}_{'media' if s == 'mean' else 'dp'}" for c, s in g.columns]
    return g


def gold(episodios: pd.DataFrame, incidentes: pd.DataFrame, validacao: pd.DataFrame
         ) -> dict[str, pd.DataFrame]:
    metricas = ["recompensa", "min_gold_desatualizado", "custo_acoes", "acoes",
                "incidentes", "dado_ruim_no_gold"]
    resumo = _media_dp(episodios, ["politica"], metricas)
    resumo.insert(0, "episodios", episodios.groupby("politica").size())
    resumo = resumo.reindex(POLITICAS).reset_index()

    inc = incidentes.assign(dado_ruim=incidentes["dado_ruim_no_gold"] > 0,
                            conserto_direto=incidentes["acoes"] <= _acoes_minimas(incidentes))
    por_inc = _media_dp(inc, ["politica", "incidente"], ["min_gold_desatualizado", "acoes"])
    extra = inc.groupby(["politica", "incidente"]).agg(
        n=("resolvido", "size"), taxa_resolvido=("resolvido", "mean"),
        taxa_dado_ruim=("dado_ruim", "mean"), taxa_conserto_direto=("conserto_direto", "mean"))
    por_inc = extra.join(por_inc).reset_index()
    por_inc["politica"] = pd.Categorical(por_inc["politica"], POLITICAS, ordered=True)
    por_inc = por_inc.sort_values(["politica", "incidente"], ignore_index=True)

    ql = episodios[episodios["politica"] == "qlearning"]
    por_agente = _media_dp(ql, ["agente"], ["recompensa", "min_gold_desatualizado"]).reset_index()

    curva = validacao.groupby("episodio")["recompensa_gulosa"].agg(
        media="mean", dp="std", minimo="min", maximo="max").reset_index()

    return {"resumo_politicas": resumo, "por_incidente": por_inc,
            "qlearning_por_agente": por_agente, "curva_aprendizado": curva}


def _acoes_minimas(incidentes: pd.DataFrame) -> pd.Series:
    """Quantas ações o conserto certo de cada incidente leva (ver CONSERTO)."""
    minimas = {i.name: sum(a != ESPERAR for a in CONSERTO[i]) for i in Incidente}
    return incidentes["incidente"].map(minimas)


# --- tudo junto -------------------------------------------------------------

def rodar(protocolo: Protocolo, saida: Path, processos: Optional[int] = None,
          salvar_bronze: bool = True) -> dict[str, pd.DataFrame]:
    saida = Path(saida)
    for pasta in ("bronze", "silver", "gold", "qtables"):
        (saida / pasta).mkdir(parents=True, exist_ok=True)

    cfg = protocolo.cfg_treino()
    print(f"treinando {protocolo.sementes_agente} agentes × {cfg.episodios} episódios", flush=True)
    treinos = treinar_sementes(cfg, range(protocolo.sementes_agente), processos)
    for r in treinos:
        salvar(saida / "qtables" / f"agente_{r['seed']}.npz", r["q_table"], cfg, r["seed"])
    retornos, validacao = tabelas_de_treino(treinos, cfg.freq_teste)

    print(f"avaliando {len(POLITICAS)} políticas em {len(protocolo.sementes_avaliacao)} sementes",
          flush=True)
    minutos, episodios, incidentes = avaliar_politicas(
        [r["q_table"] for r in treinos], protocolo.sementes_avaliacao, processos)

    tabelas = {"episodios": episodios, "incidentes": incidentes,
               "treino_retornos": retornos, "treino_validacao": validacao}
    if salvar_bronze:
        minutos.to_csv(saida / "bronze" / "minutos.csv.gz", index=False)
    for nome, df in tabelas.items():
        df.to_csv(saida / "silver" / f"{nome}.csv", index=False)
    tabelas_gold = gold(episodios, incidentes, validacao)
    for nome, df in tabelas_gold.items():
        df.to_csv(saida / "gold" / f"{nome}.csv", index=False)

    config = {**asdict(protocolo), "cfg": asdict(cfg)}
    config["sementes_avaliacao"] = [min(protocolo.sementes_avaliacao),
                                    max(protocolo.sementes_avaliacao)]
    (saida / "config.json").write_text(json.dumps(config, indent=2, ensure_ascii=False),
                                       encoding="utf-8")
    return {"minutos": minutos, **tabelas, **tabelas_gold}


def main() -> None:
    parser = argparse.ArgumentParser(description="Treina o Q-learning e avalia as 4 políticas.")
    parser.add_argument("--saida", type=Path, default=Path("resultados"))
    parser.add_argument("--rapido", action="store_true", help="protocolo curto, para testar")
    parser.add_argument("--processos", type=int, default=None)
    parser.add_argument("--sem-bronze", action="store_true", help="não salva a tabela por minuto")
    args = parser.parse_args()

    protocolo = PROTOCOLO_RAPIDO if args.rapido else Protocolo()
    t = rodar(protocolo, args.saida, args.processos, salvar_bronze=not args.sem_bronze)
    pd.set_option("display.width", 200)
    print(t["resumo_politicas"][["politica", "episodios", "recompensa_media", "recompensa_dp",
                                 "min_gold_desatualizado_media", "dado_ruim_no_gold_media"]]
          .round(2).to_string(index=False))
    print(f"resultados em {args.saida.resolve()}")


if __name__ == "__main__":
    main()
