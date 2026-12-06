"""List rooms (zones) or remove some by id, including everything attached to them.

  python scripts/remove_zones.py            # list zones: id, name, linked door
  python scripts/remove_zones.py 1 2 3      # remove zones 1, 2, 3 (asks for confirmation)
Run from the backend folder with the backend venv. Stop nothing: it works on the live database file.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import models  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.services.zone_cleanup import delete_zone_everywhere  # noqa: E402

db = SessionLocal()
zones = {z.zone_id: z for z in db.query(models.Zone).order_by(models.Zone.zone_id).all()}
ids = [int(a) for a in sys.argv[1:]]
if not ids:
    for z in zones.values():
        door = db.get(models.Door, z.door_id) if z.door_id else None
        print(f"{z.zone_id:>4}  {z.name:<30} door={door.code if door else '-'}")
    sys.exit(0)
bad = [i for i in ids if i not in zones]
if bad:
    sys.exit(f"No such zone id(s): {bad}")
print("Will remove:", ", ".join(f"{i} ({zones[i].name})" for i in ids))
if input("Type yes to continue: ").strip().lower() != "yes":
    sys.exit("Cancelled")
for i in ids:
    delete_zone_everywhere(db, i)
db.commit()
print("Done.")
