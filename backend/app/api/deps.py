from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session

from app.services import Services


def get_services(request: Request) -> Services:
    return request.app.state.services


def get_db(request: Request) -> Iterator[Session]:
    session = request.app.state.services.factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
