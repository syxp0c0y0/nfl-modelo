"""Bitácora de picks: registro, CLV (línea de cierre) y resultados."""
import os
from datetime import datetime

import numpy as np
import pandas as pd

import config
from src.equipos import norm_jugador
from src.modelo_props import MERCADOS
from src.valor import LLAVE, mejores

COLS = ["registrado", "temporada", "semana", "event_id", "inicio", "local", "visita",
        "mercado", "jugador", "seleccion", "punto", "apuesta", "casa", "momio", "dec",
        "p_final", "ev", "stake", "momio_cierre", "p_cierre", "clv", "resultado", "ganancia"]


def cargar() -> pd.DataFrame:
    if not os.path.exists(config.BITACORA):
        return pd.DataFrame(columns=COLS)
    df = pd.read_csv(config.BITACORA)
    df["jugador"] = df["jugador"].fillna("")
    df["resultado"] = df["resultado"].astype(object)
    return df


def guardar(df):
    df[COLS].to_csv(config.BITACORA, index=False)


def registrar(apuestas: pd.DataFrame, temporada: int, semana: int) -> int:
    if apuestas is None or apuestas.empty:
        return 0
    nuevas = mejores(apuestas).copy()
    if nuevas.empty:
        return 0
    nuevas["registrado"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    nuevas["temporada"], nuevas["semana"] = temporada, semana
    for c in COLS:
        if c not in nuevas.columns:
            nuevas[c] = np.nan
    log = cargar()
    if not log.empty:
        ya = set(map(tuple, log[LLAVE].astype(str).values))
        nuevas = nuevas[[tuple(x) not in ya for x in nuevas[LLAVE].astype(str).values]]
    guardar(pd.concat([log, nuevas[COLS]], ignore_index=True))
    return len(nuevas)


def cierre(consolidado: pd.DataFrame) -> int:
    """Guarda el momio de cierre. Córrelo justo antes de que empiecen los partidos."""
    log = cargar()
    if log.empty or consolidado.empty:
        return 0
    c = consolidado.copy()
    c["k"] = c[LLAVE].astype(str).agg("|".join, axis=1)
    mapa = c.set_index("k")[["momio", "p_mercado"]].to_dict("index")
    n = 0
    for i, r in log[log["resultado"].isna()].iterrows():
        k = "|".join(str(r[x]) for x in LLAVE)
        if k in mapa:
            log.at[i, "momio_cierre"] = mapa[k]["momio"]
            log.at[i, "p_cierre"] = mapa[k]["p_mercado"]
            log.at[i, "clv"] = mapa[k]["p_mercado"] * r["dec"] - 1
            n += 1
    guardar(log)
    return n


def _resultado(r, partidos, stats):
    g = partidos[(partidos["season"] == r["temporada"]) & (partidos["week"] == r["semana"]) &
                 (partidos["home_team"] == r["local"]) & (partidos["away_team"] == r["visita"])]
    if g.empty or pd.isna(g.iloc[0]["home_score"]):
        return None
    hs, as_ = g.iloc[0]["home_score"], g.iloc[0]["away_score"]
    if r["mercado"] == "h2h":
        m = hs - as_ if r["seleccion"] == "home" else as_ - hs
        return "push" if m == 0 else "gana" if m > 0 else "pierde"
    if r["mercado"] == "spreads":
        m = (hs - as_ if r["seleccion"] == "home" else as_ - hs) + r["punto"]
        return "push" if m == 0 else "gana" if m > 0 else "pierde"
    if r["mercado"] == "totals":
        d = (hs + as_) - r["punto"]
        d = d if r["seleccion"] == "over" else -d
        return "push" if d == 0 else "gana" if d > 0 else "pierde"
    if r["mercado"] in MERCADOS:
        stat = MERCADOS[r["mercado"]][0]
        s = stats[(stats["jugador_norm"] == norm_jugador(r["jugador"])) &
                  (stats["season"] == r["temporada"]) & (stats["week"] == r["semana"])]
        if s.empty:
            return "anulada"  # no jugó o no hay dato
        v = s.iloc[0][stat]
        if r["seleccion"] == "yes":
            return "gana" if v >= 1 else "pierde"
        d = v - r["punto"] if r["seleccion"] == "over" else r["punto"] - v
        return "push" if d == 0 else "gana" if d > 0 else "pierde"
    return None


def calificar(partidos, stats) -> int:
    log = cargar()
    n = 0
    for i, r in log[log["resultado"].isna()].iterrows():
        res = _resultado(r, partidos, stats)
        if res is None:
            continue
        log.at[i, "resultado"] = res
        log.at[i, "ganancia"] = (r["stake"] * (r["dec"] - 1) if res == "gana"
                                 else -r["stake"] if res == "pierde" else 0.0)
        n += 1
    guardar(log)
    return n


def resumen() -> str:
    log = cargar()
    if log.empty:
        return "Todavía no hay picks registrados."
    hechos = log[log["resultado"].notna()]
    g, p, e = (hechos["resultado"] == "gana").sum(), (hechos["resultado"] == "pierde").sum(), \
        hechos["resultado"].isin(["push", "anulada"]).sum()
    apostado = hechos["stake"].sum()
    ganancia = hechos["ganancia"].sum()
    roi = ganancia / apostado if apostado else 0
    clv = log["clv"].dropna()
    lineas = [
        f"Picks registrados: {len(log)}  (pendientes: {log['resultado'].isna().sum()})",
        f"Récord: {g}-{p}-{e}   Apostado: ${apostado:,.2f}   Ganancia: ${ganancia:+,.2f}   ROI: {roi*100:+.1f}%",
        f"CLV promedio: {clv.mean()*100:+.2f}% en {len(clv)} picks "
        f"({(clv > 0).mean()*100:.0f}% le ganaron al cierre)" if len(clv) else "CLV: sin datos aún (corre 'cierre').",
        "",
        "Cómo leerlo: con pocos picks el ROI es casi puro ruido. El CLV es la mejor señal temprana;",
        "si después de 100+ picks es positivo, el modelo probablemente encuentra valor real.",
    ]
    for mercado, sub in hechos.groupby("mercado"):
        st = sub["stake"].sum()
        lineas.append(f"  {mercado:<22} {len(sub):>4} picks  ROI {sub['ganancia'].sum()/st*100 if st else 0:+.1f}%")
    return "\n".join(lineas)
