"""Especificação dos incidentes de dados, escrita antes da implementação.

Os testes marcados com `pendente_dados` falham enquanto `dados.py` não existe.
O xfail é estrito: quando a implementação passar num teste, o pytest acusa, e
o marcador sai daquele teste.

Só o que já foi decidido (README e PLANEJAMENTO) está fixado aqui: sintomas no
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

pendente_dados = pytest.mark.xfail(raises=NotImplementedError, strict=True,
                                   reason="incidentes de dados ainda não implementados em dados.py")

SILVER = COMPONENTES_OBSERVAVEIS.index("silver")
GOLD = COMPONENTES_OBSERVAVEIS.index("gold")


def env_com(incidente, seed=0):
    env = IncidentSimEnv(incidentes=tuple(Incidente), prob_incidente=0.0)
    obs, info = env.reset(seed=seed, options={"incidente": incidente})
    return env, obs, info


@pendente_dados
def test_lote_ruim_aparece_como_silver_degradado_com_validacao_alta():
    _, obs, info = env_com(Incidente.LOTE_RUIM)
    assert info["incidente"] is Incidente.LOTE_RUIM
    assert obs["status"][SILVER] == DEGRADADO
    assert obs["status"][GOLD] == DEGRADADO
    assert obs["erro_validacao"] == ALTO
    assert obs["lote_em_quarentena"] == 0


@pendente_dados
def test_job_falhou_aparece_como_silver_degradado_com_validacao_baixa():
    _, obs, info = env_com(Incidente.JOB_FALHOU)
    assert info["incidente"] is Incidente.JOB_FALHOU
    assert obs["status"][SILVER] == DEGRADADO
    assert obs["erro_validacao"] == BAIXO


@pendente_dados
def test_job_falhou_reiniciar_resolve():
    env, _, _ = env_com(Incidente.JOB_FALHOU)
    obs, recompensa, _, _, info = env.step(REINICIAR_SILVER)
    assert info["incidente"] is None
    assert obs["status"][SILVER] == OK
    assert recompensa == -0.5


@pendente_dados
def test_lote_ruim_nao_resolve_esperando_nem_reiniciando():
    env, _, _ = env_com(Incidente.LOTE_RUIM)
    for acao in [ESPERAR] * 10 + [REINICIAR_SILVER]:
        obs, _, _, _, info = env.step(acao)
        assert info["incidente"] is Incidente.LOTE_RUIM
        assert obs["status"][SILVER] == DEGRADADO
        assert not info["dado_ruim_no_gold"]


@pendente_dados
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


@pendente_dados
def test_reprocessar_sem_quarentena_manda_dado_ruim_para_o_gold():
    env, _, _ = env_com(Incidente.LOTE_RUIM)
    _, recompensa, _, _, info = env.step(REPROCESSAR_LOTE)
    assert info["dado_ruim_no_gold"]
    assert recompensa <= -0.5 + PENALIDADE_DADO_RUIM


@pendente_dados
def test_episodios_com_os_quatro_incidentes_rodam_ate_o_fim():
    vistos = set()
    for seed in range(10):
        linhas = rodar_episodio(IncidentSimEnv(incidentes=tuple(Incidente)),
                                ArvoreComportamento(), seed=seed)
        assert len(linhas) == DURACAO_EPISODIO
        vistos |= {l["incidente"] for l in linhas}
    assert {"LOTE_RUIM", "JOB_FALHOU"} <= vistos
