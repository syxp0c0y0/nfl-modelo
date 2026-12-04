"""Pronóstico del clima a la hora del kickoff (Open-Meteo, gratis, sin llave)."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import requests

import config

# equipo local -> (lat, lon, techo). Techo: "dome" incluye retráctiles (cierran con mal clima).
ESTADIOS = {
    "ARI": (33.5276, -112.2626, "dome"), "ATL": (33.7554, -84.4008, "dome"),
    "BAL": (39.2780, -76.6227, "out"), "BUF": (42.7738, -78.7870, "out"),
    "CAR": (35.2258, -80.8528, "out"), "CHI": (41.8623, -87.6167, "out"),
    "CIN": (39.0955, -84.5160, "out"), "CLE": (41.5061, -81.6995, "out"),
    "DAL": (32.7473, -97.0945, "dome"), "DEN": (39.7439, -105.0201, "out"),
    "DET": (42.3400, -83.0456, "dome"), "GB": (44.5013, -88.0622, "out"),
    "HOU": (29.6847, -95.4107, "dome"), "IND": (39.7601, -86.1639, "dome"),
    "JAX": (30.3239, -81.6373, "out"), "KC": (39.0489, -94.4839, "out"),
    "LV": (36.0909, -115.1833, "dome"), "LAC": (33.9535, -118.3392, "dome"),
    "LA": (33.9535, -118.3392, "dome"), "MIA": (25.9580, -80.2389, "out"),
    "MIN": (44.9736, -93.2575, "dome"), "NE": (42.0909, -71.2643, "out"),
    "NO": (29.9511, -90.0812, "dome"), "NYG": (40.8135, -74.0745, "out"),
    "NYJ": (40.8135, -74.0745, "out"), "PHI": (39.9008, -75.1675, "out"),
    "PIT": (40.4468, -80.0158, "out"), "SF": (37.4030, -121.9700, "out"),
    "SEA": (47.5952, -122.3316, "out"), "TB": (27.9759, -82.5033, "out"),
    "TEN": (36.1665, -86.7713, "out"), "WAS": (38.9077, -76.8645, "out"),
}

URL = "https://api.open-meteo.com/v1/forecast"
NEUTRO = {"ajuste_total": 0.0, "factor_pase": 1.0, "factor_fg": 1.0}


def efectos(temp_f, viento, precip_mm) -> dict:
    """Convierte el clima en ajustes al modelo."""
    extra = max(0.0, viento - config.VIENTO_UMBRAL)
    ajuste = config.TOTAL_POR_MPH * extra
    pase = 1 - config.PASE_POR_MPH * extra
    fg = 1 - config.FG_POR_MPH * extra
    llueve = precip_mm >= 0.5
    if llueve and temp_f <= 32:
        ajuste += config.NIEVE_PTS; pase *= 0.93
    elif llueve:
        ajuste += config.LLUVIA_PTS; pase *= 0.95
    if temp_f < 20:
        ajuste += config.FRIO_PTS; fg *= 0.95
    return {"ajuste_total": ajuste, "factor_pase": max(pase, 0.80), "factor_fg": max(fg, 0.75)}


def describir(c) -> str:
    if c.get("techo") == "dome":
        return "Techado"
    if "temp_f" not in c:
        return "Sin pronóstico"
    t = f"{c['temp_f']:.0f}°F ({(c['temp_f']-32)*5/9:.0f}°C), viento {c['viento']:.0f} mph"
    if c["precip"] >= 0.5:
        t += ", nieve" if c["temp_f"] <= 32 else ", lluvia"
    return t


def _kickoff_utc(g) -> datetime | None:
    try:
        hora = str(g.get("gametime") or "13:00")
        local = datetime.strptime(f"{g['gameday']} {hora}", "%Y-%m-%d %H:%M")
        return local.replace(tzinfo=ZoneInfo("America/New_York")).astimezone(ZoneInfo("UTC"))
    except Exception:
        return None


def obtener(semana_df: pd.DataFrame) -> dict:
    """Igual que _obtener, pero guarda el resultado y lo reutiliza si la red falla."""
    import json, os, time
    os.makedirs(config.CACHE_DIR, exist_ok=True)
    ruta = os.path.join(config.CACHE_DIR, "clima.json")
    res = _obtener(semana_df)
    previo = {}
    if os.path.exists(ruta):
        try:
            previo = json.load(open(ruta))
        except Exception:
            previo = {}
    for (l, v), c in res.items():
        k = f"{l}|{v}"
        if "temp_f" in c:
            previo[k] = {**c, "_t": time.time()}
        elif str(c.get("desc", "")).startswith("Error") and k in previo and time.time() - previo[k]["_t"] < 12 * 3600:
            res[(l, v)] = {x: y for x, y in previo[k].items() if x != "_t"}
    json.dump(previo, open(ruta, "w"))
    return res


def _obtener(semana_df: pd.DataFrame) -> dict:
    res = {}
    for _, g in semana_df.iterrows():
        clave = (g["home_team"], g["away_team"])
        techo = str(g.get("roof") or "").lower()
        est = ESTADIOS.get(g["home_team"])
        if g.get("location") == "Neutral" or est is None:
            res[clave] = {**NEUTRO, "techo": "?", "desc": "Sede neutral (revisar)"}
            continue
        if est[2] == "dome" or techo in ("dome", "closed"):
            res[clave] = {**NEUTRO, "techo": "dome", "desc": "Techado"}
            continue
        ko = _kickoff_utc(g)
        if ko is None or ko - datetime.now(ZoneInfo("UTC")) > timedelta(days=15):
            res[clave] = {**NEUTRO, "techo": "out", "desc": "Sin pronóstico aún"}
            continue
        try:
            r = requests.get(URL, timeout=20, params={
                "latitude": est[0], "longitude": est[1],
                "hourly": "temperature_2m,precipitation,wind_speed_10m",
                "temperature_unit": "fahrenheit", "wind_speed_unit": "mph",
                "timezone": "UTC", "start_date": ko.strftime("%Y-%m-%d"),
                "end_date": (ko + timedelta(hours=4)).strftime("%Y-%m-%d")})
            r.raise_for_status()
            h = pd.DataFrame(r.json()["hourly"])
            h["time"] = pd.to_datetime(h["time"], utc=True)
            ventana = h[(h["time"] >= ko.replace(minute=0)) & (h["time"] <= ko + timedelta(hours=3))]
            c = {"techo": "out", "temp_f": ventana["temperature_2m"].mean(),
                 "viento": ventana["wind_speed_10m"].mean(), "precip": ventana["precipitation"].mean()}
            c.update(efectos(c["temp_f"], c["viento"], c["precip"]))
            c["desc"] = describir(c)
            res[clave] = c
        except Exception as e:
            res[clave] = {**NEUTRO, "techo": "out", "desc": f"Error de clima ({type(e).__name__})"}
    return res
