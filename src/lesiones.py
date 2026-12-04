"""Reporte de lesiones -> impacto en el marcador y redistribución en props.

- QB titular fuera: la ofensiva pierde QB_FUERA_PTS y bajan las yardas de pase del equipo.
- Otros jugadores: impacto proporcional a su % de yardas de scrimmage del equipo.
- Si falta un receptor/corredor, sus compañeros heredan su volumen (con tope).
"""
import numpy as np
import pandas as pd

import config
from src.equipos import norm_jugador

FUERA = {"Out", "Doubtful", "IR", "Inactive", "PUP", "Suspended"}
VENTANA = 8  # últimos partidos del equipo para medir participación


def peso_baja(estatus: str) -> float:
    if estatus in FUERA:
        return 1.0
    if estatus == "Questionable":
        return 1 - config.PROB_JUEGA_QUESTIONABLE
    if estatus == "No practicó":   # provisional, antes del reporte oficial
        return 0.5
    if estatus == "Limitado":
        return 0.1
    return 0.0


class Bajas:
    def __init__(self, stats: pd.DataFrame, lesiones: pd.DataFrame, temporada: int, semana: int):
        antes = (stats["season"] < temporada) | (stats["week"] < semana)
        s = stats[antes & (stats["season"] >= temporada - 1)].copy()
        s["orden"] = s["season"] * 100 + s["week"]
        s["scrimmage"] = s["rushing_yards"] + s["receiving_yards"]
        self.stats = s
        self.temporada, self.semana = temporada, semana
        self.lesiones = lesiones if lesiones is not None else pd.DataFrame()
        self.estatus = ({} if self.lesiones.empty else
                        dict(zip(self.lesiones["jugador_norm"], self.lesiones["estatus"])))
        self.ajuste_pts, self.factores, self.detalle, self.qb = {}, {}, [], {}
        for eq in s["equipo"].dropna().unique():
            self._equipo(eq)

    def ultimos_juegos(self, eq, n=VENTANA):
        return sorted(self.stats.loc[self.stats["equipo"] == eq, "orden"].unique())[-n:]

    def _equipo(self, eq):
        juegos = self.ultimos_juegos(eq)
        v = self.stats[(self.stats["equipo"] == eq) & self.stats["orden"].isin(juegos)]
        por = v.groupby("jugador_norm").agg(jugador=("jugador", "first"), pos=("position", "first"),
                                            scr=("scrimmage", "sum"), rec=("receiving_yards", "sum"),
                                            rush=("rushing_yards", "sum"), pase=("passing_yards", "sum"))
        tot = por[["scr", "rec", "rush"]].sum().replace(0, 1)
        ult3 = v[v["orden"].isin(juegos[-3:])]
        qb = ult3.groupby("jugador_norm")["passing_yards"].sum()
        qb_titular = qb.idxmax() if not qb.empty and qb.max() > 0 else None
        # ¿Cambió el QB? Comparamos el del último partido contra el que más lanzó en la ventana
        ultimo = v[v["orden"] == juegos[-1]].groupby("jugador")["passing_yards"].sum()
        principal = v.groupby("jugador")["passing_yards"].sum()
        cambio_pen = 0.0
        if not ultimo.empty and not principal.empty and ultimo.max() > 0:
            actual = ultimo.idxmax()
            info = {"actual": actual, "principal": principal.idxmax(),
                    "cambio": actual != principal.idxmax(), "ajuste": 0.0}
            est_principal = self.estatus.get(norm_jugador(info["principal"]), "")
            info["regresa"] = est_principal in ("Practicó completo", "Limitado", "Questionable")
            info["est_principal"] = est_principal
            if info["cambio"] and not info["regresa"]:
                # El rating del equipo se ajustó con partidos de otro QB: castigo proporcional
                # al peso que esos partidos tienen en el rating (vida media del modelo).
                todos = self.stats[self.stats["equipo"] == eq]
                lider = todos.loc[todos.groupby("orden")["passing_yards"].idxmax(), ["orden", "season", "week", "jugador"]]
                edad = (self.temporada - lider["season"]) * 25 + (self.semana - lider["week"])
                w = 0.5 ** (edad / config.VIDA_MEDIA_SEMANAS)
                frac = float(w[lider["jugador"] != actual].sum() / w.sum()) if w.sum() else 0.0
                cambio_pen = -config.QB_CAMBIO_PTS * frac
                info["ajuste"] = cambio_pen
                info["frac_otro"] = frac
            self.qb[eq] = info

        recientes = set(v.loc[v["orden"].isin(juegos[-2:]), "jugador_norm"])
        ajuste, falta_rec, falta_rush, qb_fuera = cambio_pen, 0.0, 0.0, 0.0
        if cambio_pen:
            self.detalle.append({"equipo": eq, "jugador": f"Cambio de QB → {self.qb[eq]['actual']}", "pos": "QB",
                                 "estatus": "Nuevo titular", "impacto_pts": cambio_pen, "pct_yardas": np.nan})
        for jn, r in por.iterrows():
            est = self.estatus.get(jn, "")
            w = peso_baja(est)
            # Si no jugó los últimos 2 partidos, su ausencia ya está en los números recientes
            if w == 0 or jn not in recientes:
                continue
            if jn == qb_titular and cambio_pen:
                continue  # ya castigado por el cambio de QB
            if jn == qb_titular:
                imp = config.QB_FUERA_PTS
                qb_fuera = w
            else:
                imp = r["scr"] / tot["scr"] * config.IMPACTO_SKILL_PTS
            ajuste -= w * imp
            falta_rec += w * r["rec"] / tot["rec"]
            falta_rush += w * r["rush"] / tot["rush"]
            if imp * w >= 0.2 or jn == qb_titular:
                self.detalle.append({"equipo": eq, "jugador": r["jugador"], "pos": r["pos"],
                                     "estatus": est, "impacto_pts": -w * imp,
                                     "pct_yardas": r["scr"] / tot["scr"]})
        f_rec = min(1 / max(1 - falta_rec, 0.01), config.REDISTRIB_MAX)
        f_rush = min(1 / max(1 - falta_rush, 0.01), config.REDISTRIB_MAX)
        f_qb = 1 - config.QB_FUERA_PASE * qb_fuera
        self.ajuste_pts[eq] = ajuste
        self.factores[eq] = {
            "passing_yards": f_qb, "passing_tds": f_qb,
            "receiving_yards": f_rec * f_qb, "receptions": f_rec,
            "rushing_yards": f_rush, "tds_totales": (f_rec + f_rush) / 2,
        }

    def factor(self, eq, stat) -> float:
        return self.factores.get(eq, {}).get(stat, 1.0)

    def tabla(self) -> pd.DataFrame:
        if not self.detalle:
            return pd.DataFrame(columns=["equipo", "jugador", "pos", "estatus", "impacto_pts", "pct_yardas"])
        return pd.DataFrame(self.detalle).sort_values(["equipo", "impacto_pts"])
