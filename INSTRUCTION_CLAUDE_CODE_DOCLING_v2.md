# 📋 INSTRUCTION CLAUDE CODE — Améliorations spécifiques du template docling

> À coller dans Claude Code après son diagnostic initial.

---

## CONTEXTE

Tu as identifié 7 axes d'amélioration. Je veux que tu implémentes les **4 plus critiques** 
pour le projet MED_DONNE (les 3 PDFs : Guide clinique MSF, Guideline 170, TB 2025).

L'objectif est de produire 3 fichiers chunks.jsonl optimisés pour un pipeline RAG médical.

---

## PRIORITÉS — DANS CET ORDRE

### 🔴 PRIORITÉ 1 — Traitement spécial des tableaux Markdown

**Problème identifié** : sur le PDF `msf_guide_clinique` déjà traité, des tableaux 
d'antibiothérapie (~2000-3000 chars) ont été coupés en 3-5 chunks différents, 
chaque ligne perdant ses en-têtes de colonnes. Inutilisable pour RAG.

**Exemple concret** :
```
AVANT (5 chunks séparés inutilisables) :
  chunk_25 : "...Traitement de la fièvre... [début tableau]"
  chunk_26 : "...| céfazoline (ou vancomycine)..." [pas d'en-tête]
  chunk_27 : "...| Gynécologique streptocoque..." [pas d'en-tête]
  chunk_29 : "...| clindamycine + ciprofloxacine..." [pas d'en-tête]
  chunk_30 : "...| ampicilline perfusion IV..." [pas d'en-tête]

APRÈS (1 chunk atomique exploitable) :
  chunk_25 : "| Foyer infectieux | Antibiotique |
              |---|---|
              | Pulmonaire | céfazoline (ou vancomycine) |
              | Gynécologique | clindamycine + ciprofloxacine |
              | Digestive | ampicilline + métronidazole |
              ..."  ← TABLEAU ENTIER
```

**Implémentation requise** :

1. **Détecteur de tableau Markdown** :
   ```python
   def detect_table_blocks(markdown_text):
       """
       Retourne une liste de tuples (start, end, table_content) 
       pour chaque tableau détecté.
       Détection: ligne contenant '|---' (séparateur) précédée d'une 
       ligne d'en-tête, suivie de lignes commençant par '|'.
       """
       # Pattern : header_line + separator_line + data_lines
       pattern = r'(\|[^\n]+\|\n\|[\s\-\|:]+\|\n(?:\|[^\n]+\|\n?)+)'
       # ...
   ```

2. **Chunker hybride** :
   - Si une section contient un tableau **>500 chars** : le tableau devient 
     UN CHUNK ATOMIQUE (même s'il dépasse max_chunk_size de 1500)
   - Si plusieurs tableaux dans la section : chacun = un chunk
   - Le texte ENTRE les tableaux suit le chunking normal (par taille)
   - Limite plafond : un chunk-tableau peut faire jusqu'à 4000 chars

3. **Ajouter au schéma** un champ booléen :
   ```python
   chunk["is_table_chunk"] = True  # si chunk = tableau atomique
   chunk["contains_table"] = True  # si chunk contient un tableau (même partiel)
   ```

### 🟠 PRIORITÉ 2 — Chunking adaptatif par type de contenu

**Problème** : taille fixe (1500/1000) ne convient pas à tous les types.

**Implémentation** :

```python
def determine_chunk_size(section_text, section_path):
    """Détermine la taille de chunk selon le contenu détecté."""
    
    # Détection du type de contenu
    has_table = '|---' in section_text or section_text.count('|') > 10
    has_long_list = section_text.count('\n- ') > 5
    has_dosage_info = bool(re.search(r'\d+\s*(mg|g|ml|UI)/(kg|jour|prise)', section_text))
    
    if has_table:
        return 3000, 200  # max=3000, overlap=200
    elif has_long_list:
        return 2000, 150  # listes : on garde l'intégralité si possible
    elif has_dosage_info:
        return 2000, 150  # posologies : contexte important
    else:
        return 1500, 100  # prose normale
```

### 🟡 PRIORITÉ 3 — Détection et marquage des doublons

**Problème** : pas de détection de doublons inter-chunks.

**Implémentation** :

```python
def detect_duplicate_chunks(chunks, similarity_threshold=0.95):
    """
    Détecte les chunks quasi-identiques (texte normalisé identique).
    Marque le doublon avec is_duplicate=True et duplicate_of=chunk_id_original.
    NE SUPPRIME PAS - laisse l'utilisateur décider.
    """
    seen_normalized = {}
    for chunk in chunks:
        # Normalisation: lowercase, espaces multiples → 1, ponctuation supprimée
        text_norm = re.sub(r'\s+', ' ', chunk['text'].lower())
        text_norm = re.sub(r'[^\w\s]', '', text_norm).strip()
        
        # Hash + comparaison
        if text_norm in seen_normalized:
            chunk['is_duplicate'] = True
            chunk['duplicate_of'] = seen_normalized[text_norm]
        else:
            chunk['is_duplicate'] = False
            seen_normalized[text_norm] = chunk['id']
    
    return chunks
```

### 🟢 PRIORITÉ 4 — Scoring qualité par chunk

**Problème** : pas de scoring qualité.

**Implémentation simple** (heuristique, pas de LLM) :

```python
def score_chunk_quality(chunk):
    """
    Score 0-1 basé sur des heuristiques.
    Permet de filtrer ou pondérer les chunks faibles au retrieval.
    """
    text = chunk['text']
    score = 1.0
    
    # Pénalités
    if len(text) < 200: score -= 0.3        # trop court
    if text.count('|') > len(text) * 0.05:  # densité de '|' suspicieuse
        score -= 0.2
    if not re.search(r'[a-zàâäéèêëïîôöùûüç]', text.lower()):  # pas de texte alphabétique
        score -= 0.5
    
    # Bonus
    if chunk.get('is_table_chunk'):
        score += 0.1  # tableaux atomiques = haute valeur
    if any(kw in text.lower() for kw in 
           ['mg/kg', 'mg/jour', 'voie', 'pendant', 'jours', 'heures']):
        score += 0.1  # posologie présente
    
    return max(0.0, min(1.0, score))

# Ajouter au chunk
chunk['quality_score'] = score_chunk_quality(chunk)
```

---

## CE QUI N'EST PAS DEMANDÉ (à NE PAS faire)

- ❌ Pas de validation sémantique par LLM (trop cher pour un POC)
- ❌ Pas de découpe sémantique de l'overlap (complexité non justifiée)
- ❌ Pas de refonte de la hiérarchie (le code actuel marche)

---

## SCHÉMA DE SORTIE ATTENDU

Chaque chunk doit avoir au minimum :

```json
{
  "id": "...",
  "source": "...",
  "chapter": "...",
  "pathology": "...",
  "section_path": [...],
  "text": "...",
  "char_count": ...,
  "chunk_index": ...,
  "depth": ...,
  "metadata": {...},
  
  // NOUVEAUX CHAMPS (Priorités 1-4)
  "is_table_chunk": true|false,
  "contains_table": true|false,
  "is_duplicate": true|false,
  "duplicate_of": null | "chunk_id",
  "quality_score": 0.0-1.0
}
```

---

## TESTS DE VALIDATION

Une fois les améliorations faites, exécute ces 3 tests :

### Test 1 — Préservation des tableaux
Prends 1 section de `msf_guide_clinique` qui contient un tableau (ex: "Choc septique" 
chapitre 1). Compare le résultat avant/après :
- AVANT : combien de chunks ?
- APRÈS : combien de chunks ?
- Le tableau est-il dans un seul chunk ?

### Test 2 — Détection doublons
Crée un markdown synthétique avec 2 sections identiques répétées. Vérifie que :
- 2 chunks sont générés
- Le 2ème a `is_duplicate=True` et `duplicate_of=chunk_id_du_premier`

### Test 3 — Scoring qualité
Crée un markdown avec :
- 1 section riche (posologie + tableau)
- 1 section pauvre (juste un titre + 1 ligne)
- 1 section corrompue (uniquement des `|` sans texte)

Vérifie que les scores sont cohérents : riche > pauvre > corrompu.

---

## LIVRABLES

1. **Code modifié** dans le template (mêmes fichiers)
2. **CHANGELOG.md** avec les 4 améliorations décrites
3. **3 tests** dans un dossier `tests/` (test_tables.py, test_dedup.py, test_quality.py)
4. **README mis à jour** avec exemples d'utilisation des nouveaux champs

---

## VALIDATION FINALE

Le pipeline doit pouvoir être lancé ainsi pour les 3 PDFs MED_DONNE :

```bash
python main.py --pdf guide_clinique.pdf --output chunks/guide_clinique_chunks.jsonl
python main.py --pdf tuberculose_2025.pdf --output chunks/tuberculose_chunks.jsonl
python main.py --pdf cholera.pdf --output chunks/cholera_chunks.jsonl
```

Et produire des chunks où :
- ✅ Tableaux préservés intacts (`is_table_chunk=True` pour chunks-tableaux)
- ✅ Doublons identifiés (`is_duplicate=True`)
- ✅ Qualité scorée (`quality_score`)
- ✅ Taille adaptée au type de contenu

---

## SI DIFFICULTÉS

Si un point est complexe à implémenter (ex: détection robuste des tableaux Markdown 
avec cas edge), simplifie l'approche et documente la limitation dans CHANGELOG.md.
On préfère un système robuste à un système parfait.

Si tu détectes que mon template actuel a une architecture qui rend ces changements 
difficiles (ex: fonctions trop monolithiques), propose-moi un refactoring AVANT de coder.

Lance-toi sur la Priorité 1 d'abord. Quand elle est validée par les tests, tu enchaînes 
sur les priorités 2-3-4.
