from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import event, text
from sqlmodel import SQLModel, Field, Session, create_engine, select
from .config import settings

PRIORITY_RANK = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
# Simulada NÃO é concluída: não destrava a próxima etapa da cadeia nem pode ser enviada ao Claude.
DONE_STATUSES = {"completed"}
FINISHED_STATUSES = {"completed", "completed_simulated"}


class Mission(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    objective: str
    risk: str = "low"
    priority: str = "normal"
    status: str = "queued"
    squad_id: str = "agents"
    depends_on_id: Optional[int] = None
    approved: bool = False
    reviewer_squad_id: Optional[str] = None
    review_status: Optional[str] = None
    review_notes: Optional[str] = None
    attempts: int = 0
    provider: Optional[str] = None
    ollama_model: Optional[str] = None
    target_executor: Optional[str] = Field(default="master_ai")
    mode: Optional[str] = None
    error: Optional[str] = None
    result: Optional[str] = None
    deliverable_path: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class MissionStep(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    mission_id: int
    role: str
    title: str
    status: str = "completed"
    output: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AuditEvent(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    mission_id: Optional[int] = None
    event_type: str
    detail: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=connect_args)


def _enable_sqlite_wal(dbapi_conn, _conn_record):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL;")
    cur.execute("PRAGMA busy_timeout=5000;")
    cur.execute("PRAGMA synchronous=NORMAL;")
    cur.close()


if settings.database_url.startswith("sqlite"):
    event.listen(engine, "connect", _enable_sqlite_wal)


def _migrate_sqlite_mission_columns():
    if not settings.database_url.startswith("sqlite"):
        return
    expected = {
        "priority": "TEXT NOT NULL DEFAULT 'normal'",
        "depends_on_id": "INTEGER",
        "approved": "BOOLEAN NOT NULL DEFAULT 0",
        "reviewer_squad_id": "TEXT",
        "review_status": "TEXT",
        "review_notes": "TEXT",
        "attempts": "INTEGER NOT NULL DEFAULT 0",
        "provider": "TEXT",
        "ollama_model": "TEXT",
        "target_executor": "TEXT DEFAULT 'master_ai'",
        "mode": "TEXT",
        "error": "TEXT",
        "deliverable_path": "TEXT",
    }
    with engine.begin() as conn:
        rows = conn.execute(text("PRAGMA table_info(mission)")).fetchall()
        existing = {row[1] for row in rows}
        for col, col_def in expected.items():
            if col not in existing:
                conn.execute(text(f"ALTER TABLE mission ADD COLUMN {col} {col_def}"))


def init_db():
    from . import memory as _memory  # noqa: F401
    from . import learning_engine as _learning  # noqa: F401
    from . import claude_sync as _claude_sync  # noqa: F401
    SQLModel.metadata.create_all(engine)
    _migrate_sqlite_mission_columns()
    _memory.init_memory_fts(engine)


def get_session():
    with Session(engine) as session:
        yield session


def record_event(session: Session, event_type: str, detail: str, mission_id: Optional[int] = None):
    session.add(AuditEvent(mission_id=mission_id, event_type=event_type, detail=detail))
    session.commit()


def record_step(session: Session, mission_id: int, role: str, title: str, output: str, status: str = "completed"):
    step = MissionStep(mission_id=mission_id, role=role, title=title, status=status, output=output)
    session.add(step)
    session.commit()
    session.refresh(step)
    return step


def get_mission(session: Session, mission_id: int) -> Optional[Mission]:
    return session.get(Mission, mission_id)


def list_missions(session: Session):
    return session.exec(select(Mission).order_by(Mission.id.desc())).all()


def list_mission_steps(session: Session, mission_id: int):
    return session.exec(select(MissionStep).where(MissionStep.mission_id == mission_id).order_by(MissionStep.id.asc())).all()


def recover_interrupted_missions() -> int:
    with Session(engine) as session:
        running = session.exec(select(Mission).where(Mission.status == "running")).all()
        now = datetime.now(timezone.utc)
        for m in running:
            m.status = "queued"
            m.updated_at = now
            session.add(m)
            session.add(AuditEvent(mission_id=m.id, event_type="mission_recovered", detail="Retomada automática após reinício."))
        if running:
            session.commit()
        return len(running)


def get_next_eligible_mission(session: Session) -> Optional[Mission]:
    queued = session.exec(select(Mission).where(Mission.status == "queued").order_by(Mission.id.asc())).all()
    if not queued:
        return None
    ordered = sorted(queued, key=lambda m: (PRIORITY_RANK.get(m.priority, 2), m.id or 0))
    for m in ordered:
        if m.depends_on_id is None:
            return m
        parent = session.get(Mission, m.depends_on_id)
        if parent and parent.status in DONE_STATUSES:
            return m
    return None


def list_pending_claude_handoffs(session: Session) -> list[dict]:
    """Missões enviadas ao Claude (handoff salvo) que o Claude ainda não concluiu."""
    from . import antigravity_bridge

    handoffs_dir = antigravity_bridge.DELIVERABLES_DIR / "handoffs"
    rows = session.exec(
        select(Mission).where(Mission.target_executor == "claude").order_by(Mission.updated_at.desc())
    ).all()
    out: list[dict] = []
    for m in rows:
        if m.mode == "claude":
            continue
        f = handoffs_dir / f"handoff_mission_{m.id}_claude.md"
        if not f.exists():
            continue
        out.append(
            {
                "mission_id": m.id,
                "objective": m.objective[:300],
                "squad_id": m.squad_id,
                "status": m.status,
                "handoff_file": f"deliverables/handoffs/{f.name}",
                "updated_at": m.updated_at.isoformat() if m.updated_at else None,
            }
        )
    return out
