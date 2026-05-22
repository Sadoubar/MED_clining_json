# MED_clining_json

Pipeline de nettoyage et classification de questions medicales generees par LLM.

## Contexte

Ce projet fait partie d'un pipeline plus large de creation d'un assistant IA medical
pour les agents de sante en zones rurales francophones (contexte MSF).

### Methode de generation des questions

1. **Source** : 3 guides medicaux MSF en PDF (Tuberculose 2025, Guideline 170, Guideline 800)
2. **Generation** : Les PDFs ont ete uploades sur ChatGPT avec un prompt demandant de
   generer des questions medicales variees (cas patient, questions pedagogiques, protocoles...)
3. **Resultat brut** : ~5 400 questions en vrac, reparties dans plusieurs fichiers JSON/JSONL,
   avec des artefacts de generation (slots non remplis, identifiants internes, queues mal placees)

### Le probleme

Les questions generees par LLM ne sont pas directement utilisables :

```
"Comment reconnaitre TB pulmonaire ? variante 709"     ← identifiant interne fuite
"Comment reconnaitre SRO ? en dispensaire rural"        ← queue mal placee apres le ?
"J'ai un femme enceinte avec signes severes..."         ← erreur grammaticale du template
"Quel traitement pour un cas de Ringer Lactate ?"       ← medicament mis comme pathologie
```

### La solution : ce pipeline

```
5 401 questions brutes
        |
   [Etape 2] Filtrage regex — supprime artefacts, reformate, rejette les cassees
        |
   4 583 questions propres
        |
   [Etape 3] Audit + classification LLM (GPT-5.4-nano)
        |       Chaque question : KEEP / FIX / REJECT
        |       + classification sur 3 axes taxonomiques
        |
   3 955 questions classees
        |
   [Etape 4] Integration de 2 000 questions complementaires
        |       (deduplication + audit + fusion)
        |
   5 924 questions finales, propres et classees
```

## Schema de donnees

### Entree (question brute)
```json
{"id": "Q00001", "question": "Cibles tensionnelles selon profil de risque CV ?"}
```

### Sortie (question nettoyee + classee)
```json
{
  "id": "Q00001",
  "question": "Cibles tensionnelles selon profil de risque CV ?",
  "mode_interrogation": "protocolaire",
  "type_question": "criteres_decision",
  "type": "clinical_medecin",
  "audit": "kept"
}
```

### Taxonomie de classification (3 axes)

**mode_interrogation** — contexte de la question :
| Valeur | Description |
|--------|-------------|
| `patient` | Soignant avec patient devant lui (profil concret) |
| `pedagogique` | Apprentissage/revision sans patient |
| `protocolaire` | Reference a un protocole standard |
| `diagnostique` | Orientation devant un syndrome |
| `sante_publique` | Population/prevention/epidemiologie |

**type_question** — nature de ce qui est demande :
| Valeur | Description |
|--------|-------------|
| `posologie` | Dose/voie/frequence/duree |
| `choix_therapeutique` | Selection 1ere intention |
| `adaptation_thera` | Modification face a contrainte |
| `criteres_decision` | Quand referer/arreter/escalader |
| `signes_diagnostic` | Reconnaitre/diagnostiquer |
| `mecanisme_definition` | Comprendre/expliquer |
| `protocole_procedure` | Sequence d'etapes |

**type** — categorie generale :
| Valeur | Description |
|--------|-------------|
| `clinical_medecin` | Decision clinique (72.6%) |
| `education` | Formation (13.6%) |
| `public_health` | Sante publique (13.8%) |

## Structure du projet

```
MED_clining_json/
├── run_pipeline.py              # Orchestrateur unique
├── pipeline/
│   ├── config.py                # Configuration centralisee
│   ├── io_utils.py              # Lecture/ecriture JSONL, checkpoints
│   ├── llm_client.py            # Client OpenAI, prompt, validation
│   ├── step_0_inspect.py        # Inspection des fichiers source
│   ├── step_2_filter.py         # Filtrage artefacts (regex)
│   ├── step_3_audit_tag.py      # Audit + tagging (LLM)
│   └── step_4_integrate.py      # Integration complementaires
├── output/                      # Resultats a chaque etape
│   ├── merged_clean.jsonl       # 5 401 questions fusionnees
│   ├── cleaned_v2.jsonl         # 4 583 apres filtrage
│   ├── tagged_v2.jsonl          # 3 955 apres audit LLM
│   └── tagged_v2_FINAL.jsonl    # 5 924 dataset final
├── *.jsonl                      # Fichiers source
├── .env                         # OPENAI_API_KEY (non commite)
└── .gitignore
```

## Utilisation

### Prerequis

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install openai python-dotenv
```

Creer un fichier `.env` :
```
OPENAI_API_KEY=sk-...
```

### Commandes

```bash
# Voir l'etat du pipeline
python run_pipeline.py --status

# Inspecter les fichiers source
python run_pipeline.py --step 0

# Filtrer les artefacts (sans LLM, gratuit)
python run_pipeline.py --step 2

# Audit + classification LLM
python run_pipeline.py --step 3 --test 100    # tester sur 100 questions
python run_pipeline.py --step 3 --full         # tout traiter
python run_pipeline.py --step 3 --resume       # reprendre apres coupure

# Integrer des questions complementaires
python run_pipeline.py --step 4 --full
```

## Resultats

| Etape | Entree | Sortie | Taux |
|-------|--------|--------|------|
| Filtrage regex | 5 401 | 4 583 | 84.9% conserve |
| Audit LLM | 4 583 | 3 955 | 86.3% conserve |
| Complementaires | +2 000 | +1 969 | 98.5% conserve |
| **Total final** | **7 401** | **5 924** | **80.0%** |

## Anciens scripts

Les fichiers `inpect.py`, `clean.py`, `tag.py`, `clean2.py` sont les scripts originaux
avant refactorisation dans `pipeline/`. Ils sont conserves pour reference mais ne sont
plus necessaires — utiliser `run_pipeline.py` a la place.

## Licence

Les guides medicaux source sont la propriete de Medecins Sans Frontieres (MSF).
Les PDFs ne sont pas inclus dans ce depot.
