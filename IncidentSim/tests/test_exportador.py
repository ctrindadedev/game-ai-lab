from prometheus_client import REGISTRY

from incidentsim.exportador import rodar_episodio


def amostra(nome, **labels):
    return REGISTRY.get_sample_value(nome, labels)


def test_episodio_publica_as_metricas_de_cada_politica():
    rodar_episodio(["arvore", "astar"], seed=7, segundos_por_minuto=0)
    assert amostra("incidentsim_semente") == 7
    assert amostra("incidentsim_minuto") == 119
    assert amostra("incidentsim_recompensa_acumulada", politica="arvore") == \
        amostra("incidentsim_recompensa_acumulada", politica="astar") < 0
    assert amostra("incidentsim_acoes_total", politica="arvore", acao="rollback_gateway") > 0
    assert amostra("incidentsim_dado_ruim_no_gold_total", politica="arvore") == 0
    for componente in ("api_externa", "gateway", "silver", "gold"):
        assert amostra("incidentsim_componente_status", politica="arvore", componente=componente) in (0, 1, 2)
