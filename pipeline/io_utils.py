"""
Utilitaires I/O partages par toutes les etapes du pipeline.
Lecture/ecriture JSONL, checkpoints, normalisation.
"""

import json
import re
from pathlib import Path


def load_jsonl(filepath: Path) -> list[dict]:
    """Charge un fichier JSONL (une ligne = un objet JSON)."""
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


def save_jsonl(filepath: Path, items: list[dict]):
    """Ecrit une liste de dicts en JSONL."""
    with open(filepath, "w", encoding="utf-8") as f:
        for item in items:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")


def append_jsonl(filepath: Path, item: dict):
    """Ajoute une ligne a un fichier JSONL existant."""
    with open(filepath, "a", encoding="utf-8") as f:
        f.write(json.dumps(item, ensure_ascii=False) + "\n")


def load_any_json(filepath: Path) -> list[dict]:
    """Charge un fichier .json (array) ou .jsonl (lignes)."""
    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read().strip()

    # Tentative JSON array
    try:
        data = json.loads(content)
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return [data]
    except json.JSONDecodeError:
        pass

    # Fallback JSONL
    items = []
    for line in content.split("\n"):
        line = line.strip()
        if not line:
            continue
        try:
            items.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return items


def load_checkpoint(filepath: Path) -> set:
    """Charge les IDs deja traites depuis un fichier checkpoint."""
    if not filepath.exists():
        return set()
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            return set(json.load(f).get("processed_ids", []))
    except Exception:
        return set()


def save_checkpoint(filepath: Path, processed_ids: set):
    """Sauvegarde les IDs traites dans un fichier checkpoint."""
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump({"processed_ids": list(processed_ids)}, f)


def normaliser(q: str) -> str:
    """Normalise une question pour comparaison / deduplication."""
    q = q.lower().strip()
    q = re.sub(r"\s+", " ", q)
    q = re.sub(r"[.?!]+$", "", q)
    q = re.sub(r"['']", "'", q)
    q = re.sub(r"[—–\-]", "-", q)
    return q
