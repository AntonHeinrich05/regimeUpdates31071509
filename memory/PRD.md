# PRD – Krypto Trader / Daytrading-Website

## Ausgangslage
Produktiv laufende, extern gehostete Daytrading-Website (React + FastAPI + MongoDB).
Basis dieser Iteration: GitHub `dean06greif-ai/Krypto_Trader`, Branch **1.8-ws-patch**
(inhaltlich identisch zu `new-1.8`, nur `.emergent`/`.gitignore` unterscheiden sich).
Grundsatz des Nutzers: Stabilität, Rückwärtskompatibilität und saubere, modulare
Struktur haben Vorrang vor aggressiven Änderungen. Keine Schnelllösungen.

## Architektur (unverändert)
- `backend/server.py` + `backend/routers/*` (FastAPI, alle Routen unter `/api`)
- `backend/services/*` (Scanner, KI-Engine, Backtester, Optimizer, Regime, Liquidität)
- `backend/strategies/*` (eingebaute Strategien + `CustomStrategy` für KI-Strategien)
- `frontend/src/components/*` (Panels), `frontend/src/lib/*` (Helfer)
- MongoDB über `MONGO_URL`/`DB_NAME`; Zeitzone der Anzeige/Logik: **Europe/Berlin**

## Iteration 2026-06 (diese Session)
### 1. Zeitzone durchgängig Europe/Berlin
- Neu `backend/core/timeutil.py`: `now_utc/now_berlin/berlin_date/berlin_minutes/fmt_berlin`.
  Speicherung bleibt UTC-ISO (rückwärtskompatibel), Anzeige/Logik ist Berlin.
- `services/ai_closed_loop.py`: Tages-Quote nutzt Berlin-Datum (vorher UTC).
- `services/ai_engine.py`: Makro-No-Trade-Fenster, Makro-Termine, News-Zeitstempel und
  „Letzte Analyse / Jetzt" im KI-Prompt in deutscher Zeit.
- Neu `frontend/src/lib/time.js` (`fmtDateTime/fmtDate/fmtTime/fmtShort/fmtTimeSec`),
  eingesetzt in AILabPanel, RegimeLab, RegimeChart, RegimeValidation, Optimizer,
  LocalWorkerPanel, DynamicPanel. Naive ISO-Strings werden als UTC gelesen.

### 2. Analysen löschen: ganze Strategie über alle Coins
- `routers/analytics.py`: neuer Scope `strategy`, ausgelagerte Helfer
  `_clear_scope_filter` / `_validate_clear`, neuer Endpunkt
  `POST /api/analytics/clear/preview` (Anzahl betroffener Signale/Trades + Coin-Liste).
- `PerformanceAnalytics.js`: neue Scope-Option „Strategie … – ALLE Coins" plus
  Live-Vorschau im Bestätigungsdialog (`data-testid="clear-preview"`).

### 3. Assets-Fokus im AI-Trading-Panel
- Gruppen-Schnellwahl („Alle Coins/Rohstoffe/Indizes/Forex") entfernt.
  „Alle Assets" und das aktuelle Asset bleiben.

### 4. KI-Verlauf lädt schnell
- Neu `backend/core/indexes.py` (`ensure_indexes`, im Startup): Indizes für
  `ai_chat(ts)`, `ai_chat(role,ts)`, `signals`, `auto_trades`, `analytics_daily` u.a.
- `chat_history` mit Mongo-Projection (kein `_id`-Overhead).
- `AITradingPanel.js`: Modul-Cache `chatHistoryCache` → Verlauf ist beim erneuten
  Öffnen sofort sichtbar, Server-Abruf aktualisiert im Hintergrund.

### 5. Backtest / Parameter-Optimierer für KI-Strategien (Kern-Bugfix)
Ursachen für „überall 0":
  a) `CustomStrategy.DEFAULT_PARAMS` war leer → Optimizer-Suchraum leer.
  b) KI-Indikatornamen (z.B. `close`, `ema9`, `adx14`, `crosses_above`) waren
     unbekannt → jede Regel dauerhaft `False` → 0 Trades.
Lösung:
- Neu `strategies/custom_params.py`: `normalize_definition` (Alias-Vokabular für
  Indikatoren/Operatoren + Meldung nicht auswertbarer Regeln), `build_param_meta`
  (Suchraum aus genutzten Perioden + numerischen Regel-Schwellen, max. 12 Parameter),
  `apply_params`.
- `CustomStrategy`: normalisiert die Definition, baut `DEFAULT_PARAMS`, neue Methode
  `effective_definition(params)`; neue Indikatoren `adx`, `plus_di`, `minus_di`,
  `cci`, `keltner_upper/middle/lower`, `donchian_high/low` (Parität zum Fast-Path).
- `fast_sim.provider_for(strategy, fs, settings, symbol)` als EINE Stelle für den
  Fast-Path-Provider – wendet Strategie-Parameter auch im Backtest an
  (ersetzt 6 duplizierte Blöcke in backtester/optimizer/robustness/parallel_sim/
  dynamic_strategy); Provider-Cache-Key nutzt jetzt die effektive Definition.
- Backtester & Optimizer liefern `result.strategy_warnings`; UI zeigt sie als
  gelben Hinweis (`.bt-rule-warnings`).

### 6. Liquidität: Heatmap + „Liquidity Levels" (X-Ray-Pro-Äquivalent)
- `services/liquidity_data.py` war vorhanden aber nicht verdrahtet → jetzt aktiv.
- Neu `services/liquidity_levels.py` (rein/testbar): Swing-Pivots, unberührte Level,
  EQH/EQL, unverfüllte FVGs, Volumen-Profil (POC/VAH/VAL, HVN/LVN), runde Marken,
  Scoring 0-100, `heatmap()` (Liquidations-Cluster + Volumen + Level → Preis-Buckets).
- Neu `routers/liquidity.py`: `/api/liquidity/context|levels/{symbol}|heatmap/{symbol}|live/{symbol}`
  mit 30-s-Kerzen-Cache.
- Neu `components/LiquidityPanel.js|.css` + Header-Button (`liquidity-button`).
- KI-Kontext: `AIEngine._liquidity_block()` (~2,7 KB) in Chat-, Analyse- und
  Deep-Analyse-Prompt; Config-Schalter `liquidity_enabled`, `liquidity_symbols`.
- Nur freie Quellen (Binance/OKX/Bybit), keine CoinGlass/Hyblock-Keys.

### Tests
- Neu `backend/tests/test_iter_tz_customparams_liquidity.py` (29 Tests: Zeitzone,
  Alias-Normalisierung, Param-Suchraum, Fast-Path==Referenz-Pfad, Liquidity Levels,
  Clear-Scopes).
- Vom Testing-Agent ergänzt: `backend/tests/test_iteration_review.py` (20/20 grün).
- Regression bestehender Suiten: test_strategies, test_refactor_regression,
  test_iter11/12/15/16, test_multicore – alle grün.

### 7. Nachtrag (gleiche Session): Chart-Overlay + KI-Schalter
- Neu `frontend/src/hooks/useLiquidityOverlay.js`: zeichnet die Top-8 Liquiditäts-Level
  als Preislinien im Haupt-Chart (Farbe/Stil je Typ, unberührte Level durchgezogen).
  **Standardmäßig AUS und absichtlich nicht persistiert** (kein localStorage) – nach
  Reload/Login wieder aus. Nur REST (kein WebSocket), Refresh alle 90 s solange aktiv,
  Backend cached Kerzen 30 s. Alle Linien werden beim Ausschalten sauber entfernt.
- `MainChart.js`: Umschalter `data-testid="chart-liq-toggle"` (Badge „LIQ · n") plus
  Legenden-Chips unter dem Chart-Header.
- `AIGovernancePanel.js`: neuer Abschnitt „Liquiditäts-Kontext für die KI" mit
  `liquidity-enabled-toggle` und `liquidity-symbols-input` (speichert serverseitig
  über `POST /api/ai/config`, bleibt also erhalten).

## Backlog / nächste Schritte
- P2: Optimierung der KI-Regel-Schwellen im Strategie-Labor sichtbar machen
  (Vorher/Nachher-Vergleich je Regel).
- P2: `AITradingPanel.js` in Sub-Komponenten aufteilen (Chat, Fokus-Auswahl).
- P2: Weitere Indikatoren für KI-Regeln (Supertrend, OBV, MFI, Williams %R) –
  aktuell werden sie als „nicht unterstützt" gemeldet statt still ignoriert.

## Iteration 2026-06-30 (diese Session) – Regime-Lab-Überarbeitung + Local Worker
Basis: Branch **NEW-BRO-1.8** frisch geklont und in /app übernommen.

### 1. Regime-Erkennung komplett überarbeitet (reaktives Umkehrpunkt-Prinzip)
- Neu `backend/services/regime_reactive.py`: ATR-gefilterter ZigZag; vom bestätigten
  Tiefpunkt aus beginnt die steigende Phase, vom Hochpunkt aus die fallende.
  Bestätigung = 2-3 Kerzen Persistenz (`persist_candles`), Umkehr-Schwelle =
  `rev_atr_mult` x ATR%. KEINE Prediction – nur reaktive Bestätigung.
- Seitwärts: Dow-Struktur (HH/HL bzw. LL/LH nötig) + Stall (kein neues Extrem) +
  ADX; gradueller Trend-Score + Wahrscheinlichkeiten je Klasse statt binärem Switch.
- Selbstkorrektur: Live-Labels (ohne Lookahead) + pivot-korrigierte Final-Labels;
  `corrections`-Report zeigt je Umkehrpunkt, wann er live erkannt wurde (Ø-Verzögerung).
- Integration: `regime_engine.py` DEFAULT_CONFIG `detector="reactive"` (alte Logik
  über `detector="regression"` weiter wählbar), classify_arrays delegiert,
  `final_labels`/`reactive_payload` neu; `regime_lab._symbol_payload` speichert
  segments (korrigiert) + live_segments + corrections. Auto-Profile (fein/standard/
  grob) steuern jetzt auch rev_atr_mult/side_stall_days.
- Frontend RegimeLab.js: Kopfzeile zeigt "Umkehrpunkt-Erkennung (reaktiv)",
  neuer Block data-testid="regime-corrections" (Umkehrpunkte + Ø Erkennungsdauer).
- Synthetik-Validierung: UP 91% / DOWN 98% / RANGE-Seitwärts 61% / CRASH 100% /
  langsam-fallend 74% down; Plausibilitätsprüfung 0% Verstöße.

### 2. Local Worker repariert (Paket fehlte + Verbindungsabbrüche)
- `local_worker/` (worker.py v1.8.0, requirements.txt, README.md) NEU erstellt –
  der Ordner fehlte im Repo, daher der Zip-Download-Fehler "Worker-Paket unvollständig".
- worker.py: robustes Poll mit exponentiellem Backoff (max 30s), stürzt bei
  Netzwerkfehlern (WinError 121 etc.) NIE ab, Jobs rechnen bei Disconnect weiter,
  Ergebnis-Upload mit bis zu 7,5 min Retries. Unterstützt backtest/optimizer/
  regime_lab(analysis/calibrate/regime_opt/walkforward)/Daten-Jobs.
- Server `local_exec.py`: OFFLINE_JOB_TIMEOUT 8s -> 180s (kurze Trennungen killen
  laufende Jobs nicht mehr), REQUIRED_WORKER_VERSION 1.8.0.
- E2E getestet: Zip-Download ok, Worker online, lokaler Regime-Job done,
  Server-Neustart überbrückt (Auto-Reconnect nach 21s).

### Tests
- Testing-Agent Iteration 1: Backend 10/10, Frontend 100% (Report
  /app/test_reports/iteration_1.json, pytest /app/backend/tests/test_regime_reactive_and_worker.py).
- Login: Admin/admin (siehe memory/test_credentials.md).

### Offene Ideen / Backlog
- P1: Live-Sicht als Overlay im Regime-Chart einblendbar (analog Rückblick-Vergleich)
- P1: Multi-Timeframe-Konsens für die reaktive Erkennung
- P2: Volumen-Bestätigung an Umkehrpunkten; Bollinger-Squeeze als Zusatz-Seitwärtssignal
- P2: Walk-Forward-Ansicht mit Markierung der Selbstkorrektur-Punkte im Holdout

## Iteration 2 (2026-06-30) – Mini-Phasen-Filter, MTF-Konsens, Volumen, Live-Overlay, Chart-Perf
- Mini-Phasen-Filter (`min_phase_days`, 0=auto ~1% Zeitraum): kurze Phasen werden dem
  längeren Nachbarn zugeschlagen. 15m/360d: 9 statt hunderte Segmente, Genauigkeit gestiegen
  (UP 96/SIDE 70/DOWN 100 im Synthetik-Test). UI-Feld "Min. Haltezeit" umgewidmet zu
  "Min. Phasendauer (d)" (Feineinstellung hat Vorrang vor Hauptfeld).
- Multi-Timeframe-Konsens (`mtf_confirm`/`mtf_mult`): grobere Umkehr-Schwelle als
  Richtungs-Anker, Zustimmung +0.08 / Widerspruch -0.12 auf Trend-Score.
- Volumen-Bestätigung (`use_volume_confirm`/`volume_boost`): auffälliges Volumen zählt
  doppelt bei der Pivot-Bestätigung (schnellere Erkennung echter Wenden).
- Live-Sicht-Overlay: Checkbox "Live-Sicht einblenden" (data-testid regime-show-live),
  Band oben im Chart zeigt die unkorrigierte Echtzeit-Erkennung (live_segments).
- Chart-Performance: mergeForDisplay (zu schmale Segmente fürs Display zusammengefasst,
  max ~300 Rects) + React.memo auf RegimeChart.
- Testing-Agent Iteration 2: Backend 15/15, Frontend 100% (iteration_2.json).
