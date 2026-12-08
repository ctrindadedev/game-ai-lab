import json

import pandas as pd
import pytest

from incidentsim.contrato import Incidente
from incidentsim.env import IncidentSimEnv
from incidentsim.experimentos import (
    POLITICAS,
    Protocolo,
    criar_politica,
    rodar,
    rodar_episodio_detalhado,
)
from incidentsim.politicas.qlearning import SEMENTES_AVALIACAO
from incidentsim.rodar import rodar_episodio

SEMENTES = tuple(SEMENTES_AVALIACAO)[:6]


@pytest.fixture(scope="module")
def resultado(tmp_path_factory):
    saida = tmp_path_factory.mktemp("resultados")
    protocolo = Protocolo(sementes_agente=2, episodios_treino=100, sementes_avaliacao=SEMENTES)
    return saida, rodar(protocolo, saida, processos=2)


def test_gera_as_tres_camadas(resultado):
    saida, _ = resultado
    for arquivo in ["bronze/minutos.csv.gz", "silver/episodios.csv", "silver/incidentes.csv",
                    "silver/treino_retornos.csv", "silver/treino_validacao.csv",
                    "gold/resumo_politicas.csv", "gold/por_incidente.csv",
                    "gold/qlearning_por_agente.csv", "gold/curva_aprendizado.csv",
                    "qtables/agente_0.npz", "qtables/agente_1.npz", "config.json"]:
        assert (saida / arquivo).exists(), arquivo
    config = json.loads((saida / "config.json").read_text(encoding="utf-8"))
    assert config["cfg"]["episodios"] == 100


def test_todas_as_politicas_nas_mesmas_sementes(resultado):
    _, t = resultado
    ep = t["episodios"]
    for nome in POLITICAS:
        sementes = ep[ep["politica"] == nome].groupby("agente")["seed"].apply(tuple)
        assert all(s == SEMENTES for s in sementes)
    assert sorted(ep[ep["politica"] == "qlearning"]["agente"].unique()) == [0, 1]
    assert len(t["minutos"]) == len(ep) * 120


def test_silver_bate_com_o_bronze(resultado):
    _, t = resultado
    chave = ["politica", "agente", "seed"]
    por_minuto = t["minutos"].groupby(chave)[["recompensa", "gold_desatualizado"]].sum()
    ep = t["episodios"].set_index(chave)
    assert (por_minuto["recompensa"] - ep["recompensa"]).abs().max() < 1e-9
    assert (por_minuto["gold_desatualizado"] == ep["min_gold_desatualizado"]).all()


def test_minutos_de_gold_dos_incidentes_somam_o_do_episodio(resultado):
    _, t = resultado
    chave = ["politica", "agente", "seed"]
    inc = t["incidentes"].groupby(chave)["min_gold_desatualizado"].sum()
    ep = t["episodios"].set_index(chave)["min_gold_desatualizado"]
    assert (inc.reindex(ep.index, fill_value=0) == ep).all()


def test_gold_tem_uma_linha_por_politica(resultado):
    _, t = resultado
    assert list(t["resumo_politicas"]["politica"]) == list(POLITICAS)
    assert len(t["curva_aprendizado"]) == 100 // 25


@pytest.mark.parametrize("nome", ["aleatoria", "arvore", "astar"])
def test_episodio_detalhado_igual_ao_rodar_episodio(nome):
    seed = SEMENTES[0]
    env = IncidentSimEnv(incidentes=tuple(Incidente))
    minutos, _ = rodar_episodio_detalhado(env, criar_politica(nome, env, seed), seed)
    env2 = IncidentSimEnv(incidentes=tuple(Incidente))
    ref = rodar_episodio(env2, criar_politica(nome, env2, seed), seed)
    assert [m["acao"] for m in minutos] == [r["acao"] for r in ref]
    assert [m["recompensa"] for m in minutos] == [r["recompensa"] for r in ref]
    assert [m["incidente"] for m in minutos] == [r["incidente"] for r in ref]


def test_incidente_seguido_de_outro_no_mesmo_minuto_conta_como_dois():
    # com o runbook na semente 200019, o lote ruim termina no minuto 11 e um JOB_FALHOU começa no mesmo minuto
    env = IncidentSimEnv(incidentes=tuple(Incidente))
    _, incidentes = rodar_episodio_detalhado(env, criar_politica("arvore", env, 200019), 200019)
    df = pd.DataFrame(incidentes)
    lote = df[(df["incidente"] == "LOTE_RUIM") & (df["fim"] == 11)]
    job = df[(df["incidente"] == "JOB_FALHOU") & (df["inicio"] == 11)]
    assert len(lote) == 1 and len(job) == 1
    assert lote.iloc[0]["resolvido"]
