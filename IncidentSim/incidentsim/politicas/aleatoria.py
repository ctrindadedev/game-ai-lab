"""Política aleatória: a base de comparação, o pior caso."""

from __future__ import annotations

from typing import Any, Optional

import numpy as np

from incidentsim.contrato import ACOES


class Aleatoria:
    """Escolhe uma ação uniforme entre as 5, ignorando o painel."""

    def __init__(self, seed: Optional[int] = None):
        self.seed = seed
        self.rng = np.random.default_rng(seed)

    def reset(self) -> None:
        pass

    def agir(self, obs: dict[str, Any]) -> int:
        return int(self.rng.integers(len(ACOES)))
