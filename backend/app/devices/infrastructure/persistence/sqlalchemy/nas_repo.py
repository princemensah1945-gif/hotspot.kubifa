"""SQLAlchemy implementation of `NasRepository`.

`nas` is a FreeRADIUS-owned table with no unique constraint on `nasname`
(FreeRADIUS tolerates several entries per client), so this adapter always looks
up before writing and never inserts a duplicate it created itself.
"""

from __future__ import annotations

from sqlalchemy import delete as sql_delete
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.devices.domain.entities.nas_client import NasClient
from app.devices.infrastructure.persistence.sqlalchemy.models import NasModel


class SqlAlchemyNasRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # ----------------------------------------------------------- mutations --
    def upsert(
        self, nas: NasClient, *, previous_address: str | None = None
    ) -> NasClient:
        model: NasModel | None = None

        # Follow an address change instead of leaving an orphan row behind.
        if previous_address and previous_address.strip() != nas.nasname:
            model = self._find_model(previous_address)
            if model is not None:
                model.nasname = nas.nasname

        if model is None:
            model = self._find_model(nas.nasname)

        if model is None:
            model = NasModel(nasname=nas.nasname)
            self._session.add(model)

        model.shortname = nas.shortname
        model.type = nas.type
        model.ports = nas.ports
        model.secret = nas.secret
        model.server = nas.server
        model.community = nas.community
        model.description = nas.description

        self._session.flush()
        return _to_entity(model)

    def delete(self, nasname: str) -> None:
        self._session.execute(
            sql_delete(NasModel).where(NasModel.nasname == nasname.strip())
        )
        self._session.flush()

    # ------------------------------------------------------------ queries ---
    def find(self, nasname: str) -> NasClient | None:
        model = self._find_model(nasname)
        return _to_entity(model) if model is not None else None

    def all(self) -> list[NasClient]:
        rows = (
            self._session.execute(select(NasModel).order_by(NasModel.nasname.asc()))
            .scalars()
            .all()
        )
        return [_to_entity(row) for row in rows]

    # ------------------------------------------------------------ helpers ---
    def _find_model(self, nasname: str) -> NasModel | None:
        return (
            self._session.execute(
                select(NasModel)
                .where(NasModel.nasname == (nasname or "").strip())
                .order_by(NasModel.id.asc())
                .limit(1)
            )
            .scalars()
            .first()
        )


def _to_entity(model: NasModel) -> NasClient:
    return NasClient(
        id=model.id,
        nasname=model.nasname,
        shortname=model.shortname,
        type=model.type or "other",
        ports=model.ports,
        secret=model.secret or "",
        server=model.server,
        community=model.community,
        description=model.description,
    )
