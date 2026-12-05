# Installer {{TITRE}} sur un serveur

Version documentée : {{VERSION}}

Toujours dans cet ordre : serveur de test, puis serveur de production. Le moteur de conteneurs dépend du serveur : Podman (`podman compose`) ou Docker (`docker compose`) ; les fichiers sont les mêmes.

## Avec Semaphore (recommandé)
1. Sur le serveur : créer `/data/apps/{{NOM}}/.env` à partir de `.env.exemple`, remplacer toutes les valeurs, puis `chmod 600 .env`.
2. Lancer `playbook_deploy.yaml` avec les variables `cible` (hôte) et, si le serveur est sous Docker, `moteur=docker`.
3. Lancer `playbook_check.yaml` avec les mêmes variables.
4. Poser le vhost `{{NOM}}.conf` (emplacement à vérifier avec `nginx -T`), puis `nginx -t` et rechargement. Le playbook le fait si on lance `playbook_deploy.yaml` avec `deploy_vhost=true` (il teste, puis recharge nginx seulement si le vhost a changé) ; sinon, à la main.
5. Inscrire l'application dans la supervision, programmer la sauvegarde, **essayer une restauration** et noter la date dans `docs/fiche-dsi.md`.
6. Mettre à jour le schéma d'infrastructure du serveur.

## À la main
Mêmes étapes : copier `compose.yaml`, `.env.exemple` et `{{NOM}}.conf` dans `/data/apps/{{NOM}}`, créer `.env` (droits 600), puis `podman compose up -d` (ou `docker compose up -d`).

## Sauvegarde avant chaque mise à jour
`playbook_deploy.yaml` arrête l'application, puis copie le dossier `data`, le `compose.yaml`, le vhost et la version en service dans `sauvegardes/avant-maj_<date>_v<version>.tar.gz` (droits 600, les 5 dernières gardées). Une base de données dans un conteneur s'exporte d'abord dans `data/` (variable `commande_export_avant`). Cette copie ne remplace pas la sauvegarde de la supervision : elle sert au retour arrière immédiat.

## Retour arrière
`playbook_retour.yaml` (mêmes variables ; `sauvegarde=…` pour une archive plus ancienne) remet les données et les fichiers de la version précédente, relance, attend que l'application réponde, puis rappelle de lancer `playbook_check.yaml`. Rien n'est effacé : les données de la version abandonnée restent dans `data.abandonnee_<date>`, avec les saisies faites depuis la mise à jour, que le référent décide de rapatrier. L'image précédente reste aussi disponible sous l'étiquette `avant-maj`.

À la main : arrêter (`podman compose stop`), renommer `data` en `data.abandonnee_<date>`, extraire l'archive (`tar -xzpf sauvegardes/avant-maj_….tar.gz`), relancer `up -d`, puis `playbook_check.yaml`.

Sans sauvegarde avant-maj (premier déploiement, dossier perdu) : restaurer la sauvegarde de la supervision.

## Données qui changent de forme (migration)
Toute migration de données a soit une étape de retour écrite et essayée, soit pour retour arrière la restauration de la sauvegarde avant-maj, dite dans le CHANGELOG (« retour arrière : restauration ; les saisies faites depuis la mise à jour sont à reprendre »).
