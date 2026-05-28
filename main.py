import logging
import traceback
import os
import json
from datetime import datetime
import glob

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import HTMLResponse,FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import spacy
import language_tool_python
from src.resume_parser import ResumeParser
from src.openrouter import ai_scan_resume
from src.link_extractor import extract_all_links, categorize_links

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
# GitHub analyzer — optional, won't crash if missing
try:
    from src.github_analyzer import analyze_github_from_resume, extract_github_links
    GITHUB_AVAILABLE = True
except ImportError:
    GITHUB_AVAILABLE = False
    logger.warning("github_analyzer not found — GitHub analysis disabled")

app = FastAPI(title="ATS Resume Scanner")

nlp  = spacy.load("en_core_web_sm")
tool = language_tool_python.LanguageTool('en-US')
BASE_DIR = os.getcwd()

STORE_DIR  = os.path.join(BASE_DIR, "stored_results")
RESUME_DIR = os.path.join(STORE_DIR, "resumes")
RESULT_DIR = os.path.join(STORE_DIR, "results")

os.makedirs(RESUME_DIR, exist_ok=True)
os.makedirs(RESULT_DIR, exist_ok=True)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Use absolute path for uploads too — keeps everything anchored to BASE_DIR
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")
app.mount("/static", StaticFiles(directory="app/static"),name="static")

parser = ResumeParser()


# ─────────────────────── HTML PAGES ───────────────────────

@app.get("/", response_class=HTMLResponse)
async def serve_index():
    with open("app/templates/index.html", encoding="utf-8") as f:
        return f.read()

@app.get("/results.html", response_class=HTMLResponse)
async def serve_results():
    with open("app/templates/result.html", encoding="utf-8") as f:
        return f.read()


# ─────────────────────── CLASSIC SCAN ───────────────────────

@app.post("/scan-resume")
async def scan_resume(
    file:            UploadFile = File(...),
    job_description: str        = Form(...)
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
            logger.warning(f"Link extraction failed: {e}")
            result["links"]             = []
            result["links_categorized"] = {}

        # ── Save JSON to history (strip raw_text to keep file small) ──
        result_to_save = {k: v for k, v in result.items() if k != "raw_text"}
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


# ─────────────────────── AI SCAN ───────────────────────
@app.post("/ai-scan-resume")
async def ai_scan_resume_endpoint(
    file:            UploadFile = File(...),
    job_description: str        = Form(""),
    model:           str        = Form("claude-sonnet"),
    analyze_github:  str        = Form("false"),
):
    file_path = None  # initialised here so finally block is safe
    if not file.filename.lower().endswith(('.pdf', '.docx')):
        raise HTTPException(400, detail="Only PDF and DOCX supported")

    # Read file content ONCE at the very top
    content = await file.read()
    if not content:
        raise HTTPException(422, detail="Uploaded file is empty.")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_name = file.filename.replace(" ", "_")
    stored_filename = f"{timestamp}_{safe_name}"

    # Save to RESUME_DIR for history preview
    resume_path = os.path.join(RESUME_DIR, stored_filename)
    with open(resume_path, "wb") as resume_fp:
        resume_fp.write(content)
   

    # Save to UPLOAD_DIR for processing
    file_path = os.path.join(UPLOAD_DIR, stored_filename)
    with open(file_path, "wb") as upload_fp:
        upload_fp.write(content)
   
    try:
        # ── Extract text ──
        from src.resume_parser import extract_text_from_pdf, extract_text_from_docx
        if file_path.endswith(".pdf"):
            raw_text = extract_text_from_pdf(file_path)
        else:
            raw_text = extract_text_from_docx(file_path)

     

        if not raw_text.strip():
            raise HTTPException(422, detail="Could not extract text from file.")

        # ── AI resume scan ──
       
        ai_result = await ai_scan_resume(
            resume_text=raw_text,
            job_description=job_description or None,
            model_key=model,
        )
      
        ai_result["raw_text"] = raw_text

        # ── Link extraction ──
        links = []
        try:
            links = extract_all_links(file_path)
            ai_result["links"]             = links
            ai_result["links_categorized"] = categorize_links(links)
         
        except Exception as e:
            logger.warning(f"Link extraction failed: {e}")
            ai_result["links"]             = []
            ai_result["links_categorized"] = {}

        # ── Enrich text with hidden GitHub URLs ──
        categorized = categorize_links(links)
        hidden_github_urls = [l["url"] for l in categorized.get("github", [])]
        enriched_text = raw_text

        if hidden_github_urls:
            enriched_text += "\n\nGitHub Links Found:\n" + "\n".join(hidden_github_urls)
            
            for url in hidden_github_urls:
                print(f"   → {url}")
        else:
            print("🔗 No hidden GitHub URLs found")

        # ── GitHub analysis ──
        github_result = None

        if not GITHUB_AVAILABLE:
            
            github_result = {"github_found": False, "github_score": 0,
                             "error": "GitHub analyzer module not available"}
        else:
            try:
                github_result = await analyze_github_from_resume(
                    resume_text=enriched_text,
                    job_description=job_description or "",
                    model_key=model
                )

                # Blend scores
                if github_result.get("github_found") and github_result.get("github_score", 0) > 0:
                    original_score = ai_result.get("overall_score", 0)
                    gh_score       = github_result.get("github_score", 0)
                    blended        = round(original_score * 0.80 + gh_score * 0.20, 1)

                    ai_result["original_score"]       = original_score
                    ai_result["overall_score"]        = blended
                    ai_result["github_score_blended"] = True

            except Exception as e:
            
                traceback.print_exc()
                github_result = {"github_found": False, "github_score": 0, "error": str(e)}

             # ── Save JSON — unconditional, mode:'ai' included ──
        def _save_result(ai_res, gh_res):
            try:
                to_save = {k: v for k, v in ai_res.items() if k != "raw_text"}
                data = {
                    "status":          "success",
                    "mode":            "ai",
                    "filename":        file.filename,
                    "stored_filename": stored_filename,
                    "scan_date":       datetime.now().strftime("%d-%m-%Y %H:%M:%S"),
                    "analysis":        to_save,
                    "github_result":   gh_res,
                }
                jpath = os.path.join(RESULT_DIR, f"{timestamp}.json")
                with open(jpath, "w", encoding="utf-8") as jfp:
                    json.dump(data, jfp, indent=4, ensure_ascii=False, default=str)
                
            except Exception as _se:
                print(f"❌ JSON SAVE FAILED: {_se}")
                traceback.print_exc()

        _save_result(ai_result, github_result)


        return {
            "status":        "success",
            "filename":      file.filename,
            "mode":          "ai",
            "analysis":      ai_result,
            "github_result": github_result,
        }

    except HTTPException:
        raise
    except Exception as e:
        print(f"\n❌ UNEXPECTED ERROR: {e}")
        traceback.print_exc()
        raise HTTPException(500, detail=f"Unexpected error: {str(e)}")

    finally:
        if file_path and os.path.exists(file_path):
            try:
                os.remove(file_path)
            except:
                pass


# ─────────────────────── TEST GITHUB EXTRACT ───────────────────

@app.post("/test-github-extract")
async def test_github_extract(file: UploadFile = File(...)):
    file_path = os.path.join(UPLOAD_DIR, file.filename)
    try:
        with open(file_path, "wb") as f:
            f.write(await file.read())

        from src.resume_parser import extract_text_from_pdf, extract_text_from_docx
        raw_text = extract_text_from_pdf(file_path) if file_path.endswith(".pdf") \
                   else extract_text_from_docx(file_path)

        if not GITHUB_AVAILABLE:
            return {"error": "github_analyzer module not available"}

        github_links = extract_github_links(raw_text)
        return {
            "filename":          file.filename,
            "text_length":       len(raw_text),
            "text_preview":      raw_text[:500],
            "github_links_found": github_links,
            "total_links":       len(github_links),
        }
    finally:
        pass

@app.get("/preview-file")
async def preview_file(stored_filename: str = None):
    """Preview the uploaded file."""
    
    
    uploads_dir = UPLOAD_DIR  # already absolute
    
    if stored_filename:
        file_path = os.path.join(uploads_dir, stored_filename)
        if os.path.exists(file_path):
            filename = os.path.basename(file_path)
            media_type = 'application/pdf' if filename.endswith('.pdf') else 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
            return FileResponse(file_path, media_type=media_type, filename=filename)
    
    # Fallback: get most recent file
    files = [f for f in glob.glob(os.path.join(uploads_dir, "*")) 
             if os.path.isfile(f) and (f.endswith('.pdf') or f.endswith('.docx'))]
    
    if not files:
        raise HTTPException(404, detail="No file found")
    
    latest_file = max(files, key=os.path.getctime)
    filename = os.path.basename(latest_file)
    media_type = 'application/pdf' if filename.endswith('.pdf') else 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    
    return FileResponse(latest_file, media_type=media_type, filename=filename)

# ─────────────────────── DEBUG ───────────────────────────

@app.get("/debug-env")
async def debug_env():
    key = os.getenv("OPENROUTER_APIKEY", "")
    return {
        "OPENROUTER_APIKEY_set":     bool(key),
        "OPENROUTER_APIKEY_length":  len(key),
        "OPENROUTER_APIKEY_preview": key[:12] + "..." if key else "NOT SET",
        "cwd":                       os.getcwd(),
        "github_analyzer_available": GITHUB_AVAILABLE,
    }


# ─────────────────────── HEALTH ──────────────────────────

@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/history.html")
def history():
    return FileResponse("app/templates/history.html")

@app.get("/api/history")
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
            logger.warning(f"Skipping corrupt JSON {file}: {e}")
            continue

    history.sort(reverse=True, key=lambda x: x["id"])
    return history

@app.get("/api/result/{result_id}")
def get_result(result_id: str):

    file_path = os.path.join(
        RESULT_DIR,
        f"{result_id}.json"
    )

    if not os.path.exists(file_path):
        return {"error": "Result not found"}

    with open(file_path, "r", encoding="utf-8") as f:
        return json.load(f)
    
# preview
@app.get("/api/resume/{filename}")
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


@app.get("/debug-dirs")
def debug_dirs():
    return {
        "BASE_DIR":    BASE_DIR,
        "RESULT_DIR":  RESULT_DIR,
        "RESUME_DIR":  RESUME_DIR,
        "result_dir_exists": os.path.exists(RESULT_DIR),
        "resume_dir_exists": os.path.exists(RESUME_DIR),
        "json_files": os.listdir(RESULT_DIR) if os.path.exists(RESULT_DIR) else "DIR NOT FOUND",
        "cwd": os.getcwd(),
    }

@app.get("/debug-last-scan")
def debug_last_scan():
    return {
        "result_dir": RESULT_DIR,
        "resume_dir": RESUME_DIR,
        "result_files": os.listdir(RESULT_DIR) if os.path.exists(RESULT_DIR) else [],
        "resume_files": os.listdir(RESUME_DIR) if os.path.exists(RESUME_DIR) else [],
    }


@app.get("/debug-write-test")
def debug_write_test():
    import json
    test_data = {
        "status": "success",
        "filename": "test_resume.pdf",
        "stored_filename": "20250101_000000_test_resume.pdf",
        "scan_date": "01-01-2025 00:00:00",
        "analysis": {"overall_score": 85}
    }
    test_path = os.path.join(RESULT_DIR, "test_123.json")
    with open(test_path, "w", encoding="utf-8") as f:
        json.dump(test_data, f, indent=4)
    return {
        "written_to": test_path,
        "exists_after_write": os.path.exists(test_path),
        "files_in_dir": os.listdir(RESULT_DIR)
    }