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
