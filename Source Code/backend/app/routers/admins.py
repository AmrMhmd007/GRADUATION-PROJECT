"""Administrator accounts: list, create, delete, and export. Admin e-mails are unique (case-insensitive). Only an
unrestricted admin may create/delete admins; deleting needs the actor's own e-mail + password. The export contains
names, e-mails and status only — passwords are stored as one-way hashes and can never be exported."""
import datetime
import io
import re

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models, security
from ..database import get_db
from ..services import audit_service
from . import users as users_router

router = APIRouter(prefix="/api/admins", tags=["admins"])
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AdminCreate(BaseModel):
    name: str
    email: str
    password: str


class AdminRemove(BaseModel):
    email: str
    password: str


def _row(u, db, me):
    scopes = db.query(models.AdminScope).filter(models.AdminScope.user_id == u.user_id).count()
    return {"user_id": u.user_id, "name": u.name, "email": u.email,
            "created_at": u.created_at.isoformat() if u.created_at else None,
            "must_change_password": bool(u.must_change_password), "status": getattr(u, "status", "active") or "active",
            "restricted": scopes > 0, "scope_count": scopes, "is_you": u.user_id == me.user_id}


@router.get("")
def list_admins(db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    rows = db.query(models.User).filter(models.User.role == "admin").order_by(models.User.name).all()
    return [_row(u, db, admin) for u in rows]


@router.post("", status_code=201)
def create_admin(p: AdminCreate, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    if security.is_scope_restricted(admin, db):
        raise HTTPException(403, "Only an unrestricted admin can create admin accounts")
    name, email = p.name.strip(), p.email.strip().lower()
    if not name:
        raise HTTPException(400, "Name is required")
    if not _EMAIL.match(email):
        raise HTTPException(400, "Enter a valid e-mail address")
    if len(p.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    if db.query(models.User).filter(func.lower(models.User.email) == email).first():
        raise HTTPException(409, f"An account with the e-mail '{email}' already exists — every admin needs a different e-mail")
    u = models.User(name=name, email=email, role="admin", password_hash=security.hash_password(p.password))
    db.add(u)
    db.commit()
    db.refresh(u)
    audit_service.log(db, actor=admin, action="create", resource_type="admin", resource_id=u.user_id,
                      resource_label=f"{u.name} ({u.email})", description="admin account created")
    return _row(u, db, admin)


@router.post("/{user_id}/remove", status_code=204)
def remove_admin(user_id: int, p: AdminRemove, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    target = db.get(models.User, user_id)
    if not target or target.role != "admin":
        raise HTTPException(404, "Admin not found")
    security.require_reauth(db, admin, p.email, p.password)
    users_router.delete_user(user_id, db, admin)  # keeps every existing guard (self, last admin, restricted, overrides)


@router.get("/export")
def export_admins(db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Admins"
    ws.append(["Name", "E-mail", "Scope", "Created", "Must change password"])
    for c in ws[1]:
        c.font = Font(bold=True)
    for u in db.query(models.User).filter(models.User.role == "admin").order_by(models.User.name).all():
        r = _row(u, db, admin)
        ws.append([u.name, u.email, f"Restricted ({r['scope_count']})" if r["restricted"] else "Full access",
                   u.created_at.strftime("%Y-%m-%d %H:%M") if u.created_at else "", "yes" if r["must_change_password"] else "no"])
    for col, w in zip("ABCDE", (28, 34, 18, 18, 22)):
        ws.column_dimensions[col].width = w
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    audit_service.log(db, actor=admin, action="export", resource_type="admin", resource_label="admin list",
                      description="downloaded the admin list (no passwords)")
    name = f"admins-{datetime.date.today().isoformat()}.xlsx"
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})
