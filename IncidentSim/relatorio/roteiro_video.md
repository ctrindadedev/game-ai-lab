# Roteiro do vídeo (até 10 min)

Antes de gravar:

- `cd IncidentSim/observabilidade && SEGUNDOS_POR_MINUTO=0.5 docker compose up -d --build`, com uns 2 minutos de
  antecedência para o gráfico de recompensa já ter histórico
- terminal aberto em `IncidentSim/` com o venv ativo
- Grafana aberto em http://localhost:3000 e o relatório em PDF

| Tempo | Bloco | Quem | Na tela |
|-------|-------|------|---------|
| 0:00–1:00 | Problema | Caio | Relatório, introdução |
| 1:00–2:30 | Ambiente | Luisa | Cadeia de componentes e tabela de incidentes |
| 2:30–3:30 | Episódio no terminal | Caio | `python -m incidentsim.demo --seed 7` |
| 3:30–4:45 | Árvore de comportamento | Caio | Figura do runbook |
| 4:45–6:00 | A* | Caio | Relatório, modelagem do A* |
| 6:00–7:15 | Q-learning | Luisa | Discretização e curva de aprendizado |
| 7:15–8:30 | Painel no Grafana | Caio | Grafana ao vivo |
| 8:30–9:30 | Resultados | Luisa | Tabela comparativa |
| 9:30–10:00 | Conclusão | Os dois | Relatório, conclusões |

## 0:00 – Problema

- Plantão de backend/dados: o sistema cai, o painel mostra um sintoma e é preciso achar a causa e agir sem piorar.
- Transformamos isso num ambiente do Gymnasium, como o Lago Congelado, e comparamos três técnicas da disciplina:
  árvore de comportamento (o runbook), Q-learning (aprende pelo painel) e A* (conhece a causa: é o gabarito).
- Pergunta: o runbook e o agente que aprende chegam perto da recuperação ótima?

## 1:00 – Ambiente

- Cadeia API externa → gateway → ingestão → Bronze → Silver → Gold, cada componente ok, degradado ou fora.
- Episódio de 120 minutos, 5% de chance de incidente por minuto saudável, sorteio com semente: toda política com a
  mesma semente enfrenta os mesmos incidentes.
- Os quatro incidentes: cada sintoma tem duas causas com consertos diferentes. A pista certa está no painel (502 vs
  500, validação alta vs baixa).
- Recompensa: −1 por minuto de Gold desatualizado, −0,5 por ação, −50 se dado ruim chega no Gold.

## 2:30 – Episódio no terminal

- Rodar `python -m incidentsim.demo --seed 7`.
- Mostrar um incidente minuto a minuto: o painel que o agente vê e a ação de cada política.
- Fechar na tabela de resumo da semente 7: aleatória −134, árvore −29, A* e Q-learning −26.

## 3:30 – Árvore de comportamento

- Nós do slide 3.1: sequência, seleção, condição e ação; percorrida da raiz a cada minuto.
- Gateway fora: erro 500 é rollback, erro 502 é esperar a API voltar.
- Silver degradado: reiniciar primeiro (o conserto mais comum), quarentena se a validação estiver alta, reprocessar só
  depois da quarentena. Nunca manda dado ruim para o Gold, e isso é testado nos 2916 painéis.
- A escolha de reiniciar primeiro custa um minuto no lote ruim: é o que vamos medir contra o A*.

## 4:45 – A*

- Slide 3.2: expande o menor f = g + h. Dá para usar busca porque o ambiente é clonável e determinístico com a causa
  conhecida.
- Nó: cópia do ambiente. Vizinhos: as 5 ações. Custo: o oposto da recompensa.
- Uma busca por incidente, para o A* não "ganhar" empurrando um incidente para depois do fim do episódio.
- Heurística: minutos até a API voltar, ou ações de conserto que faltam × 0,5. Comparada com h = 0, dá o mesmo custo
  (admissível), mas não poupa nenhum nó: o relógio fica fora da chave do nó, então toda ação errada leva a um estado
  já visto, mais caro, e é podada. Achado honesto, não esconder.

## 6:00 – Q-learning

- Discretização: o painel vira um inteiro entre 2916 estados, 5 ações; só 6 painéis acontecem de verdade.
- 5 agentes × 5000 episódios, α decrescente (com α constante a estimativa não assenta).
- Curva de aprendizado: empata com o A* entre os episódios 50 e 125 e termina com a política do A* nos 5 agentes.
- Ele aprendeu a ler a pista da validação, que o runbook ignora no primeiro minuto.

## 7:15 – Painel no Grafana

- Exportador → Prometheus → Grafana, tudo com `docker compose up`.
- As políticas jogando ao vivo, lado a lado, na mesma semente.
- Apontar a faixa da causa real (o agente não vê) acima das pistas e da ação: dá para ver se a política leu a pista.
- Gráfico de recompensa: A* e Q-learning sobrepostos, a árvore se separando a cada lote ruim, a aleatória descendo;
  contador de dado ruim no Gold (só a aleatória sobe).

## 8:30 – Resultados

- 1000 sementes de avaliação: aleatória −105,0, árvore −19,8, A* −18,0, Q-learning −18,1.
- Por incidente: a árvore é ótima em três dos quatro e perde só no lote ruim (2,94 min de Gold desatualizado contra
  1,99), por reiniciar antes da quarentena.
- Linha do tempo do lote ruim (semente 200002) com as 4 políticas.

## 9:30 – Conclusão

- Resposta: os dois chegam perto do ótimo. O Q-learning empata com o A*; o runbook fica a 1,8 ponto, por escolha de
  projeto.
- Limitação: cada causa tem uma pista própria e sem ruído, então o problema fica fácil para o Q-learning.
- Próximos passos: pistas ambíguas, incidentes simultâneos e propagação entre componentes.
- Links do código e do relatório na descrição.
