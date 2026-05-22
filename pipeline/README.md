# Pipeline de nettoyage MED_DONNE

## Ce que fait ce pipeline

Ce pipeline prend des **questions medicales brutes** (generees par LLM a partir de guides MSF)
et les transforme en un **dataset propre, classe et pret pour l'entrainement**.

```
ENTREE                              SORTIE
─────                               ──────
Questions brutes                    Questions propres
(vrac, doublons, artefacts)         + classees par taxonomie
                                    + auditees par LLM
```

## Le probleme qu'il resout

Les questions generees par ChatGPT contiennent des artefacts :

```
BRUT (inutilisable tel quel) :
  "Comment reconnaitre precocement TB pulmonaire ? variante 709"
  "Comment reconnaitre precocement SRO ? en dispensaire rural"
  "J'ai un femme enceinte avec signes severes..."
  "Quel traitement pour un cas de Ringer Lactate ?"

APRES PIPELINE (propre, classe) :
  {
    "id": "Q00001",
    "question": "Comment ameliorer le depistage de cholera severe ?",
    "mode_interrogation": "protocolaire",
    "type_question": "criteres_decision",
    "type": "public_health",
    "audit": "kept"
  }
```

## Les 4 etapes

### Etape 0 — Inspection
**Quoi** : Scanne les fichiers source et affiche les stats (volume, schema, exemples).
**Pourquoi** : Comprendre ce qu'on a avant de toucher quoi que ce soit.

```bash
python run_pipeline.py --step 0
```

### Etape 2 — Filtrage des artefacts (sans LLM)
**Quoi** : Nettoyage automatique par regex.
**Pourquoi** : Virer les artefacts de generation (slots, fragments, structures cassees).

3 actions possibles par question :
- **Intacte** : rien a changer → gardee telle quelle
- **Reformatee** : queue mal placee → corrigee automatiquement
- **Rejetee** : structure cassee ou slot incoherent → eliminee

```
AVANT : "Comment reconnaitre SRO ? en dispensaire rural"
APRES : "Comment reconnaitre SRO en dispensaire rural ?"
        (queue deplacee avant le ?)

AVANT : "Comment reconnaitre TB ? variante 709"
APRES : REJETEE (identifiant suspect 709)

AVANT : "Quel traitement pour un cas de Ringer Lactate ?"
APRES : REJETEE (medicament mis comme pathologie)
```

```bash
python run_pipeline.py --step 2
```

### Etape 3 — Audit + Classification par LLM
**Quoi** : Chaque question passe devant GPT-5.4-nano qui decide KEEP/FIX/REJECT
et classifie selon 3 axes.
**Pourquoi** : Les regex ne suffisent pas pour juger la qualite medicale.

Classification sur 3 axes :
- **mode_interrogation** : patient, pedagogique, protocolaire, diagnostique, sante_publique
- **type_question** : posologie, choix_therapeutique, signes_diagnostic, etc.
- **type** : clinical_medecin, education, public_health

```bash
python run_pipeline.py --step 3 --test 100   # tester sur 100
python run_pipeline.py --step 3 --full        # tout traiter
python run_pipeline.py --step 3 --resume      # reprendre apres coupure
```

### Etape 4 — Integration de questions supplementaires
**Quoi** : Ajoute un nouveau lot de questions (dedup + audit + fusion).
**Pourquoi** : Enrichir le dataset apres une premiere passe.

```bash
python run_pipeline.py --step 4 --full
```

## Exemple concret bout en bout

### Entree : merged_clean.jsonl (5 401 questions brutes)
```jsonl
{"id": "Q00001", "question": "Cibles tensionnelles selon profil de risque CV ?"}
{"id": "Q00029", "question": "Comment reconnaitre precocement TB pulmonaire ? variante 709"}
{"id": "Q00100", "question": "Comment reconnaitre SRO ? en dispensaire rural"}
{"id": "Q00200", "question": "Quel traitement pour un cas de Ringer Lactate ?"}
```

### Apres etape 2 : cleaned_v2.jsonl (4 583 questions)
```jsonl
{"id": "Q00001", "question": "Cibles tensionnelles selon profil de risque CV ?"}
{"id": "Q00085", "question": "Comment reconnaitre SRO en dispensaire rural ?"}
```
Q00029 rejetee (identifiant suspect), Q00200 rejetee (slot incoherent).
Q00100 reformatee (queue deplacee).

### Apres etape 3 : tagged_v2.jsonl (3 955 questions classees)
```jsonl
{
  "id": "Q00001",
  "question": "Cibles tensionnelles selon profil de risque CV ?",
  "mode_interrogation": "protocolaire",
  "type_question": "criteres_decision",
  "type": "clinical_medecin",
  "audit": "kept"
}
```

### Apres etape 4 : tagged_v2_FINAL.jsonl (5 924 questions)
Fusion des 3 955 existantes + 1 969 nouvelles complementaires.

## Structure des fichiers

```
MED_DONNE/
├── run_pipeline.py          # Point d'entree unique
├── pipeline/
│   ├── config.py            # Toute la configuration
│   ├── io_utils.py          # Lecture/ecriture JSONL, checkpoints
│   ├── llm_client.py        # Client OpenAI, validation, cout
│   ├── step_0_inspect.py    # Inspection
│   ├── step_2_filter.py     # Filtrage regex
│   ├── step_3_audit_tag.py  # Audit + classification LLM
│   └── step_4_integrate.py  # Integration complementaires
├── .env                     # OPENAI_API_KEY=sk-...
├── output/                  # Tous les resultats
└── *.jsonl                  # Fichiers source
```

## Commandes rapides

```bash
# Voir l'etat du pipeline
python run_pipeline.py --status

# Pipeline complet sans LLM (etapes 0 + 2)
python run_pipeline.py --all

# Audit LLM : d'abord tester, puis lancer
python run_pipeline.py --step 3 --test 100
python run_pipeline.py --step 3 --full

# Si interruption, reprendre
python run_pipeline.py --step 3 --resume
```

## Pour reutiliser sur un autre dataset

1. Mettre les nouveaux fichiers .jsonl dans le dossier racine
2. Adapter `config.py` : chemins, patterns de rejet, taxonomie
3. Lancer `python run_pipeline.py --all` puis `--step 3 --full`
