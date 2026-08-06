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
5. ✅ Indikator-Paket (Market Structure, Liquidität, Trendkanal, S/R, EMA 200, Range, FOMC 2024–2026) + editierbare Basis-Strategie "Tim Flossbach"
6. ⬜ Paper-Trading & KI-Features

## Architektur
- Backend FastAPI `/app/backend` (Router in `routers/`, Services in `services/`, Strategien in `strategies/`, State `core/state.py`). MongoDB via MONGO_URL.
- Frontend React (CRA/craco) `/app/frontend`, Regime Lab = `components/RegimeLab.js` (+ RegimeEngineSettings, RegimeOptimizePanel, StrategyBuilder, DynamicPanel).
- Regime-Engine: `services/regime_engine.py` (Config/Meta/Gruppen, resolve_config, compute_matrix), Detektoren in `services/regime_reactive.py` (reactive + ema, Dispatch in `detect()`), `services/regime_kombi.py` (kombi). Lab-Jobs `services/regime_lab.py`, Strategie-Suche `services/regime_opt.py` + `services/dynamic_strategy.py`, Simulation `services/backtester.py::simulate_pair`, Regel-Engine `strategies/rule_engine.py` + `services/fast_sim.py` (EIN Auswertungspfad für Live+Backtest).
- Nur EIN Regime-Lab-Job und EIN Backtest gleichzeitig (409 sonst). Lokaler Worker `/app/local_worker`.

## Umgesetzt 06.02.2026 (diese Session, Etappen 1–5)

### Etappe 1 – Kombi-Detektor (detector="kombi", NEU & separat)
- `services/regime_kombi.py`: Basis = EMA-Steigung (Defaults `kombi_ema_days=14`, `kombi_thr=0.18`×Tagesvola, `kombi_slope_days=5`, Hysterese thr/2). LIVE streng kausal, FINAL zentriert (lag-frei).
- Umkehrpunkte (ATR-ZigZag) NUR als Beschleuniger (`kombi_pivot_accel`); Trend-Dominanz `kombi_dominance_days=3` (Seitwärts-Einschübe ≤3d bleiben Teil des Trends, live überbrückt/final absorbiert); `kombi_persist_days=1`.
- Engine: DEFAULT_CONFIG/CONFIG_META/CONFIG_GROUPS + Sanitizing + summarize()-Branch; Dispatch in regime_reactive.detect().
- Auto-Kalibrierung: `POST /api/regime-lab/kombi-calibrate` (Grid thr×slope, Ziel Ø-Final-Phase 5–15d, Score=Holdout% − 4×Tage außerhalb Band); UI `kombi-calibrate-section` mit Tabelle + "Beste Werte übernehmen".
- Empirie BTC 180d 1h: best thr 0.14 / 3d → Ø Phase 7.9d, Holdout 71.9%. Analyse "Kombi-Test 120d" (ra_dddac80e) gespeichert.

### Etappe 2 – Übergangs-Matrix
- `services/regime_lab.py::transition_matrix`; `GET /api/regime-lab/{aid}/transitions?scope&symbol&view` (final|live, je Coin, Richtungs-Ebene gemergt, `last`-Kontext).
- UI: TransitionMatrix in RegimeLab.js (Toggle, Final/Live, 2 Tabellen, aktuelle Phase markiert).

### Etappe 3 – Richtungs-Bias in der Strategie-Suche
- `backtester.simulate_pair`: `cfg["allowed_sides"]` filtert Signale (Default unverändert = beide).
- `regime_opt.allowed_sides_for(bias, regime_id, mode)`: auto → Auf=LONG, Ab=SHORT, Seitwärts=beide; body `direction_bias`; `allowed_sides` wandert in top5-`trade_params` → über /assign in dynamische Strategie (Walk-Forward + Live-Configs).
- UI: Select `regime-opt-bias-{id}` (Default "Auto (Regime-Richtung)").

### Etappe 4 – Walk-Forward mit LIVE-Labels (verifiziert)
- run_walkforward nutzt `rg.classify_series` (kausal). E2E: Assign (Regime 4, allowed_sides=[LONG]) → alle Regime-4-Holdout-Trades LONG. Übergangsschutz existiert (Iteration 4).

### Etappe 5 – Indikator-Paket + Basis-Strategie "Tim Flossbach"
- NEU `services/structure_indicators.py` (streng kausal, Präfix-Lookahead-Tests):
  - `market_structure` (+1 HH/HL, −1 LH/LL) aus bestätigten Swing-Pivots (`struct_pivot_wing`=3)
  - `bos_up`/`bos_dn` (Break of Structure, sticky `bos_window`=10)
  - `dist_support_pct`/`dist_resistance_pct` (nächstes Swing-Level unter/über Kurs)
  - `eq_high_dist_pct`/`eq_low_dist_pct` (Equal Highs/Lows = ruhende/institutionelle Liquidität)
  - `liq_sweep_low`/`liq_sweep_high` (Liquidity Grab: Docht reißt Extrem, Close kehrt zurück)
  - `channel_pos` (±2σ-Regressionskanal 0-100, O(n)) + `channel_slope_pct`; `range_pos` (Donchian 0-100)
  - `dist_ema200_pct`; `fomc_today`/`days_to_fomc` (statischer Fed-Kalender FOMC_MEETINGS 2024–2026)
- Anbindung: fast_sim.py (EIN Pfad Live+Backtest), custom_strategy.py INDICATORS/META/PERIOD_FIELDS (+struct_pivot_wing, bos_window, channel_period, ema200_period), optimizer.build_candidates (11 neue Discovery-Regeln inkl. FOMC-Filter), RegimeOptimizePanel INDICATOR_POOL (10 neue Chips). Strategie-Builder backend-getrieben → automatisch sichtbar.
- Basis-Strategie `tim_flossbach` (strategies/flossbach.py, idempotenter Seed im server.py-Lifespan, Nutzer-Edits nie überschrieben): EMA-200-Trend + intakte Struktur + Liquidity-Grab-Einstieg + kein FOMC-Tag; SL Struktur, CRV 2, 1h. Backtest 365d BTC: 125 Trades, +132.8 PnL, 50.4% WR.
- StrategyBuilder-Fixes (iteration_6-Funde): verlustfreies Speichern (baseDefinition gespreadet → timeframe/seeded bleiben; Perioden nur wenn abweichend/original), Regel-Labels angezeigt (`rule-label-long/short-{i}`) und nur bei inhaltlicher Regel-Änderung neu erzeugt. Re-Test iteration_7: alle 3 Checks PASS.

## Tests
- `/app/backend/tests/test_etappe1_kombi.py` (16), `test_etappe2_transitions.py` (8), `test_etappe3_direction_bias.py` (7), `test_etappe5_indicators.py` (15: FOMC, Pivots kausal, Struktur/BOS, S/R, Sweeps, Kanal/Range, KEIN-Lookahead, fast_sim, Discovery, Flossbach, API) — 71 gesamt + Regression test_merge_ema_regime.py grün.
- Testing-Agent: iteration_5 (Etappe 1, Backend 22/22 + Frontend PASS), Frontend-Review Etappe 2/3 (PASS), iteration_6 (Etappe 5, Backend 48/48, echter Backtest 55 Trades; 3 StrategyBuilder-Bugs gefunden), iteration_7 (Fixes bestätigt, 0 offene Issues).
- API-Tests brauchen REACT_APP_BACKEND_URL env oder localhost:8001.

## Wichtig / Betrieb
- Login Admin/admin (siehe /app/memory/test_credentials.md). Dev nutzt lokale MongoDB.
- .env-Dateien committbar lassen (GitHub-Save).
- Marktdaten: Bitunix (fetch ~30–60s je 180d/1h).
- Gespeicherte Test-Analyse: "Kombi-Test 120d" (ra_dddac80e) nicht löschen.

## Backlog / Nächste Aufgaben
- P0 Etappe 6: Paper-Trading & KI-Features.
- P2 Strategie-Suche-Vergleich: Final-Labels vs. Live-Labels direkt gegenüberstellen (Suche auf Live-Labels).
- P2 Live-Enforcement `allowed_sides` im Autotrade-Signalpfad (Sim/Walk-Forward respektieren es bereits über configs).
- P2 Refactoring: RegimeLab.js (>1300 Zeilen) in Unterkomponenten aufteilen; Fetch-Abort bei View-Wechsel in TransitionMatrix.
- P2 Optional: Matrix-Frühwarnung am Chart (wahrscheinlichste nächste Phase aus Übergangs-Matrix).
- P1 (älter, Dean): capital_pct in Trade-Karte anzeigen; GitHub-Push/Render-Deploy via "Save to GitHub".
