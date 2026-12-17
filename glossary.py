"""Load built-in academic phrases and the current user's optional overrides."""
import json
import os
from pathlib import Path

BUILTIN = Path(__file__).with_name("glossary.txt")
PERSONAL = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "PaperTranslator"


def read_terms(path):
    terms = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        source, _, target = line.partition("=")
        if source.strip() and target.strip():
            terms[" ".join(source.lower().split())] = target.strip()
    return terms


def load_terms():
    terms = read_terms(BUILTIN)
    # Preserve entries made with the previous desktop editor.
    try:
        saved = json.loads((PERSONAL / "terms.json").read_text(encoding="utf-8-sig"))
        if isinstance(saved, dict):
            for key, value in saved.items():
                if key.strip() and isinstance(value, str) and value.strip():
                    terms[key.lower().strip()] = value.strip()
    except (OSError, ValueError):
        pass
    try:
        terms.update(read_terms(PERSONAL / "glossary.txt"))
    except (OSError, UnicodeError):
        pass
    return terms
