from incidentsim.demo import POLITICAS, rodar


def test_demo_roda_todas_as_politicas(capsys):
    resumos = {nome: rodar(nome, seed=7) for nome in POLITICAS}
    saida = capsys.readouterr().out
    assert "causa:DEPLOY_RUIM -> rollback_gateway" in saida
    assert resumos["astar"]["recompensa"] >= resumos["arvore"]["recompensa"]
    assert resumos["arvore"]["recompensa"] > resumos["aleatoria"]["recompensa"]
