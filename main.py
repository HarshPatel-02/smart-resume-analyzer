from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.routes.scan import router as scan_router
from app.routes.ai_scan import router as ai_router
from app.routes.history import router as history_router
from app.routes.pages import router as pages_router
from app.routes.job_roles import router as job_roles_router


from app.core.config import UPLOAD_DIR

app = FastAPI(title="ATS Resume Scanner")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount(
    "/uploads",
    StaticFiles(directory=UPLOAD_DIR),
    name="uploads"
)

app.mount(
    "/static",
    StaticFiles(directory="app/static"),
    name="static"
)

app.include_router(pages_router)
app.include_router(scan_router)
app.include_router(ai_router)
app.include_router(history_router)
app.include_router(job_roles_router)

