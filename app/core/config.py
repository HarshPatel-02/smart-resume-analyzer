import os

BASE_DIR = os.getcwd()

STORE_DIR = os.path.join(BASE_DIR, "stored_results")
RESUME_DIR = os.path.join(STORE_DIR, "resumes")
RESULT_DIR = os.path.join(STORE_DIR, "results")
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
JOB_ROLES_FILE = os.path.join(STORE_DIR, "job_roles.json")


os.makedirs(RESUME_DIR, exist_ok=True)
os.makedirs(RESULT_DIR, exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)