"""Removes a Zone ("room" in Campus Intelligence) together with everything that points at it."""
from sqlalchemy.orm import Session

from .. import models
from ..database import Base


def delete_zone_everywhere(db: Session, zone_id: int) -> None:
    """Rows in other tables that reference the zone are deleted when their zone_id is mandatory and
    unlinked (set NULL) when it is optional, so nothing is left pointing at a room that no longer exists."""
    zone = db.get(models.Zone, zone_id)
    if zone is None:
        return
    # Sensors/devices are handled by the ORM cascade below; do the rest generically.
    for table in Base.metadata.sorted_tables:
        if table.name == "zones":
            continue
        for col in table.columns:
            if any(fk.column.table.name == "zones" and fk.column.name == "zone_id" for fk in col.foreign_keys):
                if col.nullable:
                    db.execute(table.update().where(col == zone_id).values({col.name: None}))
                else:
                    db.execute(table.delete().where(col == zone_id))
    db.flush()
    db.expire_all()
    zone = db.get(models.Zone, zone_id)
    if zone is not None:
        db.delete(zone)
