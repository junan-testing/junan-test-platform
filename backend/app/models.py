import os
from datetime import datetime, timezone
from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./platform.db")
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {})
SessionLocal = sessionmaker(bind=engine, autoflush=False)

class Base(DeclarativeBase):
    pass

def now():
    return datetime.now(timezone.utc)

class Project(Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    sheet_order: Mapped[list] = mapped_column(JSON, default=list)
    extra_sheets: Mapped[list] = mapped_column(JSON, default=list)

class ApiCase(Base):
    __tablename__ = "api_cases"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    case_uid: Mapped[str] = mapped_column(String(120), index=True)
    sheet: Mapped[str] = mapped_column(String(120), default="Sheet1")
    row_order: Mapped[int] = mapped_column(Integer, default=0)
    fields: Mapped[dict] = mapped_column(JSON, default=dict)   # structured current values
    raw: Mapped[dict] = mapped_column(JSON, default=dict)      # raw cells {field:{t,v}} + header row
    edited: Mapped[list] = mapped_column(JSON, default=list)   # fields edited in platform

class UiCase(Base):
    __tablename__ = "ui_cases"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    case_uid: Mapped[str] = mapped_column(String(120), index=True)
    sheet: Mapped[str] = mapped_column(String(120))
    row_order: Mapped[int] = mapped_column(Integer, default=0)
    fields: Mapped[dict] = mapped_column(JSON, default=dict)
    raw: Mapped[dict] = mapped_column(JSON, default=dict)
    edited: Mapped[list] = mapped_column(JSON, default=list)
    steps: Mapped[list["UiStep"]] = relationship(back_populates="case", cascade="all, delete-orphan", order_by="UiStep.row_order")

class UiStep(Base):
    __tablename__ = "ui_steps"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("ui_cases.id"))
    row_order: Mapped[int] = mapped_column(Integer, default=0)
    fields: Mapped[dict] = mapped_column(JSON, default=dict)
    raw: Mapped[dict] = mapped_column(JSON, default=dict)
    edited: Mapped[list] = mapped_column(JSON, default=list)
    case: Mapped[UiCase] = relationship(back_populates="steps")

class Environment(Base):
    __tablename__ = "environments"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    base_url: Mapped[str] = mapped_column(String(300), default="")
    mock_url: Mapped[str] = mapped_column(String(300), default="")
    db_host: Mapped[str] = mapped_column(String(200), default="")
    db_port: Mapped[int] = mapped_column(Integer, default=3306)
    db_name: Mapped[str] = mapped_column(String(120), default="")
    db_user: Mapped[str] = mapped_column(String(120), default="")
    db_password: Mapped[str] = mapped_column(String(200), default="")

class Run(Base):
    __tablename__ = "runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), default="api")
    env_name: Mapped[str] = mapped_column(String(60), default="test")
    status: Mapped[str] = mapped_column(String(20), default="running")
    total: Mapped[int] = mapped_column(Integer, default=0)
    passed: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    skipped: Mapped[int] = mapped_column(Integer, default=0)
    log: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    results: Mapped[list["RunResult"]] = relationship(back_populates="run", cascade="all, delete-orphan")

class RunResult(Base):
    __tablename__ = "run_results"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    case_uid: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[str] = mapped_column(String(20))
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    detail: Mapped[str] = mapped_column(Text, default="")
    run: Mapped[Run] = relationship(back_populates="results")

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def init_db():
    Base.metadata.create_all(engine)
