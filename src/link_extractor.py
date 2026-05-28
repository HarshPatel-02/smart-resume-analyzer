"""
link_extractor.py
Extracts ALL links from PDF and DOCX — including hidden hyperlinks
where the visible text is different from the URL (e.g. "My GitHub" → github.com/user).
"""
import re
from typing import Optional

URL_REGEX = re.compile(
    r'(https?://[^\s\)\]\>\,]+|'
    r'(?:github|linkedin|gitlab|portfolio|behance|dribbble)\.com/[^\s\)\]\>\,]+)',
    re.IGNORECASE
)

def _clean_url(url: str) -> str:
    """Strip trailing punctuation that isn't part of the URL."""
    return url.rstrip(".,;:\"'")


# ══════════════════════════════════════════════════════
#  PDF — PyMuPDF (fitz)
# ══════════════════════════════════════════════════════
def extract_links_from_pdf(file_path: str) -> list[dict]:
    """
    Returns list of dicts:
      { url, display_text, type: 'annotation' | 'plain_text', page }

    'annotation' = hidden hyperlink (visible text ≠ URL, e.g. "My Portfolio")
    'plain_text' = URL typed directly in the resume text
    """
    import fitz

    doc     = fitz.open(file_path)
    results = []
    seen    = set()

    for page_num, page in enumerate(doc, 1):

        # ── Method 1: Clickable annotation links (catches hidden hyperlinks) ──
        for link in page.get_links():
            uri = link.get("uri")
            if not uri:
                continue
            uri = _clean_url(uri)
            if uri in seen:
                continue
            seen.add(uri)

            # Get the visible display text at the link's bounding box
            rect         = link.get("from")
            display_text = ""
            if rect:
                display_text = page.get_text("text", clip=rect).strip()

            results.append({
                "url":          uri,
                "display_text": display_text or uri,
                "type":         "annotation",
                "page":         page_num,
                "hidden":       bool(display_text and display_text != uri),
            })

        # ── Method 2: Plain text URLs ──
        page_text = page.get_text()
        for match in URL_REGEX.finditer(page_text):
            url = _clean_url(match.group(0))
            if url in seen:
                continue
            seen.add(url)
            results.append({
                "url":          url,
                "display_text": url,
                "type":         "plain_text",
                "page":         page_num,
                "hidden":       False,
            })

    return results


# ══════════════════════════════════════════════════════
#  DOCX — python-docx
# ══════════════════════════════════════════════════════
def extract_links_from_docx(file_path: str) -> list[dict]:
    """
    Returns list of dicts:
      { url, display_text, type: 'hyperlink' | 'plain_text', hidden }

    'hyperlink' = Word hyperlink field (hidden link — visible text ≠ URL)
    'plain_text' = URL typed directly
    """
    from docx import Document
    from docx.oxml.ns import qn

    doc     = Document(file_path)
    results = []
    seen    = set()

    for para in doc.paragraphs:
        # ── Method 1: Word hyperlink XML elements (catches hidden links) ──
        for hyperlink in para._element.findall(f'.//{qn("w:hyperlink")}'):
            rel_id = hyperlink.get(qn("r:id"))
            url    = ""

            if rel_id and rel_id in para.part.rels:
                url = para.part.rels[rel_id].target_ref

            # Also check inline URL (rStyle = Hyperlink with direct href)
            if not url:
                url = hyperlink.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}anchor", "")

            if not url:
                continue

            url = _clean_url(url)
            if url in seen:
                continue
            seen.add(url)

            # Get the visible text inside the hyperlink element
            display_text = "".join(
                node.text or ""
                for node in hyperlink.iter()
                if node.tag == qn("w:t")
            ).strip()

            results.append({
                "url":          url,
                "display_text": display_text or url,
                "type":         "hyperlink",
                "hidden":       bool(display_text and display_text.lower() != url.lower()),
            })

    # ── Method 2: Plain text URLs in all paragraph text ──
    full_text = "\n".join(p.text for p in doc.paragraphs)
    for match in URL_REGEX.finditer(full_text):
        url = _clean_url(match.group(0))
        if url in seen:
            continue
        seen.add(url)
        results.append({
            "url":          url,
            "display_text": url,
            "type":         "plain_text",
            "hidden":       False,
        })

    return results


# ══════════════════════════════════════════════════════
#  Unified entry point
# ══════════════════════════════════════════════════════
def extract_all_links(file_path: str) -> list[dict]:
    """
    Auto-detects PDF or DOCX and returns all links including hidden ones.
    Each dict has: url, display_text, type, hidden (bool)
    """
    if file_path.lower().endswith(".pdf"):
        return extract_links_from_pdf(file_path)
    elif file_path.lower().endswith(".docx"):
        return extract_links_from_docx(file_path)
    else:
        return []


def categorize_links(links: list[dict]) -> dict:
    """
    Categorizes extracted links into:
    github, linkedin, portfolio, other
    """
    result = {
        "github":    [],
        "linkedin":  [],
        "portfolio": [],
        "other":     [],
    }
    for lnk in links:
        url = lnk["url"].lower()
        if "github.com"   in url: result["github"].append(lnk)
        elif "linkedin.com" in url: result["linkedin"].append(lnk)
        elif any(x in url for x in ["portfolio", "behance", "dribbble"]): result["portfolio"].append(lnk)
        else: result["other"].append(lnk)
    return result