"""Une todo: modelo de partidos + props + clima + lesiones + momios -> tablas de valor."""
import numpy as np

import config
import pandas as pd

from src import modelo_partidos as mpart
from src.clima import NEUTRO
from src.equipos import norm_jugador
from src.lesiones import FUERA
from src.modelo_props import MERCADOS, ModeloProps
from src.valor import consolidar, evaluar

STATS_PASE = {"passing_yards", "passing_tds", "receiving_yards", "receptions"}
STATS_PATEADOR = {"fg_made", "kicking_pts"}


def _etiqueta(r):
    if r["mercado"] == "h2h":
        return f"{r['local'] if r['seleccion'] == 'home' else r['visita']} ML"
    if r["mercado"] == "spreads":
        eq = r["local"] if r["seleccion"] == "home" else r["visita"]
        return f"{eq} {r['punto']:+g}"
    if r["mercado"] == "totals":
        return f"{r['seleccion'].capitalize()} {r['punto']:g}"
    if r["seleccion"] == "yes":
        return "Sí anota"
    return f"{r['seleccion'].capitalize()} {r['punto']:g}"


def _texto_bajas(tabla, eq):
    t = tabla[tabla["equipo"] == eq]
    return ", ".join(f"{r.jugador} ({r.estatus}, {r.impacto_pts:+.1f})" for r in t.itertuples())


def analizar_partidos(partidos, lineas, temporada, semana, clima, bajas):
    params = mpart.ajustar(partidos, temporada, semana)
    sem = partidos[(partidos["season"] == temporada) & (partidos["week"] == semana)]
    pares = set(zip(sem["home_team"], sem["away_team"]))
    preds = {}
    for _, g in sem.iterrows():
        l, v = g["home_team"], g["away_team"]
        c = clima.get((l, v), NEUTRO)
        preds[(l, v)] = mpart.predecir(
            params, l, v, g.get("location", "Home") == "Neutral",
            adj_local=bajas.ajuste_pts.get(l, 0.0), adj_visita=bajas.ajuste_pts.get(v, 0.0),
            adj_clima=c["ajuste_total"])

    lineas = lineas[[(l, v) in pares for l, v in zip(lineas["local"], lineas["visita"])]]
    apuestas = consolidar(lineas)
    if not apuestas.empty:
        def p_mod(r):
            pr = preds[(r["local"], r["visita"])]
            if r["mercado"] == "h2h":
                return pr["p_gana_local"] if r["seleccion"] == "home" else 1 - pr["p_gana_local"]
            if r["mercado"] == "spreads":
                return mpart.prob_spread(pr, r["seleccion"], r["punto"])
            return mpart.prob_total(pr, r["seleccion"], r["punto"])
        apuestas["p_modelo"] = apuestas.apply(p_mod, axis=1)
        apuestas = evaluar(apuestas)
        apuestas["apuesta"] = apuestas.apply(_etiqueta, axis=1)

    tabla_bajas = bajas.tabla()
    filas = []
    for (l, v), pr in preds.items():
        sub = apuestas[(apuestas["local"] == l) & (apuestas["visita"] == v)] if not apuestas.empty else apuestas
        sp = sub[(sub["mercado"] == "spreads") & (sub["seleccion"] == "home")] if not sub.empty else sub
        to = sub[(sub["mercado"] == "totals") & (sub["seleccion"] == "over")] if not sub.empty else sub
        c = clima.get((l, v), NEUTRO)
        filas.append({
            "partido": f"{v} @ {l}", "local": l, "visita": v,
            "pts_modelo": f"{pr['pts_visita']:.1f} - {pr['pts_local']:.1f}",
            "spread_modelo_local": -pr["margen"],
            "spread_mercado_local": sp.sort_values("casas").iloc[-1]["punto"] if not sp.empty else np.nan,
            "total_modelo": pr["total"],
            "total_mercado": to.sort_values("casas").iloc[-1]["punto"] if not to.empty else np.nan,
            "p_gana_local": pr["p_gana_local"],
            "clima": c.get("desc", ""), "ajuste_clima": c["ajuste_total"],
            "ajuste_bajas_local": bajas.ajuste_pts.get(l, 0.0),
            "ajuste_bajas_visita": bajas.ajuste_pts.get(v, 0.0),
            "bajas_local": _texto_bajas(tabla_bajas, l), "bajas_visita": _texto_bajas(tabla_bajas, v),
        })
    resumen = pd.DataFrame(filas)
    if not resumen.empty:
        resumen["dif_spread"] = resumen["spread_mercado_local"] - resumen["spread_modelo_local"]
        resumen["dif_total"] = resumen["total_modelo"] - resumen["total_mercado"]
    return resumen, apuestas, mpart.tabla_ratings(params), preds, params


def ajustes(bajas, clima, preds, params, eq, stat, local, visita):
    """Multiplicador por bajas de compañeros, clima y puntos esperados. Devuelve (mult, detalle)."""
    det = {}
    c = clima.get((local, visita), NEUTRO)
    if eq:
        det["bajas"] = bajas.factor(eq, stat)
    if stat in STATS_PASE:
        det["clima"] = c["factor_pase"]
    if stat in STATS_PATEADOR:
        det["clima"] = c["factor_fg"]
        pr = preds.get((local, visita))
        if pr and eq:
            pts = pr["pts_local"] if eq == local else pr["pts_visita"]
            det["puntos"] = float(np.sqrt(max(pts, 3) / params["mu"]))
    mult = float(np.prod(list(det.values()))) if det else 1.0
    return mult, det


def analizar_props(stats, props, bajas, clima, preds, params, temporada, semana):
    if props is None or props.empty:
        return pd.DataFrame()
    modelo = ModeloProps(stats, temporada, semana)
    apuestas = consolidar(props)
    filas = []
    for _, r in apuestas.iterrows():
        if r["mercado"] not in MERCADOS:
            continue
        stat = MERCADOS[r["mercado"]][0]
        jn = norm_jugador(r["jugador"])
        estatus = bajas.estatus.get(jn, "")
        if estatus in FUERA or not modelo.activo(jn):
            continue
        eq = modelo.equipo_actual(jn)
        if eq not in (r["local"], r["visita"]):
            eq, rival = None, None
        else:
            rival = r["visita"] if eq == r["local"] else r["local"]

        mult, det = ajustes(bajas, clima, preds, params, eq, stat, r["local"], r["visita"])
        proy = modelo.proyectar(jn, r["mercado"], rival, mult)
        if proy is None:
            continue
        d = r.to_dict()
        d.update(p_modelo=ModeloProps.prob(proy, r["seleccion"], r["punto"]),
                 proyeccion=proy["media"], partidos_jug=proy["partidos"], ajuste=mult,
                 equipo=eq, rival=rival, lesion=estatus, tipo=MERCADOS[r["mercado"]][2],
                 base=proy["base"], f_def=proy["f_def"], ultimos=proy["ultimos"], det_ajustes=det,
                 partidos_rol=modelo.partidos_rol(jn))
        filas.append(d)
    if not filas:
        return pd.DataFrame()
    df = evaluar(pd.DataFrame(filas), peso=config.PESO_MODELO_PROPS)
    df["apuesta"] = df.apply(_etiqueta, axis=1)
    return df
