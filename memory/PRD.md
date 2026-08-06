# PRD – NewtrY / Regime-Trading-App (Anton-Etappen)

## Original-Problemstellung
Bestehende Daytrading-App (React + FastAPI + MongoDB, "Crypto Scanner"; Repo AntonHeinrich05/regimeUpdates31071509, Branch deanandanton-zusammenfuegung06-08-1610). Kern-Vorgaben:
- Regime-Zieldauer 5–15 Tage; optimale EMA-Periode 9–21d.
- Seitwärts-Regime: keine Trend-Strategien suchen; offene Trades aus vorherigen Trends halten.
- Richtungs-Logik: Aufwärts-Regime bevorzugt Longs, Abwärts-Regime Shorts.
- KEIN Lookahead im Live-/Backtest-Pfad.
- Strikt etappenweise arbeiten (eine Etappe komplett bauen + testen, dann erst die nächste).
- GitHub-Save nicht brechen (.env committbar lassen). Alte Detektoren nie verändern (kombi = parallele Option).

## 6 Etappen (User-Roadmap)
1. ✅ Kombi-Detektor mit Trend-Dominanz + Auto-Kalibrierung
2. ✅ Regime-Übergangs-Matrix
3. ✅ Regime-Strategie-Suche mit Richtungs-Bias
4. ✅ Walk-Forward mit LIVE-Labels + Übergangsschutz (verifiziert; Schutz aus Iteration 4)
5. ⬜ Indikator-Paket (Market Structure, Liquiditätszonen, Trendkanäle, S/R, EMA 200, institutionelle Liquidität, FOMC-Termine 2024–2026) + editierbare Basis-Strategie "Tim Flossbach"
6. ⬜ Paper-Trading & KI-Features

## Architektur
- Backend FastAPI `/app/backend` (Router in `routers/`, Services in `services/`, State `core/state.py`). MongoDB via MONGO_URL.
- Frontend React (CRA/craco) `/app/frontend`, Regime Lab = `components/RegimeLab.js` (+ RegimeEngineSettings, RegimeOptimizePanel, RegimeChart, DynamicPanel).
- Regime-Engine: `services/regime_engine.py` (Config/Meta/Gruppen, resolve_config, compute_matrix), Detektoren in `services/regime_reactive.py` (reactive + ema, Dispatch in `detect()`), NEU `services/regime_kombi.py` (kombi). Lab-Jobs `services/regime_lab.py`, Strategie-Suche `services/regime_opt.py`, Simulation `services/backtester.py::simulate_pair`.
- Nur EIN Regime-Lab-Job gleichzeitig (JOBS-Guard). Lokaler Worker in `/app/local_worker` (kombi-calibrate/transitions laufen nur Cloud).

## Umgesetzt 06.02.2026 (diese Session, Etappen 1–4)

### Etappe 1 – Kombi-Detektor (detector="kombi", NEU & separat)
- `services/regime_kombi.py`: Basis = EMA-Steigung (Defaults: `kombi_ema_days=14`, `kombi_thr=0.18`×Tagesvola, `kombi_slope_days=5`, Hysterese thr/2). LIVE streng kausal, FINAL zentriert (lag-frei).
- Umkehrpunkte (ATR-ZigZag, `rev_atr_mult`/`persist_candles`) NUR als Beschleuniger (`kombi_pivot_accel`): schalten einen Wechsel, den die EMA-Hysterese bereits zeigt, sofort; Gegen-Pivot beendet Dominanz-Überbrückung. Erzeugen NIE eigene Regime.
- Trend-Dominanz `kombi_dominance_days=3`: Seitwärts-Einschübe ≤3d im Trend werden live überbrückt und final absorbiert (nur zwischen gleichgerichteten Trends). `kombi_persist_days=1` Live-Stabilität.
- Engine: DEFAULT_CONFIG/CONFIG_META/CONFIG_GROUPS + Sanitizing + summarize()-Branch; Dispatch in regime_reactive.detect().
- Auto-Kalibrierung: `POST /api/regime-lab/kombi-calibrate` (Grid thr×slope, Ziel Ø-Final-Phase 5–15d, Score=Holdout% − 4×Tage außerhalb Band) → `run_kombi_calibrate` in regime_lab.py; UI-Sektion `kombi-calibrate-section` mit Tabelle + "Beste Werte übernehmen" (setzt engine_config inkl. detector=kombi).
- UI: Detektor-Option "Kombi (EMA + Umkehrpunkte)" in RegimeEngineSettings, eigene Gruppe; AnalysisDetail-Summary mit Kombi-Branch.
- Empirie (BTCUSDT 180d 1h): best thr 0.14 / Fenster 3d → Ø Phase 7.9d (im Zielband), Holdout 71.9%. Analyse "Kombi-Test 120d": Prüfung bestanden, Richtung korrekt 100%, Ø Abschnitt 6.6d, Holdout 78%.

### Etappe 2 – Übergangs-Matrix
- `services/regime_lab.py::transition_matrix(doc, scope, symbol, view)`: Übergänge aus gespeicherten Abschnitten, je Coin (nie über Coin-Grenzen), view final|live (live_segments mit Fallback). Kennzahlen je Zelle: count, prob_pct, Ø Dauer davor/danach; per_from-Kontext; Richtungs-Ebene (gleichgerichtete Nachbarn gemergt); `last` (aktuelle Phase) nur bei genau 1 Coin.
- `GET /api/regime-lab/{aid}/transitions?scope=&symbol=&view=` (400/404-Validierung).
- UI: TransitionMatrix in RegimeLab.js (Toggle `transition-matrix-toggle`, Final/Live-Buttons, 2 Tabellen `transition-matrix-direction`/`-regimes`, aktuelle Phase hervorgehoben, `transition-matrix-last`).

### Etappe 3 – Richtungs-Bias in der Strategie-Suche
- `backtester.simulate_pair`: `cfg["allowed_sides"]` (["LONG"]/["SHORT"]) filtert Signale; ungültig/leer = beide Seiten (Default unverändert).
- `regime_opt.allowed_sides_for(bias, regime_id, mode)`: auto → Auf=LONG, Ab=SHORT, Seitwärts=beide; long/short fest; off=None. In `run_regime_optimizer` via body `direction_bias`; `allowed_sides` wird in die top5-`trade_params` geschrieben → wandert über /assign in die dynamische Strategie (Walk-Forward + Live-Configs).
- UI: Select `regime-opt-bias-{id}` (Default "Auto (Regime-Richtung)"), Ergebnis-Hinweis `regime-opt-bias-out-{id}`.

### Etappe 4 – Walk-Forward mit LIVE-Labels (verifiziert)
- run_walkforward nutzt `rg.classify_series` (kausal, kein Lookahead) – E2E mit kombi-Analyse bestätigt: Assign (Regime 4, allowed_sides=[LONG]) → Walk-Forward done, alle Regime-4-Holdout-Trades LONG, Verdict-Logik ok.
- Übergangsschutz (transition_protection_enabled/block_new/close_open/lock_days, trade_guard) existiert bereits aus Iteration 4.

## Tests
- `/app/backend/tests/test_etappe1_kombi.py` (16: Config, Struktur, KEIN-Lookahead-Präfixtest, Trend-Dominanz live+final, Pivot-nie-später, Regression reactive/ema, API-Defaults/Auth)
- `/app/backend/tests/test_etappe2_transitions.py` (8: Zähler/Prob/Kontext, Richtungs-Merge, keine Coin-Verkettung, live/Fallback, per_coin+last, API-Validierung)
- `/app/backend/tests/test_etappe3_direction_bias.py` (7: Bias-Mapping Modus 3/5, simulate_pair Long/Short/ohne Filter)
- Regression: tests/test_merge_ema_regime.py grün; gesamt 56 passed. Testing-Agent: iteration_5.json (Etappe 1 Backend 22/22, Frontend pass) + Frontend-Review Etappe 2/3 (alle PASS).
- API-Tests brauchen REACT_APP_BACKEND_URL env oder localhost:8001.

## Wichtig / Betrieb
- Login Admin/admin (siehe /app/memory/test_credentials.md). Dev nutzt lokale MongoDB.
- .env-Dateien committbar lassen (GitHub-Save).
- Marktdaten: Bitunix (fetch ~30–60s je 180d/1h).

## Backlog / Nächste Aufgaben
- P0 Etappe 5: Indikator-Paket – Market Structure (HH/HL/LH/LL), Liquiditätszonen/Liquidity Grab, Trendkanäle, Support/Resistance, EMA 200, Range-Trading, institutionelle Liquidität; Indikator-Gruppierung für Strategie-Suche/Discovery; FOMC-Terminliste 2024–2026 als Ereignis-Filter; editierbare Basis-Strategie "Tim Flossbach" (Regeln vom User erfragen!).
- P1 Etappe 6: Paper-Trading & KI-Features.
- P2 Strategie-Suche-Vergleich: Final-Labels vs. Live-Labels direkt gegenüberstellen (Suche auf Live-Labels).
- P2 Live-Enforcement `allowed_sides` im Autotrade-Signalpfad (Sim/Walk-Forward respektieren es bereits über configs).
- P2 Refactoring: RegimeLab.js (>1300 Zeilen) in Unterkomponenten aufteilen (TransitionMatrix, KombiAutoCalibrate, EmaPeriodCompare, AnalysisDetail); Fetch-Abort bei View-Wechsel in TransitionMatrix.
- P1 (älter, Dean): capital_pct in Trade-Karte anzeigen; GitHub-Push/Render-Deploy via "Save to GitHub".
