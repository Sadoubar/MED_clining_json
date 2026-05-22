"""
Etape 4 — Integration des questions complementaires.

Pipeline :
  1. Filtre longueur + deduplication (vs existant)
  2. Audit + tagging via LLM
  3. Fusion avec tagged_v2.jsonl existant
  4. Sortie finale : tagged_v2_FINAL.jsonl

Usage standalone :
    python -m pipeline.step_4_integrate --test 50
    python -m pipeline.step_4_integrate --full
    python -m pipeline.step_4_integrate --resume
"""

import sys
import random
from collections import Counter

from . import config
from .io_utils import load_jsonl, save_jsonl, normaliser, load_checkpoint
from .llm_client import init_client
from .step_3_audit_tag import _process_batch


# ── Etape 1 : nettoyage + dedup ────────────────────────────

def etape_1_nettoyer(test_n=None):
    """Charge, filtre longueur, dedup interne + vs existing."""
    print(f"\n{'=' * 80}")
    print(f"  ETAPE 4.1 — NETTOYAGE DES NOUVELLES QUESTIONS")
    print(f"{'=' * 80}")

    if not config.COMPLEMENTARY_FILE.exists():
        print(f"  Fichier introuvable : {config.COMPLEMENTARY_FILE}")
        sys.exit(1)

    new_items = load_jsonl(config.COMPLEMENTARY_FILE)
    print(f"  Nouvelles chargees : {len(new_items)}")

    # Charger existantes pour dedup
    existing_norm = set()
    if config.TAGGED_FILE.exists():
        existing = load_jsonl(config.TAGGED_FILE)
        for item in existing:
            q = item.get("question", "")
            if q:
                existing_norm.add(normaliser(q))
        print(f"  Existantes (pour dedup) : {len(existing_norm)}")

    kept = []
    seen_new = set()
    stats = Counter()

    for item in new_items:
        q = item.get("question", "").strip()
        if not q:
            stats["vide"] += 1
            continue

        n_mots = len(q.split())
        if n_mots < config.COMP_MIN_MOTS:
            stats["trop_court"] += 1
            continue
        if n_mots > config.COMP_MAX_MOTS:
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
            "question": q,
        })

    print(f"\n  Filtrage :")
    print(f"    Conservees         : {len(kept)}")
    print(f"    Doublons existants : {stats['doublon_existant']}")
    print(f"    Doublons internes  : {stats['doublon_interne']}")
    print(f"    Trop courtes       : {stats['trop_court']}")
    print(f"    Trop longues       : {stats['trop_long']}")
    print(f"    Vides              : {stats['vide']}")

    if test_n:
        random.seed(42)
        kept = random.sample(kept, min(test_n, len(kept)))
        print(f"\n  Mode TEST : {len(kept)} questions echantillonnees")

    save_jsonl(config.COMP_CLEAN_FILE, kept)
    print(f"\n  Sauvegarde : {config.COMP_CLEAN_FILE}")
    return kept


# ── Etape 2 : tagging LLM ──────────────────────────────────

def etape_2_tagger(questions, resume=False):
    """Audit + tagging des nouvelles questions."""
    print(f"\n{'=' * 80}")
    print(f"  ETAPE 4.2 — AUDIT + TAGGING DES NOUVELLES")
    print(f"{'=' * 80}\n")

    client = init_client()

    processed_ids = load_checkpoint(config.COMP_CHECKPOINT) if resume else set()
    if processed_ids:
        print(f"  Reprise : {len(processed_ids)} deja traitees")

    a_traiter = [q for q in questions if q["id"] not in processed_ids]

    _process_batch(
        client, a_traiter, config.COMP_TAGGED_FILE, config.COMP_REJECTED_FILE,
        config.COMP_ERRORS_FILE, config.COMP_CHECKPOINT,
        processed_ids, mode_append=resume,
    )


# ── Etape 3 : fusion finale ────────────────────────────────

def etape_3_fusion():
    """Fusionne tagged_v2.jsonl + tagged_v2_complementaires.jsonl."""
    print(f"\n{'=' * 80}")
    print(f"  ETAPE 4.3 — FUSION FINALE")
    print(f"{'=' * 80}")

    existing = load_jsonl(config.TAGGED_FILE) if config.TAGGED_FILE.exists() else []
    new = load_jsonl(config.COMP_TAGGED_FILE) if config.COMP_TAGGED_FILE.exists() else []

    print(f"  Existantes : {len(existing)}")
    print(f"  Nouvelles  : {len(new)}")

    merged = existing + new
    for i, item in enumerate(merged, start=1):
        item["id"] = f"Q{i:05d}"

    save_jsonl(config.FINAL_FILE, merged)

    print(f"\n  Dataset final : {config.FINAL_FILE}")
    print(f"  {len(merged)} questions totales")

    # Stats
    modes = Counter(r["mode_interrogation"] for r in merged)
    types_q = Counter(r["type_question"] for r in merged)
    types = Counter(r["type"] for r in merged)

    print(f"\n  DISTRIBUTION FINALE :")
    print(f"    mode_interrogation :")
    for k, v in modes.most_common():
        print(f"      {k:18s} : {v:5d} ({100 * v / len(merged):.1f}%)")
    print(f"    type_question :")
    for k, v in types_q.most_common():
        print(f"      {k:25s} : {v:5d} ({100 * v / len(merged):.1f}%)")
    print(f"    type :")
    for k, v in types.most_common():
        print(f"      {k:20s} : {v:5d} ({100 * v / len(merged):.1f}%)")

    # Rapport
    with open(config.FINAL_REPORT, "w", encoding="utf-8") as f:
        f.write("# Rapport dataset final V2\n\n")
        f.write(f"- Total : **{len(merged)}** questions taguees\n")
        f.write(f"- Existantes integrees : {len(existing)}\n")
        f.write(f"- Nouvelles ajoutees : {len(new)}\n\n")

        f.write("## Distribution mode_interrogation\n\n")
        for k, v in modes.most_common():
            f.write(f"- {k} : {v} ({100 * v / len(merged):.1f}%)\n")
        f.write("\n## Distribution type_question\n\n")
        for k, v in types_q.most_common():
            f.write(f"- {k} : {v} ({100 * v / len(merged):.1f}%)\n")
        f.write("\n## Distribution type\n\n")
        for k, v in types.most_common():
            f.write(f"- {k} : {v} ({100 * v / len(merged):.1f}%)\n")

    print(f"\n  Rapport : {config.FINAL_REPORT}")


# ── Run ─────────────────────────────────────────────────────

def run(mode="test", n=50, resume=False):
    """Execute l'integration des complementaires."""
    if resume:
        questions = load_jsonl(config.COMP_CLEAN_FILE) if config.COMP_CLEAN_FILE.exists() else []
        if not questions:
            print(f"  {config.COMP_CLEAN_FILE} introuvable. Lance d'abord --full ou --test.")
            sys.exit(1)
        etape_2_tagger(questions, resume=True)
    else:
        test_n = n if mode == "test" else None
        questions = etape_1_nettoyer(test_n=test_n)
        etape_2_tagger(questions, resume=False)

    if mode == "full" or resume:
        etape_3_fusion()
    else:
        print(f"\n  Mode test : fusion finale non executee.")
        print(f"  Inspecte {config.COMP_TAGGED_FILE} puis lance --full.")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", type=int, default=None)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()

    if not (args.test or args.full or args.resume):
        print("Precise : --test 50 / --full / --resume")
        sys.exit(1)

    if args.test:
        run(mode="test", n=args.test)
    elif args.resume:
        run(mode="full", resume=True)
    else:
        run(mode="full")
