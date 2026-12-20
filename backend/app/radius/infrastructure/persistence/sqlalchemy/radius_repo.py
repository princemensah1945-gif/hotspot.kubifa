"""SQLAlchemy adapter for the RADIUS repository port."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.radius.domain.entities.radius_config import RadiusConfig
from app.radius.domain.exceptions import RadiusConfigNotFound
from app.radius.infrastructure.persistence.sqlalchemy.models import RadiusConfigModel


class SqlAlchemyRadiusRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list(self) -> list[RadiusConfig]:
        rows = self._session.execute(
            select(RadiusConfigModel).order_by(
                RadiusConfigModel.is_default.desc(), RadiusConfigModel.name.asc()
            )
        ).scalars()
        return [_to_entity(row) for row in rows]

    def get(self, config_id: int) -> RadiusConfig | None:
        row = self._session.get(RadiusConfigModel, config_id)
        return None if row is None else _to_entity(row)

    def get_by_name(self, name: str) -> RadiusConfig | None:
        row = self._session.execute(
            select(RadiusConfigModel).where(RadiusConfigModel.name == name)
        ).scalar_one_or_none()
        return None if row is None else _to_entity(row)

    def exists(self, *, name: str, excluding_id: int | None = None) -> bool:
        statement = (
            select(func.count())
            .select_from(RadiusConfigModel)
            .where(RadiusConfigModel.name == name)
        )
        if excluding_id is not None:
            statement = statement.where(RadiusConfigModel.id != excluding_id)
        return bool(self._session.execute(statement).scalar_one())

    def save(self, config: RadiusConfig) -> RadiusConfig:
        if config.id is None:
            row = RadiusConfigModel(
                name=config.name,
                server_ip=config.server_ip,
                secret=config.secret,
                auth_port=config.auth_port,
                acct_port=config.acct_port,
                is_default=config.is_default,
                status=config.status,
                last_checked=config.last_checked,
            )
            self._session.add(row)
            self._session.flush()
            return _to_entity(row)

        row = self._session.get(RadiusConfigModel, config.id)
        if row is None:
            raise RadiusConfigNotFound()
        row.name = config.name
        row.server_ip = config.server_ip
        row.secret = config.secret
        row.auth_port = config.auth_port
        row.acct_port = config.acct_port
        row.status = config.status
        row.last_checked = config.last_checked
        self._session.flush()
        return _to_entity(row)

    def delete(self, config_id: int) -> None:
        row = self._session.get(RadiusConfigModel, config_id)
        if row is None:
            raise RadiusConfigNotFound()
        self._session.delete(row)
        self._session.flush()


def _to_entity(row: RadiusConfigModel) -> RadiusConfig:
    return RadiusConfig(
        id=row.id,
        name=row.name,
        server_ip=row.server_ip,
        secret=row.secret,
        auth_port=row.auth_port,
        acct_port=row.acct_port,
        is_default=row.is_default,
        status=row.status,
        last_checked=row.last_checked,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
