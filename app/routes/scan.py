from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from datetime import datetime
import os
import json

from src.resume_parser import ResumeParser
from app.core.grammar import check_grammar
from src.link_extractor import extract_all_links, categorize_links
from app.core.config import UPLOAD_DIR, RESUME_DIR, RESULT_DIR

router = APIRouter()
parser = ResumeParser()


@router.post("/scan-resume")
async def scan_resume(
    file: UploadFile = File(...),
    job_description: str = Form(...),
):
    if not file.filename.lower().endswith((".pdf", ".docx")):
        raise HTTPException(400, detail="Only PDF and DOCX supported")

    content = await file.read()
    if not content:
        raise HTTPException(422, detail="Uploaded file is empty.")

    timestamp       = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_name       = file.filename.replace(" ", "_")
    stored_filename = f"{timestamp}_{safe_name}"

    resume_path = os.path.join(RESUME_DIR, stored_filename)
    file_path   = os.path.join(UPLOAD_DIR, stored_filename)

    # Save resume copy for history, and working copy for parsing
    for path in (resume_path, file_path):
        with open(path, "wb") as fp:
            fp.write(content)

    try:
        result = parser.parse(file_path, job_description)

        # ── Grammar check — single function call, no inline logic ──
        result["grammar_errors"] = check_grammar(result.get("raw_text", ""))

        # ── Link extraction ──
        try:
            links = extract_all_links(file_path)
            result["links"]             = links
            result["links_categorized"] = categorize_links(links)
        except Exception as exc:
            print(f"[Scan] Link extraction failed: {exc}")
            result["links"]             = []
            result["links_categorized"] = {}

        # ── Save result to history (strip raw_text to keep file small) ──
        result_data = {
            "status":          "success",
            "filename":        file.filename,
            "stored_filename": stored_filename,
            "scan_date":       datetime.now().strftime("%d-%m-%Y %H:%M:%S"),
            "mode":            "classic",
            "analysis":        {k: v for k, v in result.items() if k != "raw_text"},
            "github_result":   None,
        }

        json_path = os.path.join(RESULT_DIR, f"{timestamp}.json")
        try:
            with open(json_path, "w", encoding="utf-8") as fp:
                json.dump(result_data, fp, indent=4, ensure_ascii=False, default=str)
        except Exception as save_err:
            print(f"[Scan] Failed to save result JSON: {save_err}")

        return {
            "status":          "success",
            "filename":        file.filename,
            "stored_filename": stored_filename,
            "mode":            "classic",
            "analysis":        result,
        }

    finally:
        # Remove working copy only — keep the resume copy in RESUME_DIR
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except Exception:
                pass