"""
04_INTEGRATE_COMPLEMENTARY.py
─────────────────────────────
Intègre les nouvelles questions complémentaires au dataset existant.

Pipeline complet :
  1. Lecture questions_complementaires_2000.jsonl
  2. Filtre longueur + dédup (vs questions existantes !)
  3. Audit + tagging V2 avec GPT-5.4 nano
  4. Fusion avec tagged_v2.jsonl existant
  5. Sortie finale : tagged_v2_FINAL.jsonl

Usage :
    python 04_integrate_complementary.py --test 50    # test sur 50 nouvelles
    python 04_integrate_complementary.py --full        # full run
    python 04_integrate_complementary.py --resume      # reprendre

Prérequis :
    - questions_complementaires_2000.jsonl à la racine
    - output/tagged_v2.jsonl existant (résultat du tagging précédent)
    - .env avec OPENAI_API_KEY
"""

import json
import os
import sys
import re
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
    print("❌ Installe : pip install openai python-dotenv")
    sys.exit(1)

# ───────────────────────── CONFIG ─────────────────────────

INPUT_NEW = Path("questions_complementaires_2000.jsonl")
EXISTING_TAGGED = Path("output/tagged_v2.jsonl")

OUTPUT_DIR = Path("output")
OUTPUT_DIR.mkdir(exist_ok=True)

OUTPUT_CLEAN = OUTPUT_DIR / "complementaires_clean.jsonl"
OUTPUT_TAGGED = OUTPUT_DIR / "tagged_v2_complementaires.jsonl"
OUTPUT_REJECTED = OUTPUT_DIR / "rejected_complementaires.jsonl"
OUTPUT_FINAL = OUTPUT_DIR / "tagged_v2_FINAL.jsonl"
CHECKPOINT_FILE = OUTPUT_DIR / ".complementary_checkpoint.json"
ERRORS_FILE = OUTPUT_DIR / "complementary_errors.jsonl"
REPORT_FILE = OUTPUT_DIR / "final_report.md"

MODEL = "gpt-5.4-nano"
PARALLEL_WORKERS = 10
CHECKPOINT_INTERVAL = 100

MIN_MOTS = 8
MAX_MOTS = 60

PRICE_INPUT = 0.20
PRICE_CACHED = 0.02
PRICE_OUTPUT = 1.50

# ─────────────────── TAXONOMIE V2 ───────────────────

MODES_AUTORISES = {
    "patient", "pedagogique", "protocolaire", "diagnostique", "sante_publique"
}
TYPES_QUESTION_AUTORISES = {
    "posologie", "choix_therapeutique", "adaptation_thera",
    "criteres_decision", "signes_diagnostic", "mecanisme_definition",
    "protocole_procedure"
}
TYPES_AUTORISES = {"clinical_medecin", "education", "public_health"}

SYSTEM_PROMPT = """Tu es un expert médical chargé d'auditer ET classifier des questions médicales.

ÉTAPE 1 — JUGEMENT QUALITÉ
"KEEP" : Question médicalement valide
"FIX" : Récupérable avec correction mineure (double ?, faute) → fournis "question_fixed"
"REJECT" : À éliminer → fournis "reject_reason"

Rejette si :
- Slot non rempli ("concernant X" sans précision)
- Concept abstrait comme pathologie ("investigation d'alerte")
- Médicament/lieu/acte technique comme pathologie ("cas de Ringer Lactate")
- Question trop vague pour répondre
- Phrase tronquée / syntaxe cassée
- Identifiants suspects résiduels (variante N, option N)

ÉTAPE 2 — CLASSIFICATION (si KEEP/FIX)

mode_interrogation ∈ {
  "patient": soignant avec patient devant lui (profil concret: âge/poids/antécédent)
  "pedagogique": apprentissage sans patient
  "protocolaire": référentiel/protocole "froid"
  "diagnostique": orientation devant syndrome
  "sante_publique": population/prévention
}

type_question ∈ {
  "posologie": dose/voie/fréquence/durée
  "choix_therapeutique": sélection 1ère intention SANS contrainte
  "adaptation_thera": modification face à contrainte
  "criteres_decision": quand référer/arrêter/escalader
  "signes_diagnostic": reconnaître/diagnostiquer
  "mecanisme_definition": comprendre/expliquer
  "protocole_procedure": séquence d'étapes
}

type ∈ {"clinical_medecin", "education", "public_health"}

COHÉRENCE OBLIGATOIRE :
- mode=patient → type=clinical_medecin
- mode=sante_publique → type=public_health
- mode=pedagogique → type=education

FORMAT JSON UNIQUEMENT :

KEEP: {"decision":"KEEP","mode_interrogation":"...","type_question":"...","type":"..."}
FIX:  {"decision":"FIX","question_fixed":"...","mode_interrogation":"...","type_question":"...","type":"..."}
REJECT: {"decision":"REJECT","reject_reason":"..."}

Aucun markdown, aucun préambule."""


# ─────────────────── UTILITAIRES ───────────────────

def load_jsonl(filepath):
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


def normaliser(q):
    q = q.lower().strip()
    q = re.sub(r"\s+", " ", q)
    q = re.sub(r"[.?!]+$", "", q)
    q = re.sub(r"['']", "'", q)
    q = re.sub(r"[—–\-]", "-", q)
    return q


def save_checkpoint(processed_ids):
    with open(CHECKPOINT_FILE, "w", encoding="utf-8") as f:
        json.dump({"processed_ids": list(processed_ids)}, f)


def load_checkpoint():
    if not CHECKPOINT_FILE.exists():
        return set()
    try:
        return set(json.load(open(CHECKPOINT_FILE, encoding="utf-8")).get("processed_ids", []))
    except Exception:
        return set()


def valider_reponse(data):
    if not isinstance(data, dict):
        return False, "pas un dict"

    decision = data.get("decision")
    if decision not in ("KEEP", "FIX", "REJECT"):
        return False, f"decision invalide: {decision}"

    if decision == "REJECT":
        if not data.get("reject_reason"):
            return False, "reject_reason manquant"
        return True, "ok"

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
        return False, "incohérence mode=patient"
    if mode == "sante_publique" and type_ != "public_health":
        return False, "incohérence mode=sante_publique"
    if mode == "pedagogique" and type_ != "education":
        return False, "incohérence mode=pedagogique"

    if decision == "FIX" and not data.get("question_fixed"):
        return False, "question_fixed manquant"

    return True, "ok"


def traiter_question(client, question_text, max_retries=2):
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
                last_error = f"validation_failed (try {attempt + 1}): {err}"
                if attempt < max_retries:
                    time.sleep(0.5)
                    continue
                return None, last_error, response.usage.model_dump()

            return data, None, response.usage.model_dump()

        except json.JSONDecodeError as e:
            last_error = f"json_invalid (try {attempt + 1}): {e}"
            if attempt < max_retries:
                time.sleep(0.5)
                continue
        except Exception as e:
            last_error = f"api_error (try {attempt + 1}): {type(e).__name__}: {e}"
            if attempt < max_retries:
                time.sleep(1.5)
                continue

    return None, last_error, None


def calculer_cout(usages):
    total_input = sum(u.get("prompt_tokens", 0) for u in usages if u)
    total_cached = sum(u.get("prompt_tokens_details", {}).get("cached_tokens", 0) for u in usages if u)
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


# ───────────────── ÉTAPE 1 : NETTOYAGE ─────────────────

def etape_1_nettoyer(test_n=None):
    """Charge, filtre longueur, dédup interne + vs existing."""
    print(f"\n{'=' * 80}")
    print(f"  ÉTAPE 1 — NETTOYAGE DES NOUVELLES QUESTIONS")
    print(f"{'=' * 80}")

    if not INPUT_NEW.exists():
        print(f"❌ Fichier introuvable : {INPUT_NEW}")
        sys.exit(1)

    # Charger les nouvelles
    new_items = load_jsonl(INPUT_NEW)
    print(f"📂 Nouvelles chargées : {len(new_items)}")

    # Charger les existantes pour dédup
    existing_norm = set()
    if EXISTING_TAGGED.exists():
        existing = load_jsonl(EXISTING_TAGGED)
        for item in existing:
            q = item.get("question", "")
            if q:
                existing_norm.add(normaliser(q))
        print(f"📂 Existantes (pour dédup) : {len(existing_norm)}")

    # Filtre + dédup
    kept = []
    seen_new = set()
    stats = Counter()

    for item in new_items:
        q = item.get("question", "").strip()
        if not q:
            stats["vide"] += 1
            continue

        n_mots = len(q.split())
        if n_mots < MIN_MOTS:
            stats["trop_court"] += 1
            continue
        if n_mots > MAX_MOTS:
            stats["trop_long"] += 1
            continue

        norm = normaliser(q)

        if norm in existing_norm:
            stats["doublon_existant"] += 1
            continue

        if norm in seen_new:
            stats["doublon_interne"] += 1
            continue

        seen_new.add(norm)
        kept.append({
            "id": item.get("id", f"QC{len(kept) + 1:05d}"),
            "question": q
        })

    print(f"\n📊 Filtrage :")
    print(f"   ✅ Conservées        : {len(kept)}")
    print(f"   ❌ Doublons existants: {stats['doublon_existant']}")
    print(f"   ❌ Doublons internes : {stats['doublon_interne']}")
    print(f"   ❌ Trop courtes      : {stats['trop_court']}")
    print(f"   ❌ Trop longues      : {stats['trop_long']}")
    print(f"   ❌ Vides             : {stats['vide']}")

    # Mode test
    if test_n:
        random.seed(42)
        kept = random.sample(kept, min(test_n, len(kept)))
        print(f"\n🧪 Mode TEST : {len(kept)} questions échantillonnées")

    # Écriture
    with open(OUTPUT_CLEAN, "w", encoding="utf-8") as f:
        for item in kept:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")

    print(f"\n💾 Sauvegardé : {OUTPUT_CLEAN}")
    return kept


# ───────────────── ÉTAPE 2 : TAGGING ─────────────────

def etape_2_tagger(questions, resume=False):
    """Audit + tagging via GPT-5.4 nano."""
    print(f"\n{'=' * 80}")
    print(f"  ÉTAPE 2 — AUDIT + TAGGING DES NOUVELLES")
    print(f"{'=' * 80}")

    load_dotenv()
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        print("❌ OPENAI_API_KEY manquante dans .env")
        sys.exit(1)

    client = OpenAI(api_key=api_key)

    processed_ids = load_checkpoint() if resume else set()
    if processed_ids:
        print(f"♻️  Reprise : {len(processed_ids)} déjà traitées")

    a_traiter = [q for q in questions if q["id"] not in processed_ids]

    if not a_traiter:
        print("✅ Tout est déjà traité.")
        return

    n = len(a_traiter)
    cost_estime = n * 0.00027
    print(f"💰 Coût estimé : ~${cost_estime:.2f}")
    print(f"⚙️  {PARALLEL_WORKERS} workers parallèles\n")

    if n > 500:
        ans = input(f"⚠️  Tagger {n} questions ? (y/n) : ").strip().lower()
        if ans != "y":
            print("Annulé.")
            sys.exit(0)

    usages = []
    start_time = time.time()

    mode = "a" if resume else "w"
    tagged_h = open(OUTPUT_TAGGED, mode, encoding="utf-8")
    rejected_h = open(OUTPUT_REJECTED, mode, encoding="utf-8")
    errors_h = open(ERRORS_FILE, mode, encoding="utf-8")

    completed = kept_count = fixed_count = rejected_count = error_count = 0

    try:
        with ThreadPoolExecutor(max_workers=PARALLEL_WORKERS) as executor:
            future_to_q = {
                executor.submit(traiter_question, client, q["question"]): q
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
                        tagged_h.write(json.dumps(entry, ensure_ascii=False) + "\n")
                        tagged_h.flush()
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
                        tagged_h.write(json.dumps(entry, ensure_ascii=False) + "\n")
                        tagged_h.flush()
                        fixed_count += 1
                    else:
                        rejected_h.write(json.dumps({
                            "id": q["id"],
                            "question": q["question"],
                            "reject_reason": data["reject_reason"]
                        }, ensure_ascii=False) + "\n")
                        rejected_h.flush()
                        rejected_count += 1
                    processed_ids.add(q["id"])
                else:
                    errors_h.write(json.dumps({
                        "id": q["id"],
                        "question": q["question"],
                        "error": err
                    }, ensure_ascii=False) + "\n")
                    errors_h.flush()
                    error_count += 1

                if completed % 25 == 0 or completed == n:
                    elapsed = time.time() - start_time
                    rate = completed / elapsed
                    eta = (n - completed) / rate if rate > 0 else 0
                    cost = calculer_cout(usages)["cost_usd"]
                    print(f"   [{completed:5d}/{n}] K{kept_count} F{fixed_count} "
                          f"R{rejected_count} ✗{error_count} | "
                          f"{rate:.1f}q/s | ETA {eta:.0f}s | ${cost:.3f}")

                if completed % CHECKPOINT_INTERVAL == 0:
                    save_checkpoint(processed_ids)

    except KeyboardInterrupt:
        print("\n⚠️  Interruption — checkpoint sauvegardé")
        save_checkpoint(processed_ids)
        tagged_h.close();
        rejected_h.close();
        errors_h.close()
        print(f"   Reprends avec : python {sys.argv[0]} --resume")
        sys.exit(0)

    tagged_h.close();
    rejected_h.close();
    errors_h.close()
    save_checkpoint(processed_ids)

    elapsed = time.time() - start_time
    cout = calculer_cout(usages)

    print(f"\n{'=' * 80}")
    print(f"  ✅ TAGGING TERMINÉ")
    print(f"  KEEP: {kept_count} | FIX: {fixed_count} | REJECT: {rejected_count} | ERR: {error_count}")
    print(f"  Durée: {elapsed:.1f}s | Coût: ${cout['cost_usd']:.4f}")
    print(f"{'=' * 80}")


# ───────────────── ÉTAPE 3 : FUSION FINALE ─────────────────

def etape_3_fusion():
    """Fusionne tagged_v2.jsonl + tagged_v2_complementaires.jsonl."""
    print(f"\n{'=' * 80}")
    print(f"  ÉTAPE 3 — FUSION FINALE")
    print(f"{'=' * 80}")

    existing = load_jsonl(EXISTING_TAGGED) if EXISTING_TAGGED.exists() else []
    new = load_jsonl(OUTPUT_TAGGED) if OUTPUT_TAGGED.exists() else []

    print(f"📂 Existantes : {len(existing)}")
    print(f"📂 Nouvelles  : {len(new)}")

    # Fusion + re-numérotation
    merged = existing + new
    for i, item in enumerate(merged, start=1):
        item["id"] = f"Q{i:05d}"

    with open(OUTPUT_FINAL, "w", encoding="utf-8") as f:
        for item in merged:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")

    print(f"\n💾 Dataset final : {OUTPUT_FINAL}")
    print(f"   → {len(merged)} questions totales")

    # Stats finales
    modes = Counter(r["mode_interrogation"] for r in merged)
    types_q = Counter(r["type_question"] for r in merged)
    types = Counter(r["type"] for r in merged)

    print(f"\n📊 DISTRIBUTION FINALE :\n")
    print(f"  mode_interrogation :")
    for k, v in modes.most_common():
        print(f"    {k:18s} : {v:5d} ({100 * v / len(merged):.1f}%)")
    print(f"\n  type_question :")
    for k, v in types_q.most_common():
        print(f"    {k:25s} : {v:5d} ({100 * v / len(merged):.1f}%)")
    print(f"\n  type :")
    for k, v in types.most_common():
        print(f"    {k:20s} : {v:5d} ({100 * v / len(merged):.1f}%)")

    # Rapport
    with open(REPORT_FILE, "w", encoding="utf-8") as f:
        f.write("# Rapport dataset final V2\n\n")
        f.write(f"- Total : **{len(merged)}** questions taguées\n")
        f.write(f"- Existantes intégrées : {len(existing)}\n")
        f.write(f"- Nouvelles ajoutées : {len(new)}\n\n")

        f.write("## Distribution mode_interrogation\n\n")
        for k, v in modes.most_common():
            f.write(f"- {k} : {v} ({100 * v / len(merged):.1f}%)\n")
        f.write("\n## Distribution type_question\n\n")
        for k, v in types_q.most_common():
            f.write(f"- {k} : {v} ({100 * v / len(merged):.1f}%)\n")
        f.write("\n## Distribution type\n\n")
        for k, v in types.most_common():
            f.write(f"- {k} : {v} ({100 * v / len(merged):.1f}%)\n")

    print(f"\n📄 Rapport : {REPORT_FILE}")


# ───────────────── MAIN ─────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", type=int, default=None)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()

    if not (args.test or args.full or args.resume):
        print("❌ Précise : --test 50 / --full / --resume")
        sys.exit(1)

    if args.resume:
        # Reprend depuis le checkpoint, ne refait pas le nettoyage
        questions = load_jsonl(OUTPUT_CLEAN) if OUTPUT_CLEAN.exists() else []
        if not questions:
            print(f"❌ {OUTPUT_CLEAN} introuvable. Lance d'abord --full ou --test.")
            sys.exit(1)
        etape_2_tagger(questions, resume=True)
    else:
        questions = etape_1_nettoyer(test_n=args.test)
        etape_2_tagger(questions, resume=False)

    # Fusion seulement si full ou resume (pas en test)
    if args.full or args.resume:
        etape_3_fusion()
    else:
        print(f"\n💡 Mode test : fusion finale non exécutée.")
        print(f"   Inspecte {OUTPUT_TAGGED} puis lance --full pour le vrai run.")


if __name__ == "__main__":
    main()