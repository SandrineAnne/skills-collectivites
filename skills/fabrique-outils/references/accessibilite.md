# Accessibilité : tout outil, même petit

Un outil maison est utilisé par des collègues, et certains sont en situation de handicap : malvoyance, daltonisme, usage du clavier seul, lecteur d'écran, troubles de l'attention. La loi le demande aussi pour les outils internes : l'article 47 de la loi du 11 février 2005 vise les sites internet, intranet, extranet et les progiciels des personnes publiques, et le décret du 24 juillet 2019 renvoie au référentiel RGAA.

**La règle :** dès qu'un outil sert à quelqu'un d'autre que son auteur (niveau partagé et au-dessus), il est construit pour être accessible et il dit où il en est. C'est Claude qui s'en charge en écrivant le code : l'agent n'a rien de plus à faire, sauf le test de cinq minutes.

## Ce que cela ne veut pas dire

La skill ne rend pas un outil « conforme au RGAA ». La conformité se constate par un audit de tous les critères du référentiel, fait par une personne formée. Sans audit, la seule mention exacte est **« Accessibilité : non conforme »**, même pour un outil soigné. Afficher autre chose serait une fausse déclaration : le contrôle le refuse.

## Ce que Claude applique en construisant

| Sujet | Règle |
|---|---|
| Structure | `<html lang="fr">`, un `<title>` qui nomme l'outil et l'écran, un seul `<h1>`, des titres dans l'ordre, les zones `<header>`, `<main>`, `<footer>` |
| Images | `alt` sur chaque image ; `alt=""` si elle est décorative ; une icône seule dans un bouton reçoit `aria-label` |
| Formulaires | chaque champ a son `<label for>` ; le format attendu est écrit ; l'erreur est dite en texte, près du champ, et annoncée (`role="alert"`) |
| Clavier | tout se fait sans souris ; de vrais `<button>` et `<a>`, jamais un `<div>` cliquable ; le focus reste visible ; Échap ferme une fenêtre et rend le focus |
| Couleurs | contraste d'au moins 4,5 pour 1 pour le texte, 3 pour 1 pour les grands titres et les éléments d'interface ; jamais d'information par la couleur seule (ajouter un mot, une icône, un motif) |
| Zoom et petit écran | tout reste lisible à 200 % ; unités relatives ; pas de zoom bloqué |
| Tableaux | cellules d'en-tête `<th>` ; un titre de tableau ; pas de tableau pour la mise en page |
| Messages | toute action confirme en texte ce qui s'est passé ; un résultat qui change sans rechargement est annoncé (`aria-live`) |
| Mouvement | rien ne clignote, rien ne démarre seul ; les animations respectent `prefers-reduced-motion` |
| Documents produits | un PDF ou un classeur produit par l'outil a un titre, des en-têtes de colonnes et un ordre de lecture logique |

## La mention et la fiche

- Chaque page porte, en bas, la mention **« Accessibilité : non conforme »**, avec quelques mots d'explication et le moyen de signaler une difficulté. Le bloc prêt à coller est dans `docs/accessibilite.md`.
- `docs/accessibilite.md` est la déclaration d'accessibilité de l'outil : état, contact, test de cinq minutes. `creer_projet.py` la crée à tous les niveaux.
- Le contact vient de `environnement-collectivite.md`. S'il n'est pas renseigné, le demander à la cellule plutôt que d'en inventer un.
- Une autre mention (« partiellement » à partir de 50 %, « totalement » à 100 %) n'est possible qu'avec un audit RGAA daté, noté dans la fiche.

## Ce que le contrôle vérifie, et ce qu'il laisse à une personne

`fabriquer.py` refuse, dès qu'un paquet est fabriqué (simple alerte en brouillon) : la mention absente, une image sans `alt`, un champ sans étiquette, un bouton ou un lien sans nom, un élément cliquable inutilisable au clavier, un zoom bloqué, un `tabindex` positif, une page sans langue ou sans titre, un cadre sans titre.

Il ne voit ni les contrastes, ni l'ordre de lecture, ni le comportement au clavier ou au lecteur d'écran, ni ce que le code fabrique à l'exécution. C'est le rôle du **test de cinq minutes** de `docs/accessibilite.md`, à faire avant chaque livraison : sans souris, à 200 %, en regardant les couleurs, puis avec un lecteur d'écran.

## Selon le format

- **A et B (pages web) :** tout ce qui précède.
- **C (programme installé) :** composants standards du système, ordre de tabulation, raccourcis ; la mention dans « À propos ». Le contrôle ne peut pas lire l'interface : le test de cinq minutes compte double.
- **D (Grist) :** l'interface est celle de Grist ; soigner les noms de colonnes, les couleurs conditionnelles (jamais seules) et les pages personnalisées ; la mention sur la page d'accueil du document.

## Dire les choses à l'agent

« Votre outil sera utilisable au clavier et par un collègue malvoyant : je m'en occupe en le construisant. Il affichera “Accessibilité : non conforme”, parce qu'aucun audit n'a été fait : c'est la règle, pas un défaut de votre outil. Avant de le partager, je vous demanderai cinq minutes pour l'essayer sans la souris. »
