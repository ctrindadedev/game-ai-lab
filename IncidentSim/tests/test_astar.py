import pytest

from incidentsim.contrato import (
    ESPERAR,
    QUARENTENA_LOTE,
    REINICIAR_SILVER,
    REPROCESSAR_LOTE,
    ROLLBACK_GATEWAY,
    Incidente,
)
from incidentsim.env import IncidentSimEnv
from incidentsim.politicas.arvore import ArvoreComportamento
from incidentsim.politicas.astar import AEstrela, a_star, heuristica_nula
from incidentsim.rodar import rodar_episodio


def env_com(incidente, seed=0):
    env = IncidentSimEnv(prob_incidente=0.0)
    env.reset(seed=seed, options={"incidente": incidente})
    return env


def envs_no_meio_do_episodio(seeds):
    """Para em cada incidente sorteado, esperando entre eles."""
    for seed in seeds:
        env = IncidentSimEnv()
        env.reset(seed=seed)
        truncated = False
        while not truncated:
            if env.estado.incidente is not None:
                yield env.clonar()
                resultado = a_star(env)
                for acao in resultado.acoes:
                    _, _, _, truncated, _ = env.step(acao)
            else:
                _, _, _, truncated, _ = env.step(ESPERAR)


def test_deploy_ruim_e_um_rollback():
    resultado = a_star(env_com(Incidente.DEPLOY_RUIM))
    assert resultado.acoes == [ROLLBACK_GATEWAY]
    assert resultado.custo == 0.5


def test_api_caiu_so_espera():
    for seed in range(10):
        env = env_com(Incidente.API_CAIU, seed)
        volta = env.estado.api_volta_em
        resultado = a_star(env)
        assert set(resultado.acoes) == {ESPERAR}
        assert resultado.custo == volta - 1


def test_nao_mexe_no_env():
    env = env_com(Incidente.DEPLOY_RUIM)
    antes = env.clonar().estado
    a_star(env)
    assert env.estado == antes


def test_sem_incidente_nao_busca():
    env = IncidentSimEnv()
    env.reset(seed=0)
    with pytest.raises(ValueError):
        a_star(env)


def test_heuristica_admissivel_custo_igual_ao_da_busca_de_custo_uniforme():
    n = 0
    for env in envs_no_meio_do_episodio(range(30)):
        com_h, sem_h = a_star(env), a_star(env, heuristica_nula)
        assert com_h.custo == pytest.approx(sem_h.custo)
        assert com_h.expandidos <= sem_h.expandidos
        n += 1
    assert n > 30


def test_politica_empata_com_o_runbook_nos_incidentes_de_servico():
    """Nos dois incidentes de serviço o runbook já é ótimo."""
    for seed in range(20):
        env = IncidentSimEnv()
        astar = rodar_episodio(env, AEstrela(env), seed=seed)
        runbook = rodar_episodio(IncidentSimEnv(), ArvoreComportamento(), seed=seed)
        assert sum(l["recompensa"] for l in astar) == pytest.approx(
            sum(l["recompensa"] for l in runbook))


def env_de_dados(incidente, seed=0):
    env = IncidentSimEnv(incidentes=tuple(Incidente), prob_incidente=0.0)
    env.reset(seed=seed, options={"incidente": incidente})
    return env


def test_lote_ruim_quarentena_e_reprocessa():
    resultado = a_star(env_de_dados(Incidente.LOTE_RUIM))
    assert resultado.acoes == [QUARENTENA_LOTE, REPROCESSAR_LOTE]


def test_job_falhou_reinicia():
    assert a_star(env_de_dados(Incidente.JOB_FALHOU)).acoes == [REINICIAR_SILVER]


@pytest.mark.xfail(strict=True, reason=(
    "no LOTE_RUIM só existem 2 estados distintos (com e sem quarentena): esperar e "
    "reiniciar voltam ao mesmo nó e são podados, então a busca de custo uniforme "
    "também expande só 2 nós. Decidir: trocar por <= ou tirar o teste"))
def test_heuristica_poupa_nos_no_lote_ruim():
    env = env_de_dados(Incidente.LOTE_RUIM)
    com_h, sem_h = a_star(env), a_star(env, heuristica_nula)
    assert com_h.custo == pytest.approx(sem_h.custo)
    assert com_h.expandidos < sem_h.expandidos


def test_astar_ganha_do_runbook_com_os_quatro_incidentes():
    for seed in range(20):
        env = IncidentSimEnv(incidentes=tuple(Incidente))
        astar = rodar_episodio(env, AEstrela(env), seed=seed)
        runbook = rodar_episodio(IncidentSimEnv(incidentes=tuple(Incidente)),
                                 ArvoreComportamento(), seed=seed)
        assert sum(l["recompensa"] for l in astar) >= sum(l["recompensa"] for l in runbook)

