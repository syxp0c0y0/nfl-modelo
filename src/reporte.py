"""Reporte HTML + CSV de la semana."""
import html
import os
from datetime import datetime

import pandas as pd

import config
from src.momios import a_americano, fmt_momio
from src.valor import mejores

CSS = """
body{font-family:-apple-system,Segoe UI,Roboto,sans-serif;margin:0;background:#0f1419;color:#e6e6e6}
main{max-width:1100px;margin:auto;padding:20px}
h1{font-size:22px;margin:4px 0}h2{font-size:17px;margin:28px 0 8px;color:#8ec5ff}
.sub{color:#9aa4ad;font-size:13px}
.wrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{padding:6px 8px;border-bottom:1px solid #26303a;text-align:left;white-space:nowrap}
th{color:#9aa4ad;font-weight:600;position:sticky;top:0;background:#0f1419}
td.n{text-align:right;font-variant-numeric:tabular-nums}
.pos{color:#5fd38d;font-weight:600}.neg{color:#ff7b72}
.tag{background:#1f6f43;color:#fff;border-radius:4px;padding:1px 6px;font-size:11px}
.nota{background:#1a2230;border-left:3px solid #8ec5ff;padding:10px 12px;font-size:13px;color:#c9d1d9}
"""


def _pct(x, signo=False):
    if pd.isna(x):
        return "-"
    return f"{x*100:+.1f}%" if signo else f"{x*100:.1f}%"


def _num(x, d=1, signo=False):
    if pd.isna(x):
        return "-"
    return f"{x:+.{d}f}" if signo else f"{x:.{d}f}"


def _clase(x):
    return "pos" if pd.notna(x) and x > 0 else "neg" if pd.notna(x) and x < 0 else ""


def _tabla(encabezados, filas):
    th = "".join(f"<th>{html.escape(h)}</th>" for h in encabezados)
    trs = "".join("<tr>" + "".join(c for c in f) + "</tr>" for f in filas)
    return f"<div class='wrap'><table><tr>{th}</tr>{trs}</table></div>"


def _td(x, n=False, clase=""):
    c = " ".join(filter(None, ["n" if n else "", clase]))
    return f"<td class='{c}'>{html.escape(str(x))}</td>"


def _tabla_apuestas(df, con_jugador=False):
    enc = (["Jugador", "Mercado", "Partido"] if con_jugador else ["Partido"]) + \
          ["Apuesta", "Mejor momio", "Casa", "Prob. modelo", "Prob. mercado", "Momio justo", "EV", "Stake"]
    if con_jugador:
        enc.insert(3, "Proyección")
    filas = []
    for _, r in df.iterrows():
        f = []
        if con_jugador:
            f += [_td(r["jugador"]), _td(r["tipo"]), _td(f"{r['visita']} @ {r['local']}"),
                  _td(_num(r["proyeccion"]) + (f" (×{r['ajuste']:.2f})" if abs(r.get("ajuste", 1) - 1) > 0.005 else ""), n=True)]
        else:
            f += [_td(f"{r['visita']} @ {r['local']}")]
        f += [_td(r["apuesta"] + (" ⚠ revisar" if r["ev"] > 0.15 else "")), _td(fmt_momio(r["momio"]), n=True), _td(r["casa"]),
              _td(_pct(r["p_modelo"]), n=True), _td(_pct(r["p_mercado"]), n=True),
              _td(fmt_momio(a_americano(r["p_final"])), n=True),
              _td(_pct(r["ev"], True), n=True, clase=_clase(r["ev"])),
              _td(f"${r['stake']:.2f}" if r["stake"] > 0 else "-", n=True)]
        filas.append(f)
    return _tabla(enc, filas) if filas else "<p class='sub'>Nada por aquí.</p>"


def _contexto(resumen):
    filas = []
    for _, r in resumen.iterrows():
        aj = []
        if r["ajuste_clima"]:
            aj.append(f"clima {r['ajuste_clima']:+.1f} al total")
        if r["ajuste_bajas_visita"]:
            aj.append(f"{r['visita']} {r['ajuste_bajas_visita']:+.1f}")
        if r["ajuste_bajas_local"]:
            aj.append(f"{r['local']} {r['ajuste_bajas_local']:+.1f}")
        filas.append([_td(r["partido"]), _td(r["clima"]), _td(", ".join(aj) or "-"),
                      _td(r["bajas_visita"] or "-"), _td(r["bajas_local"] or "-")])
    return _tabla(["Partido", "Clima al kickoff", "Ajustes (pts)", "Bajas clave visita", "Bajas clave local"], filas)


def _lesiones(lesiones):
    if lesiones is None or lesiones.empty:
        return "<p class='sub'>Sin reporte de lesiones disponible.</p>"
    orden = {"Out": 0, "IR": 0, "Doubtful": 1, "Questionable": 2}
    lesiones = lesiones[lesiones["estatus"] != "Practicó completo"]
    l = lesiones.assign(o=lesiones["estatus"].map(orden).fillna(3)).sort_values(["equipo", "o"])
    filas = [[_td(r.equipo), _td(r.jugador), _td(r.posicion), _td(r.estatus,
              clase="neg" if r.o <= 1 else ""), _td(r.lesion if pd.notna(r.lesion) else "")]
             for r in l.itertuples()]
    return _tabla(["Equipo", "Jugador", "Pos", "Estatus", "Lesión"], filas)


def generar(resumen, ap_partidos, ap_props, ratings, temporada, semana, fuente,
            lesiones=None, tabla_bajas=None):
    os.makedirs(config.SALIDA_DIR, exist_ok=True)
    base = os.path.join(config.SALIDA_DIR, f"semana_{temporada}_{semana:02d}")

    partes = [f"<h1>NFL {temporada} · Semana {semana}</h1>",
              f"<div class='sub'>Generado {datetime.now():%Y-%m-%d %H:%M} · Momios: {html.escape(fuente)} · "
              f"Bankroll ${config.BANKROLL:,.0f} · EV mínimo {config.EDGE_MINIMO*100:.0f}%</div>",
              "<p class='nota'>La probabilidad final mezcla el modelo con el mercado sin vig "
              f"({config.PESO_MODELO*100:.0f}% modelo). El EV se calcula con esa mezcla. "
              "Revisa lesiones y clima de último minuto antes de apostar. Un EV mayor a 15% (⚠) casi siempre es "
              "un dato viejo o una lesión que el modelo no conoce, no un regalo.</p>"]

    # Resumen de partidos
    filas = []
    for _, r in resumen.iterrows():
        filas.append([_td(r["partido"]), _td(r["pts_modelo"], n=True),
                      _td(_num(r["spread_modelo_local"], 1, True), n=True),
                      _td(_num(r["spread_mercado_local"], 1, True), n=True),
                      _td(_num(r["dif_spread"], 1, True), n=True, clase="pos" if pd.notna(r["dif_spread"]) and abs(r["dif_spread"]) >= 2 else ""),
                      _td(_num(r["total_modelo"]), n=True), _td(_num(r["total_mercado"]), n=True),
                      _td(_num(r["dif_total"], 1, True), n=True),
                      _td(_pct(r["p_gana_local"]), n=True)])
    partes += ["<h2>Partidos: modelo vs. mercado</h2>",
               "<div class='sub'>Spread desde la perspectiva del local (negativo = local favorito).</div>",
               _tabla(["Partido (visita @ local)", "Marcador modelo", "Spread modelo", "Spread mercado",
                       "Diferencia", "Total modelo", "Total mercado", "Dif. total", "Prob. gana local"], filas)]

    partes += ["<h2>Clima y bajas por partido</h2>",
               "<div class='sub'>Ya están incluidos en el marcador del modelo. "
               "Questionable cuenta como 25% de una baja.</div>", _contexto(resumen)]

    vp = mejores(ap_partidos)
    partes += [f"<h2>Apuestas con valor · partidos ({len(vp)})</h2>", _tabla_apuestas(vp)]

    if ap_props is not None and not ap_props.empty:
        vpr = mejores(ap_props)
        partes += [f"<h2>Apuestas con valor · props ({len(vpr)})</h2>", _tabla_apuestas(vpr.head(60), True)]
        resto = ap_props.sort_values("ev", ascending=False).head(150)
        partes += ["<h2>Todos los props analizados (top 150 por EV)</h2>", _tabla_apuestas(resto, True)]
    else:
        partes += ["<h2>Props</h2><p class='sub'>Sin props: agrega tu ODDS_API_KEY para analizarlos.</p>"]

    if ap_partidos is not None and not ap_partidos.empty:
        todas = ap_partidos.sort_values(["local", "mercado", "seleccion"])
        partes += ["<h2>Todas las líneas de partido</h2>", _tabla_apuestas(todas)]

    partes += ["<h2>Reporte oficial de lesiones</h2>", _lesiones(lesiones)]

    filas = [[_td(i + 1, n=True), _td(r["equipo"]), _td(_num(r["ofensiva"], 1, True), n=True),
              _td(_num(r["defensiva"], 1, True), n=True), _td(_num(r["neto"], 1, True), n=True, clase=_clase(r["neto"]))]
             for i, r in ratings.iterrows()]
    partes += ["<h2>Power ranking del modelo</h2>",
               "<div class='sub'>Puntos sobre/bajo un equipo promedio. Defensiva positiva = permite menos.</div>",
               _tabla(["#", "Equipo", "Ofensiva", "Defensiva", "Neto"], filas)]

    doc = (f"<!DOCTYPE html><html lang='es'><head><meta charset='utf-8'>"
           f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
           f"<title>NFL Semana {semana}</title><style>{CSS}</style></head><body><main>"
           + "".join(partes) + "</main></body></html>")
    with open(base + ".html", "w", encoding="utf-8") as f:
        f.write(doc)
    resumen.to_csv(base + "_partidos.csv", index=False)
    if not ap_partidos.empty:
        ap_partidos.to_csv(base + "_lineas.csv", index=False)
    if ap_props is not None and not ap_props.empty:
        ap_props.to_csv(base + "_props.csv", index=False)
    return base + ".html"
