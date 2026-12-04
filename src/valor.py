"""Quita el vig, encuentra el mejor momio y calcula EV y stake (Kelly fraccional)."""
import numpy as np
import pandas as pd

import config
from src.momios import a_decimal, prob_implicita

LLAVE = ["event_id", "mercado", "jugador", "seleccion", "punto"]


def consolidar(df: pd.DataFrame) -> pd.DataFrame:
    """Una fila por apuesta posible: mejor momio + prob. justa del mercado (sin vig)."""
    if df.empty:
        return df
    df = df.copy()
    df["punto"] = df["punto"].fillna(0.0).astype(float)
    df["jugador"] = df["jugador"].fillna("")
    df["imp"] = prob_implicita(df["momio"])
    df["dec"] = a_decimal(df["momio"])
    # Clave para emparejar los dos lados de un mismo mercado en una misma casa
    df["clave"] = np.where((df["mercado"] == "spreads") & (df["seleccion"] == "away"),
                           -df["punto"], df["punto"])
    grp = df.groupby(["event_id", "casa", "mercado", "jugador", "clave"])["imp"]
    suma, cuenta = grp.transform("sum"), grp.transform("count")
    df["p_justa"] = np.where(cuenta >= 2, df["imp"] / suma,
                             df["imp"] / (1 + config.VIG_UNILATERAL))

    justa = df.groupby(LLAVE)["p_justa"].mean().rename("p_mercado")
    n_casas = df.groupby(LLAVE)["casa"].nunique().rename("casas")
    mejor = df.loc[df.groupby(LLAVE)["dec"].idxmax(),
                   LLAVE + ["casa", "momio", "dec", "inicio", "local", "visita"]]
    return mejor.join(justa, on=LLAVE).join(n_casas, on=LLAVE).reset_index(drop=True)


def evaluar(df: pd.DataFrame, peso: float | None = None) -> pd.DataFrame:
    """Requiere columna p_modelo. Agrega p_final, EV, stake y bandera de valor."""
    df = df.copy()
    peso = config.PESO_MODELO if peso is None else peso
    df["p_final"] = peso * df["p_modelo"] + (1 - peso) * df["p_mercado"]
    df["ev"] = df["p_final"] * df["dec"] - 1
    kelly = (df["p_final"] * df["dec"] - 1) / (df["dec"] - 1)
    df["stake_pct"] = np.clip(kelly * config.KELLY_FRACCION, 0, config.STAKE_MAXIMO)
    df["stake"] = (df["stake_pct"] * config.BANKROLL).round(2)
    df["valor"] = df["ev"] >= config.EDGE_MINIMO
    return df


def mejores(df: pd.DataFrame) -> pd.DataFrame:
    """Solo apuestas con valor y una por selección (la de mayor EV entre las distintas líneas)."""
    if df is None or df.empty:
        return df
    v = df[df["valor"]].sort_values("ev", ascending=False)
    return v.drop_duplicates(["event_id", "mercado", "jugador", "seleccion"])
