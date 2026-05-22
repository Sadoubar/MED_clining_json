"""
02_FILTER_ARTIFACTS.py
──────────────────────
Nettoyage des artefacts de templating dans merged_clean.jsonl.

Stratégie :
  🟢 BONNES                     → conservées telles quelles
  🟡 Queue templating récupérable → REFORMATÉES (queue déplacée avant le ?)
  🟠 Option XXX récupérable      → CORRIGÉES (suppression du fragment "— option N")
  🔴 Slots incohérents            → REJETÉES

Entrée :
  output/merged_clean.jsonl       ({id, question})

Sortie :
  output/cleaned_v2.jsonl         → questions propres (id, question)
  output/auto_rejected.jsonl      → questions rejetées avec raison
  output/corrections_log.jsonl    → trace des reformatages (avant/après)
  output/audit_sample.txt         → 30 corrigées + 30 rejetées pour validation visuelle
  output/filter_report.md         → rapport complet

Usage :
  python 02_filter_artifacts.py
"""

import json
import re
import random
from pathlib import Path
from collections import Counter

# ───────────────────────── CONFIG ─────────────────────────

INPUT_FILE = Path("output/merged_clean.jsonl")
OUTPUT_DIR = Path("output")
OUTPUT_DIR.mkdir(exist_ok=True)

# ──────────── PATTERNS DE NETTOYAGE ────────────

# Patterns 🟠 — fragments à supprimer (slots ChatGPT fuités)
# Appliqués en PRIORITÉ avant les autres règles
FRAGMENTS_A_SUPPRIMER = [
    r"\s*—\s*option\s*\d+\s*\??$",          # — option 459 ?
    r"\s+variante\s*\d+\s*\??$",             # variante 572
    r"\s+variante\s*\d+(?=\s)",              # variante 572 au milieu
    r"\s*\(\s*option\s*\d+\s*\)",            # (option 123)
]

# Patterns 🟡 — queues templating à DÉPLACER avant le "?"
# Format : "... ? <queue>"  →  "... <queue> ?"
# Le pattern capture la queue après le "?"
QUEUES_TEMPLATING = [
    # Lieux
    r"\s+(en|dans|chez|à)\s+(zone|dispensaire|centre|camp|brousse|village|hôpital|"
    r"clinique|structure|poste|région|milieu|contexte)\s+[^?]+$",
    # Contexte ressources / situation
    r"\s+(avec|sans|en|dans|sous)\s+(ressources?|absence|présence|cas|contexte|"
    r"contraintes?|condition|épidémie|urgence|laboratoire|équipement)\s+[^?]*$",
    # Profils patient
    r"\s+chez\s+(un|une|le|la|l['']|patient|enfant|adulte|nourrisson|nouveau-né|"
    r"adolescent|femme|homme|sujet)\s+[^?]+$",
    # Pour
    r"\s+pour\s+(un|une|le|la|patient|enfant)\s+[^?]+$",
    # Pendant
    r"\s+pendant\s+(une|la|le)\s+[^?]+$",
]

# Patterns 🔴 — slots incohérents → REJET pur et simple
# Cas où le slot pathologie a été rempli avec un médicament/lieu/concept abstrait
PATTERNS_REJET = [
    # Médicaments mis comme pathologies
    r"\bcas de ringer lactate\b",
    r"\bcas de sérum\b",
    r"\bconcernant ringer lactate\b",
    r"\bconcernant réhydratation iv\b",
    r"\bconcernant désinfection\b",
    r"\bconcernant chlore\b",
    r"\bflambée de ringer\b",
    r"\bflambée de sérum\b",
    r"\bflambée de chlore\b",
    # Lieux/équipements mis comme pathologies/symptômes
    r"\bcompatibles avec ctc\b",
    r"\bcas de désinfection\b",
    r"\bsuspicion de ctc\b",
    r"\bdiagnostic de ctc\b",
    # Slots non remplis
    r"\bconcernant prévention transmission\s*\?",
    r"\bconcernant promotion de la santé\s*\?",
    r"\bun cas de prévention\b",
    r"\bun cas de promotion\b",
    r"\bun cas de surveillance\b",
    r"\bun cas de dépistage\b",
    # Erreurs grammaticales templating cassé
    r"\bj['']ai un femme\b",
    r"\bj['']ai un homme enceinte\b",
    r"\bun patient présentant gestion\b",
    r"\bun patient présentant prise en charge\b",
    r"\bun patient présentant suivi\b",
    # Schéma/protocole sans complément (trop vague)
    r"^schéma standard recommandé pour \w+\s*\?$",
    r"^points clés retenir concernant\s+\w+\s*\?$",
    # Marqueurs internes
    r"\[slot[_\s]",
    r"\{\{",
    r"<<",
]

# Patterns 🔴 supplémentaires — détection par structure
def detecter_structure_cassee(q):
    """Détecte les structures de question évidemment cassées."""
    raisons = []
    q_lower = q.lower()

    # Double "?"
    if q.count("?") > 2:
        raisons.append("ponctuation_multiple")

    # Présence de "?" en plein milieu (template cassé)
    if re.search(r"\?\s+\w+\s+\?", q):
        raisons.append("question_double")

    # Numéros à 3+ chiffres suspects (slots IDs)
    if re.search(r"\b\d{3,}\b", q) and "kg" not in q_lower and "ml" not in q_lower:
        # On exclut les poids/volumes légitimes
        # Vérifier que ce n'est pas une année
        nums = re.findall(r"\b\d{3,}\b", q)
        for n in nums:
            if not (1900 <= int(n) <= 2030):  # pas une année
                raisons.append(f"identifiant_suspect_{n}")
                break

    return raisons


# ─────────────────── PIPELINE ───────────────────

def nettoyer_question(q):
    """
    Applique le pipeline de nettoyage à une question.

    Returns:
        ("kept", question_nettoyee, type_modif) si conservée (éventuellement modifiée)
        ("rejected", question_originale, raison) si rejetée
    """
    q_originale = q

    # ÉTAPE 1 — Rejets durs (patterns incohérents)
    q_lower = q.lower()
    for pattern in PATTERNS_REJET:
        if re.search(pattern, q_lower, re.IGNORECASE):
            return ("rejected", q_originale, f"slot_incoherent: {pattern[:50]}")

    # ÉTAPE 2 — Rejets structurels
    raisons_struct = detecter_structure_cassee(q)
    if raisons_struct:
        return ("rejected", q_originale, f"structure_cassee: {raisons_struct[0]}")

    # ÉTAPE 3 — Suppression des fragments "— option N"
    q_nettoye = q
    modifs = []
    for pattern in FRAGMENTS_A_SUPPRIMER:
        match = re.search(pattern, q_nettoye, re.IGNORECASE)
        if match:
            q_nettoye = re.sub(pattern, "", q_nettoye, flags=re.IGNORECASE).strip()
            modifs.append("fragment_supprime")

    # ÉTAPE 4 — Reformatage des queues "? <complément>"
    # On cherche le pattern : "...? <queue>" et on transforme en "... <queue> ?"
    for pattern in QUEUES_TEMPLATING:
        # Chercher "?" suivi de la queue à la fin
        match = re.search(r"\s*\?\s*" + pattern.lstrip(r"\s+"), q_nettoye, re.IGNORECASE)
        if match:
            # Extraire la queue
            queue = match.group(0)
            queue_clean = re.sub(r"^\s*\?\s*", "", queue).strip()
            queue_clean = re.sub(r"\s*\?+\s*$", "", queue_clean).strip()

            # Reconstruire : avant le "?" + " " + queue + " ?"
            avant = q_nettoye[:match.start()].rstrip()
            if avant.endswith("?"):
                avant = avant[:-1].rstrip()

            q_nettoye = f"{avant} {queue_clean} ?"
            modifs.append("queue_reformatee")
            break  # Une seule queue à reformater

    # ÉTAPE 5 — Nettoyage cosmétique final
    q_nettoye = re.sub(r"\s+", " ", q_nettoye).strip()
    q_nettoye = re.sub(r"\s+\?", " ?", q_nettoye)
    q_nettoye = re.sub(r"\?+", "?", q_nettoye)

    # Assurer le ? final
    if not q_nettoye.endswith("?"):
        q_nettoye = q_nettoye.rstrip(".!") + " ?"

    # Vérifier longueur post-nettoyage
    n_mots = len(q_nettoye.split())
    if n_mots < 6:
        return ("rejected", q_originale, f"trop_court_apres_nettoyage ({n_mots} mots)")
    if n_mots > 70:
        return ("rejected", q_originale, f"trop_long_apres_nettoyage ({n_mots} mots)")

    # Déterminer le type de modification
    if not modifs:
        return ("kept", q_nettoye, "intact")
    elif "queue_reformatee" in modifs:
        return ("kept", q_nettoye, "queue_reformatee")
    else:
        return ("kept", q_nettoye, "fragment_supprime")


def main():
    print(f"\n{'=' * 80}")
    print(f"  FILTRE ARTEFACTS — Nettoyage queues templating + rejet slots cassés")
    print(f"{'=' * 80}\n")

    if not INPUT_FILE.exists():
        print(f"❌ Fichier introuvable : {INPUT_FILE}")
        print(f"   Lance d'abord 01_merge_clean.py")
        return

    # Chargement
    questions = []
    with open(INPUT_FILE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                questions.append(json.loads(line))
            except json.JSONDecodeError:
                continue

    print(f"📂 Entrée : {INPUT_FILE}")
    print(f"   → {len(questions)} questions chargées\n")

    # Pipeline de nettoyage
    kept = []           # questions conservées
    corrections = []    # log des reformatages
    rejected = []       # rejetées avec raison

    stats_modif = Counter()

    for item in questions:
        q_orig = item["question"]
        statut, q_result, info = nettoyer_question(q_orig)

        if statut == "kept":
            kept.append({
                "id": item["id"],
                "question": q_result
            })
            stats_modif[info] += 1

            if info != "intact":
                corrections.append({
                    "id": item["id"],
                    "avant": q_orig,
                    "apres": q_result,
                    "type": info
                })
        else:  # rejected
            rejected.append({
                "id": item["id"],
                "question": q_orig,
                "raison": info
            })

    print(f"📊 Résultats :")
    print(f"   🟢 Conservées intactes        : {stats_modif['intact']:5d}")
    print(f"   🟡 Queue reformatée           : {stats_modif['queue_reformatee']:5d}")
    print(f"   🟠 Fragment 'option N' nettoyé: {stats_modif['fragment_supprime']:5d}")
    print(f"   🔴 Rejetées (slots incohérents): {len(rejected):5d}")
    print(f"   ───────────────────────────────")
    print(f"   ✅ Total conservé              : {len(kept):5d}")
    print()

    # Re-numérotation des IDs (Q00001 → QXXXX)
    for i, item in enumerate(kept, start=1):
        item["id"] = f"Q{i:05d}"

    # Écriture cleaned_v2.jsonl
    output_clean = OUTPUT_DIR / "cleaned_v2.jsonl"
    with open(output_clean, "w", encoding="utf-8") as f:
        for item in kept:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")

    # Écriture auto_rejected.jsonl
    output_rej = OUTPUT_DIR / "auto_rejected.jsonl"
    with open(output_rej, "w", encoding="utf-8") as f:
        for r in rejected:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    # Écriture corrections_log.jsonl
    output_corr = OUTPUT_DIR / "corrections_log.jsonl"
    with open(output_corr, "w", encoding="utf-8") as f:
        for c in corrections:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    # Écriture audit_sample.txt (30 corrigées + 30 rejetées)
    output_audit = OUTPUT_DIR / "audit_sample.txt"
    random.seed(42)

    sample_corr = random.sample(corrections, min(30, len(corrections)))
    sample_rej = random.sample(rejected, min(30, len(rejected)))

    with open(output_audit, "w", encoding="utf-8") as f:
        f.write("=" * 80 + "\n")
        f.write("AUDIT — 30 QUESTIONS CORRIGÉES (avant → après)\n")
        f.write("=" * 80 + "\n\n")
        for c in sample_corr:
            f.write(f"[{c['id']}] type: {c['type']}\n")
            f.write(f"  AVANT : {c['avant']}\n")
            f.write(f"  APRÈS : {c['apres']}\n\n")

        f.write("\n" + "=" * 80 + "\n")
        f.write("AUDIT — 30 QUESTIONS REJETÉES\n")
        f.write("=" * 80 + "\n\n")
        for r in sample_rej:
            f.write(f"[{r['id']}] raison: {r['raison']}\n")
            f.write(f"  Q: {r['question']}\n\n")

    # Rapport markdown
    output_report = OUTPUT_DIR / "filter_report.md"
    with open(output_report, "w", encoding="utf-8") as f:
        f.write("# Rapport filtre artefacts — Phase 2 nettoyage\n\n")
        f.write(f"## Volumes\n\n")
        f.write(f"- Entrée : **{len(questions)}** questions\n")
        f.write(f"- Conservées intactes : **{stats_modif['intact']}** "
                f"({100*stats_modif['intact']/len(questions):.1f}%)\n")
        f.write(f"- Reformatées (queue) : **{stats_modif['queue_reformatee']}** "
                f"({100*stats_modif['queue_reformatee']/len(questions):.1f}%)\n")
        f.write(f"- Fragments nettoyés : **{stats_modif['fragment_supprime']}** "
                f"({100*stats_modif['fragment_supprime']/len(questions):.1f}%)\n")
        f.write(f"- Rejetées : **{len(rejected)}** "
                f"({100*len(rejected)/len(questions):.1f}%)\n")
        f.write(f"- **Total final** : **{len(kept)}** "
                f"({100*len(kept)/len(questions):.1f}%)\n\n")

        f.write(f"## Top raisons de rejet\n\n")
        raisons = Counter(r["raison"].split(":")[0] for r in rejected)
        for k, v in raisons.most_common(10):
            f.write(f"- `{k}` : {v}\n")

        f.write(f"\n## Détails des slots incohérents rejetés (top 15)\n\n")
        raisons_detail = Counter(r["raison"] for r in rejected)
        for k, v in raisons_detail.most_common(15):
            f.write(f"- {k} : {v}\n")

    # Affichage final
    print(f"{'=' * 80}")
    print(f"  ✅ TERMINÉ")
    print(f"{'=' * 80}")
    print(f"  📁 {output_clean}")
    print(f"     → {len(kept)} questions propres (input Phase 3 tagging)")
    print(f"  📁 {output_rej}")
    print(f"     → {len(rejected)} rejetées")
    print(f"  📁 {output_corr}")
    print(f"     → {len(corrections)} corrections tracées")
    print(f"  📁 {output_audit}")
    print(f"     → échantillon visuel 60 lignes (30 corrigées + 30 rejetées)")
    print(f"  📁 {output_report}")
    print(f"     → rapport markdown complet")
    print(f"{'=' * 80}\n")


if __name__ == "__main__":
    main()