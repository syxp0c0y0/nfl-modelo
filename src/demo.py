"""Datos sintéticos para probar el sistema sin internet (python nfl.py analizar --demo)."""
import numpy as np
import pandas as pd

from src.equipos import NOMBRE_A_ABBR, norm_jugador
from src.momios import COLS, a_americano

EQUIPOS = sorted(NOMBRE_A_ABBR.values())
POS = [("QB", "passing_yards", 230, 1.5), ("RB", "rushing_yards", 70, 0.5),
       ("WR", "receiving_yards", 70, 0.45), ("WR", "receiving_yards", 50, 0.35),
       ("TE", "receiving_yards", 40, 0.3), ("K", "fg_made", 1.7, 0)]


def generar(temporada=2026, semana=14, semilla=7):
    rng = np.random.default_rng(semilla)
    of = dict(zip(EQUIPOS, rng.normal(0, 4, 32)))
    de = dict(zip(EQUIPOS, rng.normal(0, 4, 32)))
    partidos, stats = [], []
    jugadores = {e: [(f"Jugador {e} {'ABCDEF'[i]}", p, s, m * rng.uniform(0.8, 1.25), td)
                     for i, (p, s, m, td) in enumerate(POS)] for e in EQUIPOS}

    for season, semanas in [(temporada - 1, 18), (temporada, semana)]:
        for wk in range(1, semanas + 1):
            orden = rng.permutation(EQUIPOS)
            for j in range(16):
                h, a = orden[2 * j], orden[2 * j + 1]
                jugado = not (season == temporada and wk == semana)
                hs = as_ = np.nan
                if jugado:
                    hs = max(0, round(22.5 + 1 + of[h] - de[a] + rng.normal(0, 9.5)))
                    as_ = max(0, round(22.5 - 1 + of[a] - de[h] + rng.normal(0, 9.5)))
                    for eq, rv in [(h, a), (a, h)]:
                        for nombre, pos, stat, media, td in jugadores[eq]:
                            mu = media * (1 + (of[eq] - de[rv]) / 40)
                            fila = dict(jugador=nombre, jugador_norm=norm_jugador(nombre), position=pos,
                                        equipo=eq, rival=rv, season=season, week=wk,
                                        passing_yards=0.0, passing_tds=0.0, rushing_yards=0.0,
                                        rushing_tds=0.0, receiving_yards=0.0, receiving_tds=0.0,
                                        receptions=0.0, fg_made=0.0, fg_att=0.0, pat_made=0.0)
                            if pos == "K":
                                fila["fg_made"] = float(rng.poisson(mu))
                                fila["pat_made"] = float(rng.poisson(2.3 * (1 + (of[eq] - de[rv]) / 25)))
                                fila["fg_att"] = fila["fg_made"] + float(rng.poisson(0.3))
                            else:
                                fila[stat] = max(0.0, rng.normal(mu, 0.4 * mu))
                            if pos in ("K",):
                                pass
                            elif pos == "QB":
                                fila["passing_tds"] = float(rng.poisson(td))
                            elif pos == "RB":
                                fila["rushing_tds"] = float(rng.poisson(td))
                            else:
                                fila["receiving_tds"] = float(rng.poisson(td))
                                fila["receptions"] = float(rng.poisson(fila[stat] / 12 + 0.5))
                            fila["tds_totales"] = fila["rushing_tds"] + fila["receiving_tds"]
                            fila["kicking_pts"] = 3 * fila["fg_made"] + fila["pat_made"]
                            stats.append(fila)
                partidos.append(dict(game_id=f"{season}_{wk:02d}_{a}_{h}", season=season, week=wk,
                                     game_type="REG", gameday=f"{season}-12-06", gametime="13:00",
                                     roof="outdoors", home_team=h, away_team=a,
                                     home_score=hs, away_score=as_, location="Home"))
    partidos, stats = pd.DataFrame(partidos), pd.DataFrame(stats)

    # Momios ficticios de 3 casas con ruido alrededor de la "verdad"
    casas = ["CasaA", "CasaB", "CasaC"]
    sem = partidos[(partidos["season"] == temporada) & (partidos["week"] == semana)]
    lineas, props = [], []
    for _, g in sem.iterrows():
        h, a, eid = g["home_team"], g["away_team"], g["game_id"]
        margen = 2 + of[h] - de[a] - (of[a] - de[h])
        total = 45 + of[h] + of[a] - de[h] - de[a]
        base = [eid, "2026-12-06T18:00:00Z", h, a]
        for c in casas:
            sp = round((margen + rng.normal(0, 0.7)) * 2) / 2
            tt = round((total + rng.normal(0, 0.7)) * 2) / 2
            from scipy.stats import norm
            ph = 1 - norm.cdf(0, margen + rng.normal(0, 1), 13.5)
            lineas += [base + [c, "spreads", "home", "", -sp, -110], base + [c, "spreads", "away", "", sp, -110],
                       base + [c, "totals", "over", "", tt, -110], base + [c, "totals", "under", "", tt, -110],
                       base + [c, "h2h", "home", "", np.nan, round(a_americano(min(ph * 1.045, 0.97)))],
                       base + [c, "h2h", "away", "", np.nan, round(a_americano(min((1 - ph) * 1.045, 0.97)))]]
            for eq in (h, a):
                for nombre, pos, stat, media, td in jugadores[eq]:
                    if pos == "K":
                        props += [base + [c, "player_field_goals", "over", nombre, 1.5, -125],
                                  base + [c, "player_field_goals", "under", nombre, 1.5, +100],
                                  base + [c, "player_kicking_points", "over", nombre, 7.5, -115],
                                  base + [c, "player_kicking_points", "under", nombre, 7.5, -105]]
                        continue
                    mk = {"passing_yards": "player_pass_yds", "rushing_yards": "player_rush_yds",
                          "receiving_yards": "player_reception_yds"}[stat]
                    ln = round(media * rng.uniform(0.95, 1.05)) + 0.5
                    props += [base + [c, mk, "over", nombre, ln, -115], base + [c, mk, "under", nombre, ln, -105]]
                    if pos != "QB":
                        props += [base + [c, "player_anytime_td", "yes", nombre, np.nan,
                                          int(rng.choice([+110, +150, +200, +260]))]]
    # Lesiones ficticias: algunos titulares fuera o en duda
    les = []
    for e in rng.choice(EQUIPOS, 10, replace=False):
        nombre, pos = jugadores[e][int(rng.integers(0, 5))][:2]
        est = str(rng.choice(["Out", "Questionable", "Doubtful"]))
        les.append(dict(jugador=nombre, jugador_norm=norm_jugador(nombre), equipo=e, posicion=pos,
                        estatus=est, lesion="Knee"))
    lesiones = pd.DataFrame(les)

    # Clima ficticio
    from src.clima import ESTADIOS, NEUTRO, describir, efectos
    clima = {}
    for _, g in sem.iterrows():
        if ESTADIOS[g["home_team"]][2] == "dome":
            clima[(g["home_team"], g["away_team"])] = {**NEUTRO, "techo": "dome", "desc": "Techado"}
            continue
        cc = {"techo": "out", "temp_f": float(rng.uniform(15, 60)), "viento": float(rng.uniform(2, 22)),
              "precip": float(rng.choice([0, 0, 0, 1.2]))}
        cc.update(efectos(cc["temp_f"], cc["viento"], cc["precip"]))
        cc["desc"] = describir(cc)
        clima[(g["home_team"], g["away_team"])] = cc
    return (partidos, stats, pd.DataFrame(lineas, columns=COLS), pd.DataFrame(props, columns=COLS),
            lesiones, clima)
