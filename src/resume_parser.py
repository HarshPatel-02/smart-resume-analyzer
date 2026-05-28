import re
import fitz
from docx import Document
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

COMMON_SKILLS = {
    "python", "java", "javascript", "flutter", "dart", "fastapi", "django", "flask", "sql",
    "mysql", "firebase", "git", "docker", "aws", "machine learning", "deep learning",
    "pandas", "numpy", "html", "css", "rest api", "data analysis", "feature engineering",
    "react", "node", "nodejs", "mongodb", "postgresql", "redis", "kubernetes", "linux",
    "tensorflow", "pytorch", "scikit-learn", "excel", "power bi", "tableau", "c++", "c#",
    "typescript", "graphql", "azure", "gcp", "spring", "kotlin", "swift", "php", "ruby"
}

def extract_text_from_pdf(file_path):
    doc = fitz.open(file_path)
    return "".join(page.get_text() for page in doc)

def extract_text_from_docx(file_path):
    doc = Document(file_path)
    return "\n".join([para.text for para in doc.paragraphs])

def extract_contact(text):
    email = re.findall(r'[\w\.-]+@[\w\.-]+', text)
    phone = re.findall(r'[\+]?[0-9][0-9\s\-\(\)]{8,}', text)
    return {
        "email": email[0] if email else None,
        "phone": phone[0] if phone else None
    }

def extract_skills(text):
    text_lower = text.lower()
    # Sort by length descending so "machine learning" matches before "machine"
    sorted_skills = sorted(COMMON_SKILLS, key=len, reverse=True)
    return [skill for skill in sorted_skills if skill in text_lower]

def calculate_ats_score(resume_text, job_description):
    if not job_description or len(job_description.strip()) < 10:
        return 0.0, 0.0, 0.0, 0

    vectorizer = TfidfVectorizer(stop_words='english', ngram_range=(1, 2))
    vectors = vectorizer.fit_transform([resume_text.lower(), job_description.lower()])
    semantic_similarity = cosine_similarity(vectors[0:1], vectors[1:2])[0][0] * 100

    resume_skills = set(extract_skills(resume_text))
    jd_skills = set(extract_skills(job_description))

    keyword_match = (
        len(resume_skills & jd_skills)
            / max(len(jd_skills), 1)
        ) * 100
    # keyword_match = len(resume_words.intersection(jd_words)) / max(len(jd_words), 1) * 100

    contact = extract_contact(resume_text)
    contact_score = 0
    if contact["email"]: contact_score += 50
    if contact["phone"]: contact_score += 50

    final_score = round((keyword_match * 0.5) + (semantic_similarity * 0.4) + (contact_score * 0.1), 2)

    return final_score, round(keyword_match, 2), round(semantic_similarity, 2), contact_score


class ResumeParser:
    def parse(self, file_path: str, job_description: str):
        if file_path.endswith('.pdf'):
            text = extract_text_from_pdf(file_path)
        else:
            text = extract_text_from_docx(file_path)

        jd_lower = job_description.lower()
        resume_skills = extract_skills(text)           # skills found in resume
        jd_skills = extract_skills(job_description)    # skills required in JD

        # matched = skills that exist in BOTH resume AND job description
        matched_skills = [s for s in resume_skills if s in jd_skills]

        # missing = skills JD requires but resume does NOT have
        missing_skills = [s for s in jd_skills if s not in resume_skills]

        ats_score, keyword_match, semantic_sim, contact_score = calculate_ats_score(text, job_description)

        return {
            "contact": extract_contact(text),
            "skills": resume_skills,
            "matched_skills": matched_skills,
            "missing_skills": missing_skills,
            "ats_score": ats_score,
            "raw_text": text[:],
            "breakdown": {
                "keyword_match": keyword_match,
                "semantic_similarity": semantic_sim,
                "contact_score": contact_score
            }
        }