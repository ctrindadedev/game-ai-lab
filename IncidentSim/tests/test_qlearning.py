import numpy as np
import pytest

from incidentsim.contrato import (
    ESPERAR,
    QUARENTENA_LOTE,
    REINICIAR_SILVER,
    REPROCESSAR_LOTE,
    ROLLBACK_GATEWAY,
    Incidente,
)
from incidentsim.env import IncidentSimEnv, obs_vazia
from incidentsim.politicas.astar import AEstrela
from incidentsim.politicas.qlearning import (
    SEMENTES_AVALIACAO,
    SEMENTES_POR_AGENTE,
    SEMENTES_VALIDACAO,
    Config,
    QLearning,
    QLearningAgent,
    carregar,
    salvar,
    treinar,
)
from incidentsim.rodar import rodar_episodio

TODOS = tuple(Incidente)


def painel_de(incidente, quarentena=False):
    env = IncidentSimEnv(incidentes=TODOS, prob_incidente=0.0)
    obs, _ = env.reset(seed=0, options={"incidente": incidente})
    if quarentena:
        obs, *_ = env.step(QUARENTENA_LOTE)
    return obs


CONSERTO_POR_PAINEL = [
    (lambda: obs_vazia(), ESPERAR),
    (lambda: painel_de(Incidente.API_CAIU), ESPERAR),
    (lambda: painel_de(Incidente.DEPLOY_RUIM), ROLLBACK_GATEWAY),
    (lambda: painel_de(Incidente.JOB_FALHOU), REINICIAR_SILVER),
    (lambda: painel_de(Incidente.LOTE_RUIM), QUARENTENA_LOTE),
    (lambda: painel_de(Incidente.LOTE_RUIM, quarentena=True), REPROCESSAR_LOTE),
]


def test_blocos_de_sementes_nao_se_misturam():
    treino = range(0, 5 * SEMENTES_POR_AGENTE)
    assert not set(treino) & set(SEMENTES_VALIDACAO)
    assert not set(treino) & set(SEMENTES_AVALIACAO)
    assert not set(SEMENTES_VALIDACAO) & set(SEMENTES_AVALIACAO)


def test_truncated_continua_usando_o_proximo_estado():
    agente = QLearningAgent(2, 1, Config(alpha=1.0, gamma=0.5), seed=0)
    agente.q_table[1, 0] = -10.0
    agente.update(0, 0, -1.0, False, 1)       # truncated não zera o futuro
    assert agente.q_table[0, 0] == -1.0 + 0.5 * -10.0
    agente.update(0, 0, -1.0, True, 1)        # só terminated zera
    assert agente.q_table[0, 0] == -1.0


def test_treino_e_deterministico_pela_semente():
    cfg = Config(episodios=50)
    a, b = treinar(cfg, seed=3), treinar(cfg, seed=3)
    assert np.array_equal(a["q_table"], b["q_table"])
    assert np.array_equal(a["retornos"], b["retornos"])
    assert len(a["aval"]) == 50 // cfg.freq_teste


@pytest.fixture(scope="module")
def treinado():
    return treinar(Config(episodios=1000), seed=0)


@pytest.mark.parametrize("painel, acao", CONSERTO_POR_PAINEL)
def test_aprende_o_conserto_de_cada_painel(treinado, painel, acao):
    assert QLearning(treinado["q_table"]).agir(painel()) == acao


def test_validacao_melhora_com_o_treino(treinado):
    assert treinado["aval"][-1] > treinado["aval"][0]


@pytest.mark.parametrize("painel, acao", CONSERTO_POR_PAINEL)
def test_q_table_salva_no_pacote_tem_a_politica_certa(painel, acao):
    assert QLearning().agir(painel()) == acao


def test_salvar_e_carregar(tmp_path, treinado):
    caminho = tmp_path / "q.npz"
    salvar(caminho, treinado["q_table"], Config(), seed=0)
    assert np.array_equal(carregar(caminho), treinado["q_table"])


def test_q_table_com_formato_errado_e_recusada():
    with pytest.raises(ValueError):
        QLearning(np.zeros((10, 5)))


def test_empata_com_o_astar_com_os_quatro_incidentes():
    for seed in list(SEMENTES_AVALIACAO)[:10]:
        env = IncidentSimEnv(incidentes=TODOS)
        astar = rodar_episodio(env, AEstrela(env), seed=seed)
        ql = rodar_episodio(IncidentSimEnv(incidentes=TODOS), QLearning(), seed=seed)
        assert sum(l["recompensa"] for l in ql) == pytest.approx(sum(l["recompensa"] for l in astar))
