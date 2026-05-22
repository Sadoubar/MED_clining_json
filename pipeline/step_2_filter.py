"""
Etape 2 — Filtrage des artefacts de templating.

Strategie :
  BONNES              -> conservees telles quelles
  Queue reformatable  -> REFORMATEES (queue deplacee avant le ?)
  Fragment option N   -> CORRIGES (suppression du fragment)
  Slots incoherents   -> REJETEES

Usage standalone :
    python -m pipeline.step_2_filter
"""

import re
import random
from collections import Counter

from . import config
from .io_utils import load_jsonl, save_jsonl


# ── Detection structure cassee ───────────────────────────────

def detecter_structure_cassee(q: str) -> list[str]:
    """Detecte les structures de question evidemment cassees."""
    raisons = []
    q_lower = q.lower()

    if q.count("?") > 2:
        raisons.append("ponctuation_multiple")

    if re.search(r"\?\s+\w+\s+\?", q):
        raisons.append("question_double")

    if re.search(r"\b\d{3,}\b", q) and "kg" not in q_lower and "ml" not in q_lower:
        nums = re.findall(r"\b\d{3,}\b", q)
        for n in nums:
            if not (1900 <= int(n) <= 2030):
                raisons.append(f"identifiant_suspect_{n}")
                break

    return raisons


# ── Nettoyage d'une question ─────────────────────────────────

def nettoyer_question(q: str) -> tuple[str, str, str]:
    """
    Applique le pipeline de nettoyage a une question.

    Returns:
        (statut, question_resultat, info)
        statut = "kept" ou "rejected"
    """
    q_originale = q

    # Rejets durs (patterns incoherents)
    q_lower = q.lower()
    for pattern in config.PATTERNS_REJET:
        if re.search(pattern, q_lower, re.IGNORECASE):
            return ("rejected", q_originale, f"slot_incoherent: {pattern[:50]}")

    # Rejets structurels
    raisons_struct = detecter_structure_cassee(q)
    if raisons_struct:
        return ("rejected", q_originale, f"structure_cassee: {raisons_struct[0]}")

    # Suppression des fragments "option N"
    q_nettoye = q
    modifs = []
    for pattern in config.FRAGMENTS_A_SUPPRIMER:
        match = re.search(pattern, q_nettoye, re.IGNORECASE)
        if match:
            q_nettoye = re.sub(pattern, "", q_nettoye, flags=re.IGNORECASE).strip()
            modifs.append("fragment_supprime")

    # Reformatage des queues "? <complement>"
    for pattern in config.QUEUES_TEMPLATING:
        match = re.search(r"\s*\?\s*" + pattern.lstrip(r"\s+"), q_nettoye, re.IGNORECASE)
        if match:
            queue = match.group(0)
            queue_clean = re.sub(r"^\s*\?\s*", "", queue).strip()
            queue_clean = re.sub(r"\s*\?+\s*$", "", queue_clean).strip()

            avant = q_nettoye[:match.start()].rstrip()
            if avant.endswith("?"):
                avant = avant[:-1].rstrip()

            q_nettoye = f"{avant} {queue_clean} ?"
            modifs.append("queue_reformatee")
            break

    # Nettoyage cosmetique
    q_nettoye = re.sub(r"\s+", " ", q_nettoye).strip()
    q_nettoye = re.sub(r"\s+\?", " ?", q_nettoye)
    q_nettoye = re.sub(r"\?+", "?", q_nettoye)

    if not q_nettoye.endswith("?"):
        q_nettoye = q_nettoye.rstrip(".!") + " ?"

    # Verification longueur
    n_mots = len(q_nettoye.split())
    if n_mots < config.FILTER_MIN_MOTS:
        return ("rejected", q_originale, f"trop_court_apres_nettoyage ({n_mots} mots)")
    if n_mots > config.FILTER_MAX_MOTS:
        return ("rejected", q_originale, f"trop_long_apres_nettoyage ({n_mots} mots)")

    if not modifs:
        return ("kept", q_nettoye, "intact")
    elif "queue_reformatee" in modifs:
        return ("kept", q_nettoye, "queue_reformatee")
    else:
        return ("kept", q_nettoye, "fragment_supprime")


# ── Run ──────────────────────────────────────────────────────

def run(input_file=None, output_dir=None):
    """Execute le filtrage des artefacts."""
    input_file = input_file or config.MERGED_FILE
    output_dir = output_dir or config.OUTPUT_DIR
    output_dir.mkdir(exist_ok=True)

    print(f"\n{'=' * 80}")
    print(f"  ETAPE 2 — FILTRE ARTEFACTS")
    print(f"{'=' * 80}\n")

    if not input_file.exists():
        print(f"  Fichier introuvable : {input_file}")
        print(f"  Lance d'abord l'etape de merge.")
        return None

    questions = load_jsonl(input_file)
    print(f"  Entree : {input_file}")
    print(f"  {len(questions)} questions chargees\n")

    kept = []
    corrections = []
    rejected = []
    stats_modif = Counter()

    for item in questions:
        q_orig = item["question"]
        statut, q_result, info = nettoyer_question(q_orig)

        if statut == "kept":
            kept.append({"id": item["id"], "question": q_result})
            stats_modif[info] += 1

            if info != "intact":
                corrections.append({
                    "id": item["id"],
                    "avant": q_orig,
                    "apres": q_result,
                    "type": info,
                })
        else:
            rejected.append({
                "id": item["id"],
                "question": q_orig,
                "raison": info,
            })

    # Re-numerotation
    for i, item in enumerate(kept, start=1):
        item["id"] = f"Q{i:05d}"

    # Sorties
    out_clean = output_dir / "cleaned_v2.jsonl"
    out_rejected = output_dir / "auto_rejected.jsonl"
    out_corrections = output_dir / "corrections_log.jsonl"

    save_jsonl(out_clean, kept)
    save_jsonl(out_rejected, rejected)
    save_jsonl(out_corrections, corrections)

    # Echantillon audit
    out_sample = output_dir / "audit_sample.txt"
    random.seed(42)
    sample_corr = random.sample(corrections, min(30, len(corrections)))
    sample_rej = random.sample(rejected, min(30, len(rejected)))

    with open(out_sample, "w", encoding="utf-8") as f:
        f.write("=" * 80 + "\n")
        f.write("AUDIT — 30 QUESTIONS CORRIGEES (avant -> apres)\n")
        f.write("=" * 80 + "\n\n")
        for c in sample_corr:
            f.write(f"[{c['id']}] type: {c['type']}\n")
            f.write(f"  AVANT : {c['avant']}\n")
            f.write(f"  APRES : {c['apres']}\n\n")

        f.write("\n" + "=" * 80 + "\n")
        f.write("AUDIT — 30 QUESTIONS REJETEES\n")
        f.write("=" * 80 + "\n\n")
        for r in sample_rej:
            f.write(f"[{r['id']}] raison: {r['raison']}\n")
            f.write(f"  Q: {r['question']}\n\n")

    # Rapport
    out_report = output_dir / "filter_report.md"
    n_total = len(questions)
    with open(out_report, "w", encoding="utf-8") as f:
        f.write("# Rapport filtre artefacts — Phase 2\n\n")
        f.write(f"- Entree : **{n_total}** questions\n")
        f.write(f"- Intactes : **{stats_modif['intact']}** "
                f"({100 * stats_modif['intact'] / n_total:.1f}%)\n")
        f.write(f"- Reformatees (queue) : **{stats_modif['queue_reformatee']}** "
                f"({100 * stats_modif['queue_reformatee'] / n_total:.1f}%)\n")
        f.write(f"- Fragments nettoyes : **{stats_modif['fragment_supprime']}** "
                f"({100 * stats_modif['fragment_supprime'] / n_total:.1f}%)\n")
        f.write(f"- Rejetees : **{len(rejected)}** "
                f"({100 * len(rejected) / n_total:.1f}%)\n")
        f.write(f"- **Total final** : **{len(kept)}** "
                f"({100 * len(kept) / n_total:.1f}%)\n\n")

        f.write("## Top raisons de rejet\n\n")
        raisons = Counter(r["raison"].split(":")[0] for r in rejected)
        for k, v in raisons.most_common(10):
            f.write(f"- `{k}` : {v}\n")

    # Affichage
    print(f"  Resultats :")
    print(f"    Conservees intactes         : {stats_modif['intact']:5d}")
    print(f"    Queue reformatee            : {stats_modif['queue_reformatee']:5d}")
    print(f"    Fragment 'option N' nettoye : {stats_modif['fragment_supprime']:5d}")
    print(f"    Rejetees                    : {len(rejected):5d}")
    print(f"    --------------------------------")
    print(f"    Total conserve              : {len(kept):5d}")
    print(f"\n  Fichiers :")
    print(f"    {out_clean}")
    print(f"    {out_rejected}")
    print(f"    {out_corrections}")
    print(f"    {out_report}")

    return kept


if __name__ == "__main__":
    run()
