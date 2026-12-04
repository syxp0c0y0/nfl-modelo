"""Momios: The Odds API (varias casas, props) o consenso de nflverse como respaldo."""
import numpy as np
import pandas as pd
import requests

import config
from src.equipos import abbr

BASE = "https://api.the-odds-api.com/v4/sports/americanfootball_nfl"
COLS = ["event_id", "inicio", "local", "visita", "casa", "mercado", "seleccion",
        "jugador", "punto", "momio"]


# ---------- utilidades de momios ----------
def a_decimal(americano):
    a = np.asarray(americano, dtype=float)
    return np.where(a > 0, 1 + a / 100, 1 + 100 / np.abs(a))


def prob_implicita(americano):
    return 1 / a_decimal(americano)


def a_americano(prob):
    p = float(prob)
    if p <= 0 or p >= 1:
        return np.nan
    return -100 * p / (1 - p) if p >= 0.5 else 100 * (1 - p) / p


def fmt_momio(a):
    if pd.isna(a):
        return "-"
    a = int(round(a))
    return f"+{a}" if a > 0 else str(a)


# ---------- The Odds API ----------
def _get(url, params):
    import hashlib, json, os, time
    os.makedirs(config.CACHE_DIR, exist_ok=True)
    clave = hashlib.md5((url + json.dumps(params, sort_keys=True)).encode()).hexdigest()[:16]
    ruta = os.path.join(config.CACHE_DIR, f"momios_{clave}.json")
    if os.path.exists(ruta) and time.time() - os.path.getmtime(ruta) < config.HORAS_CACHE_MOMIOS * 3600:
        with open(ruta) as f:
            return json.load(f)
    datos = _get_api(url, params)
    with open(ruta, "w") as f:
        json.dump(datos, f)
    return datos


def _get_api(url, params):
    params = {**params, "apiKey": config.ODDS_API_KEY, "oddsFormat": "american"}
    if config.CASAS:
        params["bookmakers"] = ",".join(config.CASAS)
    else:
        params["regions"] = config.REGIONES
    r = requests.get(url, params=params, timeout=30)
    r.raise_for_status()
    restantes = r.headers.get("x-requests-remaining")
    if restantes is not None:
        print(f"  Créditos restantes en The Odds API: {restantes}")
        try:
            import os
            os.makedirs(config.CACHE_DIR, exist_ok=True)
            open(os.path.join(config.CACHE_DIR, "creditos.txt"), "w").write(str(int(float(restantes))))
        except Exception:
            pass
    return r.json()


def _sel_partido(mercado, nombre, local, visita):
    if mercado == "totals":
        return nombre.lower()
    return "home" if abbr(nombre) == local else "away"


def lineas_partidos_api() -> pd.DataFrame:
    eventos = _get(f"{BASE}/odds", {"markets": "h2h,spreads,totals"})
    filas = []
    for ev in eventos:
        local, visita = abbr(ev["home_team"]), abbr(ev["away_team"])
        for bk in ev.get("bookmakers", []):
            for mk in bk.get("markets", []):
                for o in mk.get("outcomes", []):
                    filas.append([ev["id"], ev["commence_time"], local, visita, bk["title"],
                                  mk["key"], _sel_partido(mk["key"], o["name"], local, visita),
                                  "", o.get("point", np.nan), o["price"]])
    return pd.DataFrame(filas, columns=COLS)


def props_api(eventos: pd.DataFrame) -> pd.DataFrame:
    filas = []
    for _, ev in eventos.iterrows():
        try:
            datos = _get(f"{BASE}/events/{ev['event_id']}/odds",
                         {"markets": ",".join(config.MERCADOS_PROPS)})
        except requests.HTTPError as e:
            print(f"  (aviso) props de {ev['visita']}@{ev['local']}: {e}")
            continue
        for bk in datos.get("bookmakers", []):
            for mk in bk.get("markets", []):
                for o in mk.get("outcomes", []):
                    filas.append([ev["event_id"], ev["inicio"], ev["local"], ev["visita"],
                                  bk["title"], mk["key"], o["name"].lower(),
                                  o.get("description", ""), o.get("point", np.nan), o["price"]])
    return pd.DataFrame(filas, columns=COLS)


# ---------- Respaldo: consenso de nflverse ----------
def lineas_partidos_nflverse(partidos: pd.DataFrame, temporada: int, semana: int) -> pd.DataFrame:
    sem = partidos[(partidos["season"] == temporada) & (partidos["week"] == semana)]
    filas = []
    for _, g in sem.iterrows():
        base = [g["game_id"], g.get("gameday", ""), g["home_team"], g["away_team"], "Consenso nflverse"]
        def add(mercado, sel, punto, momio):
            if pd.notna(momio):
                filas.append(base + [mercado, sel, "", punto, momio])
        add("h2h", "home", np.nan, g.get("home_moneyline"))
        add("h2h", "away", np.nan, g.get("away_moneyline"))
        if pd.notna(g.get("spread_line")):  # positivo = local favorito
            add("spreads", "home", -g["spread_line"], g.get("home_spread_odds", -110))
            add("spreads", "away", g["spread_line"], g.get("away_spread_odds", -110))
        if pd.notna(g.get("total_line")):
            add("totals", "over", g["total_line"], g.get("over_odds", -110))
            add("totals", "under", g["total_line"], g.get("under_odds", -110))
    return pd.DataFrame(filas, columns=COLS)
