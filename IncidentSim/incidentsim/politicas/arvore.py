"""Árvore de comportamento: o runbook escrito à mão.

Segue os nós da aula de autoria de comportamento (slide 3.1):

    folhas     Acao e Condicao, dependentes do domínio
    internos   Sequencia (todas precisam ter sucesso) e Selecao (basta uma)
    retorno    SUCESSO, FALHA ou EXECUTANDO

A cada minuto o env pede uma ação, e a árvore é percorrida uma vez a partir da
raiz (um "tick"). A folha de ação que roda guarda a ação escolhida no
blackboard e devolve SUCESSO, o que encerra o tick.

O runbook imita o que um time de backend escreve para o plantão:

    Gateway fora
        erro 500 (do próprio gateway)  -> rollback
        erro 502/timeout (da API)      -> esperar a API externa voltar
    Silver degradado
        lote já em quarentena          -> reprocessar
        ainda não reiniciou o Silver   -> reiniciar (o conserto mais comum)
        erro de validação alto         -> quarentena
        senão                          -> reiniciar de novo
    Tudo ok                            -> esperar

O passo "reiniciar primeiro" é de propósito: é o que um runbook costuma mandar
fazer, e ele erra no lote ruim (perde um minuto e o custo de uma ação). É esse
o tipo de diferença que a comparação com o Q-learning e o A* deve medir.

A memória do reinício só é zerada quando o painel mostra o Silver ok. Se um
incidente de dados termina e outro começa no mesmo minuto, o Silver nunca
aparece ok; o "reiniciar de novo" cobre o job falhou nesse caso.

O runbook nunca reprocessa sem quarentena, então nunca manda dado ruim para o
Gold. Ele só lê o painel (a observação), nunca a causa real.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Callable

from incidentsim.contrato import (
    COMPONENTES_OBSERVAVEIS,
    ALTO,
    ERRO_500,
    ESPERAR,
    FORA,
    OK,
    QUARENTENA_LOTE,
    REINICIAR_SILVER,
    REPROCESSAR_LOTE,
    ROLLBACK_GATEWAY,
)

GATEWAY_NO_PAINEL = COMPONENTES_OBSERVAVEIS.index("gateway")
SILVER_NO_PAINEL = COMPONENTES_OBSERVAVEIS.index("silver")

Blackboard = dict[str, Any]


class Status(Enum):
    SUCESSO = "sucesso"
    FALHA = "falha"
    EXECUTANDO = "executando"


class No:
    nome: str
    filhos: tuple["No", ...] = ()

    def tick(self, bb: Blackboard) -> Status:
        raise NotImplementedError


class Sequencia(No):
    """Roda os filhos em ordem; falha no primeiro que falhar."""

    def __init__(self, nome: str, *filhos: No):
        self.nome, self.filhos = nome, filhos

    def tick(self, bb: Blackboard) -> Status:
        for filho in self.filhos:
            status = filho.tick(bb)
            if status is not Status.SUCESSO:
                return status
        return Status.SUCESSO


class Selecao(No):
    """Tenta os filhos em ordem; tem sucesso no primeiro que não falhar."""

    def __init__(self, nome: str, *filhos: No):
        self.nome, self.filhos = nome, filhos

    def tick(self, bb: Blackboard) -> Status:
        for filho in self.filhos:
            status = filho.tick(bb)
            if status is not Status.FALHA:
                return status
        return Status.FALHA


class Condicao(No):
    def __init__(self, nome: str, teste: Callable[[Blackboard], bool]):
        self.nome, self.teste = nome, teste

    def tick(self, bb: Blackboard) -> Status:
        return Status.SUCESSO if self.teste(bb) else Status.FALHA


class Acao(No):
    """Escolhe a ação deste minuto. `efeito` atualiza a memória do blackboard."""

    def __init__(self, nome: str, acao: int, efeito: Callable[[Blackboard], None] | None = None):
        self.nome, self.acao, self.efeito = nome, acao, efeito

    def tick(self, bb: Blackboard) -> Status:
        bb["acao"] = self.acao
        if self.efeito is not None:
            self.efeito(bb)
        return Status.SUCESSO


def desenhar(no: No, nivel: int = 0) -> str:
    """A árvore em texto indentado, para o relatório e o vídeo."""
    tipo = type(no).__name__
    linhas = ["    " * nivel + f"[{tipo}] {no.nome}"]
    for filho in no.filhos:
        linhas.append(desenhar(filho, nivel + 1))
    return "\n".join(linhas)


def gateway_fora(bb: Blackboard) -> bool:
    return bb["obs"]["status"][GATEWAY_NO_PAINEL] == FORA


def erro_500(bb: Blackboard) -> bool:
    return bb["obs"]["erro_gateway"] == ERRO_500


def silver_degradado(bb: Blackboard) -> bool:
    return bb["obs"]["status"][SILVER_NO_PAINEL] != OK


def lote_em_quarentena(bb: Blackboard) -> bool:
    return bool(bb["obs"]["lote_em_quarentena"])


def ainda_nao_reiniciou(bb: Blackboard) -> bool:
    return not bb["reiniciou_silver"]


def validacao_alta(bb: Blackboard) -> bool:
    return bb["obs"]["erro_validacao"] == ALTO


def marcar_reinicio(bb: Blackboard) -> None:
    bb["reiniciou_silver"] = True


def montar_runbook() -> No:
    return Selecao(
        "Plantão",
        Sequencia(
            "Gateway fora",
            Condicao("Gateway fora?", gateway_fora),
            Selecao(
                "Diagnosticar gateway",
                Sequencia("Deploy ruim", Condicao("Erro 500?", erro_500),
                          Acao("Rollback do gateway", ROLLBACK_GATEWAY)),
                Acao("Esperar a API externa voltar", ESPERAR),
            ),
        ),
        Sequencia(
            "Silver degradado",
            Condicao("Silver degradado?", silver_degradado),
            Selecao(
                "Diagnosticar Silver",
                Sequencia("Terminar o reprocessamento",
                          Condicao("Lote em quarentena?", lote_em_quarentena),
                          Acao("Reprocessar o lote", REPROCESSAR_LOTE)),
                Sequencia("Primeira tentativa",
                          Condicao("Ainda não reiniciou o Silver?", ainda_nao_reiniciou),
                          Acao("Reiniciar o Silver", REINICIAR_SILVER, marcar_reinicio)),
                Sequencia("Lote ruim",
                          Condicao("Erro de validação alto?", validacao_alta),
                          Acao("Pôr o lote em quarentena", QUARENTENA_LOTE)),
                Acao("Reiniciar o Silver de novo", REINICIAR_SILVER),
            ),
        ),
        Acao("Tudo ok: esperar", ESPERAR),
    )


class ArvoreComportamento:
    """O runbook como política: um tick da árvore por minuto."""

    def __init__(self):
        self.raiz = montar_runbook()
        self.bb: Blackboard = {}
        self.reset()

    def reset(self) -> None:
        self.bb = {"obs": None, "acao": None, "reiniciou_silver": False}

    def agir(self, obs: dict[str, Any]) -> int:
        self.bb["obs"] = obs
        self.bb["acao"] = None
        if not silver_degradado(self.bb):
            self.bb["reiniciou_silver"] = False
        self.raiz.tick(self.bb)
        return self.bb["acao"]
