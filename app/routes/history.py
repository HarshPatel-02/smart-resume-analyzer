import os
from app.core.config import RESULT_DIR
import  json
from fastapi import HTTPException,APIRouter
from app.core.config import RESUME_DIR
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


@router.delete("/api/history/{result_id}")
def delete_history(result_id: str):
    try:
        json_file_path = os.path.join(RESULT_DIR, f"{result_id}.json")

        if not os.path.exists(json_file_path):
            print(f"DEBUG: File not found: {json_file_path}")
            raise HTTPException(status_code=404, detail="Result not found")

        # Read data to get stored_filename
        with open(json_file_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        # Delete PDF file
        stored_filename = data.get("stored_filename") or data.get("filename")
        if stored_filename:
            pdf_path = os.path.join(RESUME_DIR, stored_filename)
            if os.path.exists(pdf_path):
                os.remove(pdf_path)
               
        # Delete JSON file
        os.remove(json_file_path)
        return {
            "success": True,
            "message": "Result and resume file deleted successfully"
        }

    except HTTPException as e:
        raise e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to delete: {str(e)}")
    
    
@router.delete("/api/history")
def clear_all_history():
    try:
        if not os.path.exists(RESULT_DIR):
            return {"success": True, "message": "No results found"}

        deleted_count = 0

        for file in os.listdir(RESULT_DIR):
            if not file.endswith(".json"):
                continue

            json_path = os.path.join(RESULT_DIR, file)
            
            # Try to delete associated PDF
            try:
                with open(json_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                
                stored_filename = data.get("stored_filename") or data.get("filename")
                if stored_filename:
                    pdf_path = os.path.join(RESUME_DIR, stored_filename)
                    if os.path.exists(pdf_path):
                        os.remove(pdf_path)
            except:
                pass  # Skip if JSON is corrupted

            # Delete JSON file
            if os.path.exists(json_path):
                os.remove(json_path)
                deleted_count += 1

        return {
            "success": True,
            "message": f"Successfully deleted {deleted_count} results"
        }

    except Exception as e:
        print(f"Clear All Error: {e}")   # For debugging
        raise HTTPException(status_code=500, detail=f"Failed to clear all history: {str(e)}")