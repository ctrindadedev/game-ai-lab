"""Árvore de comportamento (o runbook)."""

import itertools

import pytest

import numpy as np

from incidentsim.contrato import (
    ACOES,
    ALTO,
    BAIXO,
    COMPONENTES_OBSERVAVEIS,
    DEGRADADO,
    ERRO_500,
    ERRO_502,
    ERRO_NENHUM,
    ESPERAR,
    FORA,
    OK,
    QUARENTENA_LOTE,
    REINICIAR_SILVER,
    REPROCESSAR_LOTE,
    ROLLBACK_GATEWAY,
    Incidente,
)
from incidentsim.env import IncidentSimEnv, obs_vazia
from incidentsim.politicas.aleatoria import Aleatoria
from incidentsim.politicas.arvore import ArvoreComportamento, desenhar
from incidentsim.rodar import rodar_episodio

SILVER = COMPONENTES_OBSERVAVEIS.index("silver")
GOLD = COMPONENTES_OBSERVAVEIS.index("gold")


def painel(silver=OK, erro_validacao=BAIXO, quarentena=0, **outros):
    obs = obs_vazia()
    obs["status"][SILVER] = silver
    if silver != OK:
        obs["status"][GOLD] = DEGRADADO
    obs["erro_validacao"] = erro_validacao
    obs["lote_em_quarentena"] = quarentena
    obs.update(outros)
    return obs


def rodar_incidente(incidente, seed=0, limite=30):
    """Roda o runbook num incidente forçado até resolver. Devolve as ações."""
    env = IncidentSimEnv(prob_incidente=0.0)
    obs, info = env.reset(seed=seed, options={"incidente": incidente})
    arvore = ArvoreComportamento()
    acoes = []
    while info["incidente"] is not None:
        assert len(acoes) < limite, "o runbook não resolveu o incidente"
        acao = arvore.agir(obs)
        acoes.append(acao)
        obs, _, _, _, info = env.step(acao)
    return acoes


def test_api_caiu_so_espera():
    for seed in range(10):
        acoes = rodar_incidente(Incidente.API_CAIU, seed=seed)
        assert set(acoes) == {ESPERAR}


def test_deploy_ruim_faz_rollback_no_primeiro_minuto():
    for seed in range(10):
        assert rodar_incidente(Incidente.DEPLOY_RUIM, seed=seed) == [ROLLBACK_GATEWAY]


def test_tudo_ok_espera():
    assert ArvoreComportamento().agir(obs_vazia()) == ESPERAR


def test_job_falhou_reinicia_o_silver():
    arvore = ArvoreComportamento()
    assert arvore.agir(painel(silver=DEGRADADO)) == REINICIAR_SILVER
    assert arvore.agir(painel()) == ESPERAR


def test_silver_ainda_degradado_com_validacao_baixa_reinicia_de_novo():
    arvore = ArvoreComportamento()
    arvore.agir(painel(silver=DEGRADADO))
    assert arvore.agir(painel(silver=DEGRADADO)) == REINICIAR_SILVER


def test_job_falhou_logo_depois_de_outro_incidente_de_dados():
    """Um incidente de dados termina e outro começa no mesmo minuto: o runbook
    nunca vê o Silver ok, então a memória do reinício não é zerada."""
    arvore = ArvoreComportamento()
    sujo = dict(silver=DEGRADADO, erro_validacao=ALTO)
    arvore.agir(painel(**sujo))
    arvore.agir(painel(**sujo))
    arvore.agir(painel(**sujo, quarentena=1))
    assert arvore.agir(painel(silver=DEGRADADO)) == REINICIAR_SILVER


def test_lote_ruim_reinicia_depois_quarentena_depois_reprocessa():
    arvore = ArvoreComportamento()
    sujo = dict(silver=DEGRADADO, erro_validacao=ALTO)
    assert arvore.agir(painel(**sujo)) == REINICIAR_SILVER
    assert arvore.agir(painel(**sujo)) == QUARENTENA_LOTE
    assert arvore.agir(painel(**sujo, quarentena=1)) == REPROCESSAR_LOTE


def test_memoria_do_reinicio_vale_so_para_o_incidente_atual():
    arvore = ArvoreComportamento()
    arvore.agir(painel(silver=DEGRADADO))
    arvore.agir(painel())                      # Silver voltou
    assert arvore.agir(painel(silver=DEGRADADO)) == REINICIAR_SILVER


def test_reset_esquece_o_reinicio():
    arvore = ArvoreComportamento()
    arvore.agir(painel(silver=DEGRADADO))
    arvore.reset()
    assert arvore.agir(painel(silver=DEGRADADO)) == REINICIAR_SILVER


def test_nunca_reprocessa_sem_quarentena():
    """Em todos os painéis possíveis, com e sem memória do reinício."""
    status = itertools.product((OK, DEGRADADO, FORA), repeat=len(COMPONENTES_OBSERVAVEIS))
    for st, erro_gw, val, quar, reiniciou in itertools.product(
            status, (ERRO_NENHUM, ERRO_502, ERRO_500), (BAIXO, ALTO), (0, 1), (False, True)):
        obs = {"status": np.array(st, dtype=np.int64), "erro_gateway": erro_gw,
               "erro_validacao": val, "lote_em_quarentena": quar}
        arvore = ArvoreComportamento()
        arvore.bb["reiniciou_silver"] = reiniciou
        acao = arvore.agir(obs)
        assert acao in ACOES
        if acao == REPROCESSAR_LOTE:
            assert quar == 1


def test_episodio_bate_a_aleatoria_e_nunca_suja_o_gold():
    for seed in range(20):
        runbook = rodar_episodio(IncidentSimEnv(), ArvoreComportamento(), seed=seed)
        aleatoria = rodar_episodio(IncidentSimEnv(), Aleatoria(seed=seed), seed=seed)
        assert not any(l["dado_ruim_no_gold"] for l in runbook)
        assert sum(l["recompensa"] for l in runbook) >= sum(l["recompensa"] for l in aleatoria)


def test_desenho_tem_todas_as_acoes():
    texto = desenhar(ArvoreComportamento().raiz)
    for trecho in ("Rollback", "Esperar a API", "Reiniciar o Silver",
                   "quarentena", "Reprocessar"):
        assert trecho in texto


def rodar_incidente_de_dados(incidente, seed=0, limite=30):
    env = IncidentSimEnv(incidentes=tuple(Incidente), prob_incidente=0.0)
    obs, info = env.reset(seed=seed, options={"incidente": incidente})
    arvore = ArvoreComportamento()
    acoes = []
    while info["incidente"] is not None:
        assert len(acoes) < limite, "o runbook não resolveu o incidente"
        acoes.append(arvore.agir(obs))
        obs, _, _, _, info = env.step(acoes[-1])
        assert not info["dado_ruim_no_gold"]
    return acoes


def test_job_falhou_no_env():
    assert rodar_incidente_de_dados(Incidente.JOB_FALHOU) == [REINICIAR_SILVER]


def test_lote_ruim_no_env():
    assert rodar_incidente_de_dados(Incidente.LOTE_RUIM) == [
        REINICIAR_SILVER, QUARENTENA_LOTE, REPROCESSAR_LOTE]

