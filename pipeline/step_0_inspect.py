"""
Etape 0 — Inspection des fichiers source.
Affiche schema, volume, longueurs et exemples pour chaque fichier JSON/JSONL.

Usage standalone :
    python -m pipeline.step_0_inspect
    python -m pipeline.step_0_inspect chemin/vers/dossier
"""

from pathlib import Path
from collections import Counter

from . import config
from .io_utils import load_any_json


def inspect_file(filepath: Path) -> dict:
    """Renvoie un dict de stats pour un fichier JSON/JSONL."""
    items = load_any_json(filepath)

    if not items:
        return {"erreur": "fichier vide ou illisible"}

    all_keys = set()
    for item in items:
        if isinstance(item, dict):
            all_keys.update(item.keys())

    questions = [item.get("question", "") for item in items if isinstance(item, dict)]
    questions = [q for q in questions if q]
    lengths = [len(q.split()) for q in questions]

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
        "exemple": questions[0][:120] if questions else "",
    }


def run(dossier: Path | None = None):
    """Inspecte tous les fichiers .json/.jsonl du dossier."""
    dossier = dossier or config.ROOT

    print(f"\n{'=' * 80}")
    print(f"  ETAPE 0 — INSPECTION : {dossier.resolve()}")
    print(f"{'=' * 80}\n")

    fichiers = sorted(
        f for f in dossier.iterdir()
        if f.is_file() and f.suffix in (".json", ".jsonl")
    )

    if not fichiers:
        print("  Aucun fichier .json ou .jsonl trouve.")
        return

    total_global = 0

    for f in fichiers:
        print(f"\n  {f.name}  ({f.stat().st_size:,} octets)")
        print("  " + "-" * 76)
        try:
            stats = inspect_file(f)

            if "erreur" in stats:
                print(f"    {stats['erreur']}")
                continue

            total_global += stats["n_total"]

            print(f"    Items           : {stats['n_total']}")
            print(f"    Avec question   : {stats['n_avec_question']}")
            print(f"    Champs          : {stats['champs']}")
            print(f"    Longueur (mots) : min={stats['long_min']} | "
                  f"max={stats['long_max']} | moy={stats['long_moy']}")

            if stats["type_question_values"]:
                print(f"    type_question   :")
                for k, v in stats["type_question_values"].items():
                    print(f"        {k}: {v}")

            if stats["exemple"]:
                print(f"    Exemple Q       : {stats['exemple']}...")

        except Exception as e:
            print(f"    Erreur de lecture : {e}")

    print(f"\n{'=' * 80}")
    print(f"  TOTAL : {total_global} items sur {len(fichiers)} fichiers")
    print(f"{'=' * 80}\n")


if __name__ == "__main__":
    import sys
    dossier = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    run(dossier)
