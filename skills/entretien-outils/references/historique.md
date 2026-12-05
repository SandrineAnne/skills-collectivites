# Historique

- 0.4.0 (05/12/2026) : l'assistant du support devient une conversation, de la même famille que l'assistant « Une question ? » des outils (même mascotte, même moteur) ; il embarque le dossier de fabrication de chaque outil quand il existe (règles de la SPEC une par une, journal des versions, exploitation, installation, fiche DSI, incidents, décisions, composants), sans les mentions de modèle non remplies, jamais la grille de vigilance ni les dérogations ; adapté au téléphone ; `test_assistant_support.py` l'essaie dans un vrai navigateur.
- 0.3.0 (05/12/2026) : septième règle « modifier, jamais réécrire » ; assistant du support pour la DSI (`assembler_support.py`, `assistant-support.md`) mis à jour au fil des versions ; fiche du support complétée à chaque dépannage et évolution ; retour arrière avec les données (`playbook_retour.yaml`) ; revue : barèmes périmés, module de tutoriel ancien, fiche du support et inventaire manquants, assistant du support en retard ; `remettre_a_niveau.py --module-prise-en-main` et `--assistant` ; `fiche_essais_claude.py` pour rejouer les cas d'essai des skills.
- 0.2.0 (23/11/2026) : sixième règle, chaque passage laisse l'outil plus accessible ; suit `fabriquer.py` 1.3 de la skill de fabrication.
- 0.1.2 (17/11/2026) : la revue des outils (`--controler`) contrôle chaque outil avec le contrôle de la skill, et non plus avec celui qu'il embarque : sans cela, repasser le parc au contrôle après le correctif de sûreté ne changeait rien. Un outil dont le contrôle est antérieur au correctif est « à traiter maintenant ». L'autotest trouve la skill de fabrication aux mêmes endroits que les autres scripts (proposition n° 8, Jorge Bravo).
- 0.1.1 (17/11/2026) : suit le correctif de sûreté de la skill de fabrication (`fabriquer.py` 1.2). La revue des outils signale les dossiers qui embarquent encore l'ancien contrôle : les remettre à niveau et les repasser au contrôle. Un composant noté « plus maintenu » compte comme un support terminé.
- 0.1.0 (17/11/2026) : première version publique, issue d'un premier usage réel dans une collectivité territoriale. Les détails propres à son système d'information ont été retirés ; ce qui dépend de votre organisation se règle dans `environnement-collectivite.md` (skill de fabrication).

## Limites connues

- Pas encore éprouvée sur un vrai incident, ni sur un vrai serveur pour les playbooks fournis ; les essais automatiques passent sur des outils fictifs.
- Les cas d'essai (`evals/evals.json`) décrivent le comportement attendu de Claude ; ils sont à rejouer à la main quand Claude change de version (`fiche_essais_claude.py`), et ne l'ont pas encore été.
- L'assistant « Une question ? » et l'assistant du support ne savent que ce qui est écrit pour eux : une fiche pauvre donne des réponses pauvres. Firefox et WebKit ne sont essayés que dans l'intégration continue.
- La détection automatique des données réelles ne voit que les numéros de sécurité sociale et les IBAN à clé valide.
