# PRD – NewtrY Daytrading-Website (Verbesserungen)

## Original-Problemstellung
Bestehende, produktiv laufende externe Daytrading-Website (GitHub: dean06greif-ai/NewtrY-, Branch conflict_050826_1757, Deployment auf Render, MongoDB Atlas, Supabase, Bitunix). Grundsatz: sauber, modular, rückwärtskompatibel erweitern – Architektur analysieren, Risiken identifizieren, Regressionstests schreiben, bestehende Workflows nicht verändern.

Gewünschte Verbesserungen (User):
1. KI-Team: pro Aufgabe/Rolle eine Fallback-1-KI UND Fallback-2-KI konfigurierbar (Wechsel bei Fehler/Ausfall UND leerer/unbrauchbarer Antwort).
2. Trade-Einstellungen (nur KI-Trader): "Max. Kapital pro Trade" – KI entscheidet pro Trade selbst, wie viel Kapital sie einsetzt (nicht automatisch immer das Maximum).
3. Trades manuell schließen: unter "Trades → Offene Trades" (Schließen + Teilschließen + SL/TP anpassen); Schließen-Button im Chart ENTFERNT.
4. (Nachtrag) Cerebras-Backup-Key CEREBRAS_API_KEY_BACKUP in .env.

## Architektur
- Backend: FastAPI (/app/backend), Router-Module in routers/, Services in services/, geteilter State in core/state.py, Scheduler-Loops in core/scheduler.py. MongoDB via MONGO_URL (lokal in Dev; produktiv Atlas).
- Frontend: React (CRA/craco), Komponenten in frontend/src/components, rechtes Analyse-Panel = PerformanceAnalytics (Tabs Übersicht/Trades/Zeit).
- KI-System: services/ai_providers.py (Provider-Katalog, Key-Rotation inkl. <ENV>_BACKUP, generate_chain), ai_roles.py (Rollen + Modell-Ketten), ai_engine.py (Analyst-Loop), ai_trade_manager.py (Trade-Steuerung), ai_supervisor.py (Aufsicht).

## Umgesetzt (06.06.2026 / Iteration 1)
1. **Fallback 2 je KI-Rolle**: ai_roles.py (_BASE_ROLE, _sanitize, load, update, chain: primär → Fallback 1 → Fallback 2 → Notfall-Provider; außerhalb Handelszeiten Fallback zuerst). UI: AITradingPanel Rollen-Karten mit "Fallback 1" + "Fallback 2" Dropdowns (data-testid ai-role-fallback2-{rolle}).
2. **Max. Kapital pro Trade (KI-Trader)**: ai_engine DEFAULT_AI_CONFIG.max_capital_per_trade (0=aus), update_config-Clamping, ANALYSIS_SYSTEM-Schema um capital_pct (10-100) erweitert, Prompt-Block "KAPITAL PRO TRADE", _emit_signal setzt ai_max_capital/ai_capital_pct; bitunix_trade nutzt ai_max_capital als Kapital-Basis; ai_trade_manager Custom-Trades respektieren das Limit ebenfalls. UI: Setup-Feld "Max. Kapital/Trade" (data-testid ai-max-capital-per-trade, onBlur-Save).
3. **Offene Trades steuern**: neuer Endpoint POST /api/autotrade/trade/{id}/action (partial_close|adjust_sl|adjust_tp, Admin, via trade_manager.apply_action source=manual). UI: OpenTradeActions in PerformanceAnalytics (Trades → OFFENE TRADES): Trade schließen, Teilschließen %, SL setzen, TP setzen (TP1/TP Full). Chart-Badge-Close-Button + CSS entfernt.
4. **CEREBRAS_API_KEY_BACKUP** in backend/.env (Backend nutzt <ENV>_BACKUP automatisch). ⚠️ Muss auch in den Render-EnvVars gesetzt werden!
- Regressionstests: /app/backend/tests/test_fallback2_capital_trades.py (16 Tests) + Testing-Agent-Suite; bestehende Suites test_ai_team_api/test_fix_custom_ai_trades/test_ai_open_trades_view grün (53 passed).

## Wichtig / Betrieb
- Dev-Umgebung nutzt lokale MongoDB (Produktions-Atlas-DB bewusst NICHT angebunden). Produktion: Render-EnvVars maßgeblich.
- Admin: Admin / Dean06Greif!/Admin (siehe /app/memory/test_credentials.md).
- Autotrade-Modus in Dev: paper.

## Backlog / Nächste Aufgaben
- P1: Kapital-Entscheidung der KI (capital_pct) sichtbar in Trade-Karte/Feed anzeigen
- P1: Änderungen ins GitHub-Repo pushen + Render-Deploy (User-Aktion via "Save to GitHub")
- P2: 404-Mapping in manual_trade_action über Statuscodes statt String-Match
- P2: Supervisor-Auto-Switch optional auch auf Fallback 2 kaskadieren

## Merge Dean + Anton (06.06.2026 / Aug-Stände)
- Basis: Deans Stand (github.com/dean06greif-ai/NewtrY-, Branch mainnewa) – AI-Trading, Bitunix, Strategy Lab, Autotrade, Performance Analytics
- Eingepflegt von Anton (github.com/AntonHeinrich05/regimeUpdates31071509, Branch ema-einbau-...):
  - EMA-Steigungs-Detektor im Regime Lab: detector='ema' wählbar, Periode 2–100 Tage (Default 14), zentrierte lag-freie Steigung für Final-Sicht, streng kausale für Live-Sicht, Hysterese (regime_engine.py, regime_reactive.py, regime_lab.py, RegimeChart/RegimeEngineSettings/RegimeLab.js, backend/scripts/ema_*)
  - GitHub-Save-Fix: .env-Regeln aus .gitignore entfernt
- Konfliktfrei: Deans HEAD und Antons Basis waren bei allen Regime-Dateien identisch
- Verifiziert: 25/25 Backend-Tests + Frontend-UI (test_reports/iteration_3.json, tests/test_merge_ema_regime.py)
- Login: Admin / admin (JWT), Env-Vars JWT_SECRET/ADMIN_USER/ADMIN_PASSWORD/TRADING_MODE in backend/.env

## Nächste Schritte (Antons Plan)
1. Analyse "EMA-Regime 720d v2" ansehen, Periode 5/9/14 vergleichen
2. Regime-Strategie-Suche auf den neuen Final-Labels
3. Walk-Forward-Backtest dynamischer Strategien mit LIVE-Labels (ohne Lookahead)
4. Übergangsschutz, 5. Paper/Live, 6. KI erst danach

