"""Lokaler Worker für die Trading-Website (Version 1.8.0).

Verbindet sich per Outbound-Polling mit dem Server (keine Portfreigaben nötig)
und rechnet Backtests, Optimierungen und Regime-Lab-Jobs lokal – mit exakt
denselben Modulen (core/services/strategies) wie der Server.

Start:  python worker.py --server https://deine-website --token DEIN_TOKEN
Token:  Website -> Ausführung -> Lokal -> Verwalten -> Token anzeigen.
Config wird nach dem ersten Start in worker_config.json gespeichert.
"""
import argparse
import asyncio
import gzip
import json
import logging
import os
import platform
import sys
import uuid
from pathlib import Path

WORKER_VERSION = "1.8.0"
BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "worker_config.json"
POLL_SECONDS = 2.0

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("worker")


# ---------------- Konfiguration ----------------
def load_config() -> dict:
    if CONFIG_FILE.is_file():
        try:
            return json.loads(CONFIG_FILE.read_text())
        except (ValueError, OSError):
            pass
    return {}


def save_config(cfg: dict):
    try:
        CONFIG_FILE.write_text(json.dumps(cfg, indent=2))
    except OSError as e:
        logger.warning(f"worker_config.json konnte nicht gespeichert werden: {e}")


def build_config() -> dict:
    p = argparse.ArgumentParser(description="Lokaler Trading-Worker")
    p.add_argument("--server", help="Basis-URL der Website (https://...)")
    p.add_argument("--token", help="Worker-Token (Website -> Lokal -> Verwalten)")
    p.add_argument("--name", help="Anzeigename dieses Rechners")
    p.add_argument("--data-dir", help="Ordner für lokale Kerzendaten")
    args = p.parse_args()
    cfg = load_config()
    if args.server:
        cfg["server_url"] = args.server
    if args.token:
        cfg["token"] = args.token
    if args.name:
        cfg["name"] = args.name
    if args.data_dir:
        cfg["data_dir"] = args.data_dir
    if not cfg.get("server_url"):
        cfg["server_url"] = input("Server-URL (https://...): ").strip()
    if not cfg.get("token"):
        cfg["token"] = input("Worker-Token: ").strip()
    cfg.setdefault("name", platform.node() or "Lokaler PC")
    cfg.setdefault("data_dir", str(BASE_DIR / "worker_data"))
    cfg.setdefault("worker_id", "w" + uuid.uuid4().hex[:11])
    cfg["server_url"] = cfg["server_url"].rstrip("/")
    save_config(cfg)
    return cfg


CFG = build_config()

# Cache-Umgebung MUSS vor dem Import der Services gesetzt sein
os.environ.setdefault("CANDLE_CACHE_DIR", CFG["data_dir"])
os.environ["CANDLE_CACHE_DISK"] = "1"
sys.path.insert(0, str(BASE_DIR))

import aiohttp  # noqa: E402

from services import backtester as bt              # noqa: E402
from services import candle_cache                  # noqa: E402
from services import optimizer as opt              # noqa: E402
from services import regime_lab as rlab            # noqa: E402
from services import regime_opt                    # noqa: E402
from strategies.registry import registry           # noqa: E402

try:
    import psutil
except ImportError:
    psutil = None

RUNNING: dict = {}          # job_id -> {"kind", "task"}
SERVER_SETTINGS: dict = {}  # vom Server verwaltete Worker-Einstellungen


def _now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def _jobs_store(kind: str):
    if kind == "backtest":
        return bt.JOBS
    if kind == "optimizer":
        return opt.JOBS
    return rlab.JOBS


def _mk_job(job_id: str, kind: str) -> dict:
    return {"id": job_id, "kind": kind, "status": "running", "progress": 0,
            "phase": "Vom Worker übernommen", "cancel": False,
            "created_at": _now_iso(), "params": {}}


def _resources() -> dict:
    out = {"cpu_count": os.cpu_count(), "platform": platform.system()}
    if psutil:
        try:
            out["cpu_percent"] = psutil.cpu_percent(interval=None)
            vm = psutil.virtual_memory()
            out["ram_total_mb"] = round(vm.total / 1048576)
            out["ram_used_mb"] = round(vm.used / 1048576)
        except Exception:  # noqa: BLE001
            pass
    return out


def _gpu_info() -> dict:
    if not SERVER_SETTINGS.get("use_gpu"):
        return {"available": False}
    try:
        import cupy
        return {"available": True, "name": str(cupy.cuda.runtime.getDeviceProperties(0).get("name", "GPU"))}
    except Exception:  # noqa: BLE001
        return {"available": False, "error": "CuPy/NVIDIA nicht verfügbar"}


def _data_info() -> dict:
    try:
        rows = candle_cache.list_disk_symbols()
        return {"symbols": len(rows),
                "list": [r.get("symbol") for r in rows][:50],
                "stats": candle_cache.stats()}
    except Exception:  # noqa: BLE001
        return {}


# ---------------- HTTP ----------------
async def api_post(session, path: str, payload, gz: bool = False):
    url = f"{CFG['server_url']}{path}"
    headers = {"X-Worker-Token": CFG["token"], "Content-Type": "application/json"}
    if gz:
        raw = gzip.compress(json.dumps(payload).encode())
        headers["Content-Encoding"] = "gzip"
        async with session.post(url, data=raw, headers=headers,
                                timeout=aiohttp.ClientTimeout(total=300)) as r:
            return r.status, await r.json(content_type=None)
    async with session.post(url, json=payload, headers=headers,
                            timeout=aiohttp.ClientTimeout(total=30)) as r:
        return r.status, await r.json(content_type=None)


# ---------------- Job-Ausführung ----------------
async def run_compute_job(session, item: dict):
    job_id, kind = item["job_id"], item["kind"]
    payload = item.get("payload") or {}
    args = payload.get("args") or {}
    for d in payload.get("custom_definitions") or []:
        try:
            registry.upsert_custom(d)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"custom strategy upsert failed: {e}")
    store = _jobs_store(kind)
    store[job_id] = _mk_job(job_id, kind)
    logger.info(f"Job {job_id} ({kind}) gestartet")
    try:
        if kind == "backtest":
            await bt.run_backtest(job_id, args.get("strategy_ids") or [],
                                  args.get("symbols") or [], int(args.get("days") or 30),
                                  args.get("cfg") or {}, registry,
                                  args.get("settings") or {}, None,
                                  args.get("strategy_configs") or {},
                                  args.get("default_timeframe"),
                                  args.get("date_from"), args.get("date_to"))
        elif kind == "optimizer":
            await opt.run_optimizer(job_id, args.get("body") or {}, registry,
                                    args.get("settings") or {},
                                    args.get("default_cfg") or {}, None)
        elif kind == "regime_lab":
            fn = args.get("fn")
            body = args.get("body") or {}
            if fn == "analysis":
                await rlab.run_analysis(job_id, body, None)
            elif fn == "calibrate":
                await rlab.run_calibration(job_id, body, None)
            elif fn == "ema_compare":
                await rlab.run_ema_compare(job_id, body, None)
            elif fn == "regime_opt":
                await regime_opt.run_regime_optimizer(
                    job_id, body, registry, args.get("settings") or {},
                    args.get("default_cfg") or {}, None)
            elif fn == "walkforward":
                await regime_opt.run_walkforward(
                    job_id, body, registry, args.get("settings") or {},
                    args.get("default_cfg") or {}, None)
            else:
                raise RuntimeError(f"Unbekannter Regime-Lab-Job: {fn}")
        else:
            raise RuntimeError(f"Unbekannter Job-Typ: {kind}")
    except Exception as e:  # noqa: BLE001
        job = store.get(job_id) or {}
        job["status"] = "error"
        job["error"] = str(e)[:300]
        logger.exception(f"Job {job_id} fehlgeschlagen")
    job = store.get(job_id) or {}
    result = {"kind": kind,
              "status": job.get("status") if job.get("status") in ("done", "error", "cancelled") else "error",
              "error": job.get("error"), "result": job.get("result")}
    if job.get("best") is not None:
        result["best"] = job["best"]
    if job.get("export_trades"):
        result["export_trades"] = job["export_trades"]
    for attempt in range(10):
        try:
            status, _ = await api_post(session, f"/api/worker/job/{job_id}/result",
                                       result, gz=True)
            if status < 500:
                break
        except Exception as e:  # noqa: BLE001
            logger.warning(f"Ergebnis-Upload {job_id} fehlgeschlagen (Versuch {attempt + 1}): {e}")
        await asyncio.sleep(min(5 * (attempt + 1), 30))
    logger.info(f"Job {job_id} beendet: {result['status']}")
    store.pop(job_id, None)


async def run_data_job(session, item: dict):
    job_id, kind = item["job_id"], item["kind"]
    params = item.get("payload") or {}
    job = _mk_job(job_id, kind)
    rlab.JOBS[job_id] = job  # nur für Progress/Cancel-Verwaltung
    summary = {}
    try:
        if kind == "data_download":
            symbols = params.get("symbols") or []
            days = int(params.get("days") or 30)
            done = []
            async with aiohttp.ClientSession() as dl:
                for i, sym in enumerate(symbols):
                    if job.get("cancel"):
                        raise rlab.JobCancelled()
                    job["phase"] = f"Lade {sym} ({days} Tage)"
                    job["progress"] = round(i / max(len(symbols), 1) * 100)
                    await candle_cache.get_candles(dl, sym, days, job=job)
                    candle_cache.persist_symbol(sym)
                    done.append(sym)
            summary = {"downloaded": done, "days": days}
        elif kind == "data_update":
            rows = candle_cache.list_disk_symbols()
            done = []
            async with aiohttp.ClientSession() as dl:
                for i, r in enumerate(rows):
                    if job.get("cancel"):
                        raise rlab.JobCancelled()
                    sym = r.get("symbol")
                    job["phase"] = f"Aktualisiere {sym}"
                    job["progress"] = round(i / max(len(rows), 1) * 100)
                    await candle_cache.get_candles(dl, sym, 7, job=job)
                    candle_cache.persist_symbol(sym)
                    done.append(sym)
            summary = {"updated": done}
        elif kind == "data_delete":
            sym = params.get("symbol")
            candle_cache.remove_symbol(sym)
            summary = {"deleted": sym}
        job["status"] = "done"
    except rlab.JobCancelled:
        job["status"] = "cancelled"
    except Exception as e:  # noqa: BLE001
        job["status"] = "error"
        job["error"] = str(e)[:300]
        logger.exception(f"Daten-Job {job_id} fehlgeschlagen")
    try:
        await api_post(session, f"/api/worker/job/{job_id}/result",
                       {"kind": kind, "status": job["status"],
                        "error": job.get("error"), "summary": summary}, gz=True)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Daten-Job-Ergebnis {job_id} fehlgeschlagen: {e}")
    rlab.JOBS.pop(job_id, None)


async def start_job(session, item: dict):
    kind = item["kind"]
    coro = run_data_job(session, item) if kind.startswith("data_") \
        else run_compute_job(session, item)
    task = asyncio.create_task(coro)
    RUNNING[item["job_id"]] = {"kind": kind, "task": task}
    task.add_done_callback(lambda _t, jid=item["job_id"]: RUNNING.pop(jid, None))


def _find_job(job_id: str):
    for store in (bt.JOBS, opt.JOBS, rlab.JOBS):
        if job_id in store:
            return store[job_id]
    return None


async def progress_loop(session):
    while True:
        for jid in list(RUNNING.keys()):
            job = _find_job(jid)
            if not job:
                continue
            body = {"progress": job.get("progress"), "phase": job.get("phase")}
            if job.get("best") is not None:
                body["best"] = job["best"]
            try:
                _, data = await api_post(session, f"/api/worker/job/{jid}/progress", body)
                if isinstance(data, dict) and data.get("cancel"):
                    job["cancel"] = True
            except Exception:  # noqa: BLE001
                pass  # Verbindung weg -> Job rechnet weiter, Upload nach Reconnect
        await asyncio.sleep(2)


async def main():
    logger.info(f"Worker {WORKER_VERSION} · Server {CFG['server_url']} · "
                f"Daten {CFG['data_dir']}")
    Path(CFG["data_dir"]).mkdir(parents=True, exist_ok=True)
    connected = None
    async with aiohttp.ClientSession() as session:
        asyncio.get_event_loop().create_task(progress_loop(session))
        while True:
            try:
                max_jobs = int(SERVER_SETTINGS.get("max_parallel_jobs") or 1)
                compute_running = sum(1 for v in RUNNING.values()
                                      if not v["kind"].startswith("data_"))
                data_running = sum(1 for v in RUNNING.values()
                                   if v["kind"].startswith("data_"))
                status, data = await api_post(session, "/api/worker/poll", {
                    "worker_id": CFG["worker_id"], "name": CFG["name"],
                    "version": WORKER_VERSION,
                    "resources": _resources(), "gpu": _gpu_info(),
                    "data": _data_info(),
                    "running_jobs": list(RUNNING.keys()),
                    "sim_workers": int(SERVER_SETTINGS.get("cpu_cores") or 0) or os.cpu_count(),
                    "want_compute": compute_running < max_jobs,
                    "want_data": data_running == 0,
                })
                if status == 401:
                    logger.error("Ungültiges Worker-Token – Token auf der Website "
                                 "prüfen (Lokal -> Verwalten -> Token)")
                    await asyncio.sleep(15)
                    continue
                if connected is not True:
                    logger.info("Mit dem Server verbunden ✓")
                    connected = True
                SERVER_SETTINGS.update(data.get("settings") or {})
                for jid in data.get("cancel_ids") or []:
                    job = _find_job(jid)
                    if job:
                        job["cancel"] = True
                job_item = data.get("job")
                if job_item:
                    await start_job(session, job_item)
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as e:
                if connected is not False:
                    logger.warning(f"Keine Verbindung zum Server ({e}) – versuche weiter...")
                    connected = False
            except Exception as e:  # noqa: BLE001
                logger.warning(f"Poll-Fehler: {e}")
            await asyncio.sleep(POLL_SECONDS)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Worker beendet")
