"""App interactiva (un solo HTML): partidos, detalle, plantillas y picks >= 70% con justificación."""
import json
import os

import numpy as np
import pandas as pd

import config
from src.analisis import ajustes
from src.clima import NEUTRO
from src.equipos import NOMBRE_A_ABBR
from src.lesiones import FUERA, peso_baja
from src.modelo_props import MERCADOS, ModeloProps
from src.momios import a_americano, fmt_momio

UMBRAL_PICK = 0.70

NOMBRES = {v: k for k, v in NOMBRE_A_ABBR.items()}
COLORES = {
    "ARI": ("#97233F", "#FFB612"), "ATL": ("#A71930", "#000000"), "BAL": ("#241773", "#9E7C0C"),
    "BUF": ("#00338D", "#C60C30"), "CAR": ("#0085CA", "#101820"), "CHI": ("#0B162A", "#C83803"),
    "CIN": ("#FB4F14", "#000000"), "CLE": ("#311D00", "#FF3C00"), "DAL": ("#003594", "#869397"),
    "DEN": ("#FB4F14", "#002244"), "DET": ("#0076B6", "#B0B7BC"), "GB": ("#203731", "#FFB612"),
    "HOU": ("#03202F", "#A71930"), "IND": ("#002C5F", "#A2AAAD"), "JAX": ("#006778", "#D7A22A"),
    "KC": ("#E31837", "#FFB81C"), "LV": ("#000000", "#A5ACAF"), "LAC": ("#0080C6", "#FFC20E"),
    "LA": ("#003594", "#FFA300"), "MIA": ("#008E97", "#FC4C02"), "MIN": ("#4F2683", "#FFC62F"),
    "NE": ("#002244", "#C60C30"), "NO": ("#101820", "#D3BC8D"), "NYG": ("#0B2265", "#A71930"),
    "NYJ": ("#125740", "#FFFFFF"), "PHI": ("#004C54", "#A5ACAF"), "PIT": ("#101820", "#FFB612"),
    "SF": ("#AA0000", "#B3995D"), "SEA": ("#002244", "#69BE28"), "TB": ("#D50A0A", "#34302B"),
    "TEN": ("#0C2340", "#4B92DB"), "WAS": ("#5A1414", "#FFB612"),
}

GRUPO_POS = {"QB": "QB", "RB": "RB", "FB": "RB", "HB": "RB", "WR": "WR", "TE": "TE", "K": "K", "PK": "K"}
ORDEN_POS = {"QB": 0, "RB": 1, "WR": 2, "TE": 3, "K": 4}
MERCADOS_POS = {
    "QB": ["player_pass_yds", "player_pass_tds", "player_rush_yds"],
    "RB": ["player_rush_yds", "player_reception_yds", "player_receptions", "player_anytime_td"],
    "WR": ["player_reception_yds", "player_receptions", "player_anytime_td"],
    "TE": ["player_reception_yds", "player_receptions", "player_anytime_td"],
    "K": ["player_field_goals", "player_kicking_points"],
}
ETIQUETA = {
    "player_pass_yds": "Yardas por pase", "player_pass_tds": "TDs por pase",
    "player_rush_yds": "Yardas por carrera", "player_reception_yds": "Yardas por recepción",
    "player_receptions": "Recepciones", "player_anytime_td": "TDs (carrera + recepción)",
    "player_field_goals": "FGs anotados", "player_kicking_points": "Puntos de pateador",
}


def _f(x, d=1):
    return None if x is None or pd.isna(x) else round(float(x), d)


# ---------------- Plantillas ----------------
def _lineas_jugador(ap_props):
    """{(jugador_norm, mercado): (linea, p_over)} con la línea más ofrecida."""
    from src.equipos import norm_jugador
    out = {}
    if ap_props is None or ap_props.empty:
        return out
    ov = ap_props[ap_props["seleccion"].isin(["over", "yes"])]
    for (j, m), g in ov.groupby(["jugador", "mercado"]):
        r = g.sort_values("casas").iloc[-1]
        out[(norm_jugador(j), m)] = (r["punto"] if r["seleccion"] == "over" else None, r["p_modelo"])
    return out


def _plantilla(modelo, bajas, clima, preds, params, eq, rival, local, visita, lineas, temporada):
    st = modelo.stats
    juegos = sorted(st.loc[st["equipo"] == eq, "orden"].unique())
    if not juegos:
        return []
    recientes = set(st.loc[(st["equipo"] == eq) & st["orden"].isin(juegos[-3:]), "jugador_norm"])
    lesionados = {jn for jn, _ in bajas.estatus.items() if modelo.equipo_actual(jn) == eq}
    jugadores = []
    for jn in recientes | lesionados:
        g = modelo.por_jugador.get(jn)
        if g is None or g.iloc[0]["equipo"] != eq:
            continue
        grupo = GRUPO_POS.get(str(g.iloc[0]["position"]).upper())
        if grupo is None:
            continue
        ult = g.head(5)
        volumen = {"QB": ult["passing_yards"].mean(),
                   "RB": (ult["rushing_yards"] + ult["receiving_yards"]).mean(),
                   "WR": ult["receiving_yards"].mean(), "TE": ult["receiving_yards"].mean(),
                   "K": ult["fg_made"].mean() * 20 + ult["pat_made"].mean() * 5}[grupo]
        if volumen < (50 if grupo == "QB" else 8):
            continue
        estatus = bajas.estatus.get(jn, "")
        fuera = estatus in FUERA
        temp = g[g["season"] == temporada]
        base_prom = temp if len(temp) else g.head(10)
        stats = []
        for m in MERCADOS_POS[grupo]:
            stat = MERCADOS[m][0]
            mult, _ = ajustes(bajas, clima, preds, params, eq, stat, local, visita)
            proy = None if fuera else modelo.proyectar(jn, m, rival, mult)
            linea, p_over = lineas.get((jn, m), (None, None))
            fila = {"m": m, "label": ETIQUETA[m], "prom": _f(base_prom[stat].mean()),
                    "ult": [_f(x, 0) for x in g[stat].head(5)], "linea": _f(linea),
                    "p_over": _f(p_over, 3)}
            if m == "player_anytime_td":
                fila["proy"] = _f(1 - np.exp(-proy["media"]), 3) if proy else None
                fila["pct"] = True
            else:
                fila["proy"] = _f(proy["media"]) if proy else None
            stats.append(fila)
        jugadores.append({"id": jn, "nombre": g.iloc[0]["jugador"], "pos": grupo,
                          "estatus": estatus, "partidos": int(len(temp)), "volumen": float(volumen),
                          "stats": stats})
    jugadores.sort(key=lambda j: (ORDEN_POS[j["pos"]], -j["volumen"]))
    return jugadores


# ---------------- Justificaciones ----------------
def _pct(x):
    return f"{x*100:.0f}%"


def _riesgo(r):
    t = []
    imp = 1 / r["dec"]
    if r["ev"] < 0:
        t.append(f"Ojo: aunque el modelo le da {_pct(r['p_modelo'])}, el momio {fmt_momio(r['momio'])} "
                 f"ya cobra {_pct(imp)} de probabilidad. Con la mezcla modelo/mercado el EV es "
                 f"{r['ev']*100:+.1f}%: es probable que pegue, pero no hay valor en el precio.")
    else:
        t.append(f"El momio {fmt_momio(r['momio'])} ({r['casa']}) implica {_pct(imp)}; con la prob. "
                 f"combinada de {_pct(r['p_final'])} el EV es {r['ev']*100:+.1f}%. "
                 f"Stake sugerido: ${r['stake']:.2f}.")
    return t


def _just_partido(r, fila, preds, ratings):
    l, v = r["local"], r["visita"]
    pr = preds[(l, v)]
    rk = ratings.set_index("equipo")
    pos = {e: i + 1 for i, e in enumerate(ratings["equipo"])}
    t = [f"El modelo proyecta {v} {pr['pts_visita']:.1f} - {l} {pr['pts_local']:.1f} "
         f"(total {pr['total']:.1f})."]
    if r["mercado"] in ("spreads", "h2h"):
        eq = l if r["seleccion"] == "home" else v
        otro = v if eq == l else l
        m = pr["margen"] if eq == l else -pr["margen"]
        if r["mercado"] == "spreads":
            t.append(f"Para {eq} el modelo espera un margen de {m:+.1f}; con la línea {r['punto']:+g} "
                     f"le basta {'ganar por más de ' + format(-r['punto'], 'g') if r['punto'] < 0 else 'no perder por más de ' + format(r['punto'], 'g')}.")
        else:
            t.append(f"Margen esperado para {eq}: {m:+.1f} pts.")
        t.append(f"Power ranking del modelo: {eq} #{pos[eq]} (neto {rk.loc[eq,'neto']:+.1f}) vs "
                 f"{otro} #{pos[otro]} (neto {rk.loc[otro,'neto']:+.1f}).")
    else:
        t.append(f"Total proyectado {pr['total']:.1f} vs línea {r['punto']:g}: "
                 f"{abs(pr['total']-r['punto']):.1f} pts {'arriba' if pr['total'] > r['punto'] else 'abajo'}.")
        t.append(f"Ofensivas: {l} {rk.loc[l,'ofensiva']:+.1f}, {v} {rk.loc[v,'ofensiva']:+.1f}. "
                 f"Defensivas: {l} {rk.loc[l,'defensiva']:+.1f}, {v} {rk.loc[v,'defensiva']:+.1f}.")
    if fila["ajuste_clima"]:
        t.append(f"Clima: {fila['clima']} → {fila['ajuste_clima']:+.1f} pts al total.")
    for eq, k, txt in [(l, "ajuste_bajas_local", "bajas_local"), (v, "ajuste_bajas_visita", "bajas_visita")]:
        if fila[k]:
            t.append(f"Bajas de {eq} ({fila[k]:+.1f} pts): {fila[txt]}.")
    t.append(f"Probabilidad: modelo {_pct(r['p_modelo'])}, mercado sin vig {_pct(r['p_mercado'])}.")
    return t + _riesgo(r)


def _just_prop(r):
    stat_lbl = ETIQUETA.get(r["mercado"], r["tipo"]).lower()
    ult = ", ".join(f"{x:.0f}" for x in r["ultimos"])
    t = [f"{r['jugador']} promedia {r['base']:.1f} {stat_lbl} (ponderado, últimos {r['partidos_jug']} partidos). "
         f"Últimos 5: {ult}."]
    if r["rival"] and abs(r["f_def"] - 1) > 0.005:
        t.append(f"La defensa de {r['rival']} permite {(r['f_def']-1)*100:+.0f}% en este rubro vs. el "
                 f"promedio de la liga (ajuste ya encogido a la mitad).")
    det = r.get("det_ajustes") or {}
    if abs(det.get("bajas", 1) - 1) > 0.005:
        t.append(f"Bajas en su equipo: volumen ×{det['bajas']:.2f}.")
    if abs(det.get("clima", 1) - 1) > 0.005:
        t.append(f"Clima: ×{det['clima']:.2f}.")
    if abs(det.get("puntos", 1) - 1) > 0.005:
        t.append(f"Puntos esperados de su equipo: ×{det['puntos']:.2f}.")
    if r["seleccion"] == "yes":
        t.append(f"Proyección {r['proyeccion']:.2f} TDs → {_pct(r['p_modelo'])} de anotar al menos uno.")
    else:
        t.append(f"Proyección: {r['proyeccion']:.1f} vs línea {r['punto']:g} → "
                 f"{_pct(r['p_modelo'])} de {'superarla' if r['seleccion'] == 'over' else 'quedar abajo'}.")
    if r.get("lesion"):
        t.append(f"Aparece como {r['lesion']} en el reporte de lesiones: confirma que juegue.")
    t.append(f"Mercado sin vig: {_pct(r['p_mercado'])}.")
    return t + _riesgo(r)


def _alerta(fila):
    """Texto si el modelo choca fuerte con el mercado (casi siempre falta información)."""
    t = []
    ds, dt = fila["dif_spread"], fila["dif_total"]
    if pd.notna(ds) and abs(ds) >= 4:
        t.append(f"spread {abs(ds):.1f} pts")
    if pd.notna(dt) and abs(dt) >= 5:
        t.append(f"total {abs(dt):.1f} pts")
    if not t:
        return None
    return ("El modelo difiere del mercado por " + " y ".join(t) + ". Una diferencia así casi siempre "
            "significa que el mercado sabe algo que el modelo no (cambio de QB, lesiones, clima). "
            "Verifica antes de apostar.")


# ---------------- Construcción ----------------
def construir(sem_df, resumen, ap_part, ap_props, ratings, preds, params, bajas, clima,
              stats, lesiones, temporada, semana, fuente):
    modelo = ModeloProps(stats, temporada, semana)
    lineas = _lineas_jugador(ap_props)
    tabla_bajas = bajas.tabla()
    res = resumen.set_index("partido")
    juegos = []
    for _, g in sem_df.iterrows():
        l, v = g["home_team"], g["away_team"]
        fila = res.loc[f"{v} @ {l}"]
        pr = preds[(l, v)]
        gid = f"{v}-{l}"
        h2h = ap_part[(ap_part["local"] == l) & (ap_part["visita"] == v) & (ap_part["mercado"] == "h2h")
                      & (ap_part["seleccion"] == "home")] if not ap_part.empty else pd.DataFrame()
        p_mkt = float(h2h["p_mercado"].iloc[0]) if len(h2h) else None

        les = []
        if lesiones is not None and not lesiones.empty:
            for eq in (v, l):
                for x in lesiones[(lesiones["equipo"] == eq) & (lesiones["estatus"] != "Practicó completo")].itertuples():
                    imp = tabla_bajas[(tabla_bajas["equipo"] == eq) & (tabla_bajas["jugador"] == x.jugador)]
                    les.append({"eq": eq, "nombre": x.jugador, "pos": x.posicion, "estatus": x.estatus,
                                "lesion": x.lesion if isinstance(x.lesion, str) else "",
                                "impacto": _f(imp["impacto_pts"].iloc[0]) if len(imp) else None})

        plant = {eq: _plantilla(modelo, bajas, clima, preds, params, eq, otro, l, v, lineas, temporada)
                 for eq, otro in ((l, v), (v, l))}
        fg = {}
        for eq in (l, v):
            k = next((j for j in plant[eq] if j["pos"] == "K" and not j["estatus"]), None)
            val = k and next((s["proy"] for s in k["stats"] if s["m"] == "player_field_goals"), None)
            pts = pr["pts_local"] if eq == l else pr["pts_visita"]
            fg[eq] = {"valor": val if val is not None else _f(pts * 0.073),
                      "estimado": val is None, "pateador": k["nombre"] if k else None}

        lin = []
        if not ap_part.empty:
            sub = ap_part[(ap_part["local"] == l) & (ap_part["visita"] == v)]
            sub = sub.sort_values(["casas", "ev"], ascending=False).drop_duplicates(["mercado", "seleccion"])
            for r in sub.sort_values(["mercado", "seleccion"]).itertuples():
                lin.append({"apuesta": r.apuesta, "momio": fmt_momio(r.momio), "casa": r.casa,
                            "pm": _f(r.p_modelo, 3), "pk": _f(r.p_mercado, 3), "ev": _f(r.ev, 3)})
        c = clima.get((l, v), NEUTRO)
        juegos.append({
            "id": gid, "local": l, "visita": v, "nl": NOMBRES.get(l, l), "nv": NOMBRES.get(v, v),
            "fecha": f"{g.get('gameday', '')} {g.get('gametime', '') if isinstance(g.get('gametime'), str) else ''}".strip(),
            "pm_local": _f(pr["p_gana_local"], 3), "pk_local": _f(p_mkt, 3),
            "pts_l": _f(pr["pts_local"]), "pts_v": _f(pr["pts_visita"]),
            "sp_mod": _f(fila["spread_modelo_local"]), "sp_mkt": _f(fila["spread_mercado_local"]),
            "tot_mod": _f(fila["total_modelo"]), "tot_mkt": _f(fila["total_mercado"]),
            "clima": c.get("desc", ""), "aj_clima": _f(c["ajuste_total"]),
            "aj_l": _f(fila["ajuste_bajas_local"]), "aj_v": _f(fila["ajuste_bajas_visita"]),
            "lesiones": les, "fg": fg, "lineas": lin, "jugadores": plant,
            "qb": {eq: bajas.qb.get(eq) for eq in (l, v)},
            "alerta": _alerta(fila),
            "rank": {eq: int(ratings.index[ratings["equipo"] == eq][0]) + 1 for eq in (l, v)
                     if (ratings["equipo"] == eq).any()},
        })

    def armar(v2):
        picks = []
        for df, es_prop in ((ap_part, False), (ap_props, True)):
            if df is None or df.empty:
                continue
            cand = df[df["p_modelo"] >= (config.V2_PROB_MODELO if v2 else UMBRAL_PICK)]
            if v2:
                cand = cand[(cand["p_mercado"] >= config.V2_PROB_MERCADO) & (cand["ev"] >= config.V2_EV_MIN)
                            & (cand["p_final"] >= config.V2_PROB_FINAL)]
                if es_prop:
                    cand = cand[(cand["partidos_rol"] >= config.V2_PARTIDOS_ROL)
                                & ~cand["lesion"].isin(["Questionable", "No practicó", "Doubtful"])]
            cand = cand.sort_values("ev", ascending=False).drop_duplicates(
                ["event_id", "mercado", "jugador", "seleccion"])
            for _, r in cand.iterrows():
                fila = res.loc[f"{r['visita']} @ {r['local']}"]
                alerta = None if es_prop else _alerta(fila)
                if v2 and alerta:
                    continue
                just = _just_prop(r) if es_prop else _just_partido(r, fila, preds, ratings)
                if alerta:
                    just = ["⚠ " + alerta] + just
                if v2:
                    extra = f" Lleva {int(r['partidos_rol'])} partidos en su rol actual." if es_prop else ""
                    just = [f"Entra en la selección v2: el modelo le da {_pct(r['p_modelo'])} y el mercado "
                            f"lo ve en {_pct(r['p_mercado'])}; combinadas dan {_pct(r['p_final'])}.{extra}"] + just
                picks.append({"alerta": bool(alerta),
                    "juego": f"{r['visita']}-{r['local']}", "partido": f"{r['visita']} @ {r['local']}",
                    "jugador": r["jugador"] if es_prop else "", "tipo": r["tipo"] if es_prop else
                    {"h2h": "Moneyline", "spreads": "Spread", "totals": "Total"}[r["mercado"]],
                    "apuesta": r["apuesta"], "momio": fmt_momio(r["momio"]), "casa": r["casa"],
                    "pm": _f(r["p_modelo"], 3), "pk": _f(r["p_mercado"], 3), "pf": _f(r["p_final"], 3),
                    "ev": _f(r["ev"], 3), "stake": _f(r["stake"], 2), "just": just,
                })
        if v2:
            picks.sort(key=lambda p: -p["pf"])
        else:
            picks.sort(key=lambda p: (p["alerta"], 0, -p["ev"]) if p["ev"] >= 0 else (p["alerta"], 1, -p["pm"]))
        return picks

    picks, picks_v2 = armar(False), armar(True)

    return {"temporada": temporada, "semana": semana, "fuente": fuente, "umbral": UMBRAL_PICK,
            "bankroll": config.BANKROLL, "colores": COLORES, "juegos": juegos, "picks": picks,
            "picks_v2": picks_v2}


def generar(data) -> str:
    os.makedirs(config.SALIDA_DIR, exist_ok=True)
    ruta = os.path.join(config.SALIDA_DIR, f"app_semana_{data['temporada']}_{data['semana']:02d}.html")
    plantilla = open(os.path.join(os.path.dirname(__file__), "app_plantilla.html"), encoding="utf-8").read()
    js = json.dumps(data, ensure_ascii=False, default=lambda o: None).replace("</", "<\\/")
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(plantilla.replace("/*__DATA__*/null", js))
    return ruta
