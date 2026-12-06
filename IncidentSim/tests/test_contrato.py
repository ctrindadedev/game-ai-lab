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


def test_cada_incidente_e_cada_acao_tem_um_so_lado():
    from incidentsim.env import ESPERAR, LADOS

    for incidente in Incidente:
        assert sum(incidente in lado.INCIDENTES_DO_LADO for lado in LADOS) == 1
    for acao in ACOES:
        donos = sum(acao in lado.ACOES_DO_LADO for lado in LADOS)
        assert donos == (0 if acao == ESPERAR else 1)


def test_lados_seguem_o_contrato():
    from incidentsim.contrato import Lado
    from incidentsim.env import LADOS

    for lado in LADOS:
        for nome in ("INCIDENTES_DO_LADO", "ACOES_DO_LADO", "iniciar", "aplicar_acao", "avancar"):
            assert hasattr(lado, nome), f"{lado.__name__} não tem {nome}"
    assert Lado.__annotations__.keys() >= {"INCIDENTES_DO_LADO", "ACOES_DO_LADO"}
