from fastapi import APIRouter
from fastapi.responses import HTMLResponse, FileResponse

router = APIRouter()

@router.get("/", response_class=HTMLResponse)
async def home():
    with open("app/templates/index.html", encoding="utf-8") as f:
        return f.read()


@router.get("/results.html", response_class=HTMLResponse)
async def results():
    with open("app/templates/result.html", encoding="utf-8") as f:
        return f.read()


@router.get("/history.html")
def history_page():
    return FileResponse("app/templates/history.html")

@router.get("/job_role.html")
def job_role():
    return FileResponse("app/templates/job_role.html")