import asyncio
from datetime import datetime, timezone
from typing import Optional
from sqlmodel import Session
from .config import settings
import app.db as db_module
from .db import get_next_eligible_mission, record_event
from .squads import get_squad
from .orchestrator import execute_mission_record
from .resources import can_run_llm_safely


class AutonomyWorker:
    def __init__(self):
        self.running: bool = False
        self._task: Optional[asyncio.Task] = None
        self.interval_seconds: int = settings.worker_interval_seconds
        self.ticks_count: int = 0
        self.consecutive_errors: int = 0
        self.max_consecutive_errors: int = 3
        self.last_tick_at: Optional[str] = None
        self.last_action: str = "idle"

    def status(self) -> dict:
        return {
            "running": self.running,
            "interval_seconds": self.interval_seconds,
            "ticks_count": self.ticks_count,
            "consecutive_errors": self.consecutive_errors,
            "last_tick_at": self.last_tick_at,
            "last_action": self.last_action,
        }

    async def run_once(self) -> dict:
        self.ticks_count += 1
        self.last_tick_at = datetime.now(timezone.utc).isoformat()

        ok, reason, snap = can_run_llm_safely()
        if not ok:
            self.last_action = f"paused_resources: {reason}"
            with Session(db_module.engine) as session:
                record_event(session, "worker_paused_resources", reason)
            return {"processed": False, "reason": reason, "resources": snap}

        try:
            with Session(db_module.engine) as session:
                mission = get_next_eligible_mission(session)
                if not mission:
                    self.last_action = "queue_empty"
                    self.consecutive_errors = 0
                    return {"processed": False, "reason": "Nenhuma missão elegível na fila.", "resources": snap}

                squad = get_squad(mission.squad_id)
                if not squad:
                    self.last_action = f"invalid_squad: {mission.squad_id}"
                    return {"processed": False, "reason": f"Squad inválido: {mission.squad_id}", "resources": snap}

                outcome = await execute_mission_record(session, mission, squad)
                self.consecutive_errors = 0
                self.last_action = f"executed mission #{mission.id}: {outcome.get('status')}"
                return {
                    "processed": True,
                    "mission_id": mission.id,
                    "status": outcome.get("status"),
                    "mode": outcome.get("mode"),
                    "resources": snap,
                }
        except Exception as exc:
            self.consecutive_errors += 1
            self.last_action = f"error: {exc}"
            if self.consecutive_errors >= self.max_consecutive_errors:
                self.running = False
                self.last_action = f"circuit_breaker_open: {exc}"
            return {"processed": False, "error": str(exc), "resources": snap}

    async def _loop(self):
        while self.running:
            await self.run_once()
            if not self.running:
                break
            await asyncio.sleep(max(1, self.interval_seconds))

    def start(self, interval_seconds: Optional[int] = None) -> dict:
        if interval_seconds is not None:
            self.interval_seconds = max(5, min(interval_seconds, 3600))
        if self.running and self._task and not self._task.done():
            return self.status()
        self.running = True
        self.consecutive_errors = 0
        self._task = asyncio.create_task(self._loop())
        return self.status()

    async def stop(self) -> dict:
        self.running = False
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        return self.status()


worker = AutonomyWorker()
