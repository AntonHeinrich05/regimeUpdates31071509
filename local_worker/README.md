# Lokaler Worker (Version 1.8.0)

Rechnet Backtests, Optimierungen und Regime-Lab-Jobs auf DEINEM Rechner –
mit exakt demselben Code wie der Server. Verbindung per Outbound-Polling,
es sind keine Portfreigaben oder feste IP nötig.

## Installation

1. Python 3.10 oder neuer installieren (https://python.org)
2. Dieses ZIP entpacken (der Ordner enthält `worker.py` sowie die Module
   `core/`, `services/`, `strategies/`, `models/`)
3. Abhängigkeiten installieren:

   ```
   pip install -r requirements.txt
   ```

   Optional für GPU-Beschleunigung (NVIDIA): `pip install cupy-cuda12x`

## Starten

Token auf der Website holen: **Ausführung → Lokal → ⚙ Verwalten → Token**.

```
python worker.py --server https://deine-website --token DEIN_TOKEN
```

Beim ersten Start wird `worker_config.json` angelegt – danach reicht:

```
python worker.py
```

Optionen:
- `--name "Gaming-PC"`  Anzeigename in der Website
- `--data-dir D:\kerzen`  Ordner für lokale Kerzendaten

## Wie es funktioniert

- Der Worker meldet sich alle ~2 Sekunden beim Server (Heartbeat) und holt
  sich wartende Jobs ab (Backtest, Optimierer, Regime-Lab, Daten-Downloads).
- Fortschritt und Ergebnis werden zurückgemeldet; die Website zeigt alles
  wie gewohnt an ("Fertig (lokal berechnet)").
- Kerzendaten werden lokal gecacht (`worker_data/`), dadurch sind lange
  Zeiträume nach dem ersten Download deutlich schneller.
- Bricht die Verbindung kurz ab (WLAN etc.), rechnet der Worker weiter und
  lädt das Ergebnis nach dem Reconnect hoch.

## Probleme

- **"Ungültiges Worker-Token"**: Token auf der Website neu anzeigen/erzeugen
  und beim Start übergeben.
- **Worker gilt als veraltet**: Paket neu von der Website herunterladen
  (Ausführung → Lokal → ⚙ Verwalten → Download) – es enthält immer den
  aktuellen Code-Stand des Servers.
