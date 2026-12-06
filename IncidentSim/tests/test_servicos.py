"""Núcleo do env e incidentes do lado dos serviços."""

import numpy as np
import pytest

from incidentsim.env import (
    DURACAO_EPISODIO,
    ERRO_500,
    ERRO_502,
    ERRO_NENHUM,
    ESPERAR,
    FORA,
    OK,
    PROB_INCIDENTE,
    REINICIAR_SILVER,
    ROLLBACK_GATEWAY,
    VOLTA_API_MAX,
    VOLTA_API_MIN,
    Incidente,
    IncidentSimEnv,
)
from incidentsim.politicas.aleatoria import Aleatoria
from incidentsim.rodar import rodar_episodio

GATEWAY_NO_PAINEL = 0  # índice do gateway em obs["status"]


def esperar_ate_resolver(env, limite=50):
    for passo in range(1, limite + 1):
        _, _, _, _, info = env.step(ESPERAR)
        if info["incidente"] is None:
            return passo
    raise AssertionError("incidente não resolveu")


def test_reset_tudo_ok():
    env = IncidentSimEnv()
    obs, info = env.reset(seed=0)
    assert env.observation_space.contains(obs)
    assert list(obs["status"]) == [OK] * 5
    assert info == {"minuto": 0, "incidente": None, "gold_desatualizado": False,
                    "dado_ruim_no_gold": False, "custo_acao": 0.0}


def test_api_caiu_tem_502_e_volta_sozinha():
    env = IncidentSimEnv(prob_incidente=0.0)
    obs, info = env.reset(seed=1, options={"incidente": Incidente.API_CAIU})
    assert info["incidente"] is Incidente.API_CAIU
    assert obs["status"][GATEWAY_NO_PAINEL] == FORA
    assert obs["erro_gateway"] == ERRO_502
    passos = esperar_ate_resolver(env)
    assert VOLTA_API_MIN <= passos <= VOLTA_API_MAX


def test_rollback_nao_acelera_a_api():
    esperas = []
    for acao in (ESPERAR, ROLLBACK_GATEWAY):
        env = IncidentSimEnv(prob_incidente=0.0)
        env.reset(seed=1, options={"incidente": Incidente.API_CAIU})
        env.step(acao)
        esperas.append(1 + esperar_ate_resolver(env))
    assert esperas[0] == esperas[1]


def test_deploy_ruim_tem_500_e_so_rollback_conserta():
    env = IncidentSimEnv(prob_incidente=0.0)
    obs, _ = env.reset(seed=2, options={"incidente": Incidente.DEPLOY_RUIM})
    assert obs["erro_gateway"] == ERRO_500
    for _ in range(20):
        _, recompensa, _, _, info = env.step(ESPERAR)
        assert info["incidente"] is Incidente.DEPLOY_RUIM
        assert recompensa == -1.0
    obs, recompensa, _, _, info = env.step(ROLLBACK_GATEWAY)
    assert info["incidente"] is None
    assert obs["status"][GATEWAY_NO_PAINEL] == OK
    assert obs["erro_gateway"] == ERRO_NENHUM
    assert recompensa == -0.5  # só o custo do rollback; o Gold já voltou


def test_acao_de_dados_sem_incidente_so_custa():
    env = IncidentSimEnv(prob_incidente=0.0)
    env.reset(seed=0)
    _, recompensa, _, _, info = env.step(REINICIAR_SILVER)
    assert recompensa == -0.5 and info["incidente"] is None


def test_episodio_trunca_no_minuto_120():
    env = IncidentSimEnv()
    env.reset(seed=3)
    for t in range(DURACAO_EPISODIO):
        _, _, terminated, truncated, _ = env.step(ESPERAR)
        assert not terminated
        assert truncated == (t == DURACAO_EPISODIO - 1)
    with pytest.raises(RuntimeError):
        env.step(ESPERAR)


def test_acao_invalida():
    env = IncidentSimEnv()
    env.reset(seed=0)
    with pytest.raises(ValueError):
        env.step(5)


def test_mesma_semente_mesmo_episodio():
    a = rodar_episodio(IncidentSimEnv(), Aleatoria(seed=7), seed=42)
    b = rodar_episodio(IncidentSimEnv(), Aleatoria(seed=7), seed=42)
    assert a == b


class SoEspera:
    """Nunca faz nada: fica presa para sempre no primeiro deploy ruim."""
    def reset(self): pass
    def agir(self, obs): return ESPERAR


class RollbackNo500:
    """Faz rollback quando vê erro 500, senão espera: resolve tudo rápido."""
    def reset(self): pass
    def agir(self, obs): return ROLLBACK_GATEWAY if obs["erro_gateway"] == ERRO_500 else ESPERAR


def sequencia_de_incidentes(politica, seed):
    """Lista ordenada de (tipo, volta da API) dos incidentes que a política enfrentou."""
    env = IncidentSimEnv()
    obs, info = env.reset(seed=seed)
    politica.reset()
    seq, truncated = [], False
    while not truncated:
        antes = info["incidente"]
        obs, _, _, truncated, info = env.step(politica.agir(obs))
        if antes is None and info["incidente"] is not None:
            seq.append((info["incidente"], env.estado.api_volta_em))
    return seq


def test_sorteio_nao_depende_da_politica():
    """Uma política lenta enfrenta um prefixo da mesma sequência que a rápida."""
    algum_diferente = False
    for seed in range(50):
        lenta = sequencia_de_incidentes(SoEspera(), seed)
        rapida = sequencia_de_incidentes(RollbackNo500(), seed)
        assert rapida[:len(lenta)] == lenta
        algum_diferente |= len(lenta) < len(rapida)
    assert algum_diferente  # o teste só vale se a lenta de fato perdeu incidentes


def test_clone_segue_o_mesmo_futuro():
    env = IncidentSimEnv()
    env.reset(seed=5)
    for _ in range(10):
        env.step(ESPERAR)
    clone = env.clonar()
    for _ in range(50):
        r1 = env.step(ESPERAR)
        r2 = clone.step(ESPERAR)
        assert r1[1:] == r2[1:]
        assert np.array_equal(r1[0]["status"], r2[0]["status"])
    clone.step(ROLLBACK_GATEWAY)
    assert clone.estado.minuto == env.estado.minuto + 1  # avançar o clone não mexe no original


def test_frequencia_de_incidentes_bate_com_a_probabilidade():
    """Com tudo ok, cerca de PROB_INCIDENTE dos minutos começam um incidente."""
    env = IncidentSimEnv()
    inicios = minutos_ok = 0
    for seed in range(300):
        _, info = env.reset(seed=seed)
        for _ in range(DURACAO_EPISODIO):
            antes = info["incidente"]
            _, _, _, _, info = env.step(ESPERAR if antes is not Incidente.DEPLOY_RUIM
                                        else ROLLBACK_GATEWAY)
            if antes is None:
                minutos_ok += 1
                inicios += info["incidente"] is not None
    assert abs(inicios / minutos_ok - PROB_INCIDENTE) < 0.01
