#!/bin/bash
# Startet FastAPI-Backend (8001) im Hintergrund + CRA-Frontend (3000) im Vordergrund.
# Supervisor 'nextjs' Programm ruft 'yarn dev' in /app auf -> dieses Script.
# Wichtig: KEIN 'set -m' (sonst landet uvicorn in eigener Prozessgruppe und
# überlebt supervisor-Restarts als Zombie mit altem Code).
pkill -f "uvicorn server:app" 2>/dev/null
sleep 1
cd /app/backend
/root/.venv/bin/python -m uvicorn server:app --host 0.0.0.0 --port 8001 >> /var/log/supervisor/backend.out.log 2>&1 &
cd /app/frontend
export HOST=0.0.0.0
export PORT=3000
exec yarn start
