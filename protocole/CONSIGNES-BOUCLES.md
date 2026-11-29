# Consignes : usage par CW des articles de presse qui citent CW

Chaque élément est un lien, dans un texte de Conspiracy Watch (CW), vers un article de presse qui lui-même
cite CW. Champs : `presse_*` (l'article de presse, son type de citation de CW : expert, texte_cw, sondage,
sur_cw, tribune_cw, passage ; un passage où il cite CW), `cw_*` (le texte de CW qui fait le lien : genre,
rubrique, date, titre), `contexte` (le texte de CW autour du lien, `[LIEN: ancre]` marque le lien).

Pour chaque lien, donne :

1. `usage` (une valeur) :
   - `revue` : simple signalement dans une revue de presse, sans en tirer d'affirmation propre ;
   - `autopromotion` : CW signale une interview, une tribune, un passage média de lui-même ou de ses membres
     (« Rudy Reichstadt était l'invité de… », « à écouter : Complorama »), ou un article sur CW ;
   - `preuve` : le lien sert d'appui à une affirmation de CW (un fait, une citation, un chiffre, une
     qualification) dans le corps du texte ;
   - `lecture` : « lire aussi », pour aller plus loin, sans appuyer une affirmation précise.
2. `circulaire` (seulement si `usage` = `preuve`) : `oui` si ce que l'article de presse apporte sur ce point
   vient lui-même de CW (il le tient « selon Conspiracy Watch », ou c'est Rudy Reichstadt / un membre de CW
   qui le dit dans l'article, ou c'est une tribune de CW) ; `non` si l'article apporte une information propre
   (enquête, document, déclaration d'un tiers) ; `inconnu` si le passage ne permet pas de le dire.
   Vérifie la chronologie : si l'article de presse est antérieur au premier texte de CW sur le sujet, il est
   plutôt source que relais.
3. `proximite_dite` : CW dit-il au lecteur que l'article cite CW ou donne la parole à un membre de CW ?
   `oui`, `non`, `sans_objet` (pour `autopromotion`, où c'est évident).
4. `affirmation` (pour `preuve`) : l'affirmation de CW appuyée par le lien, en une phrase.
5. `note` : une phrase au plus.

Sois strict : une revue de presse qui résume un article en une phrase reste une `revue`, sauf si CW y ajoute
une affirmation propre appuyée sur ce lien. Lecture seule ; écris uniquement ton fichier de sortie, une liste
JSON d'objets `{"lien_id", "usage", "circulaire", "proximite_dite", "affirmation", "note"}`.
