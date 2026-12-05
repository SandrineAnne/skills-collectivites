# Assistant « Une question ? » — 100 % local

Un petit bouton « Une question ? » en bas à droite de l'outil, avec sa mascotte (une bulle jaune souriante, dessinée pour ces skills). L'agent tape sa question avec ses mots ; l'assistant retrouve la bonne réponse et, si c'est utile, la **montre** sur l'écran. Il fait partie du module de prise en main (`assets/prise-en-main/`), rien à installer.

Ce qu'il est : un moteur de recherche en français qui tolère accents, pluriels, fautes de frappe et synonymes, sur des réponses **écrites à l'avance**. Ce qu'il n'est pas : une IA. Il ne voit pas les données de l'outil, n'invente rien, et dit « je n'ai pas trouvé » plutôt que de répondre à côté. Aucun appel réseau ; la question tapée n'est ni enregistrée ni envoyée.

## Quand l'ajouter

Oui, dès que **deux** de ces points sont vrais :

- l'outil sert à plusieurs personnes qui ne l'ont pas fabriqué (niveau partagé ou durable) ;
- il a plus d'un écran, ou un enchaînement de plusieurs gestes ;
- les mêmes questions reviennent (essais, recette, tickets « comment fait-on ») ;
- il affiche des messages d'erreur que l'agent doit comprendre seul.

Non, pour un outil à un seul geste (une calculette, un convertisseur), un outil personnel, ou quand toutes les questions portent sur les chiffres de l'agent (l'assistant ne les voit pas : c'est le guide métier ou le référent qui répond).

Le dire dans la SPEC (« Aide intégrée : tutoriel + assistant » ou « tutoriel seul »), avec la raison.

## Ce qu'il sait, sans rien écrire de plus

Il cherche tout seul dans :

1. chaque question repliable du guide (`<details><summary>`) ;
2. chaque intertitre du guide (`<h4>`) et le texte qui suit ;
3. chaque étape de la visite (bouton « Montre-moi » sur l'élément) ;
4. six réponses intégrées : visite guidée, guide complet, qui contacter, version et nouveautés, où vont mes données, ce que sait faire l'assistant.

Un guide bien écrit le rend donc utile dès le premier jour. Les questions écrites pour lui font la différence.

## Écrire les questions (20 à 40)

```js
assistant: {
  exemple: 'comment sortir les rapports en Word ?',          // texte d'exemple dans la zone de saisie
  suggestions: ['Quel fichier déposer pour commencer ?', …],  // 4 à 6 sujets proposés à l'ouverture
  synonymes: [['commission intérieure', 'CI'], ['rapport', 'délibération']],   // le vocabulaire du service
  questions: [
    { q: 'Comment sortir les rapports budgétaires en Word ?',
      variantes: ['exporter en docx', 'avoir les rapports dans Word'],
      r: '<p>Bouton <b>Exporter</b>, puis « Word ». Le fichier arrive dans vos Téléchargements.</p>',
      montrer: 'exporter',          // data-tuto de l'élément à éclairer (« Montre-moi »)
      chapitre: 'Pas à pas',        // titre du chapitre du guide (« Lire le chapitre »)
      ecran: 'onglet-rapports' },   // proposée d'abord quand cet élément est à l'écran
  ],
  erreurs: {
    'E-IMPORT-01': { titre: 'Le fichier n’a pas les bonnes colonnes', r: '<p>…</p>', montrer: 'depot' },
  },
}
```

- **D'où viennent les questions :** les essais avec de vrais agents (fiche d'observation), la transcription de la réunion de besoin, les questions de la recette, puis les tickets. Jamais d'invention : une question qu'aucun agent ne pose encombre.
- **`q` :** une question entière, telle qu'un agent la dirait. Une tâche par question.
- **`variantes` :** deux à quatre autres façons de le dire, avec les mots du terrain (« sortir » plutôt qu'« exporter », le sigle du service). Les fautes de frappe sont déjà tolérées : inutile de les écrire.
- **`r` :** une à trois phrases, le nom exact des boutons en gras, un seul geste à la fois. Si la réponse dépasse cinq lignes, la mettre au guide et y renvoyer avec `chapitre`.
- **`montrer` :** chaque fois qu'un élément de l'écran est en jeu. C'est ce qui rend l'assistant vraiment utile.
- **`erreurs` :** chaque message d'erreur montré à l'agent porte un code stable (`E-ZONE-NN`) et une entrée ici. L'outil peut ouvrir l'explication lui-même : `PriseEnMain.assistant.expliquer('E-IMPORT-01')`, par exemple depuis un lien « Que faire ? » sous le message.
- **`synonymes` :** les mots du service que personne d'autre n'emploie. Les synonymes courants (enregistrer et sauvegarder, Word et docx, exporter et sortir…) sont déjà connus.

## Ce qui n'y va jamais

- Une donnée de personne, un vrai nom, un chiffre réel.
- Un nom de serveur, un chemin, une commande, un mot de passe : cela va dans la fiche du support (`docs/support.md`), lue par la DSI, jamais dans l'outil vu par les agents. Le contrôle le signale.
- Une règle de gestion qui n'est pas dans la SPEC, un conseil juridique, une promesse (« toujours », « jamais ») que l'outil ne tient pas.

## Essayer

Le fichier `tests/assistant/questions.md` liste au moins 20 questions, écrites comme un agent les taperait, avec la réponse attendue (le début du titre suffit), dont au moins trois hors sujet qui doivent obtenir « aucune » :

```
- comment je sors le rapport en word → Comment sortir les rapports budgétaires en Word
- la ligne est dans la mauvaise commission → Une ligne est dans la mauvaise commission
- quelle est la météo demain → aucune
```

`python3 scripts/test_prise_en_main.py page.html --questions tests/assistant/questions.md` les rejoue toutes et nomme celles qui échouent. Le plus souvent, il manque une variante ou un synonyme du service.

## Faire vivre

- À chaque version : rejouer les questions d'essai (le contrôle vérifie que le fichier existe et suit la version).
- Chaque ticket « comment fait-on… » donne une question et une ligne d'essai dans la version suivante, mentionnées au CHANGELOG.
- Une fonction retirée : retirer sa question et sa ligne d'essai, et le dire au CHANGELOG (le contrôle de non-régression le vérifie).
- Le support de la DSI a son propre assistant, nourri par `docs/support.md` (voir la skill d'entretien) : les deux ne se mélangent pas.

## Garanties du module

La mascotte est la même dans l'assistant du support de la DSI (skill d'entretien) : l'agent et le support reconnaissent la même famille d'assistants, chacun avec ses réponses. Elle est dessinée en SVG dans le module (`PriseEnMain.outils.mascotte()`), sans image externe ; elle ne reprend aucun personnage de marque.

Panneau utilisable au clavier (Tab, Entrée, Échap qui rend le focus au bouton), annoncé aux lecteurs d'écran (zone de conversation en `role="log"`), lisible en thème sombre et sur un écran de 320 × 256, absent des impressions. La question de l'agent est affichée comme du texte, jamais interprétée comme du code. Flèche haut : reprendre la dernière question pour la corriger.
