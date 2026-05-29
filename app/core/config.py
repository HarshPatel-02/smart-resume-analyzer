import os
import spacy
import language_tool_python

BASE_DIR = os.getcwd()


nlp  = spacy.load("en_core_web_sm") 
tool = language_tool_python.LanguageTool('en-US')
STORE_DIR = os.path.join(BASE_DIR, "stored_results")
RESUME_DIR = os.path.join(STORE_DIR, "resumes")
RESULT_DIR = os.path.join(STORE_DIR, "results")
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")

os.makedirs(RESUME_DIR, exist_ok=True)
os.makedirs(RESULT_DIR, exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)