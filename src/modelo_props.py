"""Proyección de props por jugador.

media = promedio ponderado de sus últimos N partidos x ajuste por defensa rival
Yardas -> distribución normal; recepciones y TDs -> Poisson.
"""
import numpy as np
import pandas as pd
from scipy.stats import gamma, nbinom, norm, poisson

import config

MERCADOS = {
    "player_pass_yds": ("passing_yards", "normal", "Yardas por pase"),
    "player_pass_tds": ("passing_tds", "poisson", "TDs por pase"),
    "player_rush_yds": ("rushing_yards", "normal", "Yardas por tierra"),
    "player_reception_yds": ("receiving_yards", "normal", "Yardas por recepción"),
    "player_receptions": ("receptions", "poisson", "Recepciones"),
    "player_anytime_td": ("tds_totales", "poisson", "TD anytime"),
    "player_field_goals": ("fg_made", "poisson", "FGs anotados"),
    "player_kicking_points": ("kicking_pts", "normal", "Puntos de pateador"),
}


class ModeloProps:
    def __init__(self, stats: pd.DataFrame, temporada: int, semana: int):
        antes = (stats["season"] < temporada) | (stats["week"] < semana)
        self.stats = stats[antes & (stats["season"] >= temporada - 1)].copy()
        self.stats["orden"] = self.stats["season"] * 100 + self.stats["week"]
        self.por_jugador = {k: g.sort_values("orden", ascending=False)
                            for k, g in self.stats.groupby("jugador_norm")}
        self._factores = {}

    def equipo_actual(self, jugador_norm):
        g = self.por_jugador.get(jugador_norm)
        return None if g is None else g.iloc[0]["equipo"]

    def activo(self, jugador_norm) -> bool:
        """False si no apareció en ninguno de los últimos 2 partidos de su equipo (lesión/banca)."""
        g = self.por_jugador.get(jugador_norm)
        if g is None:
            return False
        eq = g.iloc[0]["equipo"]
        ult = sorted(self.stats.loc[self.stats["equipo"] == eq, "orden"].unique())[-2:]
        return bool(set(g["orden"]) & set(ult))

    def factor_defensa(self, stat: str, rival: str) -> float:
        """Lo que permite la defensa rival vs. el promedio de la liga (encogido 50%)."""
        if stat not in self._factores:
            permitido = (self.stats.groupby(["rival", "orden"])[stat].sum()
                         .reset_index().sort_values("orden", ascending=False))
            ult = permitido.groupby("rival").head(12)
            por_def = ult.groupby("rival")[stat].mean()
            self._factores[stat] = (por_def / por_def.mean()).to_dict()
        f = self._factores[stat].get(rival, 1.0)
        return float(np.clip(1 + 0.5 * (f - 1), 0.8, 1.2))

    def proyectar(self, jugador_norm: str, mercado: str, rival: str | None, mult: float = 1.0):
        """mult: ajustes externos combinados (clima, bajas de compañeros, puntos esperados)."""
        if mercado not in MERCADOS:
            return None
        stat, dist, _ = MERCADOS[mercado]
        g = self.por_jugador.get(jugador_norm)
        if g is None:
            return None
        vals = g[stat].to_numpy()[: config.PARTIDOS_JUGADOR]
        n = len(vals)
        if n < config.MIN_PARTIDOS_JUGADOR:
            return None
        w = config.DECAIMIENTO_JUGADOR ** np.arange(n)
        media = float(np.average(vals, weights=w))
        std = float(np.sqrt(np.average((vals - media) ** 2, weights=w)))
        base = media
        f_def = self.factor_defensa(stat, rival) if rival else 1.0
        media *= f_def * mult
        # Desviación encogida hacia un coeficiente de variación típico (más estable con pocos datos)
        # v2: la variación real de un jugador es grande; encogemos fuerte hacia un CV típico por stat
        prior = config.CV_TIPICO.get(stat, 0.5) * media
        k = config.PESO_PRIOR_SD
        sd = float(np.sqrt((n * std ** 2 + k * prior ** 2) / (n + k)))
        return {"media": media, "sd": max(sd, 1.0), "dist": dist, "partidos": n,
                "base": base, "f_def": f_def, "mult": mult, "ultimos": [float(x) for x in vals[:5]], "stat": stat}

    @staticmethod
    def prob(proy: dict, seleccion: str, linea: float) -> float:
        if proy["dist"] == "poisson":
            # v2: binomial negativa (los conteos varían más que una Poisson)
            mu = max(proy["media"], 0.01)
            r = config.DISPERSION.get(proy.get("stat"), 10)
            d = nbinom(r, r / (r + mu))
            if seleccion == "yes":
                return float(np.clip(1 - d.pmf(0), 0.02, 0.95))
            p_over = float(1 - d.cdf(np.floor(linea)))
        else:
            # v2: distribución gamma (sesgada a la derecha): la mediana queda debajo del promedio,
            # igual que en la vida real (pocos partidazos inflan el promedio)
            mu, sd = max(proy["media"], 0.5), max(proy["sd"], 1.0)
            k = (mu / sd) ** 2
            p_over = float(1 - gamma.cdf(linea, k, scale=sd ** 2 / mu))
        p = p_over if seleccion == "over" else 1 - p_over
        return float(np.clip(p, 0.02, 0.95))

    def partidos_rol(self, jugador_norm: str) -> int:
        """Partidos (de los últimos 10) con volumen real de titular/rotación."""
        g = self.por_jugador.get(jugador_norm)
        if g is None:
            return 0
        g = g.head(10)
        pos = str(g.iloc[0]["position"]).upper()
        if pos == "QB":
            uso = g["passing_yards"] >= 100
        elif pos in ("K", "PK"):
            uso = (g["fg_att"] + g["pat_made"]) >= 1
        else:
            uso = (g["rushing_yards"] + g["receiving_yards"]) >= 10
        return int(uso.sum())
