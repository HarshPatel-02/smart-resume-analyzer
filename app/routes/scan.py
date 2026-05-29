from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from datetime import datetime
import os
import json
from src.resume_parser import ResumeParser
from app.core.config import nlp, tool
from  src.link_extractor import  extract_all_links,categorize_links


from app.core.config import UPLOAD_DIR, RESUME_DIR,RESULT_DIR

router = APIRouter()
parser = ResumeParser()


@router.post("/scan-resume")
async def scan_resume(
    file: UploadFile = File(...),
    job_description: str = Form(...)
):
    
    if not file.filename.lower().endswith(('.pdf', '.docx')):
        raise HTTPException(400, detail="Only PDF and DOCX supported")

    # Read once, give it a timestamped name (same pattern as AI scan)
    content = await file.read()
    if not content:
        raise HTTPException(422, detail="Uploaded file is empty.")

    timestamp       = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_name       = file.filename.replace(" ", "_")
    stored_filename = f"{timestamp}_{safe_name}"

    # Save resume copy for history preview
    resume_path = os.path.join(RESUME_DIR, stored_filename)
    with open(resume_path, "wb") as resume_fp:
        resume_fp.write(content)

    # Save working copy for parsing
    file_path = os.path.join(UPLOAD_DIR, stored_filename)
    with open(file_path, "wb") as upload_fp:
        upload_fp.write(content)

    try:
        result = parser.parse(file_path, job_description)

        # ── Grammar check ──
        raw_text = result.get("raw_text", "")
        doc      = nlp(raw_text)
        entities = {ent.text.lower() for ent in doc.ents}
        grammar_errors = []

        for match in tool.check(raw_text):
            message = match.message.lower()
            if any(w in message for w in [
                "whitespace", "punctuation", "quotation",
                "typographical", "typo", "comma", "hyphen"
            ]):
                continue
            wrong = raw_text[match.offset: match.offset + match.error_length].strip()
            if not any(c.isalpha() for c in wrong): continue
            if wrong.isupper():                      continue
            if wrong[0].isupper():                   continue
            if len(wrong) <= 2:                      continue
            if wrong.lower() in entities:            continue
            if not wrong.strip():                    continue

            etype = {
                "misspelling":   "spelling",
                "typographical": "typo",
                "grammar":       "grammar",
                "style":         "style",
            }.get(match.rule_issue_type, "grammar")

            grammar_errors.append({
                "incorrect":   wrong,
                "message":     match.message,
                "suggestions": match.replacements[:3],
                "type":        etype,
            })

        result["grammar_errors"] = grammar_errors

        # ── Link extraction ──
        try:
            links = extract_all_links(file_path)
            result["links"]             = links
            result["links_categorized"] = categorize_links(links)
        except Exception as e:
            # logger.warning(f"Link extraction failed: {e}")
            result["links"]             = []
            result["links_categorized"] = {}

        # ── Save JSON to history (strip raw_text to keep file small) ──
        result_to_save = {key: value for key, value in result.items() if key != "raw_text"}
        result_data = {
            "status":          "success",
            "filename":        file.filename,
            "stored_filename": stored_filename,
            "scan_date":       datetime.now().strftime("%d-%m-%Y %H:%M:%S"),
            "mode":            "classic",
            "analysis":        result_to_save,
            "github_result":   None,
        }
        json_path = os.path.join(RESULT_DIR, f"{timestamp}.json")
        try:
            with open(json_path, "w", encoding="utf-8") as json_fp:
                json.dump(result_data, json_fp, indent=4, ensure_ascii=False, default=str)
            
        except Exception as save_err:
            print(f"FAILED TO SAVE JSON: {save_err}")

        return {
            "status":          "success",
            "filename":        file.filename,
            "stored_filename": stored_filename,
            "mode":            "classic",
            "analysis":        result,
        }

    finally:
        # Clean up working copy only (keep the resume in RESUME_DIR)
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except:
                pass