"""Ratings ofensivos/defensivos por equipo con mínimos cuadrados ponderados + ridge.

Puntos local  = mu + hfa/2 + of_local - def_visita
Puntos visita = mu - hfa/2 + of_visita - def_local
Los partidos recientes pesan más (vida media configurable).
"""
import numpy as np
import pandas as pd
from scipy.stats import norm

import config


def ajustar(partidos: pd.DataFrame, temporada: int, semana: int) -> dict:
    df = partidos[(partidos["season"] >= temporada - 1) & partidos["home_score"].notna()]
    df = df[(df["season"] < temporada) | (df["week"] < semana)].copy()
    if df.empty:
        raise RuntimeError("No hay partidos jugados para ajustar el modelo.")

    # Cada temporada anterior "cuesta" 25 semanas: el receso también resta peso.
    edad = (temporada - df["season"]) * 25 + (semana - df["week"])
    w = 0.5 ** (edad.to_numpy() / config.VIDA_MEDIA_SEMANAS)

    equipos = sorted(set(df["home_team"]) | set(df["away_team"]))
    idx = {e: i for i, e in enumerate(equipos)}
    n = len(equipos)
    p = 2 + 2 * n  # mu, hfa, of[n], def[n]

    neutral = (df.get("location", pd.Series("Home", index=df.index)) == "Neutral").to_numpy()
    filas, y, pesos = [], [], []
    for (h, a, hs, as_, wi, neu) in zip(df["home_team"], df["away_team"], df["home_score"],
                                        df["away_score"], w, neutral):
        f = np.zeros(p); f[0] = 1; f[1] = 0 if neu else 0.5
        f[2 + idx[h]] = 1; f[2 + n + idx[a]] = -1
        filas.append(f); y.append(hs); pesos.append(wi)
        f = np.zeros(p); f[0] = 1; f[1] = 0 if neu else -0.5
        f[2 + idx[a]] = 1; f[2 + n + idx[h]] = -1
        filas.append(f); y.append(as_); pesos.append(wi)

    X = np.array(filas); y = np.array(y, dtype=float); sw = np.sqrt(np.array(pesos))
    Xw, yw = X * sw[:, None], y * sw
    # Ridge solo sobre ratings de equipo (no sobre mu ni hfa)
    R = np.zeros((2 * n, p)); R[:, 2:] = np.eye(2 * n) * np.sqrt(config.RIDGE)
    beta, *_ = np.linalg.lstsq(np.vstack([Xw, R]), np.concatenate([yw, np.zeros(2 * n)]), rcond=None)

    return {
        "mu": beta[0], "hfa": beta[1],
        "of": {e: beta[2 + i] for e, i in idx.items()},
        "de": {e: beta[2 + n + i] for e, i in idx.items()},
    }


def predecir(params: dict, local: str, visita: str, neutral: bool = False,
             adj_local: float = 0.0, adj_visita: float = 0.0, adj_clima: float = 0.0) -> dict:
    """adj_local/adj_visita: puntos por bajas de cada ofensiva. adj_clima: puntos al total."""
    h = 0 if neutral else params["hfa"]
    pl = params["mu"] + h / 2 + params["of"].get(local, 0) - params["de"].get(visita, 0)
    pv = params["mu"] - h / 2 + params["of"].get(visita, 0) - params["de"].get(local, 0)
    pl += adj_local + adj_clima / 2
    pv += adj_visita + adj_clima / 2
    margen = pl - pv
    return {
        "pts_local": pl, "pts_visita": pv, "margen": margen, "total": pl + pv,
        "p_gana_local": 1 - norm.cdf(0, margen, config.DESV_MARGEN),
    }


def prob_spread(pred: dict, lado: str, linea: float) -> float:
    """Prob. de cubrir. lado='home'/'away'; linea desde la perspectiva de ese lado (ej. -3.5)."""
    m = pred["margen"] if lado == "home" else -pred["margen"]
    return 1 - norm.cdf(-linea, m, config.DESV_MARGEN)


def prob_total(pred: dict, lado: str, linea: float) -> float:
    p_over = 1 - norm.cdf(linea, pred["total"], config.DESV_TOTAL)
    return p_over if lado == "over" else 1 - p_over


def tabla_ratings(params: dict) -> pd.DataFrame:
    filas = [{"equipo": e, "ofensiva": params["of"][e], "defensiva": params["de"][e],
              "neto": params["of"][e] + params["de"][e]} for e in params["of"]]
    return pd.DataFrame(filas).sort_values("neto", ascending=False).reset_index(drop=True)
