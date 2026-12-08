"""Q-learning sobre o painel discretizado (decisões 7 e 9).

O agente (`Config` e `QLearningAgent`) vem de `QLearningToyText/luisa/agente_luisa.py`,
o trabalho do FrozenLake. Ele foi copiado para cá, sem as partes específicas do
FrozenLake, porque a imagem do painel no Grafana só leva a pasta `incidentsim/`.

O laço de treino é novo:
    - o env é `PainelDiscreto(IncidentSimEnv(...))`, com os 4 incidentes;
    - o episódio do IncidentSim só acaba por tempo (`truncated`), e o minuto 120
      não é um estado terminal de verdade, então o alvo continua usando a
      estimativa do próximo estado (só `terminated` zera o futuro);
    - cada episódio de treino usa uma semente do env diferente, tirada de um
      bloco que não se mistura com o das validações nem com o da avaliação final.

Sementes do env (decisão 9):
    treino      seed_agente * 10_000 + episodio
    validação   SEMENTES_VALIDACAO, o teste guloso a cada `freq_teste` episódios
    avaliação   SEMENTES_AVALIACAO, o mesmo bloco para as 4 políticas

    python -m incidentsim.politicas.qlearning            # treina e salva a Q-table
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Optional

import numpy as np

from incidentsim.contrato import ACOES, Incidente
from incidentsim.discretizacao import CodificadorPainel, PainelDiscreto
from incidentsim.env import IncidentSimEnv

SEMENTES_POR_AGENTE = 10_000
SEMENTES_VALIDACAO = range(100_000, 100_020)
SEMENTES_AVALIACAO = range(200_000, 201_000)

QTABLE_PADRAO = Path(__file__).with_name("qtable.npz")


@dataclass(frozen=True)
class Config:
    alpha: float = 0.1             # taxa de aprendizado (constante, ou inicial no modo "episodio")
    gamma: float = 0.95            # fator de desconto
    epsilon_inicial: float = 1.0
    epsilon_final: float = 0.05
    episodios: int = 5000
    freq_teste: int = 25
    alpha_modo: str = "episodio"   # "const", "visitas" ou "episodio" (const deixa 3 de 10 agentes errados)
    omega: float = 1.0             # "visitas": α = max(alpha_min, 1 / (1 + N(s,a))^omega)
    alpha_min: float = 0.0
    alpha_final: float = 0.01      # "episodio": α cai linearmente de alpha até alpha_final


class QLearningAgent:
    def __init__(self, n_estados, n_acoes, cfg: Config, seed: int):
        self.cfg = cfg
        self.q_table = np.zeros((n_estados, n_acoes))
        self.visitas = np.zeros((n_estados, n_acoes))
        self.epsilon = cfg.epsilon_inicial
        self.epsilon_decay = (cfg.epsilon_inicial - cfg.epsilon_final) / cfg.episodios
        self.alpha_ep = cfg.alpha                      # usado nos modos "const" e "episodio"
        self.alpha_decay = (cfg.alpha - cfg.alpha_final) / cfg.episodios
        self.rng = np.random.default_rng(seed)

    def eval_state(self, state):
        # ação gulosa; empates são desfeitos ao acaso
        q = self.q_table[state]
        melhores = np.flatnonzero(q == q.max())
        if len(melhores) == 1:
            return int(melhores[0])
        return int(melhores[self.rng.integers(len(melhores))])

    def choose_action(self, state):
        if self.rng.uniform() < self.epsilon:
            return int(self.rng.integers(self.q_table.shape[1]))
        return self.eval_state(state)

    def taxa(self, state, action):
        if self.cfg.alpha_modo == "visitas":
            n = self.visitas[state, action]
            return max(self.cfg.alpha_min, 1.0 / (1.0 + n) ** self.cfg.omega)
        return self.alpha_ep

    def update(self, state, action, reward, terminated, next_state):
        if terminated:
            target = reward
        else:
            target = reward + self.cfg.gamma * np.max(self.q_table[next_state])
        td_error = target - self.q_table[state, action]
        alpha = self.taxa(state, action)
        self.visitas[state, action] += 1
        self.q_table[state, action] += alpha * td_error
        return td_error, alpha

    def fim_episodio(self):
        self.epsilon = max(self.cfg.epsilon_final, self.epsilon - self.epsilon_decay)
        if self.cfg.alpha_modo == "episodio":
            self.alpha_ep = max(self.cfg.alpha_final, self.alpha_ep - self.alpha_decay)


def criar_env(incidentes=tuple(Incidente)) -> PainelDiscreto:
    return PainelDiscreto(IncidentSimEnv(incidentes=incidentes))


def politica_gulosa(q_table: np.ndarray) -> np.ndarray:
    """Ação gulosa por estado. Empate (ex.: estado nunca visitado) fica com a de
    menor índice, ESPERAR, que é a ação de custo zero."""
    return q_table.argmax(1)


def avaliar(env: PainelDiscreto, q_table: np.ndarray, sementes) -> float:
    """Recompensa média da política gulosa (sem exploração) nas sementes dadas."""
    acoes = politica_gulosa(q_table)
    total = 0.0
    for seed in sementes:
        s, _ = env.reset(seed=seed)
        truncated = terminated = False
        while not (terminated or truncated):
            s, r, terminated, truncated, _ = env.step(int(acoes[s]))
            total += r
    return total / len(sementes)


def treinar(cfg: Config, seed: int, incidentes=tuple(Incidente)) -> dict[str, Any]:
    """Treina um agente. Devolve as curvas por episódio e por teste, e a Q-table final.

    Curvas:
        retornos      recompensa de cada episódio de treino (com exploração)
        aval          recompensa média gulosa em SEMENTES_VALIDACAO a cada freq_teste
        trocas        estados visitados cuja ação gulosa mudou desde o teste anterior
        alpha_medio   α médio usado no período
    """
    env = criar_env(incidentes)
    agente = QLearningAgent(env.observation_space.n, env.action_space.n, cfg, seed)

    retornos, aval, trocas, alpha_medio, epsilon = [], [], [], [], []
    politica_ant = politica_gulosa(agente.q_table)
    soma_alpha, n_alpha = 0.0, 0

    for episodio in range(cfg.episodios):
        state, _ = env.reset(seed=seed * SEMENTES_POR_AGENTE + episodio)
        terminated = truncated = False
        total = 0.0
        while not (terminated or truncated):
            action = agente.choose_action(state)
            next_state, reward, terminated, truncated, _ = env.step(action)
            _, a = agente.update(state, action, reward, terminated, next_state)
            soma_alpha += a
            n_alpha += 1
            state = next_state
            total += reward
        epsilon.append(agente.epsilon)
        agente.fim_episodio()
        retornos.append(total)
        if (episodio + 1) % cfg.freq_teste == 0:
            aval.append(avaliar(env, agente.q_table, SEMENTES_VALIDACAO))
            politica = politica_gulosa(agente.q_table)
            visitados = agente.visitas.sum(1) > 0
            trocas.append(int((politica[visitados] != politica_ant[visitados]).sum()))
            politica_ant = politica
            alpha_medio.append(soma_alpha / max(n_alpha, 1))
            soma_alpha, n_alpha = 0.0, 0

    return {"seed": seed, "cfg": cfg, "retornos": np.array(retornos), "epsilon": np.array(epsilon),
            "aval": np.array(aval), "trocas": np.array(trocas),
            "alpha_medio": np.array(alpha_medio),
            "q_table": agente.q_table, "visitas": agente.visitas}


def _treinar(tarefa):
    cfg, seed = tarefa
    return treinar(cfg, seed)


def treinar_sementes(cfg: Config, sementes, processos: Optional[int] = None) -> list[dict[str, Any]]:
    """Treina um agente por semente, em paralelo, na ordem das sementes."""
    with ProcessPoolExecutor(max_workers=processos) as pool:
        return list(pool.map(_treinar, [(cfg, s) for s in sementes]))


def salvar(caminho: Path, q_table: np.ndarray, cfg: Config, seed: int) -> None:
    np.savez_compressed(caminho, q_table=q_table, seed=seed,
                        **{f"cfg_{k}": v for k, v in asdict(cfg).items()})


def carregar(caminho: Path = QTABLE_PADRAO) -> np.ndarray:
    with np.load(caminho) as dados:
        return dados["q_table"]


class QLearning:
    """A Q-table treinada como política: codifica o painel e escolhe a ação gulosa."""

    def __init__(self, q_table: Optional[np.ndarray] = None):
        self.q_table = carregar() if q_table is None else q_table
        self.codificador = CodificadorPainel(IncidentSimEnv().observation_space)
        if self.q_table.shape != (self.codificador.n_estados, len(ACOES)):
            raise ValueError(f"Q-table com formato {self.q_table.shape}, esperado "
                             f"{(self.codificador.n_estados, len(ACOES))}")
        self.acoes = politica_gulosa(self.q_table)

    def reset(self) -> None:
        pass

    def agir(self, obs: dict[str, Any]) -> int:
        return int(self.acoes[self.codificador.codificar(obs)])


def main() -> None:
    parser = argparse.ArgumentParser(description="Treina o Q-learning e salva a Q-table.")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--episodios", type=int, default=Config.episodios)
    parser.add_argument("--saida", type=Path, default=QTABLE_PADRAO)
    args = parser.parse_args()

    cfg = Config(episodios=args.episodios)
    r = treinar(cfg, args.seed)
    salvar(args.saida, r["q_table"], cfg, args.seed)
    print(f"Q-table salva em {args.saida}")
    print(f"validação gulosa: {r['aval'][0]:.1f} no 1º teste, {r['aval'][-1]:.1f} no último")


if __name__ == "__main__":
    main()
