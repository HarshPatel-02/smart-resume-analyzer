import os
from app.core.config import RESULT_DIR
import  json
from fastapi import HTTPException,APIRouter
from app.core.config import UPLOAD_DIR, RESUME_DIR
from  fastapi.responses import FileResponse



router = APIRouter()

@router.get("/api/history")
def get_history():
    history = []

    if not os.path.exists(RESULT_DIR):
        return history

    for file in os.listdir(RESULT_DIR):
        if not file.endswith(".json"):
            continue
        path = os.path.join(RESULT_DIR, file)
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)

            analysis = data.get("analysis") or {}
            score = (
                analysis.get("overall_score")
                or analysis.get("ats_score")
                or data.get("overall_score")
                or data.get("ats_score")
                or 0
            )
            try:
                score = float(score)
            except (TypeError, ValueError):
                score = 0

            history.append({
                "id":               file.replace(".json", ""),
                "filename":         data.get("filename", "Unknown"),
                "stored_filename":  data.get("stored_filename", data.get("filename", "")),
                "date":             data.get("scan_date", ""),
                "score":            round(score, 1),
            })
        except Exception as e:
            # logger.warning(f"Skipping corrupt JSON {file}: {e}")
            continue

    history.sort(reverse=True, key=lambda x: x["id"])
    return history


@router.get("/api/result/{result_id}")
def get_result(result_id: str):
    file_path = os.path.join(
        RESULT_DIR,
        f"{result_id}.json"
    )

    if not os.path.exists(file_path):
        return {"error": "Result not found"}

    with open(file_path, "r", encoding="utf-8") as f:
        return json.load(f)

@router.get("/api/resume/{filename}")
def get_resume(filename: str):
    file_path = os.path.join(
        RESUME_DIR,
        filename
    )
    if not os.path.exists(file_path):
        raise HTTPException(404, detail="Resume file not found")

    return FileResponse(
        file_path,
        media_type="application/pdf"
    )

