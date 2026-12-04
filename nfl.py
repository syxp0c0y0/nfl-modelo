"""Sistema de análisis NFL.

Uso:
  python nfl.py analizar               # semana actual, partidos + props
  python nfl.py analizar --semana 15   # una semana específica
  python nfl.py analizar --sin-props   # solo partidos (ahorra créditos del API)
  python nfl.py analizar --demo        # prueba con datos ficticios, sin internet
  python nfl.py cierre                 # guarda el momio de cierre de tus picks (antes del kickoff)
  python nfl.py resultados             # califica picks terminados
  python nfl.py resumen                # récord, ROI y CLV
"""
import argparse
import sys
import webbrowser
import os

import pandas as pd

import config
from src import app, bitacora, clima, datos, momios, reporte
from src.lesiones import Bajas
from src.analisis import analizar_partidos, analizar_props
from src.valor import consolidar, mejores


def _cargar_todo(args):
    if args.demo:
        from src import demo
        partidos, stats, lineas, props, lesiones, clima_ = demo.generar(config.TEMPORADA, args.semana or 14)
        return partidos, stats, lesiones, clima_, lineas, props, args.semana or 14, "datos de demo"
    print("Descargando datos de nflverse...")
    partidos = datos.cargar_partidos()
    semana = args.semana or datos.semana_actual(partidos, config.TEMPORADA)
    stats = datos.cargar_stats_jugadores([config.TEMPORADA - 1, config.TEMPORADA])
    lesiones = datos.cargar_lesiones(config.TEMPORADA, semana)
    print("Consultando clima de cada estadio...")
    sem_df = partidos[(partidos["season"] == config.TEMPORADA) & (partidos["week"] == semana)]
    clima_ = clima.obtener(sem_df)
    if config.ODDS_API_KEY:
        print("Bajando momios de The Odds API...")
        lineas = momios.lineas_partidos_api()
        props = pd.DataFrame(columns=momios.COLS)
        if not args.sin_props:
            sem = partidos[(partidos["season"] == config.TEMPORADA) & (partidos["week"] == semana)]
            pares = set(zip(sem["home_team"], sem["away_team"]))
            eventos = lineas[[(l, v) in pares for l, v in zip(lineas["local"], lineas["visita"])]]
            eventos = eventos.drop_duplicates("event_id")
            print(f"Bajando props de {len(eventos)} partidos...")
            props = momios.props_api(eventos)
        fuente = "The Odds API (mejor momio entre casas)"
    else:
        print("Sin ODDS_API_KEY: uso líneas de consenso de nflverse y me salto los props.")
        lineas = momios.lineas_partidos_nflverse(partidos, config.TEMPORADA, semana)
        props = pd.DataFrame(columns=momios.COLS)
        fuente = "consenso nflverse"
    return partidos, stats, lesiones, clima_, lineas, props, semana, fuente


def cmd_analizar(args):
    partidos, stats, lesiones, clima_, lineas, props, semana, fuente = _cargar_todo(args)
    print(f"Analizando temporada {config.TEMPORADA}, semana {semana}...")
    bajas = Bajas(stats, lesiones, config.TEMPORADA, semana)
    resumen, ap_part, ratings, preds, params = analizar_partidos(
        partidos, lineas, config.TEMPORADA, semana, clima_, bajas)
    ap_props = analizar_props(stats, props, bajas, clima_, preds, params, config.TEMPORADA, semana)
    ruta_tabla = reporte.generar(resumen, ap_part, ap_props, ratings, config.TEMPORADA, semana, fuente,
                                 lesiones, bajas.tabla())
    sem_df = partidos[(partidos["season"] == config.TEMPORADA) & (partidos["week"] == semana)]
    datos_app = app.construir(sem_df, resumen, ap_part, ap_props, ratings, preds, params, bajas, clima_,
                              stats, lesiones, config.TEMPORADA, semana, fuente)
    ruta = app.generar(datos_app)

    n_vp = len(mejores(ap_part)) if not ap_part.empty else 0
    n_vpr = len(mejores(ap_props)) if not ap_props.empty else 0
    print(f"\n{len(resumen)} partidos · {len(ap_props)} props analizados")
    print(f"Con valor: {n_vp} de partido, {n_vpr} props")
    print(f"Picks con >= 70% del modelo: {len(datos_app['picks'])}  ·  Selección v2: {len(datos_app['picks_v2'])}")
    print(f"App: {ruta}")
    print(f"Tablas completas: {ruta_tabla}")
    # Copia fija para tener siempre a la mano la última corrida
    import shutil
    shutil.copyfile(ruta, os.path.join(config.SALIDA_DIR, "ultima.html"))

    if not args.demo and not args.no_registrar:
        n = bitacora.registrar(ap_part, config.TEMPORADA, semana) + \
            bitacora.registrar(ap_props, config.TEMPORADA, semana)
        print(f"Picks nuevos en la bitácora: {n}")
    if args.abrir:
        webbrowser.open("file://" + os.path.abspath(ruta))
    return datos_app


def cmd_cierre(args):
    if not config.ODDS_API_KEY:
        sys.exit("Necesitas ODDS_API_KEY para guardar momios de cierre.")
    log = bitacora.cargar()
    pend = log[log["resultado"].isna()]
    if pend.empty:
        sys.exit("No hay picks pendientes.")
    lineas = momios.lineas_partidos_api()
    eventos = pend[pend["mercado"].str.startswith("player_")][["event_id", "inicio", "local", "visita"]]
    props = momios.props_api(eventos.drop_duplicates("event_id")) if not eventos.empty else pd.DataFrame(columns=momios.COLS)
    todo = pd.concat([consolidar(lineas), consolidar(props)], ignore_index=True)
    print(f"Momios de cierre guardados para {bitacora.cierre(todo)} picks.")


def _notificar(titulo, texto):
    """Notificación de macOS (en otros sistemas no hace nada)."""
    import subprocess
    if sys.platform == "darwin":
        t = texto.replace('"', "'")
        subprocess.run(["osascript", "-e", f'display notification "{t}" with title "{titulo}"'], check=False)


def _guardar_v2(datos_app, oficial=True):
    """Guarda la selección v2 (para calificarla después). La oficial es la del domingo;
    una corrida manual se guarda con fecha y hora para no pisarla."""
    import csv, json, shutil
    from datetime import datetime
    s, w = datos_app["temporada"], datos_app["semana"]
    sufijo = "" if oficial else datetime.now().strftime("_manual_%m%d_%H%M")
    base = os.path.join(config.SALIDA_DIR, f"picks_v2_semana_{s}_{w:02d}{sufijo}")
    with open(base + ".csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["partido", "jugador", "tipo", "apuesta", "momio", "casa", "p_modelo", "p_mercado", "p_final", "ev"])
        for p in datos_app["picks_v2"]:
            wr.writerow([p["partido"], p["jugador"], p["tipo"], p["apuesta"], p["momio"], p["casa"],
                         p["pm"], p["pk"], p["pf"], p["ev"]])
    json.dump(datos_app, open(os.path.join(config.SALIDA_DIR, f"snapshot_v2_semana_{s}_{w:02d}{sufijo}.json"), "w",
                              encoding="utf-8"), ensure_ascii=False)
    shutil.copyfile(os.path.join(config.SALIDA_DIR, f"app_semana_{s}_{w:02d}.html"),
                    os.path.join(config.SALIDA_DIR, f"app_v2_semana_{s}_{w:02d}{sufijo}.html"))


def cmd_auto(args):
    """Lo que corre solo. Domingo temprano: análisis completo con props (gasta ~110 créditos) y guarda
    la selección v2. Jueves/viernes/sábado: actualiza lesiones y clima sin props (~3 créditos).
    Martes: califica los picks de la semana."""
    from datetime import datetime
    dia = datetime.now().weekday()  # lunes=0 ... domingo=6
    print(f"\n===== {datetime.now():%Y-%m-%d %H:%M} · modo automático =====")
    try:
        if dia == 1:
            cmd_resultados(args)
            _notificar("NFL · resultados", "Ya califiqué los picks de la semana. Corre 'python3 nfl.py resumen' o pregúntale a Claude.")
            return
        creditos = None
        ruta_c = os.path.join(config.CACHE_DIR, "creditos.txt")
        if os.path.exists(ruta_c):
            creditos = int(open(ruta_c).read().strip() or 0)
        completo = dia == 6 or os.getenv("NFL_COMPLETO") == "1"
        con_props = completo and config.ODDS_API_KEY and (creditos is None or creditos >= config.AUTO_CREDITOS_MIN)
        if completo and not con_props:
            print(f"Pocos créditos ({creditos}); corro sin props.")
        a = argparse.Namespace(semana=None, sin_props=not con_props, demo=False,
                               no_registrar=not con_props, abrir=False)
        datos_app = cmd_analizar(a)
        if con_props:
            _guardar_v2(datos_app, oficial=(dia == 6))
        msg = (f"Semana {datos_app['semana']}: {len(datos_app['picks_v2'])} picks v2 listos." if con_props
               else f"Semana {datos_app['semana']}: lesiones y clima actualizados.")
        _notificar("NFL · modelo", msg)
        if config.AUTO_ABRIR and con_props and sys.platform == "darwin":
            import subprocess
            subprocess.run(["open", os.path.join(config.SALIDA_DIR, "ultima.html")], check=False)
    except Exception as e:
        print(f"ERROR: {type(e).__name__}: {e}")
        _notificar("NFL · error", f"Falló la corrida automática: {type(e).__name__}. Revisa reportes/auto.log")
        raise


def cmd_resultados(args):
    partidos = datos.cargar_partidos()
    stats = datos.cargar_stats_jugadores([config.TEMPORADA])
    print(f"Picks calificados: {bitacora.calificar(partidos, stats)}")
    print(bitacora.resumen())


def main():
    p = argparse.ArgumentParser(description="Sistema de análisis NFL")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("analizar")
    a.add_argument("--semana", type=int)
    a.add_argument("--sin-props", action="store_true")
    a.add_argument("--demo", action="store_true")
    a.add_argument("--no-registrar", action="store_true", help="no guardar picks en la bitácora")
    a.add_argument("--abrir", action="store_true", help="abrir el reporte en el navegador")
    sub.add_parser("cierre")
    sub.add_parser("resultados")
    sub.add_parser("resumen")
    sub.add_parser("auto", help="lo que corre solo según el día (ver instalar_auto.sh)")
    args = p.parse_args()
    {"analizar": cmd_analizar, "cierre": cmd_cierre, "resultados": cmd_resultados, "auto": cmd_auto,
     "resumen": lambda _: print(bitacora.resumen())}[args.cmd](args)


if __name__ == "__main__":
    main()
