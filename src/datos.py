"""Descarga y limpieza de datos de nflverse (gratis, se actualiza a diario)."""
import io
import os
import time

import numpy as np
import pandas as pd
import requests

import config
from src.equipos import abbr, norm_jugador

URL_PARTIDOS = "https://github.com/nflverse/nfldata/raw/master/data/games.csv"
URLS_STATS = [
    "https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{s}.csv",
    "https://github.com/nflverse/nflverse-data/releases/download/player_stats/player_stats_{s}.csv",
]
URL_LESIONES = "https://github.com/nflverse/nflverse-data/releases/download/injuries/injuries_{s}.csv"

HORAS_CACHE = 6


def _descargar_csv(url: str, nombre_cache: str) -> pd.DataFrame:
    os.makedirs(config.CACHE_DIR, exist_ok=True)
    ruta = os.path.join(config.CACHE_DIR, nombre_cache)
    if os.path.exists(ruta) and time.time() - os.path.getmtime(ruta) < HORAS_CACHE * 3600:
        return pd.read_csv(ruta, low_memory=False)
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    with open(ruta, "wb") as f:
        f.write(r.content)
    return pd.read_csv(io.BytesIO(r.content), low_memory=False)


def cargar_partidos() -> pd.DataFrame:
    df = _descargar_csv(URL_PARTIDOS, "games.csv")
    df["home_team"] = df["home_team"].map(abbr)
    df["away_team"] = df["away_team"].map(abbr)
    return df


def _limpiar_stats(df: pd.DataFrame) -> pd.DataFrame:
    ren = {}
    if "player_display_name" in df.columns:
        ren["player_display_name"] = "jugador"
    elif "player_name" in df.columns:
        ren["player_name"] = "jugador"
    if "team" in df.columns:
        ren["team"] = "equipo"
    elif "recent_team" in df.columns:
        ren["recent_team"] = "equipo"
    ren["opponent_team"] = "rival"
    df = df.rename(columns=ren)
    if "season_type" in df.columns:
        df = df[df["season_type"].isin(["REG", "POST"])]
    for c in ["passing_yards", "passing_tds", "rushing_yards", "rushing_tds",
              "receiving_yards", "receiving_tds", "receptions"]:
        if c not in df.columns:
            df[c] = 0.0
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
    for c in ["fg_made", "fg_att", "pat_made"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0) if c in df.columns else 0.0
    df["tds_totales"] = df["rushing_tds"] + df["receiving_tds"]
    df["kicking_pts"] = 3 * df["fg_made"] + df["pat_made"]
    df["equipo"] = df["equipo"].map(abbr)
    df["rival"] = df["rival"].map(abbr)
    df["jugador_norm"] = df["jugador"].map(norm_jugador)
    if "position" not in df.columns:
        df["position"] = ""
    cols = ["jugador", "jugador_norm", "position", "equipo", "rival", "season", "week",
            "passing_yards", "passing_tds", "rushing_yards", "rushing_tds",
            "receiving_yards", "receiving_tds", "receptions", "tds_totales",
            "fg_made", "fg_att", "pat_made", "kicking_pts"]
    return df[cols]


def cargar_stats_jugadores(temporadas) -> pd.DataFrame:
    partes = []
    for s in temporadas:
        for plantilla in URLS_STATS:
            try:
                partes.append(_limpiar_stats(_descargar_csv(plantilla.format(s=s), f"stats_{s}.csv")))
                break
            except Exception:
                continue
        else:
            print(f"  (aviso) No encontré stats de jugadores para {s}")
    if not partes:
        raise RuntimeError("No se pudieron descargar stats de jugadores.")
    return pd.concat(partes, ignore_index=True)


COLS_LESIONES = ["jugador", "jugador_norm", "equipo", "posicion", "estatus", "lesion"]


def cargar_lesiones(temporada, semana) -> pd.DataFrame:
    """Reporte oficial de lesiones de la semana (o el más reciente). Si falla, vacío."""
    try:
        df = _descargar_csv(URL_LESIONES.format(s=temporada), f"lesiones_{temporada}.csv")
    except Exception as e:
        print(f"  (aviso) No pude bajar el reporte de lesiones: {e}")
        return pd.DataFrame(columns=COLS_LESIONES)
    if df.empty or "report_status" not in df.columns:
        return pd.DataFrame(columns=COLS_LESIONES)
    if "game_type" in df.columns:
        df = df[df["game_type"].isin(["REG", "POST"])]
    sem = semana if semana in set(df["week"]) else df["week"].max()
    if sem != semana:
        print(f"  (aviso) Aún no sale el reporte de lesiones de la semana {semana}; uso el de la {sem}.")
    df = df[df["week"] == sem].copy()
    # El estatus oficial sale el viernes; antes usamos la participación en práctica como provisional
    practica = df.get("practice_status", pd.Series("", index=df.index)).fillna("")
    prov = practica.map(lambda p: "No practicó" if "Did Not" in p else "Limitado" if "Limited" in p
                        else "Practicó completo" if "Full" in p else None)
    df["estatus"] = df["report_status"].where(df["report_status"].notna(), prov)
    df = df[df["estatus"].notna()]
    if df["report_status"].notna().sum() < 20:
        print("  (aviso) El reporte oficial de lesiones aún no sale completo (normalmente viernes en la tarde);"
              " uso la participación en práctica como estatus provisional.")
    nombre = "full_name" if "full_name" in df.columns else "player_name"
    lesion = df.get("report_primary_injury", pd.Series("", index=df.index))
    lesion = lesion.fillna(df.get("practice_primary_injury", pd.Series("", index=df.index)))
    return pd.DataFrame({
        "jugador": df[nombre], "jugador_norm": df[nombre].map(norm_jugador),
        "equipo": df["team"].map(abbr), "posicion": df.get("position", ""),
        "estatus": df["estatus"], "lesion": lesion,
    })


def semana_actual(partidos: pd.DataFrame, temporada: int) -> int:
    t = partidos[partidos["season"] == temporada]
    pendientes = t[t["home_score"].isna()]
    if pendientes.empty:
        return int(t["week"].max())
    return int(pendientes["week"].min())
