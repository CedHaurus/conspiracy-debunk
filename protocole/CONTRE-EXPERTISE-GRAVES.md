# Contre-expertise des constats graves

Étape systématique avant publication de tout constat grave.

L'agent joue **l'avocat de Conspiracy Watch**. Pour chaque constat grave, il cherche la meilleure défense possible : la source citée dit-elle finalement la même chose ? le contexte du texte change-t-il le sens ? existe-t-il une source que nous n'avons pas vue ? le constat confond-il deux faits, deux dates, deux personnes ? Il lit l'extrait dans son contexte et **relit les preuves**.

Puis il tranche :
- **maintenu** : la défense ne tient pas ; le fait reproché est établi ;
- **reformulé** : le fait tient, mais la formulation doit être corrigée (exactitude, précision, cohérence des chiffres et des dates). Gravité inchangée ;
- **rétrogradé** : la base factuelle n'est pas établie (certitude seulement probable) ; gravité ramenée à « moyenne » ;
- **retiré** : la défense de Conspiracy Watch tient ; le constat tombe.

Sortie :

```json
{"id": 123, "decision": "maintenu|reformulé|rétrogradé|retiré", "gravite": "grave|moyenne", "certitude": "établi|probable", "formulation_publication": "…", "ce_qui_est_vrai": "…", "preuves": ["…"], "meilleure_defense_de_cw": "une phrase", "motif": "une ou deux phrases"}
```

Le champ `meilleure_defense_de_cw` est obligatoire, y compris quand le constat est maintenu.
