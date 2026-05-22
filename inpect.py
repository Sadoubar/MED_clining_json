"""
INSPECTION DOSSIER MED_DONNE
─────────────────────────────
Étape 0 : Avant de fusionner, on inspecte.
Objectif : comprendre la structure de chaque fichier (schéma, volume, thèmes).

Usage :
    python 00_inspect.py

Sortie :
    Affichage terminal avec stats par fichier.
"""

import json
import os
from pathlib import Path
from collections import Counter

# Dossier contenant les fichiers (à adapter)
DOSSIER = Path(".")  # exécute dans MED_DONNE/


def load_any_json(filepath):
    """Charge un fichier .json ou .jsonl."""
    items = []
    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read().strip()

    # Tentative JSON array
    try:
        data = json.loads(content)
        if isinstance(data, list):
            return data
        elif isinstance(data, dict):
            return [data]
    except json.JSONDecodeError:
        pass

    # Tentative JSONL (une ligne = un objet)
    for line in content.split("\n"):
        line = line.strip()
        if not line:
            continue
        try:
            items.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return items


def inspect_file(filepath):
    """Renvoie un dict avec les stats du fichier."""
    items = load_any_json(filepath)

    if not items:
        return {"erreur": "fichier vide ou illisible"}

    # Schéma : champs présents
    all_keys = set()
    for item in items:
        if isinstance(item, dict):
            all_keys.update(item.keys())

    # Stats sur la question
    questions = [item.get("question", "") for item in items if isinstance(item, dict)]
    questions = [q for q in questions if q]

    lengths = [len(q.split()) for q in questions]

    # type_question si présent
    types_q = [item.get("type_question") for item in items
               if isinstance(item, dict) and item.get("type_question")]

    return {
        "n_total": len(items),
        "n_avec_question": len(questions),
        "champs": sorted(all_keys),
        "long_min": min(lengths) if lengths else 0,
        "long_max": max(lengths) if lengths else 0,
        "long_moy": round(sum(lengths) / len(lengths), 1) if lengths else 0,
        "type_question_values": dict(Counter(types_q).most_common()) if types_q else {},
        "exemple": questions[0][:120] if questions else "—"
    }


def main():
    print(f"\n{'=' * 80}")
    print(f"  INSPECTION DOSSIER : {DOSSIER.resolve()}")
    print(f"{'=' * 80}\n")

    fichiers = sorted(
        [f for f in DOSSIER.iterdir()
         if f.is_file() and f.suffix in (".json", ".jsonl")]
    )

    if not fichiers:
        print("⚠️  Aucun fichier .json ou .jsonl trouvé.")
        return

    total_global = 0

    for f in fichiers:
        print(f"\n📄 {f.name}  ({f.stat().st_size:,} octets)")
        print("─" * 80)
        try:
            stats = inspect_file(f)

            if "erreur" in stats:
                print(f"   ❌ {stats['erreur']}")
                continue

            total_global += stats['n_total']

            print(f"   • Items           : {stats['n_total']}")
            print(f"   • Avec question   : {stats['n_avec_question']}")
            print(f"   • Champs présents : {stats['champs']}")
            print(f"   • Longueur (mots) : min={stats['long_min']} | "
                  f"max={stats['long_max']} | moy={stats['long_moy']}")

            if stats['type_question_values']:
                print(f"   • type_question   :")
                for k, v in stats['type_question_values'].items():
                    print(f"        - {k}: {v}")

            print(f"   • Exemple Q       : « {stats['exemple']}... »")

        except Exception as e:
            print(f"   ❌ Erreur de lecture : {e}")

    print(f"\n{'=' * 80}")
    print(f"  📊 TOTAL : {total_global} items sur {len(fichiers)} fichiers")
    print(f"{'=' * 80}\n")


if __name__ == "__main__":
    main()