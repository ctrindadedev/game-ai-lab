### IncidentSim — Planejamento (2 semanas)

Planejamento do projeto final descrito no [README](./README.md). A proposta previa 4 semanas; aqui ela está comprimida em **2 semanas**, com a divisão entre os dois papéis:

- **Software:** engenharia de software (backend, CI/CD, observabilidade)
- **Dados:** engenharia de dados (pipelines, camadas Bronze/Silver/Gold, análise)

**Prazo:** de 30/11 a 14/12/2026.

**Regra de ouro:** o *contrato* do ambiente (observação, ações, recompensa e fim de episódio) é fechado juntos e fica em [`incidentsim/env.py`](./incidentsim/env.py). Depois disso, cada um trabalha em paralelo sem depender do outro até a integração.

### Divisão de responsabilidades

| Dono | Entregáveis |
|------|-------------|
| **Software** | Núcleo do simulador (`IncidentSimEnv` no padrão Gymnasium: `reset`, `step`, semente, estado copiável/determinístico) |
| | Componentes e incidentes do lado dos serviços: API externa caiu, deploy ruim no gateway, pistas do gateway |
| | Política **aleatória** e **árvore de comportamento** (o runbook) |
| | **A\*** com a causa conhecida (usa o simulador determinístico; referência: `Node`, `a_star` e `reconstruir` em [`FrozenLake/astar.py`](../FrozenLake/astar.py)) |
| | Testes (pytest), organização do repositório e script de demonstração |
| **Dados** | Componentes Bronze/Silver/Gold e incidentes do lado dos dados: lote ruim na ingestão, job do Silver falhou |
| | Regra de "dado ruim chegou no Gold" e de Gold desatualizado |
| | **Q-learning**, reaproveitando `QLearningAgent`, `treinar` e `rodar_lote` de [`QLearningToyText/luisa/agente_luisa.py`](../QLearningToyText/luisa/agente_luisa.py) |
| | Discretização da observação (wrapper que transforma o painel em um estado inteiro) |
| | Pipeline de experimentos e métricas: rodar milhares de episódios por política e semente, salvar em CSV/Parquet, gráficos e linha do tempo dos incidentes |
| **Juntos** | Contrato do ambiente, revisão cruzada dos PRs, relatório e apresentação |

### Cronograma

#### Semana 1 — ambiente e políticas base

| Dia | Software | Dados | Marco |
|-----|----------|-------|-------|
| D1 (seg 30/11) | **Juntos:** fechar as decisões bloqueantes ⛔ | **Juntos:** fechar as decisões bloqueantes ⛔ | |
| D2 (ter 01/12) | **Juntos:** escrever o contrato do env (docstring/esqueleto) e criar a estrutura de pastas | **Juntos:** idem | Contrato fechado |
| D3 (qua 02/12) | Núcleo do env: estados, relógio, sorteio de incidentes com semente | Componentes Bronze/Silver/Gold e propagação do Gold desatualizado | |
| D4 (qui 03/12) | Incidentes de serviço + pistas do gateway + política aleatória | Incidentes de dados (lote ruim, job falhou) + coletor de métricas por episódio | |
| D5 (sex 04/12) | Integração e testes do env | Integração + tabela de métricas da aleatória | **M1** |
| D6 (sáb 05/12) | Árvore de comportamento (runbook) | Wrapper de observação discretizada | |
| D7 (dom 06/12) | Árvore de comportamento: testes nos 4 incidentes | Primeiro treino do Q-learning | |

#### Semana 2 — A\*, experimentos e relatório

| Dia | Software | Dados | Marco |
|-----|----------|-------|-------|
| D8 (seg 07/12) | A\*: modelagem do nó, vizinhos e custo | Ajuste de hiperparâmetros do Q-learning, curvas de aprendizado | |
| D9 (ter 08/12) | A\*: heurística, validação contra o simulador | Q-learning avaliado nas sementes de teste | **M2** |
| D10 (qua 09/12) | Testes, limpeza, script de demonstração | Experimentos finais (N sementes × M episódios) | |
| D11 (qui 10/12) | Revisão do código de Dados | Gráficos e linha do tempo por incidente | **M3** (code freeze) |
| D12 (sex 11/12) | **Juntos:** relatório (LaTeX, como as atividades anteriores) | **Juntos:** relatório | |
| D13 (sáb 12/12) | **Juntos:** slides e ensaio da apresentação | **Juntos:** slides e ensaio | |
| D14 (dom 13/12) | Folga para imprevistos | Folga para imprevistos | |
| Entrega (seg 14/12) | | | **Entrega** |

### Decisões

**Tomadas (05/12)**

| # | Decisão | O que ficou |
|---|---------|-------------|
| 1 | Ações | Cada ação já vem com o seu alvo: `esperar`, `rollback_gateway`, `reiniciar_silver`, `quarentena_lote`, `reprocessar_lote` |
| 2 | Pista "API caiu" × "deploy ruim" | Tipo de erro no gateway: `502/timeout` vindo da API externa × `500` do próprio gateway |
| 3 | Observação | `Dict` (o painel); o wrapper do Q-learning converte em inteiro |
| 4 | Episódio | Duração fixa de 120 min com vários incidentes |
| 5 | Sobreposição | Um incidente por vez |
| 10 | Estrutura do código | Pacote `incidentsim/` (`env.py`, `politicas/`) + notebook só para análise |
| 11 | Fluxo de git | Branch por funcionalidade + PR revisado pelo outro em até 1 dia |

**Pendentes**

| # | Decisão | Dono | Prazo |
|---|---------|------|-------|
| 6 | Valores da recompensa (no `env.py` estão os sugeridos: -1/min, -0,5 por ação, -50 por dado ruim) | Dados | D3 |
| 7 | Discretização das pistas e tamanho da Q-table | Dados | D5 |
| 8 | Modelagem do A\* (nó e heurística) | Software | D7 |
| 9 | Protocolo experimental (sementes e episódios, treino × avaliação) | Dados | D7 |
| 12 | Data e formato da entrega | Juntos | D3 |
| 13 | Respostas do professor às perguntas da proposta | Juntos | D3 |
| 14 | O que cortar se atrasar | Juntos | D9 |

### Riscos

| Risco | Mitigação |
|-------|-----------|
| Q-learning não converge | Diminuir a observação (menos pistas/níveis), mais episódios, decaimento de ε mais lento |
| A\* explode de estados | Limitar o horizonte (ex.: 30 min após o incidente) e podar estados repetidos |
| Integração atrasa | O marco M1 no D5 é inegociável: sem ele, nada da semana 2 roda |
| Um dos dois trava esperando o outro | Contrato fechado no D2; cada lado testa com dados/stubs falsos até a integração |

### Checklist de pronto

**M1 — ambiente (D5)**
- [ ] `IncidentSimEnv` roda com `reset`/`step` e semente fixa
- [ ] Os 4 incidentes acontecem e têm o conserto certo funcionando
- [ ] Política aleatória roda e as métricas saem numa tabela

**M2 — políticas (D9)**
- [ ] Árvore de comportamento resolve os 4 incidentes
- [ ] Q-learning treinado e avaliado em sementes separadas
- [ ] A\* devolve a sequência ótima com a causa conhecida
- [ ] As 4 políticas rodam no mesmo conjunto de sementes

**M3 — code freeze (D11)**
- [ ] Experimentos finais rodados e salvos
- [ ] Gráficos e linha do tempo dos incidentes prontos
- [ ] Testes passando e README atualizado com instruções de execução

**Entrega (14/12)**
- [ ] Relatório
- [ ] Slides
- [ ] Repositório limpo
