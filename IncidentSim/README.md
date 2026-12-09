### IncidentSim

<div style="display: flex; flex-wrap: wrap; gap: 10px; margin-top: 5px;">
 <img align="center" alt="Python" height="60" width="40" src="https://cdn.jsdelivr.net/gh/devicons/devicon@latest/icons/python/python-original.svg" />
 <img align="center" alt="Jupyter" height="60" width="40" src="https://cdn.jsdelivr.net/gh/devicons/devicon@latest/icons/jupyter/jupyter-original.svg" />
</div>

### Sobre o projeto

Projeto final de [DIM0126 - Inteligência Artificial para Jogos I](../README.md), feito em dupla. O cronograma e as decisões estão no [PLANEJAMENTO.md](./PLANEJAMENTO.md).

A ideia é um agente "de plantão" para uma plataforma de dados simulada. O simulador sorteia falhas, o agente vê só os sintomas e precisa escolher a ação certa para recuperar o sistema com o menor prejuízo. O projeto compara três técnicas da disciplina nesse mesmo ambiente: árvore de comportamento, A* e Q-learning.

### O ambiente

Uma cadeia de 6 componentes, parecida com a de uma plataforma de dados real:

```
API externa → gateway → ingestão → Bronze → Silver → Gold
```

- **API externa:** o sistema de outra empresa, de onde vêm os dados
- **Gateway:** a porta de entrada, o serviço que recebe esses dados
- **Ingestão:** o processo que pega os dados e guarda
- **Bronze → Silver → Gold:** etapas de limpeza. O Bronze tem o dado bruto, o Silver o dado limpo e o Gold o dado pronto para relatórios e painéis

Cada componente tem só 3 estados (ok, degradado ou fora), e cada passo da simulação é 1 "minuto". O ambiente segue a interface do Gymnasium, igual ao FrozenLake. Não precisa subir Spark, Airflow nem Docker.

Não existe sistema de verdade rodando, é tudo simulado. Funciona como os buracos do FrozenLake: lá o gerador sorteia *onde* ficam os buracos, aqui o simulador sorteia *quando* e *qual* incidente acontece. A cada minuto em que está tudo ok, há uns 5% de chance de começar um incidente. A semente é fixa, então todas as políticas enfrentam exatamente os mesmos incidentes nos mesmos minutos, e a comparação fica justa.

### Incidentes

| Incidente | Sintoma que o agente vê | Pista | Conserto certo |
|-----------|-------------------------|-------|----------------|
| API externa caiu | Gateway fora | Erro 502/timeout | **Esperar**: ela volta sozinha em 5–10 min |
| Deploy ruim no gateway | Gateway fora | Erro 500 | **Rollback** |
| Lote ruim na ingestão (nulos, placeholders) | Silver degradado | Erro de validação alto | **Quarentena** e depois **reprocessar**. Se reprocessar antes, o dado sujo chega no Gold |
| Job do Silver falhou | Silver degradado | Erro de validação baixo | **Reiniciar** |

Enquanto algo está quebrado, o Gold fica desatualizado e o prejuízo sobe a cada minuto.

**Observação parcial:** o agente vê o sintoma, não a causa. Cada sintoma tem duas causas possíveis com consertos diferentes, e o agente precisa deduzir qual é a certa pelas pistas. A observação é um painel de monitoramento com o status de cada componente (exceto a API externa, que é de outra empresa), o tipo de erro no gateway, a taxa de erros de validação e se há lote em quarentena.

Um episódio dura 120 minutos e pode ter vários incidentes, um de cada vez.

### Ações e recompensa

Ações: **esperar**, **reiniciar**, **rollback**, **quarentena**, **reprocessar**. Cada uma já vem com o componente onde faz sentido (`rollback_gateway`, `reiniciar_silver`, `quarentena_lote`, `reprocessar_lote`).

Recompensa por minuto:
- Gold desatualizado: **-1**
- cada ação: **-0,5** (esperar é grátis)
- dado ruim chegar no Gold: **-50**

### Políticas comparadas

| Política | Papel | Código |
|----------|-------|--------|
| Aleatória | Base de comparação, o pior caso | [`politicas/aleatoria.py`](./incidentsim/politicas/aleatoria.py) |
| Árvore de comportamento | O "runbook" escrito à mão, como o que um time de backend escreve para quando o sistema cai | [`politicas/arvore.py`](./incidentsim/politicas/arvore.py) |
| Q-learning | O agente aprende sozinho, a partir dos sintomas e das pistas | [`politicas/qlearning.py`](./incidentsim/politicas/qlearning.py) |
| A* | O gabarito: conhece a causa real e busca a sequência ótima de ações, uma busca por incidente. Não é uma política realizável, e sim um limite inferior de prejuízo com informação perfeita | [`politicas/astar.py`](./incidentsim/politicas/astar.py) |

**Pergunta do trabalho:** o runbook escrito à mão e o agente que aprende chegam perto da recuperação ótima?

**Métricas:** tempo até recuperar, minutos de Gold desatualizado, dado ruim que chegou no Gold e custo das ações, comparando as médias em milhares de episódios.

### Exemplo de funcionamento

Na semente 200002, um lote ruim chega na ingestão no minuto 75. O painel mostra o Silver degradado a partir do minuto 76:

| Minuto | Runbook (árvore) | Q-learning | A* (sabe a causa) |
|--------|------------------|------------|-------------------|
| 76 | Silver degradado → reinicia o Silver ❌ | Quarentena do lote | Quarentena do lote |
| 77 | Quarentena do lote | Reprocessa o lote → Gold atualizado ✅ | Reprocessa o lote → Gold atualizado ✅ |
| 78 | Reprocessa o lote → Gold atualizado ✅ | | |

O Q-learning chegou ao ótimo sem saber a causa (ele leu a pista de validação alta), e o runbook perdeu um minuto e uma ação por mandar reiniciar primeiro.

![Linha do tempo de um lote ruim](./relatorio/figuras/linha_do_tempo_lote_ruim.png)

### Resultados

As 4 políticas nas mesmas 1000 sementes de avaliação, com os 4 incidentes ligados. O Q-learning soma os 5 agentes treinados, cada um avaliado nas 1000 sementes:

| Política | Recompensa por episódio | Min de Gold desatualizado | Ações | Dado ruim no Gold |
|----------|-------------------------|---------------------------|-------|-------------------|
| Aleatória | -105,02 ± 41,55 | 27,04 | 96,27 | 0,60 |
| Árvore (runbook) | -19,83 ± 8,79 | 16,42 | 6,82 | 0 |
| A* | -18,04 ± 8,32 | 15,26 | 5,56 | 0 |
| Q-learning | -18,05 ± 8,32 | 15,26 | 5,57 | 0 |

- **Q-learning:** aprende a mesma política do A* (só 6 dos 2916 estados do painel aparecem, e cada incidente tem uma pista própria). A diferença de 0,01 vem de lotes ruins que começam no minuto 118: o A* sabe que não dá tempo e espera, o Q-learning não vê o relógio.
- **Runbook:** ótimo em 3 dos 4 incidentes; perde só no lote ruim, porque reinicia o Silver antes da quarentena.
- **A\*:** a heurística da causa é admissível, mas não poupa nós, porque as ações erradas levam a estados repetidos que já são podados.
- **Aleatória:** a única que manda dado ruim para o Gold (reprocessa antes da quarentena em 48% dos lotes ruins).

Mais tabelas e figuras no [notebook de análise](./analise.ipynb) e no [relatório](./relatorio/relatorio_incidentsim.tex).

### Relação com a disciplina

| Conteúdo | Onde aparece no projeto | Atividade relacionada |
|----------|-------------------------|-----------------------|
| Arquitetura de agente (percepção → decisão → ação) | Painel de monitoramento → escolha da ação → conserto | [FPSAgentDesign](../FPSAgentDesign) |
| Autoria de comportamento | O runbook como árvore de comportamento | [BehaviorAuthoring](../BehaviorAuthoring) |
| Busca / A* | A* no espaço de estados: cada nó é uma situação do sistema, cada aresta uma ação e o custo é o prejuízo | [RomaniaAStar](../RomaniaAStar), [FrozenLake](../FrozenLake) |
| Aprendizado por reforço | Q-learning num ambiente Gymnasium | [QLearningToyText](../QLearningToyText) |
| Comparação de técnicas de decisão | Árvore × busca ótima × aprendizado × aleatório | [TicTacToeAI](../TicTacToeAI) |
| Ambiente com sorteio e semente fixa | Incidentes sorteados como os buracos do lago | [FrozenLake](../FrozenLake) |

### Estrutura

```
incidentsim/
  contrato.py      constantes, recompensa, Estado e o contrato Lado
  env.py           IncidentSimEnv (Gymnasium): relógio, sorteio e recompensa
  servicos.py      API externa, gateway e deploy
  dados.py         ingestão, Bronze, Silver e Gold
  discretizacao.py painel → inteiro (2916 estados), para a Q-table
  rodar.py         roda um episódio e devolve uma linha por minuto
  experimentos.py  treino do Q-learning e avaliação das 4 políticas
  demo.py          linha do tempo de um episódio para cada política
  exportador.py    métricas das políticas para o Prometheus
  politicas/       aleatória, árvore de comportamento, A* e Q-learning (com a Q-table treinada)
tests/
resultados/        saída do pipeline: gold/, qtables/ e config.json (bronze/ e silver/ não vão para o git)
analise.ipynb      tabelas e figuras do relatório, a partir de resultados/
relatorio/         relatório em LaTeX e figuras
observabilidade/   docker-compose com o exportador, Prometheus e Grafana
```

### Como rodar

```bash
cd IncidentSim
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest
```

Linha do tempo de um episódio, com a mesma semente para todas as políticas:

```bash
python -m incidentsim.demo --seed 7
python -m incidentsim.demo --seed 7 --politica arvore --tudo
```

No fim aparece um resumo por política:

```
política   recompensa incidentes  min Gold custo ações dado ruim
aleatoria      -134.0          6        34       -50.0         1
arvore          -29.0          8        24        -5.0         0
astar           -26.0          8        22        -4.0         0
qlearning       -26.0          8        22        -4.0         0
```

Experimentos completos (cerca de 1,5 min): treina 5 agentes do Q-learning × 5000 episódios, avalia as 4 políticas nas mesmas 1000 sementes e grava as camadas em `resultados/`:

```bash
python -m incidentsim.experimentos            # --rapido para uma versão curta
jupyter nbconvert --to notebook --execute --inplace analise.ipynb
```

| Camada | Arquivos | Conteúdo |
|--------|----------|----------|
| Bronze | `bronze/minutos.csv.gz` | cada minuto de cada episódio: painel codificado, ação, recompensa e causa real |
| Silver | `silver/episodios.csv`, `incidentes.csv`, `treino_*.csv` | uma linha por episódio, por incidente e por episódio de treino |
| Gold | `gold/*.csv` | tabelas agregadas do relatório (resumo, por incidente, curva de aprendizado) |

Para treinar só a Q-table usada na demo e no painel:

```bash
python -m incidentsim.politicas.qlearning
```

### Painel no Grafana

As políticas jogam lado a lado, na mesma semente, e o Grafana mostra o episódio acontecendo: o status de cada
componente, a causa real (que o agente não vê), as pistas do painel, a ação escolhida e a recompensa acumulada.

```bash
cd IncidentSim/observabilidade
docker compose up -d --build
```

O painel abre em http://localhost:3000 (sem login para ver; para editar, `admin`/`admin`). Cada minuto simulado
dura 1 segundo; para mudar a velocidade ou a semente inicial:

```bash
SEGUNDOS_POR_MINUTO=0.5 SEED=42 docker compose up -d --build
```

![Painel do IncidentSim no Grafana](./observabilidade/painel.jpg)

