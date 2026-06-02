import httpx
import json
import os
import re
from typing import Optional
from pathlib import Path


def _load_env():
    """Load .env from project root."""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            key   = key.strip()
            value = value.strip()
            value = value.strip('"').strip("'")
            if key:
                os.environ.setdefault(key, value)

_load_env()

OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"

AVAILABLE_MODELS = {
    "claude-sonnet":  "anthropic/claude-sonnet-4-5",
    "gpt-4o":         "openai/gpt-4o",
    "gemini-flash":   "google/google/gemini-2.0-flash-exp",
    "llama-3":        "meta-llama/llama-3.3-70b-instruct",
    "mistral":        "mistralai/mistral-large",
    "deepseek":       "deepseek/deepseek-v4-flash",
    "Kimi K2.6":      "moonshotai/kimi-k2.6"
}

# Fallback result template
def _fallback_result(message="AI analysis failed", raw=""):
    return {
        "overall_score":    0,
        "ats_score":        0,
        "match_score":      None,
        "experience_years": None,
        "education":        "Not specified",
        "candidate_name":   "Not found",
        "email":            None,
        "phone":            None,
        "summary":          message,
        "top_skills":       [],
        "matched_keywords": [],
        "missing_keywords": [],
        "strengths":        [],
        "improvements":     [message],
        "grammar_issues":   [],
        "section_scores":   {},
        "parse_error":      True,
        "raw_response":     raw[:500] if raw else "",
    }


def _build_prompt(resume_text: str, job_description: Optional[str]) -> str:
    jd_block = ""
    if job_description and job_description.strip():
        jd_block = f"\n\nJob Description:\n{job_description.strip()}"

    return f"""You are an expert ATS (Applicant Tracking System) and senior HR consultant.

Carefully analyze the resume below.{jd_block}

Resume:
\"\"\"
{resume_text}
\"\"\"

Return ONLY a valid JSON object — no markdown, no backticks, no explanation.
Use EXACTLY this structure:

{{
  "overall_score":      <integer 0-100>,
  "ats_score":          <integer 0-100>,
  "match_score":        <integer 0-100, or null if no job description given>,
  "experience_years":   <integer or null>,
  "education":          "<highest degree found, or 'Not specified'>",
  "candidate_name":     "<full name or 'Not found'>",
  "email":              "<email or null>",
  "phone":              "<phone or null>",
  "summary":            "<2-3 sentence professional summary of the candidate>",
  "top_skills":         ["skill1", "skill2", "skill3", "skill4", "skill5"],
  "matched_keywords":   ["kw1", "kw2"],
  "missing_keywords":   ["kw1", "kw2"],
  "strengths":          ["strength 1", "strength 2", "strength 3"],
  "improvements":       ["suggestion 1", "suggestion 2", "suggestion 3"],
  "grammar_issues": [
    {{
      "text":       "<wrong text>",
      "suggestion": "<corrected text>",
      "type":       "grammar | spelling | style"
    }}
  ],
  "section_scores": {{
    "contact_info":      <0-100>,
    "work_experience":   <0-100>,
    "education":         <0-100>,
    "skills":            <0-100>,
    "formatting":        <0-100>
  }}
}}"""


def _extract_json_from_text(text: str) -> Optional[dict]:
    """Try multiple methods to extract JSON from AI response."""
    text = text.strip()
    
    # Method 1: Direct parse
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    
    # Method 2: Strip markdown fences
    if "```" in text:
        # Find content between ``` markers
        parts = text.split("```")
        for part in parts:
            cleaned = part.strip()
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:].strip()
            if cleaned.startswith("{"):
                try:
                    return json.loads(cleaned)
                except json.JSONDecodeError:
                    pass
    
    # Method 3: Find JSON object with regex
    json_match = re.search(r'\{[\s\S]*\}', text)
    if json_match:
        try:
            return json.loads(json_match.group())
        except json.JSONDecodeError:
            pass
    
    # Method 4: Try fixing common issues (trailing commas, etc.)
    try:
        # Remove trailing commas before } or ]
        fixed = re.sub(r',\s*([}\]])', r'\1', text)
        if fixed.startswith("{"):
            return json.loads(fixed)
    except json.JSONDecodeError:
        pass
    
    return None


async def ai_scan_resume(
    resume_text: str,
    job_description: Optional[str] = None,
    model_key: str = "claude-sonnet",
) -> dict:
    """Scan resume with AI — NEVER returns None."""
    
    api_key = os.getenv("OPENROUTER_APIKEY", "").strip()
    if not api_key:
        raise ValueError(
            "OPENROUTER_APIKEY is missing or empty. "
            "Check your .env file — no spaces around =, no quotes.\n"
            "Correct format:  OPENROUTER_APIKEY=sk-or-v1-xxxx"
        )

    model  = AVAILABLE_MODELS.get(model_key, AVAILABLE_MODELS["gemini-flash"])
    prompt = _build_prompt(resume_text, job_description)

  
    # Use smaller max_tokens to avoid 402 errors
    max_tokens = 1200  # Reduced from 2000
    

    payload = {
        "model":      model,
        "max_tokens": max_tokens,
        "messages":   [{"role": "user", "content": prompt}],
    }

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type":  "application/json",
        "HTTP-Referer":  "https://resu-scan.app",
        "X-Title":       "RESU-SCAN ATS Scanner",
    }

    # ── Make API call with retry ──
    raw_content = None
    last_error = None
    
    for attempt in range(2):  # Try twice
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    OPENROUTER_API_URL, json=payload, headers=headers
                )

            if response.status_code == 402:
                # Not enough credits — try with fewer tokens
                if attempt == 0:
                    payload["max_tokens"] = 200
                    continue
                else:
                    err = response.json()
                    raise RuntimeError(
                        f"OpenRouter error 402: "
                        f"{err.get('error', {}).get('message', 'Insufficient credits')}"
                    )

            if response.status_code != 200:
                err = response.json()
                raise RuntimeError(
                    f"OpenRouter error {response.status_code}: "
                    f"{err.get('error', {}).get('message', 'Unknown error')}"
                )

            # ── Extract content ──
            resp_json = response.json()
            
            choices = resp_json.get("choices", [])
            if not choices:
                last_error = "AI returned no choices"
                continue
            
            raw_content = choices[0].get("message", {}).get("content", "")
            
            if not raw_content or not raw_content.strip():
               
                last_error = "AI returned empty content"
                continue
            
            # Successfully got content
            break
            
        except RuntimeError:
            raise  # Re-raise API errors
        except Exception as e:
            last_error = str(e)
            if attempt == 0:
                continue
            raise

    # ── Parse the response ──
    if not raw_content:
        result = _fallback_result(
            f"AI returned empty response. Error: {last_error}. Try a different model.",
            ""
        )
        result["model_used"] = model
        return result

    # Try to extract JSON
    result = _extract_json_from_text(raw_content)
    
    if result is None:
        result = _fallback_result(
            "AI response could not be parsed. Try a different model.",
            raw_content
        )
    else:
        print(f"[AI] JSON parsed successfully, score: {result.get('overall_score')}")

    result["model_used"] = model
    
    # ── GUARANTEE: Never return None ──
    assert result is not None, "Result should never be None at this point"
    
    return result