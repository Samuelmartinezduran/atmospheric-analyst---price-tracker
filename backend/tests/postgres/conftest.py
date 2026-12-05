"""Tests contra un Postgres de verdad: bloqueos, concurrencia y migraciones.

SQLite no tiene bloqueos consultivos ni ``FOR UPDATE SKIP LOCKED``, así que lo que
protege contra alertas y comprobaciones duplicadas solo se puede probar aquí. Se
saltan si no hay ``TEST_POSTGRES_URL``; la CI los ejecuta con un Postgres de servicio:

    TEST_POSTGRES_URL=postgresql+psycopg2://usuario:clave@host:5432/tracker_test

La base de datos se vacía entera al empezar: no apuntes nunca a una con datos.
"""

import os
from collections.abc import Callable
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from alembic.config import Config
from app.db.base import Base
from app.db.models import User

PG_URL = os.environ.get("TEST_POSTGRES_URL", "").strip()
BACKEND_DIR = Path(__file__).resolve().parents[2]


def pytest_collection_modifyitems(config, items) -> None:
    if PG_URL:
        return
    skip = pytest.mark.skip(reason="sin TEST_POSTGRES_URL: tests de Postgres desactivados")
    for item in items:
        if "tests/postgres/" in item.nodeid.replace("\\", "/"):
            item.add_marker(skip)


def alembic_config(connection) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.attributes["configure_logger"] = False
    config.attributes["connection"] = connection
    return config


def reset_schema(engine) -> None:
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))


@pytest.fixture(scope="session")
def pg_engine():
    engine = create_engine(PG_URL, pool_pre_ping=True)
    reset_schema(engine)
    # El esquema sale de las migraciones, no de create_all: así también se prueban.
    with engine.begin() as connection:
        command.upgrade(alembic_config(connection), "head")
    yield engine
    engine.dispose()


@pytest.fixture()
def pg_factory(pg_engine) -> Callable[[], Session]:
    tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
    with pg_engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    return sessionmaker(bind=pg_engine, autoflush=False, autocommit=False, class_=Session)


@pytest.fixture()
def pg_session(pg_factory):
    with pg_factory() as session:
        yield session


@pytest.fixture()
def pg_user(pg_session) -> User:
    user = User(email="persona@example.com", password_hash=None, is_email_verified=True, is_active=True)
    pg_session.add(user)
    pg_session.commit()
    return user
