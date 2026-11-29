# Consignes : classement des citations de Conspiracy Watch dans la presse

Tu lis des articles de presse française qui mentionnent Conspiracy Watch (CW), Rudy Reichstadt ou
« l'Observatoire du conspirationnisme ». Pour chacun, tu as l'adresse, le titre, la date, les liens vers
conspiracywatch.info trouvés dans la page et jusqu'à 5 passages autour des mentions.

Tu travailles **en lecture seule**. Tu ne modifies aucun fichier du projet, sauf ton fichier de sortie.

## Pour chaque article, remplis ces champs

1. `mention_reelle` : `oui`, ou `non` si la mention n'est qu'un bloc de navigation, une publicité, un
   « à lire aussi » d'un autre article, un homonyme (le duc de Reichstadt), etc. Si c'est `non`, arrête-toi là.
2. `type` (une seule valeur, la principale) :
   - `texte_cw` : l'article reprend ou résume une enquête, une fiche ou un article de CW ;
   - `expert` : Rudy Reichstadt ou un membre de CW est interrogé ou cité comme spécialiste ;
   - `sondage` : enquête d'opinion Ifop / Fondation Jean-Jaurès / CW ;
   - `sur_cw` : l'article parle de CW lui-même (portrait, financement, polémique, procès, prix) ;
   - `tribune_cw` : texte signé par un membre de CW ;
   - `passage` : mention en passant (liste d'acteurs, crédit d'une citation sans contenu) ;
   - `autre`.
3. `presentation` : comment l'article présente ce qui vient de CW.
   - `fait` : l'affirmation de CW est donnée comme un fait établi, à l'indicatif, sans recul, ou sans dire
     qu'elle vient de CW ;
   - `attribuee` : « selon Conspiracy Watch », « d'après le site », « explique Rudy Reichstadt » ;
   - `discutee` : l'article confronte CW à d'autres avis ou à la réponse de la personne visée ;
   - `critique` : l'article critique CW ;
   - `sans_objet` : `sondage`, `passage` et `sur_cw` neutre.
4. `qualificatif_cw` : comment l'article désigne CW, en citation courte (« l'Observatoire du
   conspirationnisme », « site de référence », « site militant »…), ou `aucun`.
5. `cibles` : personnes, médias ou organisations visés par le propos de CW repris (liste courte).
6. `reprise_constat` : l'article reprend-il une affirmation de CW que notre registre juge problématique ?
   - Cherche dans la liste des constats publiés (champs `texte_id`, `url`, `titre`, `extrait`,
     `ce_qui_est_vrai`, `formulation_publication`). Pars des liens vers CW de l'article (`url` des constats),
     puis des `cibles` (cherche leur nom dans `titre` et `extrait`).
   - Valeurs : `oui` (la même affirmation, sur le même point), `en_partie` (l'idée est reprise, adoucie ou
     sans le détail faux), `non` (l'article cite CW pour autre chose), `pas_de_constat` (aucun constat
     sur ce sujet).
   - Pour `oui` et `en_partie`, donne `constat_ids` (liste) et `ce_qui_est_repris` (une phrase).
   - **Sois strict.** Même sujet ne veut pas dire même erreur. Une reprise doit porter sur le point précis du
     constat (la date, la citation, le chiffre, la qualification). Dans le doute, mets `non`.
   - Attention aux dates : un article de presse **antérieur** au texte de CW ne peut pas le reprendre. Dans ce
     cas, signale-le dans `note` (la presse peut être la source de CW).
7. `rectification` : y a-t-il dans les passages un rectificatif, une mise à jour, un erratum, un droit de
   réponse lié au propos de CW ? `oui` (cite-le), `non`, `inconnu`.
8. `note` : une phrase au plus, si besoin.

## Format de sortie

Un fichier JSON (liste d'objets), un objet par article :

```json
{"id": "P0001", "mention_reelle": "oui", "type": "expert", "presentation": "attribuee",
 "qualificatif_cw": "l'Observatoire du conspirationnisme", "cibles": ["Didier Raoult"],
 "reprise_constat": "non", "constat_ids": [], "ce_qui_est_repris": "", "rectification": "inconnu", "note": ""}
```

Rédige en français simple. N'invente rien : si un passage ne permet pas de trancher, dis-le dans `note`.
