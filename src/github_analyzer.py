# src/github_analyzer.py
import re
import httpx
import asyncio
import os
from typing import List, Dict, Optional

# ── Load GitHub token from .env ──
def _get_github_token() -> str:
    token = os.getenv("GITHUB_TOKEN", "").strip()
    return token

CODE_EXTENSIONS = {
    '.py', '.js', '.ts', '.java', '.cpp', '.c',
    '.go', '.rs', '.rb', '.php', '.cs', '.swift',
    '.kt', '.dart', '.vue', '.jsx', '.tsx'
}
PRIORITY_DIRS = {'lib', 'src', 'app', 'components', 'pages', 'screens',
                 'models', 'services', 'utils', 'controllers', 'views'}

SKIP_DIRS = {
    'node_modules', '.git', 'venv', '__pycache__',
    '.idea', 'dist', 'build', 'env', '.env',
    # ── NEW: Skip framework boilerplate ──
    'android', 'ios', 'windows', 'linux', 'macos', 'web',
    '.gradle', '.dart_tool', '.pub-cache',
    'Assets.xcassets', 'Runner.xcodeproj', 'Runner.xcworkspace',
    'gradle', 'xcshareddata', 'Base.lproj',
    'mipmap-hdpi', 'mipmap-mdpi', 'mipmap-xhdpi',
    'mipmap-xxhdpi', 'mipmap-xxxhdpi', 'mipmap-anydpi-v26',
    'drawable', 'drawable-v21', 'values', 'values-night',
    'test', 'androidTest', 'RunnerTests',
    '.github', '.vscode', 'coverage',
}
SKIP_FILES = {
    'MainActivity.kt', 'MainActivity.java',
    'AppDelegate.swift', 'AppDelegate.m',
    'RunnerTests.swift', 'ExampleInstrumentedTest.java',
    'ExampleUnitTest.java', 'GeneratedPluginRegistrant.java',
    'GeneratedPluginRegistrant.swift',
    'generated_plugin_registrant.dart',
}

# ─────────────────────────────────────────
#  1. EXTRACT GITHUB LINKS FROM RESUME TEXT
# ─────────────────────────────────────────
def extract_github_links(text: str) -> List[Dict]:
    """Extract and classify GitHub links from resume text."""
    
    patterns = [
        r'https?://github\.com/[\w\-]+/[\w\-\.]+',
        r'https?://github\.com/[\w\-]+',
        r'(?<![/@])github\.com/[\w\-]+/[\w\-\.]+',
        r'(?<![/@])github\.com/[\w\-]+',
    ]

    found = set()
    for pattern in patterns:
        matches = re.findall(pattern, text, re.IGNORECASE)
        found.update(matches)

    results = []
    for link in found:
        if not link.startswith('http'):
            link = 'https://' + link

        # Remove trailing dots/slashes
        link = link.rstrip('/.')

        parts = link.replace('https://github.com/', '').split('/')
        parts = [p for p in parts if p]  # remove empty

        if len(parts) == 0:
            continue
        elif len(parts) == 1:
            link_type = 'profile'
        else:
            link_type = 'repository'

        results.append({'url': link, 'type': link_type, 'parts': parts})

    return results


# ─────────────────────────────────────────
#  2. GITHUB API HELPERS
# ─────────────────────────────────────────
async def _gh_get(url: str) -> Optional[dict | list]:
    """Generic GitHub API GET."""
    token = _get_github_token()
    headers = {"Accept": "application/vnd.github.v3+json"}
    if token:
        headers["Authorization"] = f"token {token}"

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(url, headers=headers)
            if resp.status_code == 200:
                return resp.json()
            return None
    except Exception as e:
        print(f"[DEBUG] GitHub API exception: {e}")
        return None


async def get_repo_info(owner: str, repo: str) -> Optional[Dict]:
    return await _gh_get(f"https://api.github.com/repos/{owner}/{repo}")


async def get_repo_languages(owner: str, repo: str) -> Dict:
    result = await _gh_get(f"https://api.github.com/repos/{owner}/{repo}/languages")
    return result if isinstance(result, dict) else {}


async def get_repo_commits(owner: str, repo: str) -> List:
    result = await _gh_get(
        f"https://api.github.com/repos/{owner}/{repo}/commits?per_page=10"
    )
    return result if isinstance(result, list) else []


async def get_user_repos(username: str) -> List:
    result = await _gh_get(
        f"https://api.github.com/users/{username}/repos?sort=stars&per_page=5"
    )
    return result if isinstance(result, list) else []
async def _collect_files_recursive(
    owner: str, repo: str, path: str = "", collected: List = None, 
    max_files: int = 8, depth: int = 0, max_depth: int = 5
) -> List[Dict]:
    """Recursively collect code files from a repo (smarter filtering)."""
    if collected is None:
        collected = []

    if len(collected) >= max_files:
        return collected
    
    # Prevent infinite recursion
    if depth > max_depth:
        return collected

    token = _get_github_token()
    headers = {"Accept": "application/vnd.github.v3+json"}
    if token:
        headers["Authorization"] = f"token {token}"

    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{path}"

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(url, headers=headers)
            if resp.status_code != 200:
                return collected
            items = resp.json()

        if not isinstance(items, list):
            return collected

        # Sort: prioritize important directories first
        dirs = [i for i in items if i['type'] == 'dir']
        files = [i for i in items if i['type'] == 'file']
        
        # Priority dirs first
        priority = [d for d in dirs if d['name'].lower() in PRIORITY_DIRS]
        other_dirs = [d for d in dirs if d['name'].lower() not in PRIORITY_DIRS]
        sorted_dirs = priority + other_dirs

        # Process files first at current level
        for item in files:
            if len(collected) >= max_files:
                break

            # Skip boilerplate files
            if item['name'] in SKIP_FILES:
                continue

            ext = ''
            if '.' in item['name']:
                ext = '.' + item['name'].rsplit('.', 1)[-1].lower()

            if ext in CODE_EXTENSIONS and item.get('size', 0) < 60000:
                try:
                    async with httpx.AsyncClient(timeout=15.0) as client:
                        content_resp = await client.get(
                            item['download_url'], headers=headers
                        )
                        collected.append({
                            'name': item['name'],
                            'path': item['path'],
                            'content': content_resp.text[:3000],
                            'size': item['size']
                        })
                except Exception as e:
                    print(f"[DEBUG] Error fetching {item['path']}: {e}")

        # Then recurse into directories
        for item in sorted_dirs:
            if len(collected) >= max_files:
                break
            if item['name'] not in SKIP_DIRS:
                await _collect_files_recursive(
                    owner, repo, item['path'], collected, max_files,
                    depth + 1, max_depth
                )

    except Exception as e:
        print(f"[DEBUG] Error in _collect_files_recursive: {e}")

    return collected

# ─────────────────────────────────────────
#  3. AI CODE ANALYSIS  (uses OpenRouter)
# ─────────────────────────────────────────
async def ai_analyze_code(
    files: List[Dict],
    repo_info: Dict,
    job_description: str,
    model_key: str = "claude-sonnet"
) -> Dict:
    """Send collected code to OpenRouter for AI review."""
    
    from src.openrouter import ai_scan_resume

    # Build a text block from files
    code_block = ""
    for f in files[:6]:
        code_block += f"\n\n### File: {f['path']}\n```\n{f['content'][:1500]}\n```"

    repo_summary = f"""
Repository: {repo_info.get('name', 'Unknown')}
Description: {repo_info.get('description') or 'No description'}
Stars: {repo_info.get('stargazers_count', 0)}
Forks: {repo_info.get('forks_count', 0)}
Open Issues: {repo_info.get('open_issues_count', 0)}
Default Branch: {repo_info.get('default_branch', 'main')}
"""

    # Build a synthetic "resume text" for the prompt
    synthetic_text = f"""
GITHUB PROJECT ANALYSIS REQUEST

{repo_summary}

Job Description:
{job_description or 'Not provided'}

Code Files:
{code_block}

Please analyze this GitHub project and return JSON with this EXACT structure:
{{
  "overall_score": <0-100>,
  "ats_score": <0-100>,
  "match_score": <0-100 or null>,
  "experience_years": null,
  "education": "Not specified",
  "candidate_name": "Not found",
  "email": null,
  "phone": null,
  "summary": "<2-3 sentence assessment of this project>",
  "top_skills": ["skill1", "skill2"],
  "matched_keywords": ["kw1"],
  "missing_keywords": ["kw1"],
  "strengths": ["strength1", "strength2"],
  "improvements": ["improvement1"],
  "grammar_issues": [],
  "section_scores": {{
    "code_quality": <0-100>,
    "project_structure": <0-100>,
    "documentation": <0-100>,
    "relevance_to_jd": <0-100>,
    "best_practices": <0-100>
  }}
}}
"""
    
    try:
        result = await ai_scan_resume(
            resume_text=synthetic_text,
            job_description=job_description,
            model_key=model_key
        )
        return result
    except Exception as e:
        print(f"[DEBUG] AI analysis error: {e}")
        return {
            "overall_score": 0,
            "error": str(e)
        }


# ─────────────────────────────────────────
#  4. ANALYZE ONE REPOSITORY
# ─────────────────────────────────────────
async def analyze_repository(
    owner: str,
    repo: str,
    job_description: str,
    model_key: str = "claude-sonnet"
) -> Dict:
    """Full analysis pipeline for a single GitHub repo."""

    # Fetch all data in parallel
    repo_info, languages, commits, files = await asyncio.gather(
        get_repo_info(owner, repo),
        get_repo_languages(owner, repo),
        get_repo_commits(owner, repo),
        _collect_files_recursive(owner, repo)
    )

    if not repo_info:
        return {
            "url": f"https://github.com/{owner}/{repo}",
            "error": "Repository not found or private",
            "overall_score": 0
        }

    # Commit summary
    commit_summary = []
    for c in commits[:5]:
        msg = c.get('commit', {}).get('message', '')[:80]
        date = c.get('commit', {}).get('author', {}).get('date', '')[:10]
        commit_summary.append(f"[{date}] {msg}")

    # AI analysis
    ai_result = {}
    if files:
        try:
            ai_result = await ai_analyze_code(
                files, repo_info, job_description, model_key
            )
        except Exception as e:
            print(f"[ERROR] AI analysis failed: {e}")
            ai_result = {"error": str(e), "overall_score": 0}
    else:
        ai_result = {"overall_score": 0, "message": "No code files found"}

    overall_score = ai_result.get("overall_score", 0)

    return {
        "url": f"https://github.com/{owner}/{repo}",
        "type": "repository",
        "repo_name": repo_info.get("name"),
        "description": repo_info.get("description") or "",
        "stars": repo_info.get("stargazers_count", 0),
        "forks": repo_info.get("forks_count", 0),
        "languages": languages,
        "files_analyzed": len(files),
        "recent_commits": commit_summary,
        "ai_analysis": ai_result,
        "overall_score": overall_score
    }


# ─────────────────────────────────────────
#  5. ANALYZE GITHUB PROFILE
# ─────────────────────────────────────────
async def analyze_profile(
    username: str,
    job_description: str,
    model_key: str = "claude-sonnet"
) -> Dict:
    """Analyze top repos from a GitHub profile."""
    repos = await get_user_repos(username)

    if not repos:
        print(f"[WARN] Profile not found or no public repos: {username}")
        return {
            "url": f"https://github.com/{username}",
            "type": "profile",
            "error": "Profile not found or no public repos",
            "overall_score": 0
        }
    
    # Analyze top 2 repos
    repo_analyses = []
    for repo in repos[:2]:
        analysis = await analyze_repository(
            username, repo['name'], job_description, model_key
        )
        repo_analyses.append(analysis)

    avg_score = (
        sum(r.get('overall_score', 0) for r in repo_analyses) / len(repo_analyses)
        if repo_analyses else 0
    )

    return {
        "url": f"https://github.com/{username}",
        "type": "profile",
        "username": username,
        "public_repos": len(repos),
        "top_repos": repo_analyses,
        "overall_score": round(avg_score, 1)
    }


# ─────────────────────────────────────────
#  6. MAIN ENTRY — analyze all links
# ─────────────────────────────────────────
async def analyze_github_from_resume(
    resume_text: str,
    job_description: str,
    model_key: str = "claude-sonnet"
) -> Dict:
    """
    Extract GitHub links from resume, analyze each one,
    return combined result.
    """
    
    links = extract_github_links(resume_text)

    if not links:
        print("[INFO] No GitHub links found in resume")
        return {
            "github_found": False,
            "links": [],
            "analyses": [],
            "github_score": 0,
            "message": "No GitHub links found in resume"
        }

    analyses = []
    for link_info in enumerate(links[:3], 1):  # max 3 links
        
        parts = link_info['parts']
        try:
            if link_info['type'] == 'repository':
                owner, repo = parts[0], parts[1]
                result = await analyze_repository(owner, repo, job_description, model_key)
            else:
                username = parts[0]
                result = await analyze_profile(username, job_description, model_key)

            analyses.append(result)
            
        except Exception as e:
            analyses.append({
                "url": link_info['url'],
                "error": str(e),
                "overall_score": 0
            })

    github_score = (
        sum(a.get('overall_score', 0) for a in analyses) / len(analyses)
        if analyses else 0
    )
    return {
        "github_found": True,
        "links": [l['url'] for l in links],
        "analyses": analyses,
        "github_score": round(github_score, 1),
        "total_analyzed": len(analyses)
    }