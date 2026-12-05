"""Confere o contrato do ambiente combinado no alinhamento (PLANEJAMENTO.md)."""

from incidentsim.env import (
    ACOES,
    COMPONENTES_OBSERVAVEIS,
    CONSERTO,
    Incidente,
    IncidentSimEnv,
    obs_vazia,
)


def test_cinco_acoes_com_alvo():
    env = IncidentSimEnv()
    assert env.action_space.n == 5 == len(ACOES)


def test_api_externa_fora_do_painel():
    assert "api_externa" not in COMPONENTES_OBSERVAVEIS
    assert len(COMPONENTES_OBSERVAVEIS) == 5


def test_obs_vazia_cabe_no_espaco():
    env = IncidentSimEnv()
    assert env.observation_space.contains(obs_vazia())


def test_todo_incidente_tem_conserto():
    assert set(CONSERTO) == set(Incidente)


def test_clone_independente():
    env = IncidentSimEnv()
    clone = env.clonar()
    assert clone is not env
