"""
Configuration centrale du pipeline.
Chemins, taxonomie, patterns de filtrage, parametres LLM.
"""

from pathlib import Path

# ── Chemins ──────────────────────────────────────────────────

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "output"

# Entrees
MERGED_FILE = OUTPUT_DIR / "merged_clean.jsonl"
CLEANED_FILE = OUTPUT_DIR / "cleaned_v2.jsonl"
COMPLEMENTARY_FILE = ROOT / "questions_complementaires_2000.jsonl"

# Sorties Phase 2 (filtre artefacts)
AUTO_REJECTED_FILE = OUTPUT_DIR / "auto_rejected.jsonl"
CORRECTIONS_LOG = OUTPUT_DIR / "corrections_log.jsonl"
AUDIT_SAMPLE_FILE = OUTPUT_DIR / "audit_sample.txt"
FILTER_REPORT = OUTPUT_DIR / "filter_report.md"

# Sorties Phase 3 (audit + tagging)
TAGGED_FILE = OUTPUT_DIR / "tagged_v2.jsonl"
AUDIT_REJECTED_FILE = OUTPUT_DIR / "audit_rejected.jsonl"
AUDIT_ERRORS_FILE = OUTPUT_DIR / "audit_errors.jsonl"
AUDIT_CHECKPOINT = OUTPUT_DIR / ".audit_checkpoint.json"
AUDIT_REPORT = OUTPUT_DIR / "audit_report.md"

# Sorties Phase 4 (complementaires)
COMP_CLEAN_FILE = OUTPUT_DIR / "complementaires_clean.jsonl"
COMP_TAGGED_FILE = OUTPUT_DIR / "tagged_v2_complementaires.jsonl"
COMP_REJECTED_FILE = OUTPUT_DIR / "rejected_complementaires.jsonl"
COMP_ERRORS_FILE = OUTPUT_DIR / "complementary_errors.jsonl"
COMP_CHECKPOINT = OUTPUT_DIR / ".complementary_checkpoint.json"
FINAL_FILE = OUTPUT_DIR / "tagged_v2_FINAL.jsonl"
FINAL_REPORT = OUTPUT_DIR / "final_report.md"


# ── LLM ──────────────────────────────────────────────────────

MODEL = "gpt-5.4-nano"
PARALLEL_WORKERS = 10
CHECKPOINT_INTERVAL = 100
MAX_RETRIES = 2

# Tarifs USD / 1M tokens
PRICE_INPUT = 0.20
PRICE_CACHED = 0.02
PRICE_OUTPUT = 1.50


# ── Filtrage (Phase 2) ──────────────────────────────────────

FILTER_MIN_MOTS = 6
FILTER_MAX_MOTS = 70

# Longueur pour Phase 4 (complementaires)
COMP_MIN_MOTS = 8
COMP_MAX_MOTS = 60

# Fragments a supprimer (slots ChatGPT fuites)
FRAGMENTS_A_SUPPRIMER = [
    r"\s*—\s*option\s*\d+\s*\??$",
    r"\s+variante\s*\d+\s*\??$",
    r"\s+variante\s*\d+(?=\s)",
    r"\s*\(\s*option\s*\d+\s*\)",
]

# Queues templating a deplacer avant le "?"
QUEUES_TEMPLATING = [
    r"\s+(en|dans|chez|à)\s+(zone|dispensaire|centre|camp|brousse|village|hôpital|"
    r"clinique|structure|poste|région|milieu|contexte)\s+[^?]+$",
    r"\s+(avec|sans|en|dans|sous)\s+(ressources?|absence|présence|cas|contexte|"
    r"contraintes?|condition|épidémie|urgence|laboratoire|équipement)\s+[^?]*$",
    r"\s+chez\s+(un|une|le|la|l['']|patient|enfant|adulte|nourrisson|nouveau-né|"
    r"adolescent|femme|homme|sujet)\s+[^?]+$",
    r"\s+pour\s+(un|une|le|la|patient|enfant)\s+[^?]+$",
    r"\s+pendant\s+(une|la|le)\s+[^?]+$",
]

# Patterns de rejet (slots incoherents)
PATTERNS_REJET = [
    r"\bcas de ringer lactate\b",
    r"\bcas de sérum\b",
    r"\bconcernant ringer lactate\b",
    r"\bconcernant réhydratation iv\b",
    r"\bconcernant désinfection\b",
    r"\bconcernant chlore\b",
    r"\bflambée de ringer\b",
    r"\bflambée de sérum\b",
    r"\bflambée de chlore\b",
    r"\bcompatibles avec ctc\b",
    r"\bcas de désinfection\b",
    r"\bsuspicion de ctc\b",
    r"\bdiagnostic de ctc\b",
    r"\bconcernant prévention transmission\s*\?",
    r"\bconcernant promotion de la santé\s*\?",
    r"\bun cas de prévention\b",
    r"\bun cas de promotion\b",
    r"\bun cas de surveillance\b",
    r"\bun cas de dépistage\b",
    r"\bj['']ai un femme\b",
    r"\bj['']ai un homme enceinte\b",
    r"\bun patient présentant gestion\b",
    r"\bun patient présentant prise en charge\b",
    r"\bun patient présentant suivi\b",
    r"^schéma standard recommandé pour \w+\s*\?$",
    r"^points clés retenir concernant\s+\w+\s*\?$",
    r"\[slot[_\s]",
    r"\{\{",
    r"<<",
]


# ── Taxonomie V2 ────────────────────────────────────────────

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
