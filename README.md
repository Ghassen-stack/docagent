# DocAgent — assistant documentaire multi-agents

Défi « DocAgent: Intelligent Multi-Agent Document Editing System », Nuit de l'Info 2026.

## Fonctions
- Texte collé ou import PDF, DOCX, TXT, MD
- Analyse : thème, structure, entités, dates, mots-clés
- Demandes en langage naturel (corriger, reformuler, simplifier, vérifier, résumer, questionner)
- Contradictions, informations manquantes et incohérences, avec le paragraphe quand il est localisable
- Chaque modification est affichée avant/après, puis acceptée ou refusée
- Fiche structurée (champs et valeurs), problèmes cliquables, glisser-déposer
- Synthèse structurée et export DOCX, PDF, JSON, TXT
- Fiches du musée (sujet national) chargeables en un clic

## Architecture
```
Navigateur (HTML/CSS/JS) -> FastAPI -> Orchestrateur
                                         ├ Analyse
                                         ├ Vérification (LLM + règles)
                                         ├ Correction
                                         ├ Synthèse
                                         └ Recherche (mots communs) -> Réponse
```
- L'orchestrateur choisit l'agent selon des mots-clés de la demande.
- LLM : API Groq (modèle réglable avec `GROQ_MODEL`).
- Sans clé ou en cas de panne, des règles locales prennent le relais (capacités limitées, signalées à l'écran).

## Lancer
```
pip install -r requirements.txt
uvicorn main:app --reload
```
Puis ouvrir http://127.0.0.1:8000. Pour activer l'IA, définir la variable d'environnement `GROQ_API_KEY`.

## Déployer sur Render
New > Web Service > dépôt GitHub.
- Build : `pip install -r requirements.txt`
- Start : `uvicorn main:app --host 0.0.0.0 --port $PORT`
- Environment : `GROQ_API_KEY`

## Sécurité et limites
- La clé reste sur le serveur ; ne jamais la mettre dans le dépôt.
- Aucun document n'est enregistré. Avec l'IA activée, le texte est envoyé à Groq.
- 5 Mo par fichier, 50 pages PDF, 40 000 caractères ; l'IA lit les 9 000 premiers.
- Pas d'OCR : les PDF scannés ne sont pas lus. La mise en forme d'origine n'est pas conservée.
- L'outil ne certifie pas les faits.

## Tests
`python -m unittest test_app`
