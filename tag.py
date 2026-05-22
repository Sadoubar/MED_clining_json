"""
03_AUDIT_AND_TAG.py
───────────────────
Audit qualité + Tagging V2 combinés avec GPT-5.4 nano.

Pour chaque question :
  1. Évalue la qualité : KEEP, FIX (correction mineure), ou REJECT
  2. Si KEEP/FIX → classifie selon taxonomie V2 (mode + type_question + type)

Sortie unique :
  output/tagged_v2.jsonl     → questions conservées et taguées
  output/audit_rejected.jsonl → questions rejetées avec raison

Usage :
    python 03_audit_and_tag.py --test 100   # Test sur 100 questions
    python 03_audit_and_tag.py --full        # Full run sur tout
    python 03_audit_and_tag.py --resume      # Reprendre après interruption
"""

import json
import os
import sys
import time
import argparse
import random
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

try:
    from openai import OpenAI
    from dotenv import load_dotenv
except ImportError:
    print("❌ Modules manquants. Installe :")
    print("   pip install openai python-dotenv")
    sys.exit(1)


# ───────────────────────── CONFIG ─────────────────────────

INPUT_FILE = Path("output/cleaned_v2.jsonl")
OUTPUT_TAGGED = Path("output/tagged_v2.jsonl")
OUTPUT_REJECTED = Path("output/audit_rejected.jsonl")
CHECKPOINT_FILE = Path("output/.audit_checkpoint.json")
ERRORS_FILE = Path("output/audit_errors.jsonl")
REPORT_FILE = Path("output/audit_report.md")

MODEL = "gpt-5.4-nano"
PARALLEL_WORKERS = 10
CHECKPOINT_INTERVAL = 100

# Tarifs GPT-5.4 nano (USD per 1M tokens)
PRICE_INPUT = 0.20
PRICE_CACHED = 0.02
PRICE_OUTPUT = 1.50


# ─────────────────── TAXONOMIE V2 FIGÉE ───────────────────

MODES_AUTORISES = {
    "patient", "pedagogique", "protocolaire", "diagnostique", "sante_publique"
}
TYPES_QUESTION_AUTORISES = {
    "posologie", "choix_therapeutique", "adaptation_thera",
    "criteres_decision", "signes_diagnostic", "mecanisme_definition",
    "protocole_procedure"
}
TYPES_AUTORISES = {
    "clinical_medecin", "education", "public_health"
}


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
  - Slot non rempli : "concernant prévention transmission ?", "cas de promotion de la santé"
  - Concept abstrait utilisé comme pathologie : "investigation d'alerte choléra"
  - Médicament/lieu/acte technique mis comme pathologie : "cas de Ringer Lactate"
  - Question trop vague pour répondre : "Schéma standard recommandé pour [pathologie] ?" SANS préciser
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


# ───────────────────── UTILITAIRES ─────────────────────

def charger_jsonl(filepath):
    items = []
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return items


def sauvegarder_checkpoint(processed_ids):
    with open(CHECKPOINT_FILE, "w", encoding="utf-8") as f:
        json.dump({"processed_ids": list(processed_ids)}, f)


def charger_checkpoint():
    if not CHECKPOINT_FILE.exists():
        return set()
    try:
        with open(CHECKPOINT_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f).get("processed_ids", []))
    except Exception:
        return set()


def valider_reponse(data):
    """Valide la réponse selon la décision."""
    if not isinstance(data, dict):
        return False, "pas un dict"

    decision = data.get("decision")
    if decision not in ("KEEP", "FIX", "REJECT"):
        return False, f"decision invalide: {decision}"

    if decision == "REJECT":
        if not data.get("reject_reason"):
            return False, "reject_reason manquant"
        return True, "ok"

    # KEEP ou FIX → vérif taxonomie
    mode = data.get("mode_interrogation")
    type_q = data.get("type_question")
    type_ = data.get("type")

    if mode not in MODES_AUTORISES:
        return False, f"mode invalide: {mode}"
    if type_q not in TYPES_QUESTION_AUTORISES:
        return False, f"type_question invalide: {type_q}"
    if type_ not in TYPES_AUTORISES:
        return False, f"type invalide: {type_}"

    if mode == "patient" and type_ != "clinical_medecin":
        return False, "incohérence mode=patient type=!clinical_medecin"
    if mode == "sante_publique" and type_ != "public_health":
        return False, "incohérence mode=sante_publique type=!public_health"
    if mode == "pedagogique" and type_ != "education":
        return False, "incohérence mode=pedagogique type=!education"

    if decision == "FIX" and not data.get("question_fixed"):
        return False, "question_fixed manquant pour FIX"

    return True, "ok"


def traiter_une_question(client, question_text, question_id, max_retries=2):
    """Retourne (data_dict, error_msg, usage_dict)."""
    last_error = None

    for attempt in range(max_retries + 1):
        try:
            response = client.chat.completions.create(
                model=MODEL,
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
                last_error = f"validation_failed (try {attempt+1}): {err}"
                if attempt < max_retries:
                    time.sleep(0.5)
                    continue
                return None, last_error, response.usage.model_dump()

            return data, None, response.usage.model_dump()

        except json.JSONDecodeError as e:
            last_error = f"json_invalid (try {attempt+1}): {e}"
            if attempt < max_retries:
                time.sleep(0.5)
                continue
        except Exception as e:
            last_error = f"api_error (try {attempt+1}): {type(e).__name__}: {e}"
            if attempt < max_retries:
                time.sleep(1)
                continue

    return None, last_error, None


def calculer_cout(usages):
    total_input = sum(u.get("prompt_tokens", 0) for u in usages if u)
    total_cached = sum(
        u.get("prompt_tokens_details", {}).get("cached_tokens", 0)
        for u in usages if u
    )
    total_output = sum(u.get("completion_tokens", 0) for u in usages if u)
    input_uncached = total_input - total_cached
    cost = (
        (input_uncached / 1_000_000) * PRICE_INPUT
        + (total_cached / 1_000_000) * PRICE_CACHED
        + (total_output / 1_000_000) * PRICE_OUTPUT
    )
    return {
        "input_tokens": total_input,
        "cached_tokens": total_cached,
        "output_tokens": total_output,
        "cost_usd": cost
    }


# ─────────────────────── PIPELINE ───────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", type=int, default=None)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()

    if not (args.test or args.full or args.resume):
        print("❌ Précise un mode : --test 100 / --full / --resume")
        sys.exit(1)

    load_dotenv()
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        print("❌ OPENAI_API_KEY manquante dans .env")
        sys.exit(1)

    client = OpenAI(api_key=api_key)

    if not INPUT_FILE.exists():
        print(f"❌ Fichier introuvable : {INPUT_FILE}")
        sys.exit(1)

    print(f"\n{'='*80}")
    print(f"  AUDIT + TAGGING V2 — GPT-5.4 nano")
    print(f"{'='*80}\n")

    questions = charger_jsonl(INPUT_FILE)
    print(f"📂 {len(questions)} questions chargées depuis {INPUT_FILE}")

    processed_ids = set()
    if args.resume:
        processed_ids = charger_checkpoint()
        print(f"♻️  Reprise : {len(processed_ids)} déjà traitées")

    a_traiter = [q for q in questions if q["id"] not in processed_ids]

    if args.test:
        random.seed(42)
        if len(a_traiter) > args.test:
            a_traiter = random.sample(a_traiter, args.test)
        OUT_TAGGED = Path("output/tagged_v2_test.jsonl")
        OUT_REJECTED = Path("output/audit_rejected_test.jsonl")
        print(f"🧪 Mode TEST : {len(a_traiter)} questions")
    else:
        OUT_TAGGED = OUTPUT_TAGGED
        OUT_REJECTED = OUTPUT_REJECTED
        print(f"🚀 Mode FULL : {len(a_traiter)} questions à traiter")

    if not a_traiter:
        print("✅ Tout est déjà traité.")
        return

    n = len(a_traiter)
    cost_estime = n * 0.0003
    print(f"💰 Coût estimé : ~${cost_estime:.2f}\n")

    if args.full and n > 500:
        ans = input(f"⚠️  Lancer le full run sur {n} questions ? (y/n) : ").strip().lower()
        if ans != "y":
            print("Annulé.")
            return

    print(f"⚙️  {PARALLEL_WORKERS} workers parallèles\n")

    usages = []
    start_time = time.time()

    mode = "a" if args.resume and OUT_TAGGED.exists() else "w"

    tagged_handle = open(OUT_TAGGED, mode, encoding="utf-8")
    rejected_handle = open(OUT_REJECTED, mode, encoding="utf-8")
    errors_handle = open(ERRORS_FILE, mode, encoding="utf-8")

    completed = 0
    kept_count = 0
    fixed_count = 0
    rejected_count = 0
    error_count = 0

    try:
        with ThreadPoolExecutor(max_workers=PARALLEL_WORKERS) as executor:
            future_to_q = {
                executor.submit(traiter_une_question, client, q["question"], q["id"]): q
                for q in a_traiter
            }

            for future in as_completed(future_to_q):
                q = future_to_q[future]
                data, err, usage = future.result()
                completed += 1

                if usage:
                    usages.append(usage)

                if data:
                    decision = data["decision"]
                    if decision == "KEEP":
                        entry = {
                            "id": q["id"],
                            "question": q["question"],
                            "mode_interrogation": data["mode_interrogation"],
                            "type_question": data["type_question"],
                            "type": data["type"],
                            "audit": "kept"
                        }
                        tagged_handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
                        tagged_handle.flush()
                        kept_count += 1
                    elif decision == "FIX":
                        entry = {
                            "id": q["id"],
                            "question": data["question_fixed"],
                            "original": q["question"],
                            "mode_interrogation": data["mode_interrogation"],
                            "type_question": data["type_question"],
                            "type": data["type"],
                            "audit": "fixed"
                        }
                        tagged_handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
                        tagged_handle.flush()
                        fixed_count += 1
                    else:  # REJECT
                        entry = {
                            "id": q["id"],
                            "question": q["question"],
                            "reject_reason": data["reject_reason"]
                        }
                        rejected_handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
                        rejected_handle.flush()
                        rejected_count += 1

                    processed_ids.add(q["id"])
                else:
                    err_entry = {
                        "id": q["id"],
                        "question": q["question"],
                        "error": err
                    }
                    errors_handle.write(json.dumps(err_entry, ensure_ascii=False) + "\n")
                    errors_handle.flush()
                    error_count += 1

                if completed % 25 == 0 or completed == n:
                    elapsed = time.time() - start_time
                    rate = completed / elapsed
                    eta = (n - completed) / rate if rate > 0 else 0
                    cost_so_far = calculer_cout(usages)["cost_usd"]
                    print(f"   [{completed:5d}/{n}] K{kept_count} F{fixed_count} "
                          f"R{rejected_count} ✗{error_count} | "
                          f"{rate:.1f}q/s | ETA {eta:.0f}s | ${cost_so_far:.3f}")

                if completed % CHECKPOINT_INTERVAL == 0:
                    sauvegarder_checkpoint(processed_ids)

    except KeyboardInterrupt:
        print("\n\n⚠️  Interruption — sauvegarde checkpoint")
        sauvegarder_checkpoint(processed_ids)
        tagged_handle.close()
        rejected_handle.close()
        errors_handle.close()
        print(f"   Reprends avec : python {sys.argv[0]} --resume")
        sys.exit(0)

    tagged_handle.close()
    rejected_handle.close()
    errors_handle.close()
    sauvegarder_checkpoint(processed_ids)

    elapsed = time.time() - start_time
    cout = calculer_cout(usages)

    print(f"\n{'='*80}")
    print(f"  ✅ TERMINÉ")
    print(f"{'='*80}")
    print(f"  Traité     : {completed}")
    print(f"  🟢 KEEP    : {kept_count} ({100*kept_count/completed:.1f}%)")
    print(f"  🟡 FIX     : {fixed_count} ({100*fixed_count/completed:.1f}%)")
    print(f"  🔴 REJECT  : {rejected_count} ({100*rejected_count/completed:.1f}%)")
    print(f"  ❌ ERREUR  : {error_count} ({100*error_count/completed:.1f}%)")
    print(f"  ─────────────────────")
    print(f"  Conservés  : {kept_count + fixed_count} ({100*(kept_count+fixed_count)/completed:.1f}%)")
    print(f"  Durée      : {elapsed:.1f} s ({completed/elapsed:.1f} q/s)")
    print(f"  Tokens IN  : {cout['input_tokens']:,} (cached: {cout['cached_tokens']:,})")
    print(f"  Tokens OUT : {cout['output_tokens']:,}")
    print(f"  💰 COÛT    : ${cout['cost_usd']:.4f}")
    print(f"  📁 Taguées : {OUT_TAGGED}")
    print(f"  📁 Rejets  : {OUT_REJECTED}")
    if error_count > 0:
        print(f"  📁 Erreurs : {ERRORS_FILE}")
    print(f"{'='*80}\n")

    # Distribution + rapport
    if kept_count + fixed_count > 0:
        results = charger_jsonl(OUT_TAGGED)
        modes = Counter(r["mode_interrogation"] for r in results)
        types_q = Counter(r["type_question"] for r in results)
        types = Counter(r["type"] for r in results)

        print("📊 Distribution des classifications :\n")
        print(f"  mode_interrogation :")
        for k, v in modes.most_common():
            print(f"    {k:18s} : {v:5d} ({100*v/len(results):.1f}%)")
        print(f"\n  type_question :")
        for k, v in types_q.most_common():
            print(f"    {k:25s} : {v:5d} ({100*v/len(results):.1f}%)")
        print(f"\n  type :")
        for k, v in types.most_common():
            print(f"    {k:20s} : {v:5d} ({100*v/len(results):.1f}%)")

        with open(REPORT_FILE, "w", encoding="utf-8") as f:
            f.write("# Rapport audit + tagging V2\n\n")
            f.write(f"- Total traité : **{completed}**\n")
            f.write(f"- KEEP : {kept_count}\n")
            f.write(f"- FIX : {fixed_count}\n")
            f.write(f"- REJECT : {rejected_count}\n")
            f.write(f"- Erreurs : {error_count}\n")
            f.write(f"- Durée : {elapsed:.1f} s\n")
            f.write(f"- Coût : **${cout['cost_usd']:.4f}**\n\n")

            f.write("## Distribution mode_interrogation\n\n")
            for k, v in modes.most_common():
                f.write(f"- {k} : {v} ({100*v/len(results):.1f}%)\n")
            f.write("\n## Distribution type_question\n\n")
            for k, v in types_q.most_common():
                f.write(f"- {k} : {v} ({100*v/len(results):.1f}%)\n")
            f.write("\n## Distribution type\n\n")
            for k, v in types.most_common():
                f.write(f"- {k} : {v} ({100*v/len(results):.1f}%)\n")

            # Top raisons de rejet
            rejected = charger_jsonl(OUT_REJECTED)
            if rejected:
                f.write("\n## Top raisons de rejet\n\n")
                reasons = Counter(r["reject_reason"][:50] for r in rejected)
                for k, v in reasons.most_common(15):
                    f.write(f"- {k} : {v}\n")

            # Échantillons
            f.write("\n## Échantillon 30 questions KEEP/FIX taguées\n\n")
            sample = random.sample(results, min(30, len(results)))
            for r in sample:
                marker = "✏️" if r.get("audit") == "fixed" else " "
                f.write(f"- {marker} `{r['mode_interrogation']:14s}` / "
                        f"`{r['type_question']:22s}` / "
                        f"`{r['type']:18s}` — {r['question'][:80]}\n")

            if rejected:
                f.write("\n## Échantillon 20 questions REJECT\n\n")
                rsample = random.sample(rejected, min(20, len(rejected)))
                for r in rsample:
                    f.write(f"- `{r['reject_reason'][:40]}` — {r['question'][:80]}\n")

        print(f"\n📄 Rapport : {REPORT_FILE}")


if __name__ == "__main__":
    main()
