# 📋 INSTRUCTION POUR CLAUDE CODE — Audit & nettoyage final

> À coller directement dans Claude Code (terminal Claude Code dans `MED_DONNE/`).

---

## CONTEXTE

Je suis Sadou, data scientist. Je prépare un dataset médical (`cleaned_v2.jsonl`) qui contient environ 4583 questions médicales en français destinées à entraîner un modèle d'assistant médical IA pour soignants en zone rurale francophone.

Un premier filtre regex a déjà été passé (`02_filter_artifacts.py`) qui :
- Reformaté les queues templating (déplacement du `?`)
- Rejeté les slots incohérents évidents (Ringer Lactate, CTC, etc.)

Il reste **~10% de questions bizarres** que la regex n'a pas attrapées. Avant de payer un tagging GPT-4o-mini, je veux que **tu** (Claude Code) parcoures le fichier et fasses un second nettoyage intelligent.

---

## TÂCHE PRÉCISE

Lis le fichier `output/cleaned_v2.jsonl` (~4583 lignes JSONL, schéma `{"id": "Q00001", "question": "..."}`).

Pour **chaque question**, classifie-la en 3 catégories :

### ✅ **KEEP** — Question médicalement valide
- Question clinique claire avec pathologie identifiable
- Cas patient avec contexte concret
- Question pédagogique propre sur un sujet médical défini
- Question protocolaire/diagnostique cohérente

### 🔧 **FIX** — Question récupérable avec correction mineure
- Double `?` au milieu et à la fin → garder uniquement le `?` final
  - Ex: `"Comment gérer méningite chez un nouveau-né ? aux urgences ?"`
  - → `"Comment gérer méningite chez un nouveau-né aux urgences ?"`
- Erreur grammaticale mineure récupérable
  - Ex: `"de anémie"` → `"d'anémie"`
- Espaces multiples ou ponctuation parasite

### ❌ **REJECT** — Question à éliminer
- Slot non rempli avec concept abstrait au lieu de pathologie :
  - `"investigation d'alerte choléra"` utilisé comme pathologie
  - `"surveillance épidémiologique"` utilisé comme pathologie
  - `"prévention transmission"` utilisé comme pathologie
  - `"promotion de la santé"` utilisé comme pathologie
  - `"contrôle qualité"`, `"organisation des soins"` utilisés comme pathologie
- Question médicalement incohérente :
  - `"Comment diagnostiquer un cas de [médicament] ?"` (un médicament n'est pas un cas)
  - `"signes de gravité de [acte technique] ?"` (un acte n'a pas de signes de gravité)
  - `"Quels sont les complications de [concept abstrait] ?"`
- Question trop vague pour être taguée :
  - `"Schéma standard recommandé pour [pathologie] ?"` SANS précision (de quoi : ttt, dépistage, suivi ?)
  - `"Quels points clés retenir concernant X ?"` SANS angle clair
- Phrases tronquées ou cassées syntaxiquement
- Mention d'identifiants suspects résiduels (variante N, option N, slot N)

---

## RÈGLES DE DÉCISION

**Sois STRICT mais pas excessivement zélé.** Si tu hésites entre KEEP et REJECT, regarde :
- Est-ce qu'un médecin trouverait cette question utile dans sa pratique ?
- Est-ce qu'on peut y répondre avec une recommandation médicale concrète ?
- Si oui aux deux → **KEEP**

**Sois GÉNÉREUX sur FIX.** Si une question est médicalement bonne mais a juste un défaut de format (double `?`, espace, faute grammaticale), corrige-la et garde-la.

**Pour les questions sur des sujets HORS corpus MSF** (cardio spécialisée, oncologie, neurochir, maladies auto-immunes) : KEEP quand même. Elles serviront pour les cas "info_insuffisante" en Phase 3.

---

## LIVRABLES ATTENDUS

Produis 3 fichiers dans `output/` :

### 1. `output/audit_final.jsonl`
Toutes les questions conservées (KEEP + FIX), au format :
```json
{"id": "Q00001", "question": "...", "audit": "kept"}
{"id": "Q00002", "question": "...", "audit": "fixed", "original": "..."}
```
- Re-numérote les IDs proprement (Q00001 → QXXXXX continu après filtrage)
- Pour les FIX, garde la version corrigée dans `question` et l'originale dans `original`

### 2. `output/audit_rejected.jsonl`
Questions rejetées avec raison concise :
```json
{"id": "Q00042", "question": "...", "raison": "slot_concept_abstrait: investigation d'alerte"}
{"id": "Q00867", "question": "...", "raison": "question_vague: schéma sans précision"}
```

### 3. `output/audit_report.md`
Rapport en markdown :
- Total entrée / KEEP / FIX / REJECT (avec pourcentages)
- Top 10 raisons de rejet (avec counts)
- 20 exemples de FIX (avant → après)
- 20 exemples de REJECT (avec raison)
- 20 exemples de KEEP au hasard (pour vérification que tu gardes les bonnes)

---

## CONTRAINTES TECHNIQUES

- Lis le fichier en streaming si possible (4583 lignes, c'est gérable mais pas énorme)
- N'utilise pas d'API LLM externe — fais ça avec ton jugement direct + Python pur (regex + heuristiques)
- Ne modifie pas `cleaned_v2.jsonl` (le fichier source)
- Travaille sur ton instance locale, pas besoin de me demander confirmation à chaque étape
- Si tu rencontres des patterns d'erreur récurrents que tu ne sais pas trancher (>20 cas similaires), liste-les dans le rapport et explique ta décision

---

## QUALITÉ ATTENDUE

Sur les ~4583 questions, je m'attends à :
- KEEP intact : ~75-80% (3400-3600)
- FIX : ~5-10% (200-450)
- REJECT : ~10-15% (450-700)

Si tu rejettes >25% ou <5%, c'est probablement que tes critères sont mal calibrés — relis tes décisions.

---

## VÉRIFICATION POST-TRAITEMENT

Une fois fini, échantillonne 30 questions au hasard de `audit_final.jsonl` et affiche-les dans le rapport. Je veux pouvoir vérifier visuellement que tout est propre avant de passer au tagging GPT.

---

## SI BESOIN

Si tu détectes que le fichier source a un problème (encodage, format JSONL cassé, etc.), arrête-toi et signale-le-moi avant de produire les livrables.

Lance-toi.
