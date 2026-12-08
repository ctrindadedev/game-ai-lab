"""Incidentes de dados: LOTE_RUIM e JOB_FALHOU.

A primeira parte é a especificação escrita antes da implementação. Só o que já foi decidido (README e PLANEJAMENTO) está fixado aqui: sintomas no
painel, conserto certo de cada incidente e a penalidade de reprocessar sem
quarentena. Como o lado de Dados guarda o estado interno fica livre.
"""

import pytest

from incidentsim.contrato import (
    ALTO,
    BAIXO,
    COMPONENTES_OBSERVAVEIS,
    DEGRADADO,
    DURACAO_EPISODIO,
    ESPERAR,
    OK,
    PENALIDADE_DADO_RUIM,
    QUARENTENA_LOTE,
    REINICIAR_SILVER,
    REPROCESSAR_LOTE,
    Incidente,
)
from incidentsim.env import IncidentSimEnv
from incidentsim.politicas.arvore import ArvoreComportamento
from incidentsim.rodar import rodar_episodio

SILVER = COMPONENTES_OBSERVAVEIS.index("silver")
GOLD = COMPONENTES_OBSERVAVEIS.index("gold")


def env_com(incidente, seed=0):
    env = IncidentSimEnv(incidentes=tuple(Incidente), prob_incidente=0.0)
    obs, info = env.reset(seed=seed, options={"incidente": incidente})
    return env, obs, info


def test_lote_ruim_aparece_como_silver_degradado_com_validacao_alta():
    _, obs, info = env_com(Incidente.LOTE_RUIM)
    assert info["incidente"] is Incidente.LOTE_RUIM
    assert obs["status"][SILVER] == DEGRADADO
    assert obs["status"][GOLD] == DEGRADADO
    assert obs["erro_validacao"] == ALTO
    assert obs["lote_em_quarentena"] == 0


def test_job_falhou_aparece_como_silver_degradado_com_validacao_baixa():
    _, obs, info = env_com(Incidente.JOB_FALHOU)
    assert info["incidente"] is Incidente.JOB_FALHOU
    assert obs["status"][SILVER] == DEGRADADO
    assert obs["erro_validacao"] == BAIXO


def test_job_falhou_reiniciar_resolve():
    env, _, _ = env_com(Incidente.JOB_FALHOU)
    obs, recompensa, _, _, info = env.step(REINICIAR_SILVER)
    assert info["incidente"] is None
    assert obs["status"][SILVER] == OK
    assert recompensa == -0.5


def test_lote_ruim_nao_resolve_esperando_nem_reiniciando():
    env, _, _ = env_com(Incidente.LOTE_RUIM)
    for acao in [ESPERAR] * 10 + [REINICIAR_SILVER]:
        obs, _, _, _, info = env.step(acao)
        assert info["incidente"] is Incidente.LOTE_RUIM
        assert obs["status"][SILVER] == DEGRADADO
        assert not info["dado_ruim_no_gold"]


def test_lote_ruim_quarentena_depois_reprocessar_resolve():
    env, _, _ = env_com(Incidente.LOTE_RUIM)
    obs, _, _, _, info = env.step(QUARENTENA_LOTE)
    assert info["incidente"] is Incidente.LOTE_RUIM
    assert obs["lote_em_quarentena"] == 1
    assert obs["status"][SILVER] == DEGRADADO

    obs, recompensa, _, _, info = env.step(REPROCESSAR_LOTE)
    assert info["incidente"] is None
    assert not info["dado_ruim_no_gold"]
    assert obs["status"][SILVER] == OK
    assert obs["erro_validacao"] == BAIXO
    assert obs["lote_em_quarentena"] == 0
    assert recompensa == -0.5


def test_reprocessar_sem_quarentena_manda_dado_ruim_para_o_gold():
    env, _, _ = env_com(Incidente.LOTE_RUIM)
    _, recompensa, _, _, info = env.step(REPROCESSAR_LOTE)
    assert info["dado_ruim_no_gold"]
    assert recompensa <= -0.5 + PENALIDADE_DADO_RUIM


def test_episodios_com_os_quatro_incidentes_rodam_ate_o_fim():
    vistos = set()
    for seed in range(10):
        linhas = rodar_episodio(IncidentSimEnv(incidentes=tuple(Incidente)),
                                ArvoreComportamento(), seed=seed)
        assert len(linhas) == DURACAO_EPISODIO
        vistos |= {l["incidente"] for l in linhas}
    assert {"LOTE_RUIM", "JOB_FALHOU"} <= vistos


# Escolhas do lado de Dados que a especificação deixou em aberto.

def test_reprocessar_sem_quarentena_resolve_o_incidente_mas_cobra_o_dado_ruim():
    env, _, _ = env_com(Incidente.LOTE_RUIM)
    obs, recompensa, _, _, info = env.step(REPROCESSAR_LOTE)
    assert info["incidente"] is None
    assert obs["status"][SILVER] == OK
    assert recompensa == -0.5 + PENALIDADE_DADO_RUIM
    _, _, _, _, info = env.step(ESPERAR)
    assert not info["dado_ruim_no_gold"]


def test_job_falhou_nao_resolve_com_as_acoes_do_lote():
    env, _, _ = env_com(Incidente.JOB_FALHOU)
    for acao in [ESPERAR, QUARENTENA_LOTE, REPROCESSAR_LOTE]:
        obs, _, _, _, info = env.step(acao)
        assert info["incidente"] is Incidente.JOB_FALHOU
        assert obs["lote_em_quarentena"] == 0
        assert not info["dado_ruim_no_gold"]


@pytest.mark.parametrize("acao", [QUARENTENA_LOTE, REPROCESSAR_LOTE, REINICIAR_SILVER])
def test_acao_de_dados_sem_incidente_so_custa(acao):
    env, obs, _ = env_com(Incidente.DEPLOY_RUIM)
    env.estado.incidente = None
    env.estado.status = [OK] * len(env.estado.status)
    obs, recompensa, _, _, info = env.step(acao)
    assert recompensa == -0.5
    assert obs["lote_em_quarentena"] == 0
    assert not info["dado_ruim_no_gold"]


@pytest.mark.parametrize("incidente", list(Incidente))
def test_gold_desatualizado_enquanto_a_cadeia_nao_esta_ok(incidente):
    env, obs, info = env_com(incidente)
    assert info["gold_desatualizado"]
    assert obs["status"][GOLD] == DEGRADADO
