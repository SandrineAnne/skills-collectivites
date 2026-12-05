# Assistant du support — pour la DSI, une fois les outils déployés

Une seule page, `assistant-support.html`, ouverte par les personnes du support (premier et deuxième niveau) quand un agent appelle ou écrit au sujet d'un outil maison. Elle cherche dans les **fiches du support** de tous les outils et donne, pour le symptôme décrit ou le message d'erreur lu à l'écran : les causes probables, quoi vérifier, quoi faire, la réponse à copier pour l'agent et à qui transmettre. Pour chaque outil, une fiche résume la version en service, le référent et son suppléant, où est l'outil, ses journaux, ses données, sa sauvegarde, comment le redémarrer et comment revenir à la version précédente.

Même moteur que l'assistant « Une question ? » des outils : 100 % local, sans IA, tolérant aux fautes, aux synonymes et aux tournures. La page n'appelle rien sur le réseau et n'enregistre aucune question.

## Ce que le support y gagne

- Répondre sans appeler l'auteur de l'outil, et continuer à répondre quand il part.
- Ne voir que les réponses qui valent pour **la version qu'utilise l'agent** (un agent garde parfois une ancienne copie d'un fichier HTML).
- Taper le code d'erreur affiché (`E-IMPORT-01`) et tomber sur la bonne réponse.
- Exporter les questions restées sans réponse pour le référent de l'outil.

## D'où viennent les réponses

De chaque outil, jamais d'une saisie à part : `docs/support.md`, écrit à la fabrication (au moins cinq réponses ; modèle posé par `creer_projet.py`) et complété à chaque passage d'entretien. Le contrôle (`build/fabriquer.py`) :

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

## Questions sans réponse

Une question sans réponse sûre est notée dans la page, le temps de la séance seulement. Le bouton « Exporter ces questions » donne un fichier texte à relire (retirer tout nom ou donnée de personne) puis à envoyer au référent de l'outil, qui ajoute la réponse à la fiche dans la version suivante.

## Où la déposer

Là où seul le support y accède : la page peut citer des serveurs, des chemins et des commandes. Jamais sur un espace ouvert aux agents. Les agents ont, dans chaque outil, l'assistant « Une question ? », qui ne contient rien de tout cela.

## Limites

La page ne sait que ce que disent les fiches : une fiche pauvre donne des réponses pauvres. Elle ne voit ni les journaux ni les données ; elle ne remplace pas le diagnostic (`references/depannage.md`) ni le jugement du support. Accessibilité : non conforme (pas d'audit), utilisable au clavier et avec un lecteur d'écran.
