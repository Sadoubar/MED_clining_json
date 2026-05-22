# Rapport de fusion — Phase 1

## Volumes

- Total brut extrait : **6000**
- Après filtre longueur [8-60 mots] : 5500 (rejetés: 500)
- Après dédup exacte : **5401** (doublons: 99)
- **Total final dans `merged_clean.jsonl` : 5401**

## Stats par fichier source

| Fichier | Extrait brut | Conservé final |
|---|---|---|
| 1000_questions_3_documents.jsonl | 1000 | 924 |
| cholera_1000_questions.jsonl | 1000 | 1000 |
| guide170_1000_questions.jsonl | 1000 | 952 |
| questions_3_guides_1000.jsonl | 1000 | 965 |
| questions_medicales_500 (1).json | 500 | 447 |
| questions_medicales_500.json | 500 | 114 |
| questions_tuberculose_500.jsonl | 500 | 499 |
| questions_tuberculose_500_v2.jsonl | 500 | 500 |

## Raisons de rejet

- trop court: 500
- doublon de 'Femme enceinte avec suspicion de choc — conduite à...': 4
- doublon de 'Quels sont les signes de gravité dans paludisme ?...': 4
- doublon de 'Patient âgé avec érysipèle et insuffisance rénale ...': 4
- doublon de 'Protocole de prise en charge de VIH pédiatrique ?...': 4
- doublon de 'Quels examens demander devant suspicion de choc ?...': 3
- doublon de 'Quels examens demander devant suspicion de douleur...': 3
- doublon de 'Devant traumatisme avec fièvre persistante, quels ...': 3
- doublon de 'Protocole de prise en charge de hypoglycémie pédia...': 3
- doublon de 'Quels sont les signes de gravité de paludisme sévè...': 2
- doublon de 'Patient âgé avec hypoglycémie et insuffisance réna...': 2
- doublon de 'Devant douleur avec fièvre persistante, quels diag...': 2
- doublon de 'Devant hypotension et drépanocytose, quelle urgenc...': 2
- doublon de 'Devant drépanocytose avec fièvre persistante, quel...': 2
- doublon de 'Quels examens demander devant suspicion de drépano...': 2
- doublon de 'Protocole de prise en charge de traumatisme pédiat...': 2
- doublon de 'Quels examens demander devant suspicion de anémie ...': 2
- doublon de 'Comment prévenir infection urinaire en zone rurale...': 2
- doublon de 'Quels sont les signes de gravité dans pneumonie ?...': 2
- doublon de 'Patient VIH avec choc et allergie pénicilline — qu...': 2
- doublon de 'Protocole de prise en charge de érysipèle pédiatri...': 2
- doublon de 'Quels sont les signes de gravité de choc septique ...': 1
- doublon de 'Quels sont les signes de gravité de infection resp...': 1
- doublon de 'Quels diagnostics différentiels évoquer devant dés...': 1
- doublon de 'Quels diagnostics différentiels évoquer devant dou...': 1
- doublon de 'Quels sont les signes de gravité de anémie sévère ...': 1
- doublon de 'Comment prévenir prostatite aiguë dans une communa...': 1
- doublon de 'Quels sont les signes de gravité de convulsions ?...': 1
- doublon de 'Quels sont les signes de gravité de embolie pulmon...': 1
- doublon de 'Quels sont les signes de gravité de TB chez patien...': 1
- doublon de 'Quels sont les signes de gravité de prostatite aig...': 1
- doublon de 'Quels sont les signes de gravité de déshydratation...': 1
- doublon de 'Quels sont les signes de gravité de infection tube...': 1
- doublon de 'Quels diagnostics différentiels évoquer devant mén...': 1
- doublon de 'Quels diagnostics différentiels évoquer devant inf...': 1
- doublon de 'Quels diagnostics différentiels évoquer devant Xpe...': 1
- doublon de 'Quels sont les signes de gravité de hypertension a...': 1
- doublon de 'Quels sont les signes de gravité de diabète de typ...': 1
- doublon de 'Quels sont les signes de gravité de méningite tube...': 1
- doublon de 'Enfant 3 ans avec pneumonie sévère — quel traiteme...': 1
- doublon de 'Femme enceinte avec suspicion de méningite — condu...': 1
- doublon de 'Patient âgé avec convulsions et insuffisance rénal...': 1
- doublon de 'Devant hypotension et infection urinaire, quelle u...': 1
- doublon de 'Quels examens demander devant suspicion de méningi...': 1
- doublon de 'Devant hypotension et anémie, quelle urgence évoqu...': 1
- doublon de 'Devant hypotension et pneumonie, quelle urgence év...': 1
- doublon de 'Quels sont les signes de gravité dans érysipèle ?...': 1
- doublon de 'Patient VIH avec traumatisme et allergie pénicilli...': 1
- doublon de 'Enfant 3 ans avec VIH sévère — quel traitement ini...': 1
- doublon de 'J'ai un patient adulte avec méningite et hypotensi...': 1
- doublon de 'Patient âgé avec pneumonie et insuffisance rénale ...': 1
- doublon de 'Devant pneumonie avec fièvre persistante, quels di...': 1
- doublon de 'Devant hypotension et paludisme, quelle urgence év...': 1
- doublon de 'Devant anémie avec fièvre persistante, quels diagn...': 1
- doublon de 'Patient VIH avec pneumonie et allergie pénicilline...': 1
- doublon de 'Devant méningite avec fièvre persistante, quels di...': 1
- doublon de 'Quels sont les signes de gravité dans anémie ?...': 1
- doublon de 'Patient VIH avec drépanocytose et allergie pénicil...': 1
- doublon de 'Devant hypotension et douleur, quelle urgence évoq...': 1
- doublon de 'Patient âgé avec douleur et insuffisance rénale — ...': 1
- doublon de 'Patient âgé avec drépanocytose et insuffisance rén...': 1
- doublon de 'J'ai un patient adulte avec drépanocytose et hypot...': 1
- doublon de 'Schéma thérapeutique de infection urinaire chez ad...': 1
- doublon de 'Quels sont les signes de gravité dans déshydratati...': 1
- doublon de 'Devant hypotension et méningite, quelle urgence év...': 1
- doublon de 'Patient VIH avec paludisme et allergie pénicilline...': 1
- doublon de 'Patient VIH avec anémie et allergie pénicilline — ...': 1
- doublon de 'Devant déshydratation avec fièvre persistante, que...': 1

## Schéma de sortie

```json
{"id": "Q00001", "question": "..."}
```

Aucune autre métadonnée — base neutre pour tagging Phase 2.
