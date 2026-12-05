# Assistant du support — pour la DSI, une fois les outils déployés

Une seule page, `assistant-support.html`, ouverte par les personnes du support (premier et deuxième niveau) quand un agent appelle ou écrit au sujet d'un outil maison. Elle se présente comme une conversation : le support tape le symptôme décrit ou le message d'erreur lu à l'écran, l'assistant répond par les causes probables, quoi vérifier, quoi faire, la réponse à copier pour l'agent et à qui transmettre. Pour chaque outil, une fiche résume la version en service, le référent et son suppléant, où est l'outil, ses journaux, ses données, sa sauvegarde, comment le redémarrer et comment revenir à la version précédente.

**Deux assistants, une même famille.** L'agent a, dans chaque outil, l'assistant « Une question ? » (comment faire, à partir du guide et des questions de l'outil). Le support a cette page, qui embarque en plus **toute la chaîne de fabrication** de chaque outil quand elle existe. Même mascotte, même présentation en conversation, même moteur : 100 % local, sans IA, tolérant aux fautes, aux synonymes et aux tournures. Aucune des deux n'appelle le réseau ni n'enregistre de question.

## Ce que le support y gagne

- Répondre sans appeler l'auteur de l'outil, et continuer à répondre quand il part.
- Ne voir que les réponses qui valent pour **la version qu'utilise l'agent** (un agent garde parfois une ancienne copie d'un fichier HTML).
- Taper le code d'erreur affiché (`E-IMPORT-01`) et tomber sur la bonne réponse.
- Exporter les questions restées sans réponse pour le référent de l'outil.

## D'où viennent les réponses

De chaque outil, jamais d'une saisie à part.

| Source dans le dossier de l'outil | Ce que la page en tire |
|---|---|
| `docs/support.md` (fiche du support) | Réponses : symptôme, causes, vérifier, faire, réponse à l'agent, transmettre |
| `SPEC.md` | Chaque règle de gestion (RG-xx) une par une, puis les autres sections remplies |
| `CHANGELOG.md` | Ce qui a changé à chaque version (« qu'est-ce qui change en 1.2 ? ») |
| `docs/exploitation.md`, `docs/fiche-dsi.md`, `deploy/procedure-installation.md` | Installer, mettre à jour, sauvegarder, redémarrer, revenir en arrière |
| `docs/incidents.md`, `docs/decisions.md`, `docs/composants.md`, `docs/entrees.md`, `docs/perimetre.md`, `docs/accessibilite.md` | Incidents passés, décisions, composants, données d'entrée, périmètre, accessibilité |

Seules les sections réellement remplies entrent : les mentions « À COMPLÉTER », les exemples `<…>` ou `…` et les choix non faits du modèle sont écartés. **Jamais embarquées** : la grille de vigilance (elle appartient à l'équipe cybersécurité) et les dérogations, ni comme document ni comme section de la SPEC. Un outil sans dossier n'apporte que sa fiche du support.

La fiche du support : `docs/support.md`, écrit à la fabrication (au moins cinq réponses ; modèle posé par `creer_projet.py`) et complété à chaque passage d'entretien. Le contrôle (`build/fabriquer.py`) :

- vérifie que la fiche suit la version de l'outil (« Version documentée ») ;
- refuse un message d'erreur codé du code sans réponse dans la fiche ;
- refuse une réponse qui disparaît sans être annoncée au CHANGELOG (inventaire de non-régression) ;
- écrit `build/support.json`, la fiche lue proprement, qui part dans le paquet.

Une réponse qui ne vaut plus pour la version en service n'est pas effacée : on écrit « jusqu'à x.y » dans « Versions ».

## Mise à jour au fil des versions

1. À chaque version d'un outil : fiche du support à jour (nouvelle réponse pour chaque défaut corrigé, pour chaque nouveau message d'erreur, pour chaque question qui revient), puis `build/fabriquer.py`.
2. Puis régénérer la page :

```
python3 scripts/assembler_support.py <dossier des outils> --sortie <partage du support>/assistant-support.html
```

   Le script lit chaque outil (son `build/support.json`, ou à défaut `docs/support.md`), compare avec la page existante et écrit dans la nouvelle page **ce qui a changé** (outil ajouté, version changée, réponse ajoutée, modifiée ou retirée). L'ancienne page est gardée en `.precedente.html`.
3. La revue des outils signale une page en retard : `veille_outils.py <dossier> --base-support <page>` (outil plus récent que la page, outil absent).
4. La page affiche elle-même sa date, et un bandeau au-delà de 30 jours.

Avec `--articles <dossier>`, les mêmes réponses sortent en CSV (une ligne par réponse, séparateur « ; »), pour la base de connaissances de l'outil de tickets si la DSI y travaille déjà : la page et la base de connaissances disent alors la même chose. Le format d'import est à faire valider par l'administrateur de l'outil de tickets.

Avec `--synonymes <fichier>`, un groupe de mots par ligne : le vocabulaire du support (sigles, noms des applications).

## Essai de la page

`python3 scripts/test_assistant_support.py <page> [--navigateurs chromium,firefox]` (Playwright) : accueil annoncé aux lecteurs d'écran, code d'erreur, règle de la SPEC, version du journal, filtre de version, aveu et export des questions sans réponse, injection affichée comme du texte, écran de 320 px, aucune requête réseau, aucune erreur JavaScript. À lancer après chaque changement du modèle de page.

## Questions sans réponse

Une question sans réponse sûre est notée dans la page, le temps de la séance seulement. Le bouton « Exporter ces questions » donne un fichier texte à relire (retirer tout nom ou donnée de personne) puis à envoyer au référent de l'outil, qui ajoute la réponse à la fiche dans la version suivante.

## Où la déposer

Là où seul le support y accède : la page peut citer des serveurs, des chemins et des commandes. Jamais sur un espace ouvert aux agents. Les agents ont, dans chaque outil, l'assistant « Une question ? », qui ne contient rien de tout cela.

## Limites

La page ne sait que ce que disent les fiches et les dossiers : un dossier pauvre donne des réponses pauvres. Les passages des documents sont coupés au-delà de 2 500 caractères (renvoi au fichier). Elle ne voit ni les journaux ni les données ; elle ne remplace pas le diagnostic (`references/depannage.md`) ni le jugement du support. Accessibilité : non conforme (pas d'audit), utilisable au clavier et avec un lecteur d'écran.
