#!/bin/bash
# Apaga el modo automático.
PLIST="$HOME/Library/LaunchAgents/com.nflmodelo.auto.plist"
launchctl unload "$PLIST" 2>/dev/null || true
rm -f "$PLIST"
echo "Modo automático apagado. Tus archivos en ~/nfl_modelo siguen ahí."
