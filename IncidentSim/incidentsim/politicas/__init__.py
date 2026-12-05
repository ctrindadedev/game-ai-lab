"""Políticas comparadas: aleatória, árvore de comportamento (runbook), A* e Q-learning.

Toda política realizável segue o mesmo formato: recebe a observação (o painel)
e devolve uma ação. Ela não pode ler a causa real que vem no `info`. O A* é a
exceção, porque é o gabarito com informação perfeita.
"""

from typing import Any, Protocol


class Politica(Protocol):
    def reset(self) -> None:
        """Chamado no começo de cada episódio (para políticas com memória)."""

    def agir(self, obs: dict[str, Any]) -> int:
        """Escolhe a próxima ação a partir do painel."""
