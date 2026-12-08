import numpy as np
import pytest
from gymnasium import spaces

from incidentsim.contrato import ESPERAR, QUARENTENA_LOTE, Incidente
from incidentsim.discretizacao import CodificadorPainel, PainelDiscreto
from incidentsim.env import IncidentSimEnv, obs_vazia
from incidentsim.politicas.aleatoria import Aleatoria


def codificador():
    return CodificadorPainel(IncidentSimEnv().observation_space)


def test_tamanho_da_q_table():
    assert codificador().n_estados == 3**5 * 3 * 2 * 2 == 2916


def test_painel_com_tudo_ok_e_zero():
    assert codificador().codificar(obs_vazia()) == 0


def test_codificar_e_decodificar_sao_inversos_em_todos_os_estados():
    cod = codificador()
    for estado in range(cod.n_estados):
        obs = cod.decodificar(estado)
        assert IncidentSimEnv().observation_space.contains(obs)
        assert cod.codificar(obs) == estado


def test_cada_campo_muda_o_estado():
    cod = codificador()
    base = cod.codificar(obs_vazia())
    vistos = {base}
    for campo in ("erro_gateway", "erro_validacao", "lote_em_quarentena"):
        obs = obs_vazia()
        obs[campo] = 1
        vistos.add(cod.codificar(obs))
    for i in range(5):
        obs = obs_vazia()
        obs["status"][i] = 1
        vistos.add(cod.codificar(obs))
    assert len(vistos) == 1 + 3 + 5


def test_painel_fora_do_espaco_e_recusado():
    obs = obs_vazia()
    obs["erro_gateway"] = 3
    with pytest.raises(ValueError):
        codificador().codificar(obs)
    with pytest.raises(ValueError):
        codificador().decodificar(2916)


def test_painel_sem_um_campo_e_recusado():
    espaco = spaces.Dict({"status": spaces.MultiDiscrete([3] * 5)})
    with pytest.raises(ValueError):
        CodificadorPainel(espaco)


def test_os_quatro_incidentes_viram_estados_diferentes():
    env = PainelDiscreto(IncidentSimEnv(incidentes=tuple(Incidente), prob_incidente=0.0))
    estados = {env.reset(seed=0, options={"incidente": i})[0] for i in Incidente}
    assert len(estados) == 4
    assert 0 not in estados


def test_quarentena_muda_o_estado():
    env = PainelDiscreto(IncidentSimEnv(incidentes=tuple(Incidente), prob_incidente=0.0))
    antes, _ = env.reset(seed=0, options={"incidente": Incidente.LOTE_RUIM})
    depois, *_ = env.step(QUARENTENA_LOTE)
    assert depois != antes


def test_wrapper_devolve_inteiros_dentro_do_espaco_e_nao_muda_o_resto():
    env = PainelDiscreto(IncidentSimEnv(incidentes=tuple(Incidente)))
    cru = IncidentSimEnv(incidentes=tuple(Incidente))
    assert env.observation_space == spaces.Discrete(2916)
    politica = Aleatoria(seed=3)
    s, info = env.reset(seed=3)
    obs, _ = cru.reset(seed=3)
    truncated = False
    while not truncated:
        assert isinstance(s, int) and env.observation_space.contains(s)
        assert s == env.codificador.codificar(obs)
        acao = politica.agir(obs)
        s, r, _, truncated, info = env.step(acao)
        obs, r_cru, _, _, info_cru = cru.step(acao)
        assert r == r_cru and info == info_cru


def test_decodificar_devolve_o_painel_original():
    env = IncidentSimEnv(incidentes=tuple(Incidente), prob_incidente=0.0)
    obs, _ = env.reset(seed=0, options={"incidente": Incidente.API_CAIU})
    obs, *_ = env.step(ESPERAR)
    volta = codificador().decodificar(codificador().codificar(obs))
    assert np.array_equal(volta["status"], obs["status"])
    assert {k: v for k, v in volta.items() if k != "status"} == \
        {k: v for k, v in obs.items() if k != "status"}
