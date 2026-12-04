"""Configuración del sistema. Ajusta estos valores a tu gusto."""
import os

# API de momios (https://the-odds-api.com). Sin llave, el sistema usa las líneas
# de consenso de nflverse para partidos y se salta los props.
_ARCHIVO_LLAVE = os.path.join(os.path.dirname(__file__), "llave_odds.txt")
ODDS_API_KEY = os.getenv("ODDS_API_KEY", "") or (
    open(_ARCHIVO_LLAVE).read().strip() if os.path.exists(_ARCHIVO_LLAVE) else "")
HORAS_CACHE_MOMIOS = 3     # reusar momios descargados hace menos de esto (ahorra créditos)
REGIONES = "us"            # us, us2, eu, uk ... (separadas por coma)
CASAS = []                 # ej. ["draftkings", "fanduel"]; vacío = todas

TEMPORADA = 2026           # temporada NFL actual

# --- Modelo de partidos ---
VIDA_MEDIA_SEMANAS = 10    # qué tan rápido pierden peso los partidos viejos
RIDGE = 6.0                # regularización de ratings (más alto = ratings más conservadores)
DESV_MARGEN = 13.5         # desviación estándar del margen final en la NFL
DESV_TOTAL = 10.0          # desviación estándar del total de puntos

# --- Modelo de props ---
PARTIDOS_JUGADOR = 10      # últimos N partidos para proyectar a un jugador
MIN_PARTIDOS_JUGADOR = 3   # menos que esto = no se proyecta
DECAIMIENTO_JUGADOR = 0.85 # peso del partido k-ésimo hacia atrás = 0.85^k
VIG_UNILATERAL = 0.07      # vig asumido en mercados de un solo lado (TD anytime)

# --- v2: props más realistas ---
CV_TIPICO = {"passing_yards": 0.30, "rushing_yards": 0.55, "receiving_yards": 0.65,
             "kicking_pts": 0.45, "passing_tds": 0.6}
PESO_PRIOR_SD = 8          # cuánto pesa ese CV típico vs. la variación observada (en "partidos")
DISPERSION = {"receptions": 8, "passing_tds": 10, "tds_totales": 12, "fg_made": 12}
PESO_MODELO_PROPS = 0.3    # en props el mercado pesa 70%

# --- v2: filtros de la selección ---
V2_PROB_MODELO = 0.70      # el modelo le da al menos esto
V2_PROB_MERCADO = 0.50     # y el mercado (sin vig) también lo ve como lo más probable
V2_PROB_FINAL = 0.60       # probabilidad combinada (modelo + mercado) mínima
V2_EV_MIN = 0.02           # y paga algo de valor
V2_PARTIDOS_ROL = 5        # mínimo de partidos en su rol actual (de los últimos 10)

# --- Valor y stakes ---
PESO_MODELO = 0.5          # prob final = PESO*modelo + (1-PESO)*mercado sin vig
EDGE_MINIMO = 0.03         # EV mínimo (3%) para marcar una apuesta
BANKROLL = 1000.0
KELLY_FRACCION = 0.25      # cuarto de Kelly
STAKE_MAXIMO = 0.02        # nunca más del 2% del bankroll en una apuesta

# --- Lesiones / bajas ---
QB_FUERA_PTS = 5.0         # puntos que pierde la ofensiva si no juega su QB titular
QB_CAMBIO_PTS = 4.0        # castigo si el equipo cambió de QB (x % del rating hecho con el anterior)
QB_FUERA_PASE = 0.12       # % que bajan yardas de pase/recepción del equipo sin su QB
IMPACTO_SKILL_PTS = 4.0    # pts si faltara el 100% de las yardas de scrimmage (WR1 con 25% = 1 pt)
PROB_JUEGA_QUESTIONABLE = 0.75  # un Questionable cuenta como 25% de una baja
REDISTRIB_MAX = 1.15       # tope al aumento de un compañero cuando falta alguien

# --- Clima (Open-Meteo, gratis y sin llave) ---
VIENTO_UMBRAL = 10         # mph; arriba de esto empieza a afectar
TOTAL_POR_MPH = -0.30      # pts al total por cada mph arriba del umbral
LLUVIA_PTS = -1.5          # pts al total con lluvia
NIEVE_PTS = -2.0           # pts al total con nieve
FRIO_PTS = -1.0            # pts al total con < 20 °F
PASE_POR_MPH = 0.012       # % menos yardas de pase por mph arriba del umbral
FG_POR_MPH = 0.015         # % menos FGs por mph arriba del umbral

MERCADOS_PROPS = [
    "player_pass_yds",
    "player_pass_tds",
    "player_rush_yds",
    "player_reception_yds",
    "player_receptions",
    "player_anytime_td",
    "player_field_goals",
    "player_kicking_points",
]

# --- Modo automático ---
AUTO_CREDITOS_MIN = 120    # si quedan menos créditos, el domingo corre sin props
AUTO_ABRIR = True          # abrir la app sola cuando termine la corrida del domingo

CACHE_DIR = os.path.join(os.path.dirname(__file__), "cache")
SALIDA_DIR = os.path.join(os.path.dirname(__file__), "reportes")
BITACORA = os.path.join(os.path.dirname(__file__), "picks.csv")
