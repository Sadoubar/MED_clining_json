"""
Orchestrateur du pipeline de nettoyage MED_DONNE.

Usage :
    python run_pipeline.py                         # Affiche l'aide
    python run_pipeline.py --step 0                # Inspection
    python run_pipeline.py --step 2                # Filtre artefacts
    python run_pipeline.py --step 3 --test 100     # Audit+tag test
    python run_pipeline.py --step 3 --full         # Audit+tag complet
    python run_pipeline.py --step 3 --resume       # Reprendre audit+tag
    python run_pipeline.py --step 4 --full         # Complementaires complet
    python run_pipeline.py --step 4 --resume       # Reprendre complementaires
    python run_pipeline.py --all                   # Etapes 0 → 2 (sans LLM)
"""

import sys
import argparse
from pathlib import Path

# Ajouter la racine au path pour les imports
sys.path.insert(0, str(Path(__file__).resolve().parent))

from pipeline import config
from pipeline.step_0_inspect import run as run_inspect
from pipeline.step_2_filter import run as run_filter
from pipeline.step_3_audit_tag import run as run_audit_tag
from pipeline.step_4_integrate import run as run_integrate


def print_status():
    """Affiche l'etat actuel du pipeline."""
    print(f"\n{'=' * 80}")
    print(f"  PIPELINE MED_DONNE — ETAT ACTUEL")
    print(f"{'=' * 80}\n")

    files_status = [
        ("Etape 0", "Sources JSON/JSONL", config.ROOT, "dossier"),
        ("Etape 2 IN", "merged_clean.jsonl", config.MERGED_FILE, "fichier"),
        ("Etape 2 OUT", "cleaned_v2.jsonl", config.CLEANED_FILE, "fichier"),
        ("Etape 3 OUT", "tagged_v2.jsonl", config.TAGGED_FILE, "fichier"),
        ("Etape 4 IN", "complementaires_2000.jsonl", config.COMPLEMENTARY_FILE, "fichier"),
        ("Etape 4 OUT", "tagged_v2_FINAL.jsonl", config.FINAL_FILE, "fichier"),
    ]

    for label, name, path, kind in files_status:
        if kind == "dossier":
            n_files = len(list(path.glob("*.json")) + list(path.glob("*.jsonl")))
            status = f"{n_files} fichiers" if n_files > 0 else "vide"
        else:
            if path.exists():
                size = path.stat().st_size
                # Compter les lignes
                with open(path, "r", encoding="utf-8") as f:
                    n_lines = sum(1 for line in f if line.strip())
                status = f"{n_lines} items ({size:,} octets)"
            else:
                status = "absent"

        marker = "OK" if (kind == "fichier" and path.exists()) or (kind == "dossier") else "--"
        print(f"  [{marker:2s}] {label:12s} | {name:35s} | {status}")

    print(f"\n{'=' * 80}\n")


def main():
    parser = argparse.ArgumentParser(
        description="Pipeline de nettoyage et tagging MED_DONNE",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Etapes disponibles :
  0  Inspection des fichiers source
  2  Filtrage des artefacts de templating
  3  Audit qualite + tagging V2 (LLM)
  4  Integration des questions complementaires (LLM)

Exemples :
  python run_pipeline.py --status
  python run_pipeline.py --step 0
  python run_pipeline.py --step 2
  python run_pipeline.py --step 3 --test 100
  python run_pipeline.py --step 3 --full
  python run_pipeline.py --step 3 --resume
  python run_pipeline.py --all
        """,
    )
    parser.add_argument("--step", type=int, choices=[0, 2, 3, 4],
                        help="Etape a executer")
    parser.add_argument("--all", action="store_true",
                        help="Executer etapes 0 + 2 (sans LLM)")
    parser.add_argument("--status", action="store_true",
                        help="Afficher l'etat du pipeline")
    parser.add_argument("--test", type=int, default=None,
                        help="Mode test avec N questions (etapes 3-4)")
    parser.add_argument("--full", action="store_true",
                        help="Mode complet (etapes 3-4)")
    parser.add_argument("--resume", action="store_true",
                        help="Reprendre depuis checkpoint (etapes 3-4)")

    args = parser.parse_args()

    config.OUTPUT_DIR.mkdir(exist_ok=True)

    # Aucun argument → aide + status
    if not any([args.step is not None, args.all, args.status]):
        parser.print_help()
        print_status()
        return

    if args.status:
        print_status()
        return

    if args.all:
        print(f"\n{'#' * 80}")
        print(f"  PIPELINE COMPLET (etapes 0 + 2)")
        print(f"{'#' * 80}")
        run_inspect()
        run_filter()
        print(f"\n  Pipeline termine. Pour le tagging LLM :")
        print(f"    python run_pipeline.py --step 3 --test 100")
        return

    if args.step == 0:
        run_inspect()

    elif args.step == 2:
        run_filter()

    elif args.step == 3:
        if not (args.test or args.full or args.resume):
            print("Etape 3 : precise --test N / --full / --resume")
            sys.exit(1)
        if args.test:
            run_audit_tag(mode="test", n=args.test)
        elif args.resume:
            run_audit_tag(mode="full", resume=True)
        else:
            run_audit_tag(mode="full")

    elif args.step == 4:
        if not (args.test or args.full or args.resume):
            print("Etape 4 : precise --test N / --full / --resume")
            sys.exit(1)
        if args.test:
            run_integrate(mode="test", n=args.test)
        elif args.resume:
            run_integrate(mode="full", resume=True)
        else:
            run_integrate(mode="full")


if __name__ == "__main__":
    main()
