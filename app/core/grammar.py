import spacy
import language_tool_python

nlp = spacy.load("en_core_web_sm")
tool = language_tool_python.LanguageTool("en-US")

def check_grammar(raw_text):
    doc = nlp(raw_text)
    entities = {ent.text.lower() for ent in doc.ents}

    grammar_errors = []

    for match in tool.check(raw_text):
        message = match.message.lower()

        if any(w in message for w in [
            "whitespace",
            "punctuation",
            "quotation",
            "typographical",
            "typo",
            "comma",
            "hyphen"
        ]):
            continue

        wrong = raw_text[
            match.offset:
            match.offset + match.error_length
        ].strip()

        if not any(c.isalpha() for c in wrong):
            continue

        if wrong.isupper():
            continue

        if wrong[0].isupper():
            continue

        if len(wrong) <= 2:
            continue

        if wrong.lower() in entities:
            continue

        grammar_errors.append({
            "incorrect": wrong,
            "message": match.message,
            "suggestions": match.replacements[:3],
            "type": match.rule_issue_type
        })

    return grammar_errors