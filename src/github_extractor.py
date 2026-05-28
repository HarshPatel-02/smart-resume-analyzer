# github_extractor.py
import re
from typing import List

def extract_github_links(text: str) -> List[str]:
    """Extract GitHub profile/repo links from resume text"""
    
    patterns = [
        r'https?://github\.com/[\w\-]+/[\w\-\.]+',  # Repo links
        r'https?://github\.com/[\w\-]+',              # Profile links
        r'github\.com/[\w\-]+/[\w\-\.]+',             # Without https
    ]
    
    links = []
    for pattern in patterns:
        found = re.findall(pattern, text, re.IGNORECASE)
        links.extend(found)
    
    # Clean and deduplicate
    cleaned = []
    for link in links:
        if not link.startswith('http'):
            link = 'https://' + link
        if link not in cleaned:
            cleaned.append(link)
    
    return cleaned


def classify_github_link(url: str) -> str:
    """Check if link is profile or specific repo"""
    parts = url.replace('https://github.com/', '').split('/')
    
    if len(parts) == 1:
        return 'profile'
    elif len(parts) >= 2:
        return 'repository'
    return 'unknown'