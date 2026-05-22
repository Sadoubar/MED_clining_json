"""
Client LLM partage : prompt systeme, appel API, validation, calcul de cout.
Utilise par step_3 (audit+tag) et step_4 (complementaires).
"""

import json
import os
import sys
import time

try:
    from openai import OpenAI
    from dotenv import load_dotenv
except ImportError:
    print("Modules manquants. Installe : pip install openai python-dotenv")
    sys.exit(1)

from . import config


# ── Prompt systeme (audit + classification) ──────────────────

SYSTEM_PROMPT = """Tu es un expert médical chargé d'auditer ET classifier des questions médicales.

═══════════════════════════════════════════════════════════════
ÉTAPE 1 — JUGEMENT QUALITÉ (decision)
═══════════════════════════════════════════════════════════════

Évalue chaque question :

"KEEP" : Question médicalement valide et claire
  - Cas patient avec contexte concret OU
  - Question pédagogique propre sur sujet médical défini OU
  - Question protocolaire/diagnostique cohérente

"FIX" : Question récupérable avec correction mineure
  - Double "?" (au milieu et à la fin) → unifier
  - Faute grammaticale mineure ("de anémie" → "d'anémie")
  - Espaces parasites
  → Tu fournis la version corrigée dans "question_fixed"

"REJECT" : Question à éliminer (impossible à répondre médicalement)
  - Slot non rempli : "concernant prévention transmission ?"
  - Concept abstrait utilisé comme pathologie : "investigation d'alerte choléra"
  - Médicament/lieu/acte technique mis comme pathologie : "cas de Ringer Lactate"
  - Question trop vague pour répondre : "Schéma standard recommandé pour [pathologie] ?"
  - Phrase tronquée ou syntaxe cassée
  - Identifiants suspects résiduels (variante N, option N)
  → Tu fournis la raison dans "reject_reason"

═══════════════════════════════════════════════════════════════
ÉTAPE 2 — CLASSIFICATION TAXONOMIQUE (si KEEP ou FIX)
═══════════════════════════════════════════════════════════════

mode_interrogation ∈ {
  "patient"        : Soignant avec patient devant lui (profil concret : âge/poids/antécédents)
  "pedagogique"    : Apprentissage/révision sans patient
  "protocolaire"   : Référentiel/protocole standard, "froid"
  "diagnostique"   : Orientation devant un syndrome
  "sante_publique" : Population/prévention/épidémio
}

type_question ∈ {
  "posologie"            : Dose/voie/fréquence/durée
  "choix_therapeutique"  : Sélection 1ère intention SANS contrainte
  "adaptation_thera"     : Modification face à contrainte (allergie, IR, grossesse, comorbidité)
  "criteres_decision"    : Quand référer/arrêter/escalader/agir
  "signes_diagnostic"    : Reconnaître/diagnostiquer/identifier
  "mecanisme_definition" : Comprendre/expliquer/définir
  "protocole_procedure"  : Séquence d'étapes/schéma standardisé
}

type ∈ {
  "clinical_medecin"  : Question liée à patient ou décision clinique
  "education"         : Apprentissage/formation
  "public_health"     : Santé publique/population
}

RÈGLES DE COHÉRENCE OBLIGATOIRES :
1. mode=patient        → type=clinical_medecin
2. mode=sante_publique → type=public_health
3. mode=pedagogique    → type=education
4. mode=diagnostique   : avec patient → clinical_medecin, sinon → education
5. mode=protocolaire   : usage clinique → clinical_medecin, sinon → education

═══════════════════════════════════════════════════════════════
FORMAT DE SORTIE — JSON UNIQUEMENT
═══════════════════════════════════════════════════════════════

Si KEEP :
{
  "decision": "KEEP",
  "mode_interrogation": "...",
  "type_question": "...",
  "type": "..."
}

Si FIX :
{
  "decision": "FIX",
  "question_fixed": "version corrigée",
  "mode_interrogation": "...",
  "type_question": "...",
  "type": "..."
}

Si REJECT :
{
  "decision": "REJECT",
  "reject_reason": "raison concise"
}

Aucun préambule, aucun markdown, aucune explication. JSON pur uniquement."""


# ── Client ───────────────────────────────────────────────────

def init_client() -> OpenAI:
    """Initialise le client OpenAI depuis .env."""
    load_dotenv()
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        print("OPENAI_API_KEY manquante dans .env")
        sys.exit(1)
    return OpenAI(api_key=api_key)


# ── Validation ───────────────────────────────────────────────

def valider_reponse(data: dict) -> tuple[bool, str]:
    """Valide la reponse LLM selon la decision et la taxonomie."""
    if not isinstance(data, dict):
        return False, "pas un dict"

    decision = data.get("decision")
    if decision not in ("KEEP", "FIX", "REJECT"):
        return False, f"decision invalide: {decision}"

    if decision == "REJECT":
        if not data.get("reject_reason"):
            return False, "reject_reason manquant"
        return True, "ok"

    # KEEP ou FIX : verifier taxonomie
    mode = data.get("mode_interrogation")
    type_q = data.get("type_question")
    type_ = data.get("type")

    if mode not in config.MODES_AUTORISES:
        return False, f"mode invalide: {mode}"
    if type_q not in config.TYPES_QUESTION_AUTORISES:
        return False, f"type_question invalide: {type_q}"
    if type_ not in config.TYPES_AUTORISES:
        return False, f"type invalide: {type_}"

    # Coherence
    if mode == "patient" and type_ != "clinical_medecin":
        return False, "incoherence mode=patient type!=clinical_medecin"
    if mode == "sante_publique" and type_ != "public_health":
        return False, "incoherence mode=sante_publique type!=public_health"
    if mode == "pedagogique" and type_ != "education":
        return False, "incoherence mode=pedagogique type!=education"

    if decision == "FIX" and not data.get("question_fixed"):
        return False, "question_fixed manquant pour FIX"

    return True, "ok"


# ── Appel LLM ────────────────────────────────────────────────

def traiter_question(client: OpenAI, question_text: str) -> tuple[dict | None, str | None, dict | None]:
    """
    Audit + classifie une question via LLM.

    Returns:
        (data, error, usage) — data est None si erreur.
    """
    last_error = None

    for attempt in range(config.MAX_RETRIES + 1):
        try:
            response = client.chat.completions.create(
                model=config.MODEL,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": f"Question: {question_text}\n\nAudit + classifie en JSON."}
                ],
                response_format={"type": "json_object"},
                temperature=0,
                max_completion_tokens=200,
            )

            content = response.choices[0].message.content.strip()
            data = json.loads(content)

            valid, err = valider_reponse(data)
            if not valid:
                last_error = f"validation_failed (try {attempt + 1}): {err}"
                if attempt < config.MAX_RETRIES:
                    time.sleep(0.5)
                    continue
                return None, last_error, response.usage.model_dump()

            return data, None, response.usage.model_dump()

        except json.JSONDecodeError as e:
            last_error = f"json_invalid (try {attempt + 1}): {e}"
            if attempt < config.MAX_RETRIES:
                time.sleep(0.5)
        except Exception as e:
            last_error = f"api_error (try {attempt + 1}): {type(e).__name__}: {e}"
            if attempt < config.MAX_RETRIES:
                time.sleep(1)

    return None, last_error, None


# ── Cout ─────────────────────────────────────────────────────

def calculer_cout(usages: list[dict]) -> dict:
    """Calcule le cout total a partir des usages API."""
    total_input = sum(u.get("prompt_tokens", 0) for u in usages if u)
    total_cached = sum(
        u.get("prompt_tokens_details", {}).get("cached_tokens", 0)
        for u in usages if u
    )
    total_output = sum(u.get("completion_tokens", 0) for u in usages if u)
    input_uncached = total_input - total_cached
    cost = (
        (input_uncached / 1_000_000) * config.PRICE_INPUT
        + (total_cached / 1_000_000) * config.PRICE_CACHED
        + (total_output / 1_000_000) * config.PRICE_OUTPUT
    )
    return {
        "input_tokens": total_input,
        "cached_tokens": total_cached,
        "output_tokens": total_output,
        "cost_usd": cost,
    }
