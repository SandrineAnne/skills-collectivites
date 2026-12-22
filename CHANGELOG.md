# Journal des versions

## 0.6.0 — repères de l'ANSSI, selon l'outil

**Les deux skills ont été comparées aux six fiches « ReCyF en pratique » de l'ANSSI (décembre 2026).** L'essentiel y était déjà ; les manques sont comblés, chacun seulement pour les formats d'outil concernés. Rien de nouveau pour un fichier HTML autonome ni en voie courte.
- **Comptes et droits** (serveur, Grist) : aucun mot de passe par défaut ; accès réservé au groupe prévu par la SPEC, être connecté ne suffit pas ; rôle d'administration à part ; comptes désactivés au départ et revus une fois par an.
- **Journal** : connexions, droits donnés ou retirés, actions sur les données ; en ajout seulement ; gardé au moins 3 mois, durée à fixer avec le DPO.
- **Configuration du serveur** : compose, vhost et playbooks relus par l'exploitant avant la production, puisqu'ils sont écrits par une IA.
- **Outil ouvert à l'extérieur** : double facteur pour les comptes externes, serveur séparé de celui des outils internes sensibles.
- **Fiche DSI** : une ligne « Comptes et droits », à remplir pour un outil sur serveur ou dans Grist, « sans objet » d'office pour les autres.
- **Entretien** : `veille_outils.py` rappelle la revue annuelle des comptes et des droits ; un outil déjà en service sans cette ligne est signalé « à planifier », sans blocage.
- **Référence technique** : tableau de correspondance avec les objectifs ReCyF, par format.

Limites : le ReCyF est un document de travail, pas encore obligatoire ; ce qui relève de la DSI (annuaire, postes d'administration, pare-feu, supervision centrale) n'est pas couvert ; cet alignement n'est ni une certification ni une preuve de conformité, et n'a pas été relu par l'ANSSI.

## 0.5.1 — relecture du code

**Relecture complète avec les outils d'analyse des développeurs** (ruff, bandit, mypy, vulture, radon, ESLint), puis à la main. Aucune règle nouvelle pour les outils déjà fabriqués, sauf les écritures sur le poste qui échappaient au contrôle.
- **Règle 15, trous comblés** : en format C, le contrôle refuse aussi une archive ouverte en écriture ou en ajout (`ZipFile`, `tarfile`), une base SQLite, `shelve` ou `dbm` enregistrée dans un fichier (en mémoire ou en lecture seule, elle passe), `os.open` en écriture sans création exclusive, les exports PowerShell (`Export-Csv`, `Export-Clixml`, `Tee-Object`, `Start-Transcript`, `New-Item -Force`) et, en Node, `createWriteStream` et `fs.open` en écriture.
- **Revue de sécurité plus fiable** : le statut d'un constat est lu dans la dernière case (une barre « | » dans le texte ne le décale plus) ; une exception « RS-01 » n'est plus couverte par la ligne de « RS-010 » ; une faille de gravité élevée laissée en exception sans l'équipe cybersécurité donne une alerte ; le dossier de transmission dit « non exigée pour Grist ». Contrôle découpé en fonctions courtes.
- **Contrôle `fabriquer.py` 1.5** (le numéro aurait dû changer dès la 0.5.0) : la revue des outils (`veille_outils.py`) signale à planifier les outils qui embarquent un contrôle plus ancien, sans la règle 15 ni la revue de sécurité.
- **Entretien** : `fiche_essais_claude.py` ne s'arrête plus sur un titre « ### Cas » sans numéro ; `autotest_entretien.py` passe aussi depuis la skill installée, qui n'a pas les cas d'essai (`evals/`).
- **Code** : règles `ruff.toml` vérifiées par l'intégration continue ; actions GitHub épinglées par empreinte, Playwright et ansible-core par version ; module de prise en main 1.3.2 (écriture JavaScript allégée, sans changement de comportement) ; affiches du dépôt allégées de 1,4 Mo à 0,4 Mo, sans perte visible.

## 0.5.0 — rien n’est écrit sur le poste, revue de sécurité

**Un outil ne touche jamais aux fichiers de l’agent, et un outil durable passe une revue de sécurité.**
- **Règle 15 : rien n’est écrit dans les fichiers du poste.** Un outil ne modifie, n’écrase, ne déplace ni ne supprime jamais un fichier du poste ; il ne crée que de nouveaux fichiers à la demande (téléchargement ; programme installé : création exclusive à l’endroit choisi, exemple `nouveau_fichier` dans le socle technique). `fabriquer.py` le bloque même en brouillon, sans exemption « nosec » : écriture directe depuis le navigateur pour tous les formats ; en format C, écriture, ajout, suppression, déplacement ou copie en Python, PowerShell, commandes Windows et Node. Les serveurs ne sont pas concernés (données d’une application, scripts d’installation).
- **Claude n’écrit jamais sur le poste** pendant la fabrication : il travaille dans son espace et livre des fichiers à télécharger.
- **Revue de sécurité des outils durables** (`references/revue-securite.md`), adaptée de la commande `/security-review` de Claude Code : entrées, comptes et droits, secrets, exécution de code, données, règles de la méthode contournées ; contre-examen de chaque constat, seules les failles sûres (8/10 au moins) de gravité élevée ou moyenne sont gardées ; chaque constat est corrigé avec un test qui rejoue l’attaque, ou noté en exception. Gabarit `docs/revue-securite.md` ; `fabriquer.py` refuse le paquet tant que la revue manque, porte sur une autre version ou garde un constat ouvert (simple rappel en brouillon) ; une ligne dans le dossier de transmission. Non exigée en voie courte ni pour Grist.
- **Entretien** : chaque correction ou évolution d’un outil durable passe par la revue des changements ; `remettre_a_niveau.py` pose le gabarit dans les outils qui ne l’ont pas.
- Page d’accueil renommée « Fabriquer et maintenir ses outils maison » ; nouvelles affiches.

## 0.4.0 — deux assistants, une même famille

**L’agent et le support reconnaissent les mêmes assistants**, chacun avec ses réponses.
- Une **mascotte** commune (bulle jaune souriante, dessinée pour ces skills, en SVG intégré, sans image externe) sur le bouton « Une question ? » des outils, dans son panneau et dans l’assistant du support.
- **Assistant du support de la DSI en conversation** : le support tape le symptôme ou le code d’erreur, l’assistant répond ; mêmes filtres par outil et par version ; réponse à copier pour l’agent ; questions sans réponse à exporter. Adapté au téléphone (écran de 320 px).
- **Le dossier de fabrication embarqué** quand il existe : règles de la SPEC une par une, journal des versions, exploitation, installation, fiche DSI, incidents, décisions, composants, accessibilité. Les mentions de modèle non remplies sont écartées ; la grille de vigilance et les dérogations ne sont jamais embarquées.
- `test_assistant_support.py` essaie la page dans un vrai navigateur (réponses, règles, versions, aveu, injection, petit écran, aucun réseau) ; l’intégration continue la passe dans Chromium, Firefox et WebKit.
- Module de prise en main 1.3.1 ; les outils déjà fabriqués le reçoivent avec `remettre_a_niveau.py --module-prise-en-main`.

## 0.3.0 — aide intégrée, assistant du support, zéro régression

Comprend la 0.2.0 (accessibilité pour tout outil), qui n’avait pas encore été publiée ici. **Les outils déjà fabriqués recevront de nouvelles demandes au prochain contrôle** : fiche du support, tests aux dates limites, questions d’essai si l’assistant est activé.

**Tutoriel et assistant des agents (module de prise en main 1.3.0)**
- La fenêtre d’accueil ne s’ouvre seule **qu’à la toute première utilisation** ; ensuite l’aide reste disponible par le bouton « ? Prise en main ». Si le navigateur ne peut rien retenir, rien ne s’ouvre seul (au lieu de revenir à chaque lancement).
- **Assistant « 💬 Une question ? »**, quand c’est adapté : 100 % local, sans IA, il répond avec les mots de l’agent (accents, pluriels, fautes de frappe et synonymes tolérés) à partir des questions écrites pour lui, du guide, de la visite et des messages d’erreur ; « Montre-moi » éclaire l’élément sur l’écran ; il dit « je n’ai pas trouvé » plutôt que d’inventer ; la question n’est ni enregistrée ni envoyée. Guide d’écriture : `references/assistant-local.md` ; `creer_projet.py --assistant`.
- Bandeau quand un barème de l’outil est périmé (`parametres.valablesJusquAu`).

**Assistant du support pour la DSI (skill d’entretien)**
- Chaque outil durable a une **fiche du support** (`docs/support.md`) : symptôme, causes, quoi vérifier, quoi faire, réponse à donner à l’agent, à qui transmettre. Le contrôle exige une réponse pour chaque message d’erreur codé et la rassemble dans `build/support.json`.
- **`assembler_support.py`** en fait une page 100 % locale pour le support : recherche par symptôme ou par code d’erreur, filtrée sur la version de l’agent, fiche de chaque outil, questions sans réponse à exporter. Relancé après chaque version, il dit ce qui a changé ; `--articles` exporte les réponses en CSV pour l’outil de tickets.

**Zéro régression (contrôle `fabriquer.py` 1.4)**
- Règle « **modifier, jamais réécrire** » dans les deux skills.
- Inventaire de chaque version livrée (`build/inventaire.json`) : un test, une règle, une réponse du support ou une question de l’assistant qui disparaît sans être annoncé au CHANGELOG est refusé ; « réécriture probable » si plus d’un cinquième des fonctions disparaît d’un coup.
- Jeu de référence (`tests/reference/`) : une sortie attendue modifiée en silence est refusée.
- Dates : tests exigés au 31/12 → 01/01, au 29 février, en fin de mois (et au changement d’heure si l’outil compte les heures) ; année écrite en dur signalée (`nodate : raison` si voulue) ; barème périmé refusé, alerte 60 jours avant.
- Taille du code ou durée des tests en hausse de plus de 50 % : alerte.
- Playbooks : **sauvegarde des données avant chaque mise à jour** (application arrêtée, 5 gardées), dossier des données à l’utilisateur du conteneur (ticket n° 4), **`playbook_retour.yaml`** qui remet les données sans rien effacer.
- Navigateurs cibles déclarés dans la SPEC et essayés : `test_prise_en_main.py --navigateurs` ; un navigateur absent est « non testé », jamais réussi. L’intégration continue essaie Chromium, Firefox et WebKit, et joue les playbooks à blanc.
- **Revue des outils** : barème périmé, module de tutoriel ancien, fiche du support ou inventaire manquant, assistant du support en retard ; `remettre_a_niveau.py --module-prise-en-main` met le module à jour.
- **`fiche_essais_claude.py`** : fiche pour rejouer à la main les cas d’essai des skills à chaque changement et à chaque nouveau modèle Claude ; six cas ajoutés.

## 0.2.0 — accessibilité pour tout outil

**Les outils déjà fabriqués seront refusés au prochain contrôle tant qu’ils n’ont pas été mis à niveau** (mention, fiche, défauts relevés).

- **Treizième règle : accessible, même petit.** Dès le niveau partagé, Claude construit l’outil pour qu’il soit utilisable par une personne handicapée : structure, étiquettes, clavier, contrastes, zoom. L’agent n’a rien de plus à faire, sauf un test de cinq minutes avant de partager.
- **Mention obligatoire.** Chaque page affiche « Accessibilité : non conforme » tant qu’aucun audit RGAA ne dit mieux, avec le moyen de signaler une difficulté. Une autre mention n’est acceptée qu’avec un audit daté.
- **`docs/accessibilite.md`**, créée à tous les niveaux : c’est la déclaration d’accessibilité de l’outil.
- **Contrôle `fabriquer.py` 1.3** : refuse la mention absente, l’image sans texte de remplacement, le champ sans étiquette, le bouton ou le lien sans nom, l’élément cliquable inutilisable au clavier, le zoom bloqué, le `tabindex` positif, la page sans langue ou sans titre. Simple alerte en brouillon.
- **Skill d’entretien :** chaque dépannage, évolution ou reprise remet l’outil au niveau.
- Vingt essais ajoutés à l’autotest ; page d’exemple du module de prise en main corrigée (deux champs sans étiquette).

Le contrôle ne remplace pas un audit : il lit le code, il ne voit ni les contrastes, ni l’usage au clavier, ni le lecteur d’écran.

## 0.1.2 — revue des outils et contributions

- **Revue des outils (`entretien-outils`).** Avec `--controler`, la revue contrôlait chaque outil avec le contrôle qu’il embarque, c’est-à-dire l’ancien : repasser le parc au contrôle après le correctif de la 0.1.1 ne changeait rien. Elle utilise désormais le contrôle de la skill, et place en « à traiter maintenant » tout outil dont le contrôle est antérieur au correctif.
- **Mode essai** tant que la skill n’est pas adaptée : aucun niveau ni score annoncé sans grille remplie (n° 7).
- **Module de prise en main plus accessible** : contour de focus lisible dans les deux thèmes, bulle entière à fort zoom, focus rendu à la fermeture (n° 9).
- **Playbooks** : santé du conteneur vérifiée, étiquette de retour arrière conservée, nginx rechargé seulement si le vhost a changé et s’il est valide (n° 10).
- L’autotest de l’entretien trouve la skill de fabrication aux mêmes endroits que les autres scripts (n° 8).

Merci à Jorge Bravo pour les propositions n° 7 à 10.

## 0.1.1 — correctif de sûreté

**À installer à la place de la 0.1.0, puis repasser au contrôle tout outil déjà fabriqué.**

- **Contrôle `fabriquer.py` 1.2.** Trois défauts signalés en privé, selon `SECURITY.md` : une adresse rangée dans une constante n’était pas vue ; « nosec » sans raison suffisait à lever un refus ; les fichiers d’extension inconnue (`.jsx`, `.tsx`, `.php`, `.sql`, `.pem`) partaient dans le paquet sans être lus.
- **Relecture complète du contrôle.** Il lit désormais tout ce qui part dans le paquet, quels que soient l’extension, l’encodage, le dossier ou la longueur des lignes ; ce qu’il ne peut pas lire est nommé dans le bilan. Toute adresse écrite dans le code doit être déclarée ; une adresse construite à l’exécution est refusée ; la balise de sécurité (CSP) est exigée en format A ; chaque exemption est motivée et recopiée au bilan ; les réglages de conteneur qui donnent la main sur le serveur sont refusés ; les données de personnes sont cherchées aussi dans les classeurs.
- **`autotest_surete.py` :** 63 cas piégés, un par contournement connu.
- **Démarrage sous Python 3.10 et 3.11** (proposition n° 1), **restes de la grille d’origine retirés** (n° 2), **composant « plus maintenu » compté comme un support terminé** (n° 3). Merci à Jorge Bravo pour ces trois propositions et pour sa relecture.
- Le contrôle dit maintenant ce qu’il ne garantit pas : il cherche des défauts connus, il ne prouve pas leur absence.

## 0.1.0 — première ébauche publique

- `fabrique-outils` et `entretien-outils`, deux skills génériques issues d’un premier usage au Département du Loiret (novembre 2026).
- Aucune référence à une organisation particulière dans les skills ; l’environnement se décrit dans `environnement-collectivite.md`.
- Grille de vigilance livrée comme modèle vide, à remplir avec votre cybersécurité.
- Grille de vigilance fournie comme modèle vide ; la skill y renvoie par thème, plus par numéro de point.
- Essais automatiques : 130 contrôles pour la fabrique, 47 pour l’entretien, sur des outils fictifs.
