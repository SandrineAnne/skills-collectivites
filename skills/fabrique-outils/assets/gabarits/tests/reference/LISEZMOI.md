# Jeu de référence

Quelques entrées **fictives** et, pour chacune, la sortie attendue, enregistrée une fois vérifiée à la main (par exemple `cas-01-entree.csv` et `cas-01-attendu.csv`). Un test compare la sortie réelle à la sortie attendue à chaque version.

- Ne jamais modifier une sortie attendue pour « faire passer » un test : si le résultat doit changer, c'est un changement de comportement. Le dire au CHANGELOG (nom du fichier et raison) ; le contrôle refuse sinon le paquet.
- Couvrir les cas limites : passage d'année, 29 février, fins de mois, valeurs vides, montants à zéro, plus grand fichier attendu.
- Aucune donnée réelle.
