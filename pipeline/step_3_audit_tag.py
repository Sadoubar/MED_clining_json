"""
Etape 3 — Audit qualite + Tagging V2 via LLM.

Pour chaque question :
  1. Evalue la qualite : KEEP, FIX ou REJECT
  2. Si KEEP/FIX -> classifie selon taxonomie V2

Usage standalone :
    python -m pipeline.step_3_audit_tag --test 100
    python -m pipeline.step_3_audit_tag --full
    python -m pipeline.step_3_audit_tag --resume
"""

import json
import sys
import time
import random
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import config
from .io_utils import load_jsonl, save_checkpoint, load_checkpoint
from .llm_client import init_client, traiter_question, calculer_cout


def _process_batch(client, a_traiter, out_tagged, out_rejected, out_errors,
                   checkpoint_file, processed_ids, mode_append=False):
    """Traite un batch de questions via LLM en parallele."""
    n = len(a_traiter)
    if not n:
        print("  Tout est deja traite.")
        return 0, 0, 0, 0

    cost_estime = n * 0.0003
    print(f"  Cout estime : ~${cost_estime:.2f}")
    print(f"  {config.PARALLEL_WORKERS} workers paralleles\n")

    usages = []
    start_time = time.time()

    fmode = "a" if mode_append else "w"
    tagged_h = open(out_tagged, fmode, encoding="utf-8")
    rejected_h = open(out_rejected, fmode, encoding="utf-8")
    errors_h = open(out_errors, fmode, encoding="utf-8")

    completed = kept_count = fixed_count = rejected_count = error_count = 0

    try:
        with ThreadPoolExecutor(max_workers=config.PARALLEL_WORKERS) as executor:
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
                            "audit": "kept",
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
                            "audit": "fixed",
                        }
                        tagged_h.write(json.dumps(entry, ensure_ascii=False) + "\n")
                        tagged_h.flush()
                        fixed_count += 1
                    else:
                        entry = {
                            "id": q["id"],
                            "question": q["question"],
                            "reject_reason": data["reject_reason"],
                        }
                        rejected_h.write(json.dumps(entry, ensure_ascii=False) + "\n")
                        rejected_h.flush()
                        rejected_count += 1

                    processed_ids.add(q["id"])
                else:
                    errors_h.write(json.dumps({
                        "id": q["id"],
                        "question": q["question"],
                        "error": err,
                    }, ensure_ascii=False) + "\n")
                    errors_h.flush()
                    error_count += 1

                if completed % 25 == 0 or completed == n:
                    elapsed = time.time() - start_time
                    rate = completed / elapsed
                    eta = (n - completed) / rate if rate > 0 else 0
                    cost = calculer_cout(usages)["cost_usd"]
                    print(f"    [{completed:5d}/{n}] K{kept_count} F{fixed_count} "
                          f"R{rejected_count} E{error_count} | "
                          f"{rate:.1f}q/s | ETA {eta:.0f}s | ${cost:.3f}")

                if completed % config.CHECKPOINT_INTERVAL == 0:
                    save_checkpoint(checkpoint_file, processed_ids)

    except KeyboardInterrupt:
        print("\n  Interruption — checkpoint sauvegarde")
        save_checkpoint(checkpoint_file, processed_ids)
        tagged_h.close()
        rejected_h.close()
        errors_h.close()
        print(f"  Reprends avec --resume")
        sys.exit(0)

    tagged_h.close()
    rejected_h.close()
    errors_h.close()
    save_checkpoint(checkpoint_file, processed_ids)

    elapsed = time.time() - start_time
    cout = calculer_cout(usages)

    print(f"\n  {'=' * 60}")
    print(f"  Traite     : {completed}")
    print(f"  KEEP       : {kept_count} ({100 * kept_count / max(completed, 1):.1f}%)")
    print(f"  FIX        : {fixed_count} ({100 * fixed_count / max(completed, 1):.1f}%)")
    print(f"  REJECT     : {rejected_count} ({100 * rejected_count / max(completed, 1):.1f}%)")
    print(f"  ERREUR     : {error_count}")
    print(f"  Duree      : {elapsed:.1f}s ({completed / max(elapsed, 0.1):.1f} q/s)")
    print(f"  Cout       : ${cout['cost_usd']:.4f}")
    print(f"  {'=' * 60}")

    return kept_count, fixed_count, rejected_count, error_count


def run(mode="test", n=100, resume=False):
    """
    Execute l'audit + tagging.

    Args:
        mode: "test" ou "full"
        n: nombre de questions en mode test
        resume: reprendre depuis checkpoint
    """
    print(f"\n{'=' * 80}")
    print(f"  ETAPE 3 — AUDIT + TAGGING V2 ({config.MODEL})")
    print(f"{'=' * 80}\n")

    if not config.CLEANED_FILE.exists():
        print(f"  Fichier introuvable : {config.CLEANED_FILE}")
        print(f"  Lance d'abord l'etape 2 (filter).")
        return

    client = init_client()
    questions = load_jsonl(config.CLEANED_FILE)
    print(f"  {len(questions)} questions chargees\n")

    processed_ids = load_checkpoint(config.AUDIT_CHECKPOINT) if resume else set()
    if processed_ids:
        print(f"  Reprise : {len(processed_ids)} deja traitees")

    a_traiter = [q for q in questions if q["id"] not in processed_ids]

    if mode == "test":
        random.seed(42)
        if len(a_traiter) > n:
            a_traiter = random.sample(a_traiter, n)
        out_tagged = config.OUTPUT_DIR / "tagged_v2_test.jsonl"
        out_rejected = config.OUTPUT_DIR / "audit_rejected_test.jsonl"
        print(f"  Mode TEST : {len(a_traiter)} questions")
    else:
        out_tagged = config.TAGGED_FILE
        out_rejected = config.AUDIT_REJECTED_FILE
        print(f"  Mode FULL : {len(a_traiter)} questions")

    _process_batch(
        client, a_traiter, out_tagged, out_rejected,
        config.AUDIT_ERRORS_FILE, config.AUDIT_CHECKPOINT,
        processed_ids, mode_append=resume,
    )

    # Distribution
    if out_tagged.exists():
        results = load_jsonl(out_tagged)
        if results:
            modes = Counter(r["mode_interrogation"] for r in results)
            types_q = Counter(r["type_question"] for r in results)

            print(f"\n  Distribution ({len(results)} questions) :")
            print(f"    mode_interrogation :")
            for k, v in modes.most_common():
                print(f"      {k:18s} : {v:5d} ({100 * v / len(results):.1f}%)")
            print(f"    type_question :")
            for k, v in types_q.most_common():
                print(f"      {k:25s} : {v:5d} ({100 * v / len(results):.1f}%)")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", type=int, default=None)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()

    if not (args.test or args.full or args.resume):
        print("Precise un mode : --test 100 / --full / --resume")
        sys.exit(1)

    if args.test:
        run(mode="test", n=args.test, resume=False)
    elif args.resume:
        run(mode="full", resume=True)
    else:
        run(mode="full", resume=False)
