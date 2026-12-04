"""Agents spécialisés et orchestrateur.

Chaque agent a un rôle unique. S'il ne peut pas utiliser le LLM, il bascule sur
les règles locales et le signale dans le journal renvoyé à l'interface.
"""
import time

import llm, rules

MAX_LLM_CHARS = 9000  # reste sous le quota gratuit par minute


class Run:
    """Journal d'une exécution : quel agent, quel moteur, quelle durée."""

    def __init__(self, text: str):
        self.text = text
        self.log: list[dict] = []
        self.warnings: list[str] = []
        if llm.available() and len(text) > MAX_LLM_CHARS:
            self.warnings.append(f"Document long : l'IA n'a lu que les {MAX_LLM_CHARS} premiers caractères.")

    def document(self) -> str:
        return f"<document>\n{self.text[:MAX_LLM_CHARS]}\n</document>"

    async def agent(self, name, system, user, parse, fallback):
        start = time.perf_counter()
        engine = "IA"
        try:
            result = parse(await llm.ask_json(system, user))
        except llm.LLMError as exc:
            engine, result = "règles locales", fallback()
            warning = f"Mode secours ({exc})."
            if warning not in self.warnings:
                self.warnings.append(warning)
        self.note(name, engine, start)
        return result

    def note(self, name, engine, start):
        self.log.append({"agent": name, "engine": engine, "ms": round((time.perf_counter() - start) * 1000)})


def _strings(value) -> list[str]:
    return [str(v) for v in value if isinstance(v, (str, int, float))] if isinstance(value, list) else []


def _changes(data: dict, text: str) -> list[dict]:
    """Ne garde que les modifications dont le texte d'origine existe vraiment."""
    changes, taken = [], []
    for item in data.get("changes") or []:
        if not isinstance(item, dict):
            continue
        original, replacement = str(item.get("original", "")), str(item.get("replacement", ""))
        start = text.find(original) if original else -1
        end = start + len(original)
        if start < 0 or original == replacement or any(start < e and s < end for s, e in taken):
            continue
        taken.append((start, end))
        changes.append({"original": original, "replacement": replacement, "reason": str(item.get("reason", ""))})
    return changes


async def analyzer(run: Run) -> dict:
    base = rules.analyze(run.text)

    def parse(data):
        return {**base, "theme": str(data.get("theme") or base["theme"]), "type": str(data.get("type") or "document"),
                **{k: _strings(data.get(k)) or base[k] for k in ("structure", "entities", "dates", "keywords")}}

    return await run.agent(
        "Analyse",
        "Tu es l'agent d'analyse documentaire. Clés : theme (phrase courte), type, structure (liste des parties), "
        "entities (liste), dates (liste), keywords (liste, 8 maximum). Réponds en français.",
        run.document(), parse, lambda: base)


async def verifier(run: Run) -> list[dict]:
    local = rules.check(run.text)

    def parse(data):
        found = []
        for item in data.get("issues") or []:
            if isinstance(item, dict) and item.get("message"):
                kind, severity = str(item.get("type", "")), str(item.get("severity", ""))
                found.append({"type": kind if kind in ("contradiction", "manquant", "incohérence") else "incohérence",
                              "severity": severity if severity in ("haute", "moyenne", "faible") else "moyenne",
                              "message": str(item["message"]), "excerpt": str(item.get("excerpt", ""))})
        # Les champs vides repérés par les règles sont certains : on les conserve
        for item in local:
            if item["type"] == "manquant" and not any(item["excerpt"] in f["excerpt"] for f in found):
                found.append(item)
        return found

    found = await run.agent(
        "Vérification",
        "Tu es l'agent de vérification. Repère les contradictions internes, informations manquantes et incohérences "
        "(dates, chiffres, noms, chronologie). N'invente rien et ne juge pas le style. Clé : issues, liste d'objets "
        "{type: contradiction|manquant|incohérence, severity: haute|moyenne|faible, message, excerpt (citation exacte)}.",
        run.document(), parse, lambda: local)
    for issue in found:
        position = run.text.find(issue["excerpt"]) if issue["excerpt"] else -1
        issue["paragraph"] = len(rules.paragraphs(run.text[:position + 1])) if position >= 0 else None
    return found


async def corrector(run: Run, instruction: str, selection: str = "") -> list[dict]:
    target = selection or run.text
    scope = f"Travaille uniquement sur ce passage :\n<document>\n{selection[:MAX_LLM_CHARS]}\n</document>" if selection else run.document()
    return await run.agent(
        "Correction",
        "Tu es l'agent de correction. Applique la demande sans ajouter de faits ni changer le sens. "
        "Réponds avec un objet de la forme {\"changes\": [{\"original\": \"...\", \"replacement\": \"...\", \"reason\": \"...\"}]}. original doit être copié exactement, "
        "caractère pour caractère, depuis le document ; une phrase ou un paragraphe par objet, sans chevauchement.",
        f"Demande : {instruction}\n{scope}",
        lambda data: _changes(data, target), lambda: rules.correct(target))


async def synthesizer(run: Run, issues: list[dict]) -> dict:
    def fallback():
        return rules.summarize(run.text)

    def parse(data):
        return {"title": str(data.get("title") or "Synthèse"), "summary": str(data.get("summary") or ""),
                "key_points": _strings(data.get("key_points")),
                "fields": [{"label": str(f["label"]), "value": str(f.get("value") or "(non renseigné)")}
                           for f in (data.get("fields") if isinstance(data.get("fields"), list) else [])
                           if isinstance(f, dict) and f.get("label")] or rules.fields(run.text)}

    report = await run.agent(
        "Synthèse",
        "Tu es l'agent de synthèse. N'utilise que le document. Clés : title, summary (3 à 5 phrases), "
        "key_points (liste), fields (liste d'objets {label, value} : les informations factuelles du document ; "
        "si deux valeurs se contredisent, garde les deux). Réponds en français.",
        run.document(), parse, fallback)
    report["open_points"] = [i["message"] for i in issues]
    return report


async def analyze_pipeline(text: str) -> dict:
    run = Run(text)
    analysis = await analyzer(run)
    issues = await verifier(run)
    return {"analysis": analysis, "issues": issues, "agents": run.log, "warnings": run.warnings}


def _intent(message: str) -> str:
    lowered = message.lower()
    if any(w in lowered for w in ("corrig", "reformul", "simplifi", "réécri", "raccourci", "améliore", "traduis")):
        return "correct"
    if any(w in lowered for w in ("résum", "synth", "rapport")):
        return "summarize"
    if any(w in lowered for w in ("contradic", "cohéren", "manqu", "vérifi")):
        return "verify"
    return "question"


async def orchestrate(text: str, message: str, selection: str = "") -> dict:
    """L'orchestrateur choisit l'agent à partir de la demande en langage naturel."""
    run = Run(text)
    intent = _intent(message)
    result: dict = {"intent": intent}

    if intent == "correct":
        result["changes"] = await corrector(run, message, selection)
        count = len(result["changes"])
        result["reply"] = (f"{count} modification(s) proposée(s). Acceptez ou refusez chacune." if count
                           else "Aucune modification à proposer.")
        if any(w.startswith("Mode secours") for w in run.warnings):
            result["reply"] += " Les règles locales ne corrigent que la typographie et quelques fautes courantes."
    elif intent == "summarize":
        issues = await verifier(run)
        result["report"] = await synthesizer(run, issues)
        result["reply"] = "La synthèse structurée est prête dans l'onglet Synthèse."
    elif intent == "verify":
        result["issues"] = await verifier(run)
        result["reply"] = f"{len(result['issues'])} point(s) à vérifier, visibles dans l'onglet Diagnostic."
    else:
        start = time.perf_counter()
        passages = rules.search(text, message)
        run.note("Recherche", "règles locales", start)

        def local_answer():
            if not passages:
                return "Je n'ai trouvé aucun passage correspondant dans le document."
            return "Passages les plus proches de votre question :\n" + "\n".join(
                f"§{p['paragraph']} — {p['text']}" for p in passages)

        result["reply"] = await run.agent(
            "Réponse",
            "Tu réponds à une question sur le document, en français, en citant les paragraphes sous la forme §n. "
            "Si l'information n'y figure pas, dis-le. Clé : answer.",
            f"Question : {message}\n<document>\n" + "\n".join(
                f"§{i} {p}" for i, p in enumerate(rules.paragraphs(text), 1))[:MAX_LLM_CHARS] + "\n</document>",
            lambda data: str(data.get("answer") or local_answer()), local_answer)

    result.update(agents=run.log, warnings=run.warnings)
    return result


async def indices(text: str) -> dict:
    """Module « Info ou intox » : l'IA aide à douter, elle ne décide pas de la vérité."""
    try:
        data = await llm.ask_json(
            "Tu aides à exercer l'esprit critique. Ne dis jamais si le texte est vrai ou faux et n'invente aucune source. "
            "Réponds en français avec un objet : claims (affirmations à vérifier), techniques (procédés de persuasion "
            "visibles dans le texte), questions (questions à se poser). Trois éléments maximum par liste.",
            f"<document>\n{text}\n</document>")
    except llm.LLMError:
        return {"available": False}
    result = {k: _strings(data.get(k))[:3] for k in ("claims", "techniques", "questions")}
    return {"available": any(result.values()), **result}
