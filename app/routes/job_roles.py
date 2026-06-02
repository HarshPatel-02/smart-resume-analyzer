"""
app/routes/job_roles.py
Roles are stored in  stored_results/job_roles.json
"""
import os, json
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.core.config import JOB_ROLES_FILE

router = APIRouter()

def _load():
    if not os.path.exists(JOB_ROLES_FILE):
        return []
    try:
        with open(JOB_ROLES_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []

def _save(roles):
    os.makedirs(os.path.dirname(JOB_ROLES_FILE), exist_ok=True)
    with open(JOB_ROLES_FILE, "w", encoding="utf-8") as f:
        json.dump(roles, f, indent=4, ensure_ascii=False)

class JobRoleIn(BaseModel):
    name: str
    description: str = ""

@router.get("/api/job-roles")
def list_job_roles():
    return _load()

@router.post("/api/job-roles", status_code=201)
def create_job_role(body: JobRoleIn):
    roles = _load()
    if any(r["name"].lower() == body.name.strip().lower() for r in roles):
        raise HTTPException(409, detail="Job role already exists.")
    roles.append({"name": body.name.strip(), "description": body.description.strip()})
    _save(roles)
    return {"message": "Saved", "name": body.name.strip()}

@router.put("/api/job-roles/{name}")
def update_job_role(name: str, body: JobRoleIn):
    roles = _load()
    for r in roles:
        if r["name"].lower() == name.lower():
            r["description"] = body.description.strip()
            r["name"] = body.name.strip()
            _save(roles)
            return {"message": "Updated"}
    raise HTTPException(404, detail="Role not found.")

@router.delete("/api/job-roles/{name}")
def delete_job_role(name: str):
    roles = _load()
    new_roles = [r for r in roles if r["name"].lower() != name.lower()]
    if len(new_roles) == len(roles):
        raise HTTPException(404, detail="Role not found.")
    _save(new_roles)
    return {"message": "Deleted"}