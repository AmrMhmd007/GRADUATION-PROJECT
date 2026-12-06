import datetime
from app import models


def test_delete_door_with_history(client, admin_token, db_session):
    d = models.Door(code="DDH1", name="R", building="B", fail_mode="secure", online=True, locked=True)
    db_session.add(d); db_session.commit(); db_session.refresh(d)
    db_session.add(models.AccessEvent(door_id=d.door_id, result="granted", method="rfid"))
    db_session.add(models.AccessWindow(door_id=d.door_id, user_id=1, recurring=True, day_of_week=0,
                                       start_time=datetime.time(9), end_time=datetime.time(10)))
    db_session.commit()
    r = client.delete(f"/api/doors/{d.door_id}", headers={"Authorization": f"Bearer {admin_token}"})
    assert r.status_code == 204, r.text
    assert db_session.query(models.Door).filter_by(code="DDH1").count() == 0


def test_delete_door_removes_its_room_and_readings(client, admin_token, db_session):
    d = models.Door(code="DDH2", name="R2", building="B", fail_mode="secure", online=True, locked=True)
    db_session.add(d); db_session.commit(); db_session.refresh(d)
    z = models.Zone(name="Room DDH2", zone_type="CLASSROOM", door_id=d.door_id)
    db_session.add(z); db_session.commit(); db_session.refresh(z)
    zid = z.zone_id
    r = client.delete(f"/api/doors/{d.door_id}", headers={"Authorization": f"Bearer {admin_token}"})
    assert r.status_code == 204, r.text
    db_session.expire_all()
    assert db_session.get(models.Zone, zid) is None


def test_zone_cleanup_helper(db_session):
    from app.services.zone_cleanup import delete_zone_everywhere
    z = models.Zone(name="Orphan", zone_type="CLASSROOM")
    db_session.add(z); db_session.commit(); zid = z.zone_id
    delete_zone_everywhere(db_session, zid); db_session.commit()
    assert db_session.get(models.Zone, zid) is None
