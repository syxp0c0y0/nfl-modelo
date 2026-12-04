# Sistema de análisis NFL

Analiza cada semana:
- **Partidos:** spread, total (over/under) y moneyline. Compara la línea del modelo con la del mercado.
- **Props de jugadores:** yardas por pase, por tierra y por recepción, recepciones, TDs por pase, TD anytime, FGs anotados y puntos del pateador.
- **Clima:** pronóstico a la hora del kickoff en cada estadio (viento, temperatura, lluvia o nieve). Los estadios techados se ignoran.
- **Lesiones:** reporte oficial de la semana. Calcula cuánto pesa cada baja y pasa el volumen del lesionado a sus compañeros.
- **Valor:** quita el vig, busca el mejor momio entre casas, calcula el EV y sugiere un stake con ¼ de Kelly.
- **Bitácora:** guarda tus picks, registra el momio de cierre (CLV) y califica resultados.

## Instalación

```bash
pip install -r requirements.txt
```

Para momios de varias casas y para props, saca una llave gratis en https://the-odds-api.com (el plan gratis trae créditos limitados al mes) y defínela:

```bash
# Mac/Linux
export ODDS_API_KEY="tu_llave"
# Windows (PowerShell)
$env:ODDS_API_KEY="tu_llave"
```

Sin llave, el sistema usa las líneas de consenso de nflverse para los partidos y se salta los props.

## Uso semanal

```bash
python nfl.py analizar --demo     # pruébalo primero con datos ficticios, sin internet
python nfl.py analizar --abrir    # semana actual; abre el reporte en tu navegador
python nfl.py cierre              # el domingo antes del kickoff: guarda el momio de cierre
python nfl.py resultados          # el martes: califica tus picks
python nfl.py resumen             # récord, ROI y CLV acumulados
```

Otras opciones: `--semana 15`, `--sin-props` (gasta menos créditos del API) y `--no-registrar`.

Cada análisis genera dos archivos en `reportes/`:
- `app_semana_...html`: la app interactiva (se abre con `--abrir`). Ahí ves los partidos con la probabilidad del modelo y del mercado; al tocar uno aparecen spread, puntos, FG, clima, lesiones, líneas y la plantilla de cada equipo. Al tocar un jugador ves su promedio, sus últimos 5 partidos y la proyección del modelo. Abajo están los picks con ≥70% según el modelo; al tocar uno se abre su justificación.
- `semana_...html` y los CSV: todas las tablas completas.

Puedes abrir la app en el celular mandándote el archivo (AirDrop, por ejemplo); funciona sin internet. Tus picks quedan en `picks.csv`.

## Cómo funciona

**Partidos.** Saca ratings ofensivos y defensivos de cada equipo con los marcadores de esta temporada y la anterior. Los partidos recientes pesan más (vida media de 10 semanas) y también calcula la ventaja de local. Con eso proyecta el marcador y convierte spread y total a probabilidades con una distribución normal (σ 13.5 para el margen y 10 para el total).

**Props.** Toma un promedio ponderado de los últimos 10 partidos del jugador y lo ajusta según lo que permite la defensa rival. Usa una distribución normal para yardas y Poisson para recepciones y TDs. Se salta a los jugadores reportados como Out o Doubtful.

**Mezcla con el mercado.** La probabilidad final es 50% modelo y 50% mercado sin vig (`PESO_MODELO` en `config.py`). Así el modelo no te grita "valor" cada vez que se equivoca: el mercado de la NFL es muy eficiente y un modelo solo rara vez le gana.

**Clima** (Open-Meteo, gratis): cada mph de viento arriba de 10 resta 0.3 pts al total, 1.2% de yardas de pase y 1.5% de FGs. La lluvia resta 1.5 pts, la nieve 2 y el frío menor a 20 °F 1 pt. Los retráctiles se tratan como techados. El pronóstico está disponible desde ~15 días antes; vuelve a correr el análisis el día del partido.

**Lesiones** (reporte oficial vía nflverse): si el QB titular está Out o Doubtful, su ofensiva pierde 5 pts y bajan 12% las yardas de pase. Cualquier otro jugador resta según su % de yardas del equipo (un WR con 25% ≈ 1 pt), y sus compañeros heredan ese volumen con un tope de +30%. Questionable cuenta como 25% de una baja. Si un jugador no jugó los últimos 2 partidos, su ausencia ya está en los números y no se cuenta doble. Todos los pesos están en `config.py`.

**Pateadores**: FGs y puntos se proyectan con su historial, el viento y los puntos que el modelo espera para su equipo.

## Lo que todavía conviene revisar a mano

- Noticias de después del último reporte (inactivos del domingo, ~90 min antes del kickoff)
- El QB suplente: el modelo resta un valor fijo, no sabe si el backup es bueno o malo
- Bajas defensivas y de línea ofensiva: no hay stats de jugador para medirlas
- Cambios de rol recientes, nuevo coordinador o trades
- Números clave del spread (3, 7, 10): el modelo usa una curva continua

## Cómo saber si funciona

Con -110 necesitas acertar **52.4%** solo para no perder. No juzgues el modelo por una o dos semanas. El indicador que importa es el **CLV**: si tus picks le ganan seguido a la línea de cierre, el modelo encuentra valor real. Si después de 100+ picks el CLV es negativo, el modelo no le está ganando al mercado.

Apuesta solo lo que estés dispuesto a perder. El stake sugerido nunca pasa de 2% del bankroll (`STAKE_MAXIMO`).

## Configuración

Todo está en `config.py`: temporada, bankroll, EV mínimo, fracción de Kelly, casas, mercados de props y parámetros del modelo.

## Correr en la nube (GitHub Actions)

El archivo `.github/workflows/nfl.yml` corre el modelo en servidores de GitHub aunque tu Mac esté apagada:
viernes 6:30 pm y sábado 6:07 pm (lesiones y clima), domingo 10:13 am (análisis completo con props) y martes 10:03 am (califica picks), hora de Ciudad de México.
La última corrida se publica en GitHub Pages (`https://TU_USUARIO.github.io/nfl-modelo/`).

Configuración (una sola vez):
1. Sube este proyecto a un repositorio público llamado `nfl-modelo` (sin `llave_odds.txt`).
2. Settings → Secrets and variables → Actions → New repository secret: nombre `ODDS_API_KEY`, valor tu llave.
3. Settings → Pages → Source: **GitHub Actions**.
4. Actions → Modelo NFL → Run workflow para probarlo.
