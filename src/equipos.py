"""Nombres de equipos y normalización de nombres de jugadores."""
import re
import unicodedata

NOMBRE_A_ABBR = {
    "Arizona Cardinals": "ARI", "Atlanta Falcons": "ATL", "Baltimore Ravens": "BAL",
    "Buffalo Bills": "BUF", "Carolina Panthers": "CAR", "Chicago Bears": "CHI",
    "Cincinnati Bengals": "CIN", "Cleveland Browns": "CLE", "Dallas Cowboys": "DAL",
    "Denver Broncos": "DEN", "Detroit Lions": "DET", "Green Bay Packers": "GB",
    "Houston Texans": "HOU", "Indianapolis Colts": "IND", "Jacksonville Jaguars": "JAX",
    "Kansas City Chiefs": "KC", "Las Vegas Raiders": "LV", "Los Angeles Chargers": "LAC",
    "Los Angeles Rams": "LA", "Miami Dolphins": "MIA", "Minnesota Vikings": "MIN",
    "New England Patriots": "NE", "New Orleans Saints": "NO", "New York Giants": "NYG",
    "New York Jets": "NYJ", "Philadelphia Eagles": "PHI", "Pittsburgh Steelers": "PIT",
    "San Francisco 49ers": "SF", "Seattle Seahawks": "SEA", "Tampa Bay Buccaneers": "TB",
    "Tennessee Titans": "TEN", "Washington Commanders": "WAS",
}

ALIAS_ABBR = {"LAR": "LA", "OAK": "LV", "SD": "LAC", "STL": "LA", "WSH": "WAS", "JAC": "JAX"}


def abbr(equipo: str) -> str:
    if equipo in NOMBRE_A_ABBR:
        return NOMBRE_A_ABBR[equipo]
    e = str(equipo).upper().strip()
    return ALIAS_ABBR.get(e, e)


_SUFIJOS = {"jr", "sr", "ii", "iii", "iv", "v"}


def norm_jugador(nombre: str) -> str:
    """'Kenneth Walker III' -> 'kenneth walker'; 'D.K. Metcalf' -> 'dk metcalf'."""
    s = unicodedata.normalize("NFKD", str(nombre)).encode("ascii", "ignore").decode()
    s = s.lower().replace(".", "").replace("'", "")
    s = re.sub(r"[^a-z ]", " ", s)
    partes = [p for p in s.split() if p not in _SUFIJOS]
    return " ".join(partes)
