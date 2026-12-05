# Accessibilité — {{TITRE}}

Version documentée : {{VERSION}}

Cette fiche est la déclaration d'accessibilité de l'outil : où il en est, comment signaler une difficulté, ce qui a été vérifié. La loi vise aussi les outils internes (intranet, extranet, progiciels).

## État

- Mention affichée dans l'outil : **Accessibilité : non conforme**
- Raison : l'outil n'a pas fait l'objet d'un audit selon le référentiel RGAA. Sans audit, c'est la seule mention exacte, même si l'outil a été conçu pour être accessible.
- Date de l'audit : aucun
- Taux de conformité : sans objet

Pour afficher « partiellement conforme » (au moins 50 %) ou « totalement conforme » (100 %), il faut un audit RGAA daté : remplacer les deux lignes ci-dessus par sa date (JJ/MM/AAAA) et son taux (en %). Le contrôle refuse toute autre mention sans ces deux lignes.

## Signaler une difficulté

- Contact : À COMPLÉTER (adresse ou formulaire prévu par la collectivité)
- Engagement : une réponse, et une autre façon d'accéder au contenu ou au service.
- Sans réponse satisfaisante, la personne peut saisir le Défenseur des droits.

## Le bloc à coller en bas de chaque page

```html
<footer>
  <details>
    <summary>Accessibilité : non conforme</summary>
    <p>Cet outil n'a pas fait l'objet d'un audit d'accessibilité : il est donc déclaré non conforme. Il a été conçu pour être utilisable au clavier et avec un lecteur d'écran.</p>
    <p>Une difficulté pour l'utiliser ? Écrivez à CONTACT : nous vous proposerons une solution.</p>
  </details>
</footer>
```

Programme installé (format C) : la même phrase dans la fenêtre « À propos ». Grist (format D) : sur la page d'accueil du document.

## Le test de cinq minutes, avant chaque livraison

1. **Sans la souris :** tout faire au clavier (Tab, Maj + Tab, Entrée, Espace, Échap). On voit toujours où l'on est.
2. **Zoom à 200 % :** rien n'est coupé, rien ne se superpose.
3. **Couleurs :** le texte se lit sans effort ; aucune information n'est donnée par la couleur seule.
4. **Lecteur d'écran** (NVDA sous Windows, VoiceOver sous Mac) : titres, boutons, champs et messages d'erreur sont annoncés.

- Test fait le : À COMPLÉTER (JJ/MM/AAAA)
- Ce qui reste difficile, et comment faire autrement : À COMPLÉTER (ou « rien de relevé »)
