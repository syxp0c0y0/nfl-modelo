#!/bin/bash
# Deja el modelo corriendo solo en tu Mac. Úsalo una vez:  bash instalar_auto.sh
set -e
ORIGEN="$(cd "$(dirname "$0")" && pwd)"
DESTINO="$HOME/nfl_modelo"

# macOS no deja que los procesos en segundo plano lean la carpeta Descargas,
# así que copiamos el proyecto a tu carpeta de usuario (~/nfl_modelo).
if [ "$ORIGEN" != "$DESTINO" ]; then
  echo "Copiando el proyecto a $DESTINO ..."
  mkdir -p "$DESTINO"
  rsync -a --exclude "__pycache__" "$ORIGEN/" "$DESTINO/"
fi
mkdir -p "$DESTINO/reportes"

PY=""
for c in /Library/Frameworks/Python.framework/Versions/Current/bin/python3 /usr/local/bin/python3 /opt/homebrew/bin/python3; do
  if [ -x "$c" ] && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then echo "No encontré Python 3.10+ (instálalo de python.org)"; exit 1; fi
echo "Python: $PY"
"$PY" -c "import pandas, scipy, requests" 2>/dev/null || "$PY" -m pip install -r "$DESTINO/requirements.txt"

PLIST="$HOME/Library/LaunchAgents/com.nflmodelo.auto.plist"
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.nflmodelo.auto</string>
  <key>ProgramArguments</key>
  <array><string>$PY</string><string>$DESTINO/nfl.py</string><string>auto</string></array>
  <key>WorkingDirectory</key><string>$DESTINO</string>
  <key>StandardOutPath</key><string>$DESTINO/reportes/auto.log</string>
  <key>StandardErrorPath</key><string>$DESTINO/reportes/auto.log</string>
  <key>StartCalendarInterval</key>
  <array>
    <!-- Viernes 6:30 pm: lesiones (ya salió el reporte oficial) y clima -->
    <dict><key>Weekday</key><integer>5</integer><key>Hour</key><integer>18</integer><key>Minute</key><integer>30</integer></dict>
    <!-- Sábado 6:00 pm: lesiones y clima -->
    <dict><key>Weekday</key><integer>6</integer><key>Hour</key><integer>18</integer><key>Minute</key><integer>0</integer></dict>
    <!-- Domingo 10:15 am: análisis completo con props + guarda la selección v2 -->
    <dict><key>Weekday</key><integer>0</integer><key>Hour</key><integer>10</integer><key>Minute</key><integer>15</integer></dict>
    <!-- Martes 10:00 am: califica los picks de la semana -->
    <dict><key>Weekday</key><integer>2</integer><key>Hour</key><integer>10</integer><key>Minute</key><integer>0</integer></dict>
  </array>
</dict>
</plist>
EOF
launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"
echo ""
echo "Listo. El modelo va a correr solo:"
echo "  Viernes 6:30 pm y sábado 6:00 pm  -> lesiones y clima (casi sin créditos)"
echo "  Domingo 10:15 am                  -> análisis completo con props; se abre la app sola"
echo "  Martes 10:00 am                   -> califica los picks"
echo "La última corrida siempre está en: $DESTINO/reportes/ultima.html"
echo "Bitácora: $DESTINO/reportes/auto.log"
echo "Para probar ahora:  $PY $DESTINO/nfl.py auto"
