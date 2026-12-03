"""Règles locales : mode secours, et contrôles déterministes qui complètent le LLM."""
import re
from collections import Counter

MONTHS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
DATE = re.compile(r"\b(\d{1,2}(?:er)?\s+(?:%s)\s+\d{4}|\d{1,2}/\d{1,2}/\d{4}|(?:19|20)\d{2})\b" % "|".join(MONTHS), re.I)
STOP = set("""le la les un une des de du d l et ou à au aux en dans sur pour par avec sans ce cette ces son sa ses
est sont a ont été être qui que qu il elle ils elles on nous vous se ne pas plus il y the of and to in""".split())

# (motif, remplacement, raison)
FIXES = [
    (r"[ \t]{2,}", " ", "Espaces en double"),
    (r" +([,.])", r"\1", "Espace avant la ponctuation"),
    (r"([,;])(?=[A-Za-zÀ-ÿ])", r"\1 ", "Espace manquante après la ponctuation"),
    (r"\b(\w+) \1\b", r"\1", "Mot répété"),
    (r"\bmalgrés\b", "malgré", "Orthographe"),
    (r"\bparmis\b", "parmi", "Orthographe"),
    (r"\bdévelopement\b", "développement", "Orthographe"),
    (r"\blangage language\b", "langage", "Répétition"),
    (r"\bau jour d'aujourd'hui\b", "aujourd'hui", "Pléonasme"),
]


def words(text: str) -> list[str]:
    return re.findall(r"[A-Za-zÀ-ÿ0-9]+", text.lower())


def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n+", text) if p.strip()]


def sentences(text: str) -> list[str]:
    return [s.strip() for p in paragraphs(text) for s in re.split(r"(?<=[.!?])\s+", p) if s.strip()]


def analyze(text: str) -> dict:
    found = words(text)
    common = Counter(w for w in found if w not in STOP and len(w) > 3 and not w.isdigit())
    sents = sentences(text)
    return {
        "theme": ", ".join(w for w, _ in common.most_common(4)) or "indéterminé",
        "type": "document",
        "structure": [p[:80] for p in paragraphs(text)[:8]],
        "entities": [],
        "dates": list(dict.fromkeys(DATE.findall(text)))[:20],
        "keywords": [w for w, _ in common.most_common(8)],
        "stats": {"mots": len(found), "phrases": len(sents), "paragraphes": len(paragraphs(text)),
                  "mots_par_phrase": round(len(found) / max(1, len(sents)), 1)},
    }


def check(text: str) -> list[dict]:
    issues = []
    # « Libellé : valeur » : champ vide, ou deux valeurs différentes pour le même libellé
    fields: dict[str, tuple[str, str]] = {}
    for line in paragraphs(text):
        match = re.match(r"^[-*•\s]*([^:]{2,40}?)\s*:\s*(.*)$", line)
        if not match:
            continue
        label, value = match.group(1).strip(), match.group(2).strip()
        if value.lower().strip(" .") in ("", "?", "...", "…", "à compléter", "inconnu", "tbd", "n/a"):
            issues.append({"type": "manquant", "severity": "moyenne", "excerpt": line,
                           "message": f"Le champ « {label} » n'est pas renseigné."})
            continue
        previous = fields.setdefault(label.lower(), (value, line))
        if previous[0].lower() != value.lower():
            issues.append({"type": "contradiction", "severity": "haute", "excerpt": line,
                           "message": f"« {label} » a deux valeurs : « {previous[0]} » et « {value} »."})
    # Même événement daté de deux années différentes
    events: dict[str, set[str]] = {}
    for sentence in sentences(text):
        for verb, year in re.findall(r"\b(lancée?|créée?|fondée?|inventée?|découverte?|publiée?)\b[^.]*?\b((?:19|20)\d{2})\b", sentence, re.I):
            events.setdefault(verb.lower().rstrip("e"), set()).add(year)
    for verb, years in events.items():
        if len(years) > 1:
            issues.append({"type": "incohérence", "severity": "moyenne", "excerpt": "",
                           "message": f"Plusieurs années associées à « {verb} » : {', '.join(sorted(years))}. À vérifier."})
    for marker in re.findall(r"\b(TODO|XXX|à compléter|à définir)\b|\?\?\?", text, re.I):
        if marker and not any(marker.lower() in i["excerpt"].lower() for i in issues):
            issues.append({"type": "manquant", "severity": "moyenne", "excerpt": marker,
                           "message": f"Mention « {marker} » restée dans le texte."})
    return issues


def correct(text: str) -> list[dict]:
    """Propose des remplacements ligne par ligne, sans modifier le texte."""
    changes = []
    for line in paragraphs(text):
        fixed, reasons = line, []
        for pattern, replacement, reason in FIXES:
            fixed, count = re.subn(pattern, replacement, fixed, flags=re.I)
            if count:
                reasons.append(reason)
        if fixed != line:
            changes.append({"original": line, "replacement": fixed, "reason": ", ".join(reasons)})
    return changes


def search(text: str, question: str, limit: int = 3) -> list[dict]:
    """Agent de recherche : passages qui partagent le plus de mots avec la question."""
    wanted = {w for w in words(question) if w not in STOP and len(w) > 2}
    scored = []
    for number, passage in enumerate(paragraphs(text), 1):
        score = sum(1 for w in words(passage) if w in wanted)
        if score:
            scored.append((score, number, passage))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [{"paragraph": n, "text": p[:600]} for _, n, p in scored[:limit]]


def fields(text: str) -> list[dict]:
    """Lignes « Libellé : valeur » transformées en champs ; les doublons restent visibles."""
    found = []
    for line in paragraphs(text):
        match = re.match(r"^[-*•\s]*([^:.!?]{2,40}?)\s*:\s*(.*)$", line)
        if match:
            found.append({"label": match.group(1).strip(), "value": match.group(2).strip() or "(non renseigné)"})
    return found[:30]


def summarize(text: str) -> dict:
    keywords = set(analyze(text)["keywords"])
    sents = sentences(text)
    ranked = sorted(range(len(sents)), key=lambda i: -sum(w in keywords for w in words(sents[i])))
    points = [sents[i] for i in sorted(ranked[:4])]
    return {"title": (paragraphs(text) or ["Document"])[0][:80], "summary": " ".join(points[:2]),
            "key_points": points, "fields": fields(text)}
