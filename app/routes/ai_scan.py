from fastapi import APIRouter,HTTPException,UploadFile,File,Form
from app.core.config import UPLOAD_DIR, RESUME_DIR
import os
from src.openrouter import ai_scan_resume
from datetime import datetime
from src.resume_parser import extract_text_from_pdf, extract_text_from_docx
from src.link_extractor import extract_all_links, categorize_links
import json
from app.core.config import UPLOAD_DIR, RESUME_DIR,RESULT_DIR
import traceback

try:
    from src.github_analyzer import analyze_github_from_resume
    GITHUB_AVAILABLE = True
except ImportError:
    GITHUB_AVAILABLE = False
   

router = APIRouter()

@router.post("/ai-scan-resume")
async def ai_scan_resume_endpoint(
    file:            UploadFile = File(...),
    job_description: str        = Form(""),
    model:           str        = Form("..."),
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
        # from src.resume_parser import extract_text_from_pdf, extract_text_from_docx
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
                # logger.warning(f"Link extraction failed: {e}")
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

        def _save_result(ai_res, gh_res):
            try:
                to_save = {key: value for key, value in ai_res.items() if key != "raw_text"}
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
        error_msg = str(e)
        if "402" in error_msg:
            raise HTTPException(
                status_code=402,
                detail="OpenRouter credits are low. Reduce max_tokens or recharge credits."
        )
        print(f"\n❌ UNEXPECTED ERROR: {e}")
        traceback.print_exc()
        raise HTTPException(500, detail=f"Unexpected error: {str(e)}")

    finally:
        if file_path and os.path.exists(file_path):
            try:
                os.remove(file_path)
            except:
                pass