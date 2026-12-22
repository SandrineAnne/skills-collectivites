"""Contrôle un projet d'outil, écrit le dossier de transmission pour la cellule et fabrique le paquet (zip) si tout est cohérent.

Deux niveaux (ligne « Niveau : » du README) :
  partagé   un fichier HTML pour des collègues : seul le socle de sûreté est exigé (secrets, appels externes, code dangereux,
            écriture dans les fichiers du poste, tests en échec s'il y en a) ; tout le reste est une recommandation ;
  durable   un outil destiné à être installé : socle complet, documentation, tests, composants.
Le contrôle ne vous empêche jamais d'utiliser votre outil : il dit ce qu'il manque pour que la cellule puisse l'installer.

Usage : python3 fabriquer.py [dossier_du_projet] [options]      (python3 fabriquer.py --help pour les options)

Bibliothèque standard uniquement (Python 3.9 ou plus). Code de sortie : 0 si aucune erreur, 1 sinon.
Tout ce qui est contrôlé, réussi, refusé ou non testé est écrit en clair dans dist/bilan-fabrication.md.

Ce que le script contrôle :
  1. fichiers obligatoires présents ; champs « À COMPLÉTER » restants ;
  2. un seul numéro de version partout (VERSION, README, CHANGELOG, docs, APP_VERSION, package.json) ;
  3. chaque règle de gestion RG-xx de la SPEC a un test ET une mention dans le code ; SPEC validée ;
  4. **les tests sont exécutés et doivent passer** (pytest s'il est installé, sinon un lanceur intégré ; node pour les tests JavaScript) ;
  5. le code : syntaxe Python et JavaScript, motifs dangereux (eval, shell=True, SQL construit…), erreurs avalées en silence ;
     **jamais d'écriture dans les fichiers du poste** (navigateur ; en format C aussi Python, PowerShell, Node), sans exemption ;
     outil durable : **revue de sécurité** de la version livrée (docs/revue-securite.md), sans constat ouvert ;
  6. aucun secret en dur, aucun fichier .env dans le dossier ;
  7. aucun appel réseau sortant hors de la liste déclarée et motivée dans reseau-autorise.txt ;
  8. dépendances figées (requirements, package-lock, Dockerfile) ;
  9. analyses quand les outils sont installés : ruff, bandit, pip-audit, npm audit, gitleaks, trivy (sur demande) ;
 10. (format B) compose et vhost conformes au socle ; essai de restauration noté ;
 11. composants listés, avec une date de fin de support non dépassée ;
 12. exceptions à revoir, changements de périmètre non validés, décisions techniques notées ;
 13. outil réutilisable pas encore signalé à la cellule opérationnelle (alerte amicale, jamais bloquante) ;
 14. rôle d'éditeur : contrat d'entrée (un exemple par format reçu), fiche rustine à revoir, questions-tests des fonctions
     d'IA, mention de traçabilité sur les documents produits. Ce sont des exigences de complétude ou des alertes :
     elles ne bloquent jamais un brouillon ni un outil partagé.

Marqueurs reconnus dans le code : « nosecret : raison » (exemple fictif de secret) et « nosec : raison » (motif dangereux justifié) ;
sans raison écrite, le marqueur ne compte pas, et chaque exemption est recopiée dans le bilan,
toujours suivis de la raison sur la même ligne.
"""
from __future__ import annotations

import argparse
import ast
import contextlib
import dataclasses
import datetime
import fnmatch
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import zipfile

for _flux in (sys.stdout, sys.stderr):          # consoles Windows : toujours écrire en UTF-8
    with contextlib.suppress(AttributeError, ValueError):
        _flux.reconfigure(encoding='utf-8', errors='replace')

Chemin = pathlib.Path

MARQUEUR = 'À COMPLÉTER'
RE_MARQUEUR = re.compile(r'À[ _-]?COMPLÉTER')
RE_PLUS_MAINTENU = re.compile(r'(?i)\b(?:plus|non|pas)\s+maintenu')   # « plus maintenu », « non maintenu depuis 2023 »
TAILLE_MAX_TEXTE = 25_000_000     # au-delà, un fichier texte n'est pas lu : il est signalé au bilan
# Dossiers jamais lus parce qu'ils ne partent jamais dans le paquet (voir EXCLUS_PAQUET). Tout le reste est lu.
DOSSIERS_IGNORES = {'.git', 'node_modules', 'dist', '__pycache__', 'data', '.venv', 'venv', '.pytest_cache', '.ruff_cache'}
DOSSIERS_HORS_CODE = {'docs', 'tests', 'build'}          # ni motifs dangereux ni analyse de style
EXCLUS_PAQUET = ['.env', '.env.*', '*.env', 'dist', '__pycache__', '*.pyc', 'data', 'node_modules', '.git', '.DS_Store',
                 'donnees-reelles', '*.sqlite', '*.db', '.pytest_cache', '.ruff_cache', '.venv', 'venv']
FICHIERS_ENV_AUTORISES = {'.env.exemple', '.env.example'}
LIGNE_MINIFIEE = 2000            # au-delà, la ligne est sans doute une bibliothèque embarquée : ce qu'on y trouve donne une alerte, jamais un silence
FONCTION_LONGUE = 80
MODULE_PRISE_EN_MAIN = {'prise-en-main.js'}
OBLIGATOIRES = ['README.md', 'SPEC.md', 'CHANGELOG.md', 'VERSION', '.gitignore', 'reseau-autorise.txt',
                'docs/grille-vigilance.md', 'docs/recette.md', 'docs/composants.md', 'docs/derogations.md',
                'docs/perimetre.md', 'docs/exploitation.md', 'docs/fiche-dsi.md']
OBLIGATOIRES_B = ['deploy/.env.exemple', 'deploy/procedure-installation.md', 'deploy/playbook_retour.yaml']
# Niveau « partagé » : un HTML utilisé par quelques collègues. Socle minimal pour tous, le reste vient avec le niveau durable.
OBLIGATOIRES_PARTAGE = ['README.md', 'SPEC.md', 'CHANGELOG.md', 'VERSION', '.gitignore', 'reseau-autorise.txt', 'docs/partage.md']
NIVEAU_PARTAGE = 'partagé'
VERSION_CONTROLE = '1.5'   # version de ce contrôle : la revue des outils repère les dossiers qui en embarquent une ancienne
FICHIERS_DE_SURETE = {'README.md', 'VERSION', '.gitignore', 'reseau-autorise.txt'}   # sans eux, les contrôles de sûreté ne peuvent pas tourner
NIVEAU_DURABLE = 'durable'


# ================================================================ bilan et contexte
@dataclasses.dataclass
class Bilan:
    """Résultat des contrôles, dans l'ordre où ils sont faits."""
    erreurs: list[str] = dataclasses.field(default_factory=list)
    alertes: list[str] = dataclasses.field(default_factory=list)
    ok: list[str] = dataclasses.field(default_factory=list)
    non_testes: list[str] = dataclasses.field(default_factory=list)
    exemptions: list[str] = dataclasses.field(default_factory=list)   # lignes exemptées avec leur raison : à relire par la cellule

    def erreur(self, message: str) -> None:
        self.erreurs.append(message)

    def alerte(self, message: str) -> None:
        self.alertes.append(message)

    def reussi(self, message: str) -> None:
        self.ok.append(message)

    def non_teste(self, message: str) -> None:
        self.non_testes.append(message)


@dataclasses.dataclass
class Contexte:
    """Tout ce dont un contrôle a besoin : le projet, les options et le bilan."""
    racine: Chemin
    format: str
    brouillon: bool
    aujourdhui: datetime.date
    exiger_analyses: bool
    sans_tests: bool
    analyser_images: bool
    delai: int
    niveau: str = NIVEAU_DURABLE
    bilan: Bilan = dataclasses.field(default_factory=Bilan)
    version: str | None = None
    images: list[str] = dataclasses.field(default_factory=list)
    _textes: dict[Chemin, str | None] = dataclasses.field(default_factory=dict)
    _est_texte: dict[Chemin, bool] = dataclasses.field(default_factory=dict)
    _hotes: set[str] | None = None
    lignes_longues: dict[str, set[str]] = dataclasses.field(default_factory=dict)
    inventaire: dict | None = None          # non-régression : ce que contient la version en cours
    duree_tests: float | None = None        # secondes, pour repérer un ralentissement

    def texte(self, chemin: Chemin) -> str | None:
        """Contenu d'un fichier texte, lu une seule fois ; None s'il est absent.

        Un fichier qui n'est pas en UTF-8 est lu quand même (UTF-16, puis Latin-1) : un autre encodage ne fait pas échapper au contrôle.
        """
        if chemin not in self._textes:
            try:
                brut = chemin.read_bytes()
            except OSError:
                self._textes[chemin] = None
                return None
            if brut[:2] in (b'\xff\xfe', b'\xfe\xff'):
                self._textes[chemin] = brut.decode('utf-16', errors='replace')
            else:
                try:
                    self._textes[chemin] = brut.decode('utf-8')
                except UnicodeDecodeError:
                    self._textes[chemin] = brut.decode('latin-1')
        return self._textes[chemin]

    def est_texte(self, chemin: Chemin) -> bool:
        """Vrai si le fichier se lit comme du texte, quelle que soit son extension : c'est le contenu qui décide."""
        if chemin not in self._est_texte:
            try:
                with chemin.open('rb') as flux:
                    debut = flux.read(8192)
            except OSError:
                debut = b'\x00'
            self._est_texte[chemin] = debut[:2] in (b'\xff\xfe', b'\xfe\xff') or b'\x00' not in debut
        return self._est_texte[chemin]

    def oublier(self, chemin: Chemin) -> None:
        self._textes.pop(chemin, None)

    def rel(self, chemin: Chemin) -> str:
        return chemin.relative_to(self.racine).as_posix()

    def fichiers(self, sous_dossier: str | None = None, extensions: set[str] | None = None) -> list[Chemin]:
        """Fichiers texte du projet, reconnus à leur contenu : hors dossiers jamais livrés et hors le script de contrôle lui-même."""
        base = self.racine / sous_dossier if sous_dossier else self.racine
        if not base.exists():
            return []
        if base.is_file():
            return [base] if self._retenu(base, extensions) else []
        return [p for p in sorted(base.rglob('*')) if self._retenu(p, extensions)]

    def _retenu(self, p: Chemin, extensions: set[str] | None) -> bool:
        if not p.is_file() or any(part in DOSSIERS_IGNORES for part in p.relative_to(self.racine).parts):
            return False
        if p.is_symlink() or p.stat().st_size > TAILLE_MAX_TEXTE or p == self.racine / 'build' / 'fabriquer.py':
            return False
        if extensions is not None and p.suffix.lower() not in extensions:
            return False
        return self.est_texte(p)

    def fichiers_code(self, extensions: set[str]) -> list[Chemin]:
        """Le code de l'outil : tout sauf la documentation, les tests et le dossier build/."""
        return [p for p in self.fichiers(extensions=extensions)
                if p.relative_to(self.racine).parts[0] not in DOSSIERS_HORS_CODE]

    def fichiers_executables(self, extensions: set[str]) -> list[Chemin]:
        """Tout fichier de code du projet, documentation et tests compris : un tutoriel s'ouvre, un test se lance."""
        return self.fichiers(extensions=extensions)

    @property
    def souple(self) -> bool:
        """Brouillon ou niveau partagé : la complétude est recommandée, pas exigée. Le socle de sûreté reste exigé."""
        return self.brouillon or self.niveau == NIVEAU_PARTAGE

    def exiger(self, message: str) -> None:
        """Exigence de complétude : bloquante pour une livraison durable, simple alerte en brouillon ou niveau partagé."""
        (self.bilan.alerte if self.souple else self.bilan.erreur)(message)

    def outil_absent(self, outil: str, role: str) -> None:
        """Analyse impossible faute d'outil : « non testé », ou erreur si les analyses sont exigées."""
        if self.exiger_analyses:
            self.bilan.erreur(f'Analyse exigée mais « {outil} » n\'est pas installé ({role})')
        else:
            self.bilan.non_teste(f'« {outil} » absent — non fait : {role}')

    def ligne_derogation(self, mot: str) -> str | None:
        """La ligne de docs/derogations.md qui cite ce mot entier, en minuscules (« RS-01 » ne se confond pas avec « RS-010 »)."""
        motif = re.compile(rf'(?<!\w){re.escape(mot.lower())}(?!\w)')
        texte = (self.texte(self.racine / 'docs' / 'derogations.md') or '').lower()
        return next((ligne for ligne in texte.splitlines() if motif.search(ligne)), None)

    def derogation_notee(self, *mots: str) -> bool:
        return any(self.ligne_derogation(mot) is not None for mot in mots)


# ================================================================ petits outils
def lancer(commande: list[str], dossier: Chemin, delai: int, env_plus: dict[str, str] | None = None) -> tuple[int | None, str]:
    """Lance une commande sans interpréteur de commandes. Retourne (code, sortie) ; code None si elle n'a pas pu tourner."""
    env = {**os.environ, 'PYTHONIOENCODING': 'utf-8', 'PYTHONDONTWRITEBYTECODE': '1', **(env_plus or {})}
    try:
        res = subprocess.run(commande, cwd=dossier, capture_output=True, text=True, encoding='utf-8', errors='replace',
                             timeout=delai, env=env, check=False)
    except subprocess.TimeoutExpired:
        return None, f'délai de {delai} s dépassé'
    except OSError as erreur:
        return None, str(erreur)
    return res.returncode, (res.stdout + '\n' + res.stderr).strip()


def fin_de_sortie(sortie: str, lignes: int = 8, largeur: int = 700) -> str:
    """Les dernières lignes d'une sortie de commande, sur une seule ligne lisible dans le bilan."""
    utiles = [ligne.strip() for ligne in sortie.splitlines() if ligne.strip()]
    return ' ⏎ '.join(utiles[-lignes:])[-largeur:]


def lignes_tableau(texte: str) -> list[list[str]]:
    """Lignes d'un tableau Markdown, sans l'en-tête ni la ligne de séparation."""
    lignes = []
    for ligne in texte.splitlines():
        brut = ligne.strip()
        if brut.startswith('|') and not re.match(r'^\|[\s:|-]+\|?$', brut):
            lignes.append([case.strip() for case in brut.strip('|').split('|')])
    return lignes[1:]


def lire_date(valeur: str) -> datetime.date | None:
    """AAAA-MM-JJ, AAAA-MM (dernier jour du mois) ou JJ/MM/AAAA ; None si illisible."""
    # première date trouvée dans le champ : « 01/10/2026, réussi » ou « le 2026-10-01 par la cellule » sont lus aussi
    m = re.search(r'(?<!\d)(\d{2})/(\d{2})/(\d{4})(?!\d)', valeur)
    if m:
        valeur = f'{m.group(3)}-{m.group(2)}-{m.group(1)}'
    m = re.search(r'(?<!\d)(\d{4})-(\d{2})(?:-(\d{2}))?(?!\d)', valeur)
    if not m or not 1 <= int(m.group(2)) <= 12:
        return None
    annee, mois = int(m.group(1)), int(m.group(2))
    if m.group(3):
        with contextlib.suppress(ValueError):
            return datetime.date(annee, mois, int(m.group(3)))
        return None
    return datetime.date(annee + (mois == 12), mois % 12 + 1, 1) - datetime.timedelta(days=1)


def champ_fiche(texte: str, libelle: str) -> str | None:
    """Valeur d'une ligne « - Libellé (…) : valeur » ; chaîne vide si rien n'est saisi ; None si la ligne est absente."""
    m = re.search(rf'(?im)^[ \t]*[-*][ \t]*{libelle}[^:\n]*:[ \t]*(.*)$', texte)
    return m.group(1).strip() if m else None


def a_completer(valeur: str | None) -> bool:
    return valeur is None or not valeur or bool(RE_MARQUEUR.search(valeur))


# ================================================================ 1. fichiers obligatoires et champs à compléter
def controle_fichiers(ctx: Contexte) -> None:
    if ctx.niveau == NIVEAU_PARTAGE:
        attendus = OBLIGATOIRES_PARTAGE
    else:
        attendus = OBLIGATOIRES + (OBLIGATOIRES_B if ctx.format == 'B' else [])
    manquants = [f for f in attendus if not (ctx.racine / f).exists()]
    for fichier in manquants:
        if fichier in FICHIERS_DE_SURETE:
            ctx.bilan.erreur(f'Fichier obligatoire absent : {fichier}')
        else:
            ctx.exiger(f'Document absent : {fichier} (nécessaire pour une installation par la cellule)')
    if not manquants:
        ctx.bilan.reussi('Tous les fichiers obligatoires sont présents')
    restants = []
    for p in ctx.fichiers(extensions={'.md', '.yaml', '.yml', '.txt', '.conf'}):
        nombre = len(RE_MARQUEUR.findall(ctx.texte(p) or ''))
        if nombre:
            restants.append(f'{ctx.rel(p)} ({nombre})')
    if restants:
        ctx.exiger(f'Champs « {MARQUEUR} » restants : ' + ', '.join(restants))
    else:
        ctx.bilan.reussi(f'Aucun champ « {MARQUEUR} » restant')


# ================================================================ 2. version unique
RE_VERSION_DOC = re.compile(r'(?im)^.*\bVersion(?: documentée)?\s*:\s*\**\s*(\d+\.\d+\.\d+)')
RE_APP_VERSION = re.compile(r'APP_VERSION\s*[:=]\s*[\'"](\d+\.\d+\.\d+)[\'"]')


def ecarts_documents(ctx: Contexte, version: str) -> list[str]:
    ecarts = []
    cibles = [ctx.racine / 'README.md', *sorted((ctx.racine / 'docs').glob('*.md')), *sorted((ctx.racine / 'deploy').glob('*.md'))]
    for p in cibles:
        texte = ctx.texte(p)
        if texte is None or ctx.rel(p) == REVUE:          # la revue porte sa propre version, contrôlée à part
            continue
        m = RE_VERSION_DOC.search(texte)
        if not m:
            ecarts.append(f'{ctx.rel(p)} : aucune ligne « Version : x.y.z »')
        elif m.group(1) != version:
            ecarts.append(f'{ctx.rel(p)} : {m.group(1)} au lieu de {version}')
    m = re.search(r'(?m)^##\s*\[?(\d+\.\d+\.\d+)\]?', ctx.texte(ctx.racine / 'CHANGELOG.md') or '')
    if not m:
        ecarts.append('CHANGELOG.md : aucune entrée de version')
    elif m.group(1) != version:
        ecarts.append(f'CHANGELOG.md : première entrée {m.group(1)} au lieu de {version}')
    return ecarts


def ecarts_code(ctx: Contexte, version: str) -> tuple[list[str], int]:
    ecarts, constantes = [], 0
    for p in ctx.fichiers(extensions={'.py', '.js', '.mjs', '.ts', '.html', '.htm', '.json', '.yaml', '.yml'}):
        if p.name == 'package-lock.json':
            continue
        texte = ctx.texte(p) or ''
        for m in RE_APP_VERSION.finditer(texte):
            constantes += 1
            if m.group(1) != version:
                ecarts.append(f'{ctx.rel(p)} : APP_VERSION = {m.group(1)} au lieu de {version}')
        m = re.search(r'"version"\s*:\s*"(\d+\.\d+\.\d+)"', texte) if p.name == 'package.json' else None
        if m and m.group(1) != version:
            ecarts.append(f'package.json : {m.group(1)} au lieu de {version}')
    return ecarts, constantes


def controle_version(ctx: Contexte) -> None:
    version = (ctx.texte(ctx.racine / 'VERSION') or '').strip()
    if not re.fullmatch(r'\d+\.\d+\.\d+', version):
        ctx.bilan.erreur(f'VERSION doit contenir x.y.z (trouvé : « {version} »)')
        return
    ctx.version = version
    spec = re.search(r'(?m)^#\s*SPEC.*?\bv(\d+)\.(\d+)', ctx.texte(ctx.racine / 'SPEC.md') or '')
    if spec and f'{spec.group(1)}.{spec.group(2)}' != '.'.join(version.split('.')[:2]):
        ctx.bilan.alerte(f'SPEC.md annonce v{spec.group(1)}.{spec.group(2)} alors que la version de l\'outil est {version}')
    ecarts_du_code, constantes = ecarts_code(ctx, version)
    if not constantes:
        ctx.bilan.alerte('Aucune constante APP_VERSION dans le code : la version affichée par l\'application n\'est pas contrôlée')
    ecarts = ecarts_documents(ctx, version) + ecarts_du_code
    for ecart in ecarts:
        ctx.exiger('Version non alignée — ' + ecart)
    if not ecarts:
        ctx.bilan.reussi(f'Version {version} identique partout')


# ================================================================ 3. règles de gestion
RE_RG_DEF = re.compile(r'(?m)^\s*[-*]\s*\**\s*(RG-\d+)\s*\**\s*[—–-]\s*(.*)$')


def emplacements_code(ctx: Contexte) -> list[str]:
    """Où est le code : src/ par défaut ; pour un outil repris, ce que déclare build/controles.json : {"code": ["index.html"]}."""
    fichier = ctx.racine / 'build' / 'controles.json'
    if fichier.exists():
        try:
            declares = json.loads(ctx.texte(fichier) or '{}').get('code')
        except (json.JSONDecodeError, AttributeError):
            declares = None
        if isinstance(declares, list) and declares:
            return [str(d).strip('/') for d in declares if str(d).strip('/') and not str(d).startswith('..')]
    return ['src']


def contenu_sans_doc(ctx: Contexte, dossier: str, extensions: set[str] | None = None) -> str:
    """Le texte du code ou des tests : la documentation (.md, .txt) ne compte pas comme une mention."""
    return '\n'.join(ctx.texte(p) or '' for p in ctx.fichiers(dossier, extensions) if p.suffix.lower() not in ('.md', '.txt'))


def controle_regles(ctx: Contexte) -> None:
    spec = ctx.texte(ctx.racine / 'SPEC.md') or ''
    definitions = {m.group(1): m.group(2) for m in RE_RG_DEF.finditer(spec)}
    actives = [rg for rg, texte in definitions.items() if 'supprimée' not in texte.lower() and '<' not in texte[:3]]
    if not actives:
        ctx.exiger('SPEC.md : aucune règle de gestion « - RG-01 — … » trouvée (recommandé dès qu\'il y a un calcul ou un tri)')
        return
    code = '\n'.join(contenu_sans_doc(ctx, d) for d in emplacements_code(ctx)) + '\n' + contenu_sans_doc(ctx, 'deploy', {'.py', '.js', '.sh', '.ps1'})
    tests = contenu_sans_doc(ctx, 'tests')
    sans_test = [rg for rg in actives if not re.search(rf'\b{re.escape(rg)}\b', tests)]
    sans_code = [rg for rg in actives if not re.search(rf'\b{re.escape(rg)}\b', code)]
    if sans_test:
        ctx.exiger('Règles sans test dans tests/ : ' + ', '.join(sans_test))
    if sans_code:
        ctx.exiger(f'Règles jamais citées dans le code ({", ".join(emplacements_code(ctx))}) : ' + ', '.join(sans_code))
    inconnues = sorted(set(re.findall(r'\bRG-\d+\b', code + '\n' + tests)) - set(definitions))
    if inconnues:
        ctx.bilan.alerte('Règles citées dans le code ou les tests mais absentes de la SPEC : ' + ', '.join(inconnues))
    if not sans_test and not sans_code:
        ctx.bilan.reussi(f'{len(actives)} règle(s) de gestion : chacune a un test et une mention dans le code')
    statut = re.search(r'(?im)^Statut\s*:\s*(.*)$', spec)
    if statut and statut.group(1).strip().lower().startswith('validée'):
        ctx.bilan.reussi('SPEC validée')
    else:
        ctx.exiger('SPEC.md : le statut n\'est pas « validée le JJ/MM/AAAA par … »')


# ================================================================ 4. exécution des tests
MINI_LANCEUR = r'''
import runpy, sys, traceback
total = echecs = 0
for chemin in sys.argv[1:]:
    try:
        espace = runpy.run_path(chemin, run_name="__test__")
    except BaseException:
        echecs += 1
        print("ÉCHEC au chargement de", chemin)
        traceback.print_exc()
        continue
    for nom, objet in sorted(espace.items()):
        if nom.startswith("test_") and callable(objet):
            total += 1
            try:
                objet()
            except BaseException:
                echecs += 1
                print("ÉCHEC", chemin, nom)
                traceback.print_exc()
print(f"{total} test(s) exécuté(s), {echecs} échec(s)")
sys.exit(1 if echecs else (5 if total == 0 else 0))
'''
AUCUN_TEST = 5                    # code de sortie de pytest et du lanceur intégré quand aucun test n'a tourné


def fichiers_tests(ctx: Contexte, *motifs: str) -> list[str]:
    base = ctx.racine / 'tests'
    trouves = {p for motif in motifs for p in base.rglob(motif)} if base.exists() else set()
    return sorted(ctx.rel(p) for p in trouves if not any(part in DOSSIERS_IGNORES for part in p.relative_to(ctx.racine).parts))


def commandes_declarees(ctx: Contexte) -> list[list[str]] | None:
    """Commandes de test écrites dans build/controles.json : {"tests": [["python3", "-m", "pytest", "tests"]]}."""
    fichier = ctx.racine / 'build' / 'controles.json'
    if not fichier.exists():
        return None
    try:
        declarees = json.loads(ctx.texte(fichier) or '').get('tests')
    except (json.JSONDecodeError, AttributeError):
        ctx.bilan.erreur('build/controles.json illisible : attendu {"tests": [["commande", "argument", …]]}')
        return []
    if not isinstance(declarees, list) or not declarees:
        return None
    return [shlex.split(c) if isinstance(c, str) else [str(x) for x in c] for c in declarees]


def commandes_tests(ctx: Contexte) -> list[list[str]]:
    declarees = commandes_declarees(ctx)
    if declarees is not None:
        return declarees
    commandes: list[list[str]] = []
    python = fichiers_tests(ctx, 'test_*.py', '*_test.py')
    if python and importlib.util.find_spec('pytest'):
        commandes.append([sys.executable, '-m', 'pytest', '-q', '--no-header', '-p', 'no:cacheprovider', 'tests'])
    elif python:
        commandes.append([sys.executable, '-c', MINI_LANCEUR, *python])
    node_test = fichiers_tests(ctx, '*.test.js', '*.test.mjs', '*.test.cjs')
    if node_test:
        commandes.append(['node', '--test', *node_test])
    scripts = fichiers_tests(ctx, 'test_*.js', 'test_*.mjs', 'essai_*.js', 'essai_*.mjs')
    commandes += [['node', f] for f in scripts if f not in node_test]
    return commandes


def lancer_un_test(ctx: Contexte, commande: list[str], journal: list[str]) -> bool:
    lisible = ' '.join('<lanceur intégré>' if c == MINI_LANCEUR else c for c in commande)
    if commande[0] == 'node' and not shutil.which('node'):
        ctx.exiger(f'Tests JavaScript non exécutés : « node » n\'est pas installé ({lisible})')
        return False
    code, sortie = lancer(commande, ctx.racine, ctx.delai, {'PYTHONPATH': str(ctx.racine)})
    journal.append(f'$ {lisible}\n{sortie}\n')
    if code == 0:
        return True
    if code == AUCUN_TEST:
        ctx.exiger(f'Aucun test n\'a tourné ({lisible}) : écrire les tests sous forme de fonctions « test_… »')
        return False
    raison = 'n\'a pas pu tourner' if code is None else 'en échec'
    ctx.bilan.erreur(f'Tests {raison} — {lisible} : {fin_de_sortie(sortie)} (détail : dist/tests-sortie.txt)')
    return False


def controle_tests(ctx: Contexte) -> None:
    if ctx.sans_tests:
        ctx.bilan.non_teste('Tests non exécutés (option --sans-tests)')
        if not ctx.souple:
            ctx.bilan.erreur('Une livraison exige des tests exécutés : --sans-tests n\'est accepté qu\'avec --brouillon (ou en niveau partagé)')
        return
    commandes = commandes_tests(ctx)
    if not commandes:
        if ctx.format == 'D':
            ctx.bilan.non_teste('Format D (Grist) : pas de test exécutable attendu ; la recette métier fait foi')
        else:
            ctx.exiger('Aucun test exécutable dans tests/ (attendus : test_*.py, *.test.js, test_*.js ou essai_*.js)')
        return
    journal: list[str] = []
    debut = time.monotonic()
    reussis = sum(lancer_un_test(ctx, commande, journal) for commande in commandes)
    ctx.duree_tests = time.monotonic() - debut
    (ctx.racine / 'dist').mkdir(exist_ok=True)
    (ctx.racine / 'dist' / 'tests-sortie.txt').write_text('\n'.join(journal), encoding='utf-8')
    if reussis == len(commandes):
        ctx.bilan.reussi(f'Tests exécutés : {len(commandes)} commande(s), aucun échec')


# ================================================================ 5. code : syntaxe, motifs dangereux, erreurs avalées
MOTIFS_PYTHON = [
    (re.compile(r'(?<![\w.])(?:eval|exec)\(|\bbuiltins\.(?:eval|exec)\('), 'eval() ou exec() : exécution de code à partir d\'un texte', True),
    (re.compile(r'shell\s*=\s*True'), 'shell=True : commande système construite (risque d\'injection)', True),
    (re.compile(r'\bos\.(?:system|popen)\('), 'os.system() ou os.popen() : préférer subprocess avec une liste d\'arguments', True),
    (re.compile(r'\b(?:pickle|cPickle|dill|jsonpickle|marshal|shelve)\.(?:loads?|decode|open)\('),
     'pickle, marshal ou shelve : ne jamais relire un fichier reçu avec ces modules', True),
    (re.compile(r'\bssl\._create_unverified_context\b|\bCERT_NONE\b'), 'vérification du certificat désactivée', True),
    (re.compile(r'\b__import__\('), '__import__() : import construit à l\'exécution, à remplacer par un import normal', False),
    (re.compile(r'\.extractall\('), 'extractall() : une archive reçue peut écrire hors du dossier prévu ; vérifier chaque chemin avant d\'extraire', False),
    (re.compile(r'\brender_template_string\('), 'render_template_string() : ne jamais y passer un texte saisi ou importé', False),
    (re.compile(r'host\s*=\s*["\']0\.0\.0\.0["\']'), 'écoute sur 0.0.0.0 : l\'outil doit n\'écouter qu\'en local, derrière le frontal', False),
    (re.compile(r'Access-Control-Allow-Origin["\']?\s*[,:=]\s*["\']\*'), 'Access-Control-Allow-Origin « * » : toute page web pourrait appeler l\'outil', False),
    (re.compile(r'\byaml\.load\((?!.*Safe)'), 'yaml.load sans SafeLoader : utiliser yaml.safe_load', True),
    (re.compile(r'verify\s*=\s*False'), 'verify=False : vérification du certificat désactivée', True),
    (re.compile(r'\.execute(?:many)?\(\s*f["\']|\.execute(?:many)?\([^)\n]*["\']\s+(?:%|\+)\s*\w'),
     'requête SQL construite avec du texte : utiliser une requête paramétrée', True),
    (re.compile(r'\bdebug\s*=\s*True'), 'debug=True : mode débogage à ne pas livrer', False),
    (re.compile(r'\betree\.(?:parse|fromstring|XML)\((?!.*parser\s*=)'),
     'lecture XML d\'un fichier reçu : désactiver les entités externes (XMLParser(resolve_entities=False, no_network=True)) ou utiliser defusedxml', False),
    (re.compile(r'\bhashlib\.(?:md5|sha1)\('), 'md5 ou sha1 : à ne pas utiliser pour la sécurité', False),
]
MOTIFS_WEB = [
    (re.compile(r'(?<![\w.])eval\(|\b(?:window|globalThis|self|top|parent)\s*\.\s*eval\b|,\s*eval\s*\)|\[\s*["\']eval["\']\s*\]'),
     'eval() : exécution de code à partir d\'un texte', True),
    (re.compile(r'(?<![\w.])(?:new\s+)?Function\(\s*["\'`]|\bnew\s+Function\('), 'Function() : exécution de code à partir d\'un texte', True),
    (re.compile(r'(?i)["\']\s*javascript:'), 'adresse « javascript: » : exécution de code à partir d\'un texte', False),
    (re.compile(r'\bimport\(\s*[^"\'`\s)]'), 'import() d\'une adresse calculée : le contrôle ne peut pas savoir ce qui sera chargé', False),
    (re.compile(r'\bdocument\.write\('), 'document.write() : à remplacer par la création d\'éléments', True),
    (re.compile(r'\bset(?:Timeout|Interval)\(\s*["\']'), 'setTimeout ou setInterval avec un texte : passer une fonction', False),
]
RE_HTML_DYNAMIQUE = re.compile(r'\.(?:innerHTML|outerHTML)\s*\+?=|\.insertAdjacentHTML\(')
RE_STOCKAGE = re.compile(r'\b(?:localStorage|sessionStorage)\.setItem\(|\bindexedDB\.open\(')
MOTIFS_PHP = [
    (re.compile(r'(?<![\w>$])(?:eval|assert|system|exec|shell_exec|passthru|popen|proc_open)\s*\('), 'exécution de code ou de commande système', True),
    (re.compile(r'`[^`\n]*\$[^`\n]*`'), 'commande système entre accents graves', True),
    (re.compile(r'\bunserialize\s*\('), 'unserialize() : ne jamais relire ainsi une donnée reçue', True),
    (re.compile(r'\b(?:include|require)(?:_once)?\s*\(?\s*\$'), 'include ou require d\'un chemin calculé', True),
    (re.compile(r'->(?:query|exec)\s*\(\s*["\'][^"\'\n]*\$|->(?:query|exec)\s*\([^)\n]*["\']\s*\.\s*\$'),
     'requête SQL construite avec du texte : utiliser une requête préparée', True),
]
MOTIFS_SHELL = [
    (re.compile(r'(?i)\b(?:curl|wget)\b[^|\n]*\|\s*(?:sudo\s+)?(?:ba|z|da)?sh\b'), 'script téléchargé puis exécuté d\'un trait', True),
    (re.compile(r'(?i)\b(?:Invoke-Expression|iex)\b'), 'Invoke-Expression : exécution de code à partir d\'un texte', True),
    (re.compile(r'(?<![\w.])eval\s+["\'$]'), 'eval : exécution de code à partir d\'un texte', True),
]
# Règle 15 : rien n'est écrit dans les fichiers du poste. Toujours bloquant, même en brouillon, sans exemption « nosec ».
# Le navigateur tourne sur le poste quel que soit le format ; Python, PowerShell et Node seulement en format C (le programme
# installé sur le poste). Les serveurs ne sont pas concernés : une application du format B écrit ses données sur le serveur.
CONSEIL_NAVIGATEUR = 'proposer un téléchargement (lien avec « download »), qui crée un nouveau fichier choisi par l\'agent'
CONSEIL_PROGRAMME = 'créer un nouveau fichier avec open(chemin, \'x\') à l\'endroit choisi par l\'agent (socle technique, format C)'
POSTE_NAVIGATEUR = [
    (re.compile(r'\b(?:showSaveFilePicker|showDirectoryPicker)\b'), 'écriture directe dans un fichier ou un dossier du poste'),
    (re.compile(r'\bcreateWritable\b|\bFileSystemWritableFileStream\b|\bremoveEntry\s*\('), 'modification ou suppression d\'un fichier du poste'),
    (re.compile(r'\b(?:ActiveXObject|FileSystemObject|webkitRequestFileSystem)\b'), 'accès aux fichiers du poste par ActiveX ou FileSystemObject'),
]
POSTE_PYTHON = [
    (re.compile(r'\bopen\((?:[^)\n]*?(?:,\s*|\bmode\s*=\s*))?["\'][rbtU]*[wa+][rbtxU+]*["\']'),
     'fichier ouvert en écriture ou en ajout (« w », « a », « + ») : écraserait ou modifierait un fichier existant'),
    (re.compile(r'\.(?:write_text|write_bytes|touch)\('), 'write_text, write_bytes ou touch : écraseraient ou modifieraient un fichier existant'),
    (re.compile(r'\b(?:os\.(?:remove|unlink|rmdir|removedirs|rename|renames|replace|truncate)|'
                r'shutil\.(?:rmtree|move|copy|copy2|copyfile|copytree)|send2trash(?:\.send2trash)?)\('),
     'suppression, déplacement, renommage ou copie de fichiers'),
    (re.compile(r'\.(?:unlink|rmdir)\('), 'suppression de fichier ou de dossier'),
    (re.compile(r'\bZipFile\([^)\n]*["\'][wa]["\']|\btarfile\.open\([^)\n]*["\'][wa](?::\w*)?["\']'),
     'archive ouverte en écriture ou en ajout : écraserait ou modifierait un fichier existant'),
    (re.compile(r'\bos\.open\((?![^)\n]*O_EXCL)[^)\n]*O_(?:WRONLY|RDWR|TRUNC|APPEND)'), 'fichier ouvert en écriture par os.open, sans création exclusive'),
    (re.compile(r'\bsqlite3\.connect\((?!\s*["\']:memory:["\'])(?![^)\n]*mode=ro)|\b(?:shelve|dbm)\.open\('),
     'base de données enregistrée sur le poste (garder la base en mémoire, ou passer au format B)'),
]
POSTE_SCRIPT = [
    (re.compile(r'(?i)\b(?:Set-Content|Add-Content|Out-File|Clear-Content|Remove-Item|Move-Item|Rename-Item|Copy-Item'
                r'|Export-Csv|Export-Clixml|Tee-Object|Start-Transcript)\b|\bNew-Item\b[^\n]*-Force\b'
                r'|\[(?:System\.)?IO\.File\]::(?:Write|Append|Delete|Move|Copy|Replace)'), 'écriture, suppression ou déplacement de fichiers'),
    (re.compile(r'(?im)^\s*@?\s*(?:del|erase|move|ren|rename|rd|rmdir|copy|xcopy|robocopy)\b'), 'commande qui supprime, déplace ou copie des fichiers'),
]
POSTE_NODE = [
    (re.compile(r'\bfs(?:\.promises)?\.(?:writeFile|appendFile|unlink|rm|rmdir|rename|copyFile|cp|truncate|createWriteStream)(?:Sync)?\('
                r'|\bfs(?:\.promises)?\.open(?:Sync)?\([^)\n]*["\'][wa]\+?["\']'),
     'écriture, suppression ou déplacement de fichiers'),
]
RE_ENREGISTREMENT_BIBLIOTHEQUE = re.compile(r'\.(?:save|to_csv|to_excel|to_json|to_parquet|savefig)\(')
DOSSIERS_INSTALLATION = {'deploy'}                        # construction et installation : écrivent sur la machine qui installe
EXT_PYTHON = {'.py', '.pyw'}
EXT_WEB = {'.js', '.mjs', '.cjs', '.ts', '.jsx', '.tsx', '.html', '.htm', '.xhtml', '.vue', '.svelte', '.svg'}
EXT_PHP = {'.php', '.phtml'}
EXT_SHELL = {'.sh', '.bash', '.ps1', '.bat', '.cmd'}
EXT_NON_COUVERTES = {'.rb', '.go', '.java', '.cs', '.pl', '.lua', '.rs', '.kt', '.swift', '.c', '.cpp', '.h', '.vbs', '.vba'}


class VisiteurPython(ast.NodeVisitor):
    """Repère ce qu'une relecture attentive relèverait : erreurs avalées et fonctions trop longues."""

    def __init__(self, lignes: list[str]):
        self.lignes = lignes
        self.erreurs: list[str] = []
        self.alertes: list[str] = []

    def visit_ExceptHandler(self, noeud: ast.ExceptHandler) -> None:
        commentee = '#' in self.lignes[noeud.lineno - 1] or (noeud.body and '#' in self.lignes[noeud.body[0].lineno - 1])
        if noeud.type is None:
            self.erreurs.append(f'ligne {noeud.lineno} : « except: » sans type (attrape tout, y compris l\'arrêt du programme)')
        elif len(noeud.body) == 1 and isinstance(noeud.body[0], ast.Pass) and not commentee:
            self.alertes.append(f'ligne {noeud.lineno} : erreur avalée en silence (« pass ») sans commentaire qui dise pourquoi')
        self.generic_visit(noeud)

    def _fonction(self, noeud: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        longueur = (noeud.end_lineno or noeud.lineno) - noeud.lineno + 1
        if longueur > FONCTION_LONGUE:
            self.alertes.append(f'ligne {noeud.lineno} : fonction « {noeud.name} » de {longueur} lignes (à découper)')
        self.generic_visit(noeud)

    visit_FunctionDef = _fonction
    visit_AsyncFunctionDef = _fonction


def analyse_python(ctx: Contexte) -> None:
    fichiers = ctx.fichiers(extensions=EXT_PYTHON)
    if not fichiers:
        return
    fautes = 0
    for p in fichiers:
        texte = ctx.texte(p) or ''
        try:
            arbre = ast.parse(texte, filename=str(p))
        except SyntaxError as erreur:
            fautes += 1
            ctx.bilan.erreur(f'Erreur de syntaxe Python — {ctx.rel(p)}:{erreur.lineno} : {erreur.msg}')
            continue
        if p.relative_to(ctx.racine).parts[0] in DOSSIERS_HORS_CODE:
            continue
        visiteur = VisiteurPython(texte.splitlines())
        visiteur.visit(arbre)
        for message in visiteur.erreurs:
            fautes += 1
            ctx.bilan.erreur(f'Code — {ctx.rel(p)}, {message}')
        for message in visiteur.alertes:
            ctx.bilan.alerte(f'Code — {ctx.rel(p)}, {message}')
    if not fautes:
        ctx.bilan.reussi(f'Python : syntaxe correcte, aucune erreur avalée sans type ({len(fichiers)} fichier(s))')


def chercher_motifs(ctx: Contexte, extensions: set[str], motifs: list) -> int:
    """Applique les motifs ligne à ligne et retourne le nombre d'erreurs.

    Rien n'est sauté. Une ligne très longue (bibliothèque embarquée) donne une alerte au lieu d'un refus ; une exemption
    doit être motivée (« nosec : la raison ») et elle est recopiée au bilan.
    """
    erreurs = 0
    for p in ctx.fichiers_executables(extensions):
        for numero, ligne in enumerate((ctx.texte(p) or '').splitlines(), 1):
            for motif, message, bloquant in motifs:
                if not motif.search(ligne):
                    continue
                if len(ligne) > LIGNE_MINIFIEE:
                    ctx.lignes_longues.setdefault(ctx.rel(p), set()).add(message.split(' :')[0])
                elif not exemptee(ctx, p, numero, ligne, 'nosec'):
                    erreurs += bloquant
                    (ctx.bilan.erreur if bloquant else ctx.bilan.alerte)(
                        f'Code — {ctx.rel(p)}:{numero} : {message} (si c\'est justifié : « nosec : la raison » sur la ligne)')
    return erreurs


def compter(ctx: Contexte, motif: re.Pattern) -> dict[str, int]:
    """Nombre d'occurrences d'un motif par fichier web, hors lignes très longues, lignes exemptées avec raison et module de prise en main."""
    comptes: dict[str, int] = {}
    for p in ctx.fichiers_code(EXT_WEB):
        if p.name in MODULE_PRISE_EN_MAIN:
            continue
        nombre = sum(1 for numero, ligne in enumerate((ctx.texte(p) or '').splitlines(), 1)
                     if len(ligne) <= LIGNE_MINIFIEE and motif.search(ligne) and not exemptee(ctx, p, numero, ligne, 'nosec'))
        if nombre:
            comptes[ctx.rel(p)] = nombre
    return comptes


def _ecritures_dans_le_fichier(ctx: Contexte, p: Chemin, motifs: list, conseil: str) -> tuple[int, bool]:
    """Erreurs trouvées dans un fichier, et vrai si une ligne très longue (bibliothèque embarquée) en contient."""
    erreurs, embarquee = 0, False
    bibliotheques = ctx.format == 'C' and p.suffix.lower() in EXT_PYTHON
    for numero, ligne in enumerate((ctx.texte(p) or '').splitlines(), 1):
        longue = len(ligne) > LIGNE_MINIFIEE
        for motif, message in motifs:
            if motif.search(ligne):
                embarquee |= longue
                if not longue:
                    erreurs += 1
                    ctx.bilan.erreur(f'Fichiers du poste — {ctx.rel(p)}:{numero} : {message}. Interdit (règle 15, sans exemption) : {conseil}')
        if bibliotheques and not longue and RE_ENREGISTREMENT_BIBLIOTHEQUE.search(ligne):
            ctx.bilan.alerte(f'Fichiers du poste — {ctx.rel(p)}:{numero} : enregistrement par une bibliothèque. Vérifier qu\'il se fait '
                             'dans un fichier neuf déjà ouvert avec open(chemin, \'xb\'), jamais sur un chemin existant')
    return erreurs, embarquee


def ecriture_sur_le_poste(ctx: Contexte) -> None:
    """Règle 15 : un outil ne modifie, n'écrase, ne déplace ni ne supprime aucun fichier du poste. Pas d'exemption possible."""
    familles = [(EXT_WEB, POSTE_NAVIGATEUR, CONSEIL_NAVIGATEUR)]
    if ctx.format == 'C':
        familles += [(EXT_PYTHON, POSTE_PYTHON, CONSEIL_PROGRAMME), (EXT_SHELL, POSTE_SCRIPT, CONSEIL_PROGRAMME),
                     ({'.js', '.mjs', '.cjs', '.ts'}, POSTE_NODE, CONSEIL_PROGRAMME)]
    erreurs, a_verifier = 0, set()
    for extensions, motifs, conseil in familles:
        for p in ctx.fichiers_code(extensions):
            if p.relative_to(ctx.racine).parts[0] in DOSSIERS_INSTALLATION:
                continue
            nombre, embarquee = _ecritures_dans_le_fichier(ctx, p, motifs, conseil)
            erreurs += nombre
            if embarquee:
                a_verifier.add(ctx.rel(p))
    for fichier in sorted(a_verifier):
        ctx.bilan.alerte(f'Fichiers du poste — {fichier} : une bibliothèque embarquée contient un accès en écriture aux fichiers du poste. '
                         'Vérifier que l\'outil ne s\'en sert jamais (règle 15)')
    if not erreurs:
        portee = 'navigateur, Python, PowerShell et Node' if ctx.format == 'C' else 'navigateur'
        ctx.bilan.reussi(f'Aucune écriture dans les fichiers du poste repérée ({portee}) : l\'outil ne crée que de nouveaux fichiers à la demande')


def motifs_dangereux(ctx: Contexte) -> None:
    erreurs = sum(chercher_motifs(ctx, extensions, motifs) for extensions, motifs in (
        (EXT_PYTHON, MOTIFS_PYTHON), (EXT_WEB, MOTIFS_WEB), (EXT_PHP, MOTIFS_PHP), (EXT_SHELL, MOTIFS_SHELL)))
    if not erreurs:
        ctx.bilan.reussi('Aucun motif dangereux repéré dans le code (eval, shell=True, SQL construit, document.write…)')
    for fichier, natures in sorted(ctx.lignes_longues.items()):
        ctx.bilan.alerte(f'Ligne très longue contenant {", ".join(sorted(natures))} — {fichier}. Si c\'est une bibliothèque embarquée, '
                         'la déclarer dans docs/composants.md ; sinon, remettre ce code sur des lignes normales pour qu\'il soit contrôlé')
    autres = [ctx.rel(p) for p in ctx.fichiers_executables(EXT_NON_COUVERTES)]
    if autres:
        ctx.bilan.non_teste(f'Langage non couvert par la recherche de motifs dangereux ({len(autres)} fichier(s) : {", ".join(autres[:5])}) : '
                            'seuls les secrets, les adresses et les données de personnes y sont cherchés ; relecture humaine nécessaire')
    dynamique = compter(ctx, RE_HTML_DYNAMIQUE)
    if dynamique:
        detail = ', '.join(f'{f} ({n})' for f, n in dynamique.items())
        ctx.bilan.alerte(f'HTML inséré par le code (innerHTML…) : {detail}. Vérifier qu\'aucune donnée importée ou saisie '
                         'n\'y passe telle quelle (sinon textContent), puis marquer les lignes sûres « nosec : texte fixe »')
    stockage = compter(ctx, RE_STOCKAGE)
    if stockage:
        ctx.bilan.alerte('Stockage du navigateur utilisé (' + ', '.join(stockage) + ') : aucune donnée de personne ne doit y rester')
        if not fichiers_qui_contiennent(ctx, re.compile(r'(?i)\bexport|sauvegarder|t[ée]l[ée]charger')):
            ctx.bilan.alerte('Les saisies sont gardées dans le navigateur, sans fonction d\'export : elles disparaissent si l\'agent change de poste '
                             'ou vide son navigateur. Prévoir « Exporter » et « Importer » (fichier JSON)')


RE_SCRIPT_INTERNE = re.compile(r'(?is)<script\b([^>]*)>(.*?)</script>')


def scripts_internes(html: str) -> list[tuple[str, str]]:
    """Les blocs <script> écrits dans la page : (extension à utiliser, code)."""
    blocs = []
    for attributs, code in RE_SCRIPT_INTERNE.findall(html):
        genre = re.search(r'\btype\s*=\s*["\']?([^"\'\s>]+)', attributs)
        nature = genre.group(1).lower() if genre else 'text/javascript'
        if re.search(r'\bsrc\s*=', attributs) or not code.strip():
            continue
        if nature == 'module':
            blocs.append(('.mjs', code))
        elif nature in ('text/javascript', 'application/javascript'):
            blocs.append(('.js', code))
    return blocs


def verifier_js(ctx: Contexte, source: str, extension: str, origine: str, temporaire: Chemin) -> bool:
    fichier = temporaire / f'bloc{extension}'
    fichier.write_text(source, encoding='utf-8')
    code, sortie = lancer(['node', '--check', str(fichier)], ctx.racine, 60)
    if code != 0 and extension == '.js' and re.search(r'(?m)^\s*(?:import|export)\s', source):
        fichier = temporaire / 'bloc.mjs'                     # module écrit dans un fichier .js
        fichier.write_text(source, encoding='utf-8')
        code, sortie = lancer(['node', '--check', str(fichier)], ctx.racine, 60)
    if code == 0:
        return True
    ctx.bilan.erreur(f'Erreur de syntaxe JavaScript — {origine} : {fin_de_sortie(sortie, 4, 300)}')
    return False


def syntaxe_javascript(ctx: Contexte) -> None:
    fichiers = ctx.fichiers(extensions={'.js', '.mjs', '.cjs', '.html', '.htm'})
    if not fichiers:
        return
    if not shutil.which('node'):
        ctx.outil_absent('node', 'contrôle de la syntaxe JavaScript')
        return
    verifies, justes = 0, True
    with tempfile.TemporaryDirectory() as dossier:
        for p in fichiers:
            texte = ctx.texte(p) or ''
            if p.suffix.lower() in ('.html', '.htm'):
                blocs = [(ext, code, f'{ctx.rel(p)}, bloc <script> n° {i}') for i, (ext, code) in enumerate(scripts_internes(texte), 1)]
            else:
                blocs = [(p.suffix.lower(), texte, ctx.rel(p))]
            for extension, source, origine in blocs:
                verifies += 1
                justes = verifier_js(ctx, source, extension, origine, Chemin(dossier)) and justes
    if verifies and justes:
        ctx.bilan.reussi(f'JavaScript : syntaxe correcte ({verifies} fichier(s) ou bloc(s) <script>)')


def controle_code(ctx: Contexte) -> None:
    analyse_python(ctx)
    syntaxe_javascript(ctx)
    motifs_dangereux(ctx)
    ecriture_sur_le_poste(ctx)


# ================================================================ exemptions motivées
RE_EXEMPTION = {
    'nosec': (re.compile(r'\bnosec\b(?!ret)\s*:\s*(\S.{4,})'), re.compile(r'\bnosec\b(?!ret)')),
    'nosecret': (re.compile(r'\bnosecret\b\s*:\s*(\S.{4,})'), re.compile(r'\bnosecret\b')),
    'nodate': (re.compile(r'\bnodate\b\s*:\s*(\S.{4,})'), re.compile(r'\bnodate\b')),
}


def exemptee(ctx: Contexte, p: Chemin, numero: int, ligne: str, marqueur: str) -> bool:
    """Vrai si la ligne porte une exemption motivée (« nosec : la raison »). Elle est recopiée au bilan : rien n'est levé en silence."""
    avec_raison, nu = RE_EXEMPTION[marqueur]
    m = avec_raison.search(ligne)
    if m:
        raison = re.sub(r'\s*(?:\*/|-->|#\}|%\})\s*$', '', m.group(1)).strip()[:90]
        note = f'{ctx.rel(p)}:{numero} — {marqueur} : {raison}'
        if note not in ctx.bilan.exemptions:
            ctx.bilan.exemptions.append(note)
        return True
    if nu.search(ligne):
        message = (f'Exemption sans raison — {ctx.rel(p)}:{numero} : écrire « {marqueur} : la raison ». '
                   'Sans raison écrite, le marqueur ne compte pas')
        if message not in ctx.bilan.erreurs:
            ctx.bilan.erreur(message)
    return False


# ================================================================ 6. secrets
RE_SECRET_QUOTE = re.compile(r'(?i)(password|passwd|pwd|mot_?de_?passe|mdp|passphrase|secret|token|api[_-]?key|apikey|credential)'
                             r'["\']?\s*[:=]\s*["\']([^"\'\s]{6,})["\']')
RE_SECRET_BRUT = re.compile(r'(?im)^\s*[A-Z0-9_]*(PASSWORD|PASSWD|PWD|MOT_DE_PASSE|MOTDEPASSE|MDP|PASSPHRASE|SECRET|TOKEN|API_?KEY)[A-Z0-9_]*'
                            r'\s*[:=]\s*([^\s#"\'$<{][^\s#]*)')
RE_JETONS = [re.compile(p) for p in (
    r'-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY', r'\bAKIA[0-9A-Z]{16}\b', r'\bsk-[A-Za-z0-9_-]{20,}', r'\bsk_live_[0-9A-Za-z]{16,}',
    r'\bgh[pousr]_[A-Za-z0-9]{30,}', r'\bgithub_pat_[A-Za-z0-9_]{30,}', r'\bglpat-[A-Za-z0-9_-]{20,}', r'\bxox[abprs]-[A-Za-z0-9-]{10,}',
    r'\bAIza[0-9A-Za-z_-]{35}\b', r'\beyJ[A-Za-z0-9_-]{12,}\.eyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{8,}')]
RE_ADRESSE_AVEC_MOT_DE_PASSE = re.compile(r'(?i)\b[a-z][a-z0-9+.-]{1,20}://[^/\s:@"\'<>{}$]{1,64}:([^/\s:@"\'<>{}$]{3,})@[a-z0-9.-]+')
# Une valeur est tenue pour factice seulement si elle commence par un mot de remplissage : « votre-mot-de-passe », pas « Secret-votre-2026 ».
FACTICE = re.compile(r'(?i)^(?:changeme|change[-_ ]?me|exemple|example|x{3,}|\*{3,}|\.{3,}|fictif|factice|motdepasse|mot[-_ ]de[-_ ]passe|password|'
                     r'votre|your|placeholder|todo|à[-_ ]?compléter|<)')
VALEUR_INDIRECTE = ('${', '{{', '$(', '%', 'os.', 'process.')
EXT_VALEUR_BRUTE = {'.yaml', '.yml', '.ini', '.conf', '.cfg', '.toml', '.env', '.exemple', '.sh', '.ps1', '.properties', '.tfvars'}


def secret_dans_ligne(ligne: str, valeur_brute: bool, documentation: bool) -> str | None:
    """Nature du secret repéré dans la ligne, ou None. Les jetons et clés sont cherchés partout, même dans une ligne très longue."""
    if any(jeton.search(ligne) for jeton in RE_JETONS):
        return 'jeton ou clé privée'
    adresse = RE_ADRESSE_AVEC_MOT_DE_PASSE.search(ligne)
    if adresse and not FACTICE.search(adresse.group(1)):
        return 'mot de passe écrit dans une adresse'
    if documentation or len(ligne) > LIGNE_MINIFIEE:
        return None
    candidats = [RE_SECRET_QUOTE.search(ligne)] + ([RE_SECRET_BRUT.search(ligne)] if valeur_brute else [])
    for m in candidats:
        if m and not FACTICE.search(m.group(2)) and not m.group(2).startswith(VALEUR_INDIRECTE):
            return f'« {m.group(1)} » écrit en dur'
    return None


def fichiers_env_reels(ctx: Contexte) -> list[str]:
    reels = []
    for p in ctx.racine.rglob('*'):
        ignore = any(part in DOSSIERS_IGNORES for part in p.relative_to(ctx.racine).parts)
        est_env = p.name == '.env' or p.name.startswith('.env.') or p.suffix == '.env'
        if p.is_file() and est_env and not ignore and p.name not in FICHIERS_ENV_AUTORISES:
            reels.append(ctx.rel(p))
    return reels


def analyse_gitleaks(ctx: Contexte) -> None:
    if not shutil.which('gitleaks'):
        ctx.outil_absent('gitleaks', 'recherche approfondie de secrets (seule l\'analyse intégrée, plus simple, a été faite)')
        return
    code, _ = lancer(['gitleaks', 'detect', '--no-git', '--source', str(ctx.racine), '--redact', '--no-banner'], ctx.racine, 180)
    if code == 0:
        ctx.bilan.reussi('gitleaks : aucun secret trouvé')
    elif code == 1:
        ctx.bilan.erreur('gitleaks a trouvé des secrets (lancer « gitleaks detect --no-git --source . » pour le détail)')
    else:
        ctx.bilan.alerte('gitleaks n\'a pas pu s\'exécuter correctement : analyse à refaire')


def controle_secrets(ctx: Contexte) -> None:
    trouves = set()
    for p in ctx.fichiers():
        suffixe = p.suffix.lower()
        valeur_brute = suffixe in EXT_VALEUR_BRUTE or p.name.startswith('.env')
        for numero, ligne in enumerate((ctx.texte(p) or '').splitlines(), 1):
            nature = secret_dans_ligne(ligne, valeur_brute, suffixe == '.md')
            if nature and not exemptee(ctx, p, numero, ligne, 'nosecret'):
                trouves.add(f'{ctx.rel(p)}:{numero} ({nature})')
    for fichier in fichiers_env_reels(ctx):
        trouves.add(f'{fichier} (fichier .env réel : à ne jamais laisser dans le dossier de travail)')
    for trouve in sorted(trouves):
        ctx.bilan.erreur('Secret possible — ' + trouve + ' (si c\'est un exemple fictif : « nosecret : la raison » sur la ligne)')
    if not trouves:
        ctx.bilan.reussi('Aucun secret en dur repéré (contrôle intégré)')
    if not re.search(r'(?m)^\.env\s*$', ctx.texte(ctx.racine / '.gitignore') or ''):
        ctx.bilan.erreur('.gitignore doit exclure « .env »')
    analyse_gitleaks(ctx)


# ================================================================ 7. réseau sortant
RE_ADRESSE = re.compile(r'(?i)\b(?:https?|wss?|ftp)://([a-z0-9][a-z0-9.-]*)')
RE_ADRESSE_RELATIVE = re.compile(r'''(?i)(?:\b(?:src|href|action|data|poster)\s*=\s*["']|\burl\(\s*["']?|@import\s+["']|["'`])//([a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)*\.[a-z]{2,})''')
RE_ADRESSE_CONSTRUITE = re.compile(r'''(?i)\b(?:https?|wss?|ftp)://(?:["'`]\s*(?:\+|%|\.\s*(?:concat|format)\b)|\$\{|\{|%[sd(])''')
RE_API_RESEAU = re.compile(r'\b(?:fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon|importScripts)\b'
                           r'|\b(?:requests|httpx|aiohttp|urllib3?|smtplib|ftplib|paramiko|socket|telnetlib)\.\w'
                           r'|\bhttp\.client\b|\bInvoke-(?:WebRequest|RestMethod)\b|\b(?:curl|wget)\s')
COMMENTAIRE_DIESE = re.compile(r'\s*#(?!!)')
COMMENTAIRE_BARRES = re.compile(r'\s*(?://|/\*|\*(?:\s|/|$)|<!--)')
EXT_COMMENTAIRE_DIESE = {'.py', '.pyw', '.sh', '.bash', '.ps1', '.yml', '.yaml', '.toml', '.cfg', '.ini', '.conf', '.rb', '.pl', ''}
EXT_COMMENTAIRE_BARRES = EXT_WEB | {'.css', '.php', '.phtml', '.java', '.cs', '.go', '.c', '.cpp', '.h', '.rs', '.kt', '.swift'}
EXT_SANS_ADRESSES = {'.md', '.txt', '.rst', '.csv', '.tsv', '.sha256'}        # documentation et données : pas du code
NOMS_SANS_ADRESSES = {'license', 'licence', 'notice', 'changelog', 'package-lock.json', 'yarn.lock', 'pnpm-lock.yaml', 'poetry.lock',
                      'uv.lock', 'pipfile.lock'}
# Espaces de noms XML et SVG : des identifiants, pas des appels réseau.
HOTES_TOLERES = {'localhost', '127.0.0.1', '::1', '0.0.0.0', 'www.w3.org', 'schemas.openxmlformats.org', 'schemas.microsoft.com',  # noqa: S104
                 'purl.org', 'ns.adobe.com', 'xmlns.com', 'www.inkscape.org', 'sodipodi.sourceforge.net', 'json-schema.org',
                 'example.com', 'example.org', 'example.net'}
DOMAINES_RESERVES = ('.invalid', '.example', '.test', '.localhost')             # jamais joignables, par construction


def hote_tolere(hote: str) -> bool:
    return hote in HOTES_TOLERES or hote.endswith(DOMAINES_RESERVES) or re.fullmatch(r'127(?:\.\d{1,3}){3}', hote) is not None


def hotes_autorises(ctx: Contexte) -> set[str]:
    """Hôtes déclarés dans reseau-autorise.txt ; un hôte sans raison écrite est refusé."""
    if ctx._hotes is None:
        ctx._hotes = set()
        for ligne in (ctx.texte(ctx.racine / 'reseau-autorise.txt') or '').splitlines():
            mots = ligne.split('#', 1)[0].split()
            if not mots:
                continue
            hote = re.sub(r'(?i)^[a-z]+://', '', mots[0]).split('/')[0].lower()
            if '*' in hote or ('.' not in hote and hote != 'localhost'):
                ctx.bilan.erreur(f'reseau-autorise.txt : « {mots[0]} » n\'est pas un nom d\'hôte complet (pas de joker, pas de domaine entier)')
                continue
            ctx._hotes.add(hote)
            if len(mots) < 2:
                ctx.bilan.erreur(f'reseau-autorise.txt : l\'hôte « {mots[0]} » est déclaré sans raison (écrire la raison après le nom)')
    return ctx._hotes


def fichiers_avec_adresses(ctx: Contexte) -> list[Chemin]:
    """Tout fichier texte du projet où une adresse est du code : tout, sauf la documentation, les données et les fichiers de verrouillage."""
    return [p for p in ctx.fichiers() if p.suffix.lower() not in EXT_SANS_ADRESSES and p.name.lower() not in NOMS_SANS_ADRESSES
            and p.name != 'reseau-autorise.txt']


def est_commentaire(p: Chemin, ligne: str) -> bool:
    suffixe = p.suffix.lower()
    return bool((suffixe in EXT_COMMENTAIRE_DIESE and COMMENTAIRE_DIESE.match(ligne))
                or (suffixe in EXT_COMMENTAIRE_BARRES and COMMENTAIRE_BARRES.match(ligne)))


def seulement_un_lien(ligne: str, hote: str) -> bool:
    """Vrai si l'hôte n'apparaît dans la ligne que comme lien cliquable (<a href>)."""
    liens = len(re.findall(r'(?i)<a\b[^>]*\bhref\s*=\s*["\'](?:https?:)?//' + re.escape(hote), ligne))
    return liens > 0 and liens == ligne.lower().count('//' + hote)


@dataclasses.dataclass
class Adresses:
    """Ce que la lecture du code a relevé : hôtes non déclarés, liens, lignes longues, adresses construites, fichiers qui appellent le réseau."""
    hors: dict[str, set[str]] = dataclasses.field(default_factory=dict)
    liens: dict[str, set[str]] = dataclasses.field(default_factory=dict)
    longues: dict[str, set[str]] = dataclasses.field(default_factory=dict)
    construites: list[str] = dataclasses.field(default_factory=list)
    appels: list[str] = dataclasses.field(default_factory=list)


def relever_ligne(ctx: Contexte, p: Chemin, numero: int, ligne: str, autorises: set[str], releve: Adresses) -> None:
    longue = len(ligne) > LIGNE_MINIFIEE
    if not longue and RE_ADRESSE_CONSTRUITE.search(ligne) and not exemptee(ctx, p, numero, ligne, 'nosec'):
        releve.construites.append(f'{ctx.rel(p)}:{numero}')
    for hote in {h.lower().rstrip('.-') for h in RE_ADRESSE.findall(ligne) + RE_ADRESSE_RELATIVE.findall(ligne)}:
        if hote and not hote_tolere(hote) and hote not in autorises:
            cible = releve.longues if longue else releve.liens if seulement_un_lien(ligne, hote) else releve.hors
            cible.setdefault(hote, set()).add(ctx.rel(p))


def relever_adresses(ctx: Contexte, autorises: set[str]) -> Adresses:
    releve = Adresses()
    for p in fichiers_avec_adresses(ctx):
        texte = ctx.texte(p) or ''
        if RE_API_RESEAU.search(texte):
            releve.appels.append(ctx.rel(p))
        for numero, ligne in enumerate(texte.splitlines(), 1) if '//' in texte else ():
            if '//' in ligne and not est_commentaire(p, ligne):
                relever_ligne(ctx, p, numero, ligne, autorises, releve)
    return releve


def controle_reseau(ctx: Contexte) -> None:
    """Toute adresse écrite dans le code doit être déclarée : qu'elle soit dans l'appel, dans une constante ou dans un réglage."""
    autorises = hotes_autorises(ctx)
    releve = relever_adresses(ctx, autorises)
    for hote, sources in sorted(releve.hors.items()):
        rappel = ' — règle absolue : aucun appel à l\'API Anthropic' if 'anthropic' in hote else ''
        ctx.bilan.erreur(f'Adresse non déclarée « {hote} » dans {", ".join(sorted(sources)[:3])}{rappel}. '
                         'Soit on la supprime (bibliothèque embarquée), soit on l\'ajoute à reseau-autorise.txt avec sa raison')
    for ou in releve.construites[:8]:
        ctx.bilan.erreur(f'Adresse construite à l\'exécution — {ou} : le contrôle ne peut pas vérifier la destination. Écrire l\'adresse '
                         'complète et la déclarer dans reseau-autorise.txt, ou justifier par « nosec : la raison » sur la ligne')
    if releve.liens:
        ctx.bilan.alerte('Lien cliquable vers l\'extérieur non déclaré : ' + ', '.join(sorted(releve.liens)[:8])
                         + '. Un lien n\'envoie rien tout seul, mais il doit figurer dans reseau-autorise.txt avec sa raison')
    for hote, sources in sorted(releve.longues.items())[:12]:
        ctx.bilan.alerte(f'Adresse « {hote} » dans une ligne très longue de {", ".join(sorted(sources)[:2])} : si c\'est une bibliothèque '
                         'embarquée, la déclarer dans docs/composants.md ; sinon, déclarer l\'adresse ou la retirer')
    if not releve.hors and not releve.construites:
        declares = f' ({len(autorises)} hôte(s) déclaré(s))' if autorises else ''
        ctx.bilan.reussi('Aucune adresse hors liste déclarée repérée dans le code' + declares)
    if releve.appels:
        suite = ('la balise de sécurité de la page (CSP) fait bloquer le reste par le navigateur' if ctx.format == 'A'
                 else 'demander à la DSI de limiter les sorties du serveur aux hôtes de reseau-autorise.txt')
        ctx.bilan.non_teste(f'Le code sait appeler le réseau ({", ".join(releve.appels[:4])}) : le contrôle ne voit que les adresses '
                            f'écrites en clair, pas celles calculées ou saisies ; {suite}')
    ctx.bilan.non_teste('Le contrôle réseau lit le code ; le test navigateur (test_prise_en_main.py, ou Playwright) vérifie l\'exécution réelle')


RE_CSP = re.compile(r'(?is)<meta\b[^>]*http-equiv\s*=\s*["\']Content-Security-Policy["\'][^>]*\bcontent\s*=\s*"([^"]*)"')
SOURCES_CSP_LOCALES = {"'self'", "'none'", "'unsafe-inline'", "'unsafe-eval'", "'wasm-unsafe-eval'", 'data:', 'blob:'}


def csp_conseillee(autorises: set[str]) -> str:
    hotes = ' '.join('https://' + h for h in sorted(autorises))
    return ('<meta http-equiv="Content-Security-Policy" content="default-src \'self\' \'unsafe-inline\' data: blob:'
            + (' ' + hotes if hotes else '') + '; connect-src ' + (hotes or "'none'") + '; form-action \'self\'; base-uri \'self\'">')


def sources_csp_refusees(directives: dict[str, list[str]], autorises: set[str]) -> list[tuple[str, str]]:
    """Sources d'une balise CSP qui ouvrent plus que la liste déclarée : (directive, source)."""
    refusees = []
    for nom, sources in directives.items():
        for source in sources if nom.endswith('-src') or nom in ('form-action', 'base-uri') else []:
            if source.lower() in SOURCES_CSP_LOCALES or source.startswith(("'sha", "'nonce-")):
                continue
            hote = re.sub(r'(?i)^[a-z]+://', '', source).split('/')[0].split(':')[0].lower()
            if '*' in source or source.endswith(':') or not (hote in autorises or hote_tolere(hote)):
                refusees.append((nom, source))
    return refusees


def controle_csp(ctx: Contexte) -> None:
    """Format A : chaque page porte une balise qui fait bloquer par le navigateur tout appel hors de la liste déclarée.

    C'est la seule vérification qui porte sur l'exécution réelle : elle tient même si une adresse a échappé à la lecture du code.
    Sans « 'unsafe-eval' », elle fait aussi refuser eval() par le navigateur, même déguisé.
    """
    pages = ctx.fichiers_code({'.html', '.htm'}) if ctx.format == 'A' else []
    autorises = hotes_autorises(ctx)
    sans, fautes = [], 0
    for p in pages:
        balise = RE_CSP.search(ctx.texte(p) or '')
        if not balise:
            sans.append(ctx.rel(p))
            continue
        directives = {mots[0].lower(): mots[1:] for mots in (d.split() for d in balise.group(1).split(';')) if mots}
        if 'default-src' not in directives:
            fautes += 1
            ctx.bilan.erreur(f'Balise de sécurité (CSP) incomplète — {ctx.rel(p)} : il manque « default-src »')
        for nom, source in sources_csp_refusees(directives, autorises):
            fautes += 1
            ctx.bilan.erreur(f'Balise de sécurité (CSP) trop large — {ctx.rel(p)} : « {source} » dans {nom} '
                             'n\'est pas un hôte déclaré dans reseau-autorise.txt')
        manquantes = [nom for nom in ('form-action', 'base-uri') if nom not in directives]
        if manquantes:
            ajout = ' ; '.join(nom + " 'self'" for nom in manquantes)
            ctx.bilan.alerte(f'Balise de sécurité (CSP) — {ctx.rel(p)} : ajouter « {ajout} » ; '
                             'sans cela, un formulaire ou une balise <base> peut encore envoyer vers une adresse non déclarée')
        if "'unsafe-eval'" in balise.group(1):
            ctx.bilan.alerte(f'Balise de sécurité (CSP) — {ctx.rel(p)} : « \'unsafe-eval\' » autorise eval() dans la page ; '
                             'à retirer sauf si une bibliothèque déclarée en a besoin')
    if sans:
        (ctx.bilan.alerte if ctx.brouillon else ctx.bilan.erreur)(
            f'Balise de sécurité (CSP) absente — {", ".join(sans[:4])} : sans elle, rien n\'empêche la page d\'appeler une adresse '
            f'non déclarée. Ajouter dans <head> : {csp_conseillee(autorises)}')
    elif pages and not fautes:
        ctx.bilan.reussi(f'Balise de sécurité (CSP) présente : le navigateur bloque tout appel hors liste déclarée ({len(pages)} page(s))')


# ================================================================ 8. dépendances figées
def controle_requirements(ctx: Contexte) -> list[Chemin]:
    fichiers = [p for p in ctx.fichiers(extensions={'.txt'}) if re.fullmatch(r'requirements[\w.-]*\.txt', p.name)]
    for p in fichiers:
        lignes = [ligne.split('#', 1)[0].strip() for ligne in (ctx.texte(p) or '').splitlines()]
        paquets = [ligne for ligne in lignes if ligne and not ligne.startswith(('-', '--'))]
        libres = [ligne for ligne in paquets if '==' not in ligne and ' @ ' not in ligne]
        if libres:
            ctx.exiger(f'Dépendances non figées — {ctx.rel(p)} : {", ".join(libres[:5])} (écrire paquet==version)')
        elif paquets:
            ctx.bilan.reussi(f'{ctx.rel(p)} : {len(paquets)} dépendance(s), toutes figées')
        if paquets and '--hash=' not in (ctx.texte(p) or ''):
            ctx.bilan.alerte(f'{ctx.rel(p)} : pas d\'empreintes (--hash) ; les ajouter protège contre un paquet remplacé')
    return fichiers


def controle_package_json(ctx: Contexte) -> list[Chemin]:
    verrous = []
    for p in ctx.fichiers(extensions={'.json'}):
        if p.name != 'package.json':
            continue
        try:
            contenu = json.loads(ctx.texte(p) or '{}')
        except json.JSONDecodeError:
            ctx.bilan.erreur(f'{ctx.rel(p)} : fichier JSON illisible')
            continue
        verrou = p.with_name('package-lock.json')
        if (contenu.get('dependencies') or contenu.get('devDependencies')) and not verrou.exists():
            ctx.exiger(f'Dépendances non figées — {ctx.rel(p)} sans package-lock.json (lancer npm install puis livrer le verrou)')
        elif verrou.exists():
            verrous.append(verrou)
    return verrous


RE_FROM = re.compile(r'(?im)^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)')


def controle_dockerfiles(ctx: Contexte) -> None:
    for p in sorted(ctx.racine.rglob('Dockerfile')) + sorted(ctx.racine.rglob('*.Dockerfile')):
        if any(part in DOSSIERS_IGNORES for part in p.relative_to(ctx.racine).parts):
            continue
        texte = ctx.texte(p) or ''
        fautes = []
        etapes = {nom.lower() for nom in re.findall(r'(?im)^\s*FROM\s+\S+\s+AS\s+(\S+)', texte)} | {'scratch'}
        for image in RE_FROM.findall(texte):
            precise = '@sha256:' in image or (':' in image.split('/')[-1] and not image.endswith(':latest'))
            if image.lower() not in etapes and not precise:
                fautes.append(f'image de base « {image} » sans version précise')
        if re.search(r'(?im)^\s*ADD\s+https?://', texte):
            fautes.append('ADD depuis une adresse Internet (télécharger, vérifier l\'empreinte, puis COPY)')
        if re.search(r'(?m)^\s*(?:ENV|ARG)\s+(?:\w+_)?(?:PASSWORD|PASSWD|SECRET|TOKEN|API_?KEY|KEY)(?:_\w+)?[= ]\s*[^\s$]', texte):
            fautes.append('secret écrit dans le Dockerfile')
        for faute in fautes:
            ctx.bilan.erreur(f'Dockerfile — {ctx.rel(p)} : {faute}')
        utilisateurs = re.findall(r'(?im)^\s*USER\s+(\S+)', texte)
        if (not utilisateurs or utilisateurs[-1] in ('root', '0')) and not ctx.derogation_notee('non root', 'user'):
            ctx.bilan.alerte(f'Dockerfile — {ctx.rel(p)} : l\'application tourne en root (ajouter USER, ou noter l\'exception)')
        if not fautes:
            ctx.bilan.reussi(f'{ctx.rel(p)} : image de base figée, aucun secret')


def controle_dependances(ctx: Contexte) -> tuple[list[Chemin], list[Chemin]]:
    requirements = controle_requirements(ctx)
    verrous = controle_package_json(ctx)
    controle_dockerfiles(ctx)
    return requirements, verrous


# ================================================================ 9. analyses avec les outils installés
PANNE_RESEAU = re.compile(r'(?i)ENOTFOUND|ECONNREFUSED|EAI_AGAIN|ETIMEDOUT|ConnectionError|Max retries|Name or service not known|'
                          r'Temporary failure|network|proxy')


def analyse_ruff(ctx: Contexte) -> None:
    if not shutil.which('ruff'):
        ctx.outil_absent('ruff', 'analyse du code Python (noms inconnus, imports inutiles, pièges courants)')
        return
    cibles = [d for d in [*emplacements_code(ctx), 'tests', 'deploy'] if (ctx.racine / d).exists()]
    base = ['ruff', 'check', '--no-cache', '--output-format', 'concise', '--exclude', 'build', *cibles]
    code, sortie = lancer([*base, '--select', 'E9,F'], ctx.racine, 120)
    if code == 0:
        ctx.bilan.reussi('ruff : aucune erreur (noms inconnus, imports inutiles, syntaxe)')
    elif code == 1:
        ctx.bilan.erreur(f'ruff — erreurs à corriger : {fin_de_sortie(sortie, 10)}')
    else:
        ctx.bilan.alerte(f'ruff n\'a pas pu tourner : {fin_de_sortie(sortie, 2, 200)}')
    code, sortie = lancer([*base, '--select', 'B,C901,SIM', '--exit-zero', '--statistics'], ctx.racine, 120)
    conseils = [ligne.strip() for ligne in sortie.splitlines() if re.match(r'^\s*\d+\s+[A-Z]+\d+', ligne)]
    if code == 0 and conseils:
        ctx.bilan.alerte('ruff — conseils de relecture (pièges, complexité, simplifications) : ' + ' ; '.join(conseils[:6]))


def analyse_bandit(ctx: Contexte) -> None:
    cibles = [d for d in emplacements_code(ctx) if (ctx.racine / d).is_dir() or d.endswith('.py')]
    cibles = [d for d in cibles if (ctx.racine / d).exists()]
    if not cibles:
        return
    if not shutil.which('bandit'):
        ctx.outil_absent('bandit', 'analyse de sécurité du code Python')
        return
    code, sortie = lancer(['bandit', '-q', '-r', *cibles, '-ll'], ctx.racine, 180)
    if code == 0:
        ctx.bilan.reussi('bandit : aucun défaut de sécurité de gravité moyenne ou haute')
    elif code == 1:
        issues = [ligne.strip() for ligne in sortie.splitlines() if ligne.strip().startswith(('>> Issue', 'Location'))]
        ctx.bilan.erreur('bandit — défauts de sécurité : ' + ' ⏎ '.join(issues[:8]))
    else:
        ctx.bilan.alerte(f'bandit n\'a pas pu tourner : {fin_de_sortie(sortie, 2, 200)}')


def analyse_pip_audit(ctx: Contexte, requirements: list[Chemin]) -> None:
    if not requirements:
        return
    if not shutil.which('pip-audit'):
        ctx.outil_absent('pip-audit', 'recherche de failles connues dans les dépendances Python')
        return
    for p in requirements:
        code, sortie = lancer(['pip-audit', '-r', str(p), '--no-deps', '--disable-pip', '--progress-spinner', 'off'], ctx.racine, 240)
        if code == 0:
            ctx.bilan.reussi(f'pip-audit : aucune faille connue dans {ctx.rel(p)}')
        elif code is not None and re.search(r'(?i)found \d+ known vulnerabilit', sortie):
            utile = '\n'.join(ligne for ligne in sortie.splitlines() if not ligne.startswith('WARNING'))
            ctx.bilan.erreur(f'pip-audit — failles connues dans {ctx.rel(p)} : {fin_de_sortie(utile, 6)}')
        else:
            ctx.bilan.non_teste(f'pip-audit n\'a pas pu interroger la base des failles pour {ctx.rel(p)} ({fin_de_sortie(sortie, 1, 160)})')


def analyse_npm_audit(ctx: Contexte, verrous: list[Chemin]) -> None:
    if not verrous:
        return
    if not shutil.which('npm'):
        ctx.outil_absent('npm', 'recherche de failles connues dans les dépendances JavaScript')
        return
    for verrou in verrous:
        code, sortie = lancer(['npm', 'audit', '--omit=dev', '--audit-level=high'], verrou.parent, 240)
        if code == 0:
            ctx.bilan.reussi(f'npm audit : aucune faille haute ou critique ({ctx.rel(verrou)})')
        elif code is not None and 'vulnerabilit' in sortie.lower() and not PANNE_RESEAU.search(sortie):
            ctx.bilan.erreur(f'npm audit — failles hautes ou critiques ({ctx.rel(verrou)}) : {fin_de_sortie(sortie, 5)}')
        else:
            ctx.bilan.non_teste(f'npm audit n\'a pas pu interroger la base des failles ({ctx.rel(verrou)})')


def analyse_trivy(ctx: Contexte) -> None:
    if ctx.format != 'B' or not ctx.images:
        return
    if not ctx.analyser_images:
        ctx.bilan.non_teste('Images non analysées (lancer avec --analyser-images sur une machine qui a trivy et l\'accès au registre)')
        return
    if not shutil.which('trivy'):
        ctx.outil_absent('trivy', 'recherche de failles dans les images')
        return
    for image in ctx.images:
        code, sortie = lancer(['trivy', 'image', '--quiet', '--severity', 'HIGH,CRITICAL', '--exit-code', '1', image], ctx.racine, 900)
        if code == 0:
            ctx.bilan.reussi(f'trivy : aucune faille haute ou critique dans {image}')
        elif code == 1:
            ctx.bilan.erreur(f'trivy — failles hautes ou critiques dans {image} : {fin_de_sortie(sortie, 6)}')
        else:
            ctx.bilan.non_teste(f'trivy n\'a pas pu analyser {image} ({fin_de_sortie(sortie, 1, 160)})')


def controle_analyses(ctx: Contexte, requirements: list[Chemin], verrous: list[Chemin]) -> None:
    if ctx.fichiers(extensions=EXT_PYTHON):
        analyse_ruff(ctx)
        analyse_bandit(ctx)
    analyse_pip_audit(ctx, requirements)
    analyse_npm_audit(ctx, verrous)
    analyse_trivy(ctx)


# ================================================================ 10. compose, vhost, restauration (format B)
RE_SECRET_COMPOSE = re.compile(r'^\s+(?:-\s*)?["\']?([A-Za-z0-9_]*(?:PASSWORD|PASSWD|MOT_DE_PASSE|SECRET|TOKEN|KEY)[A-Za-z0-9_]*)'
                               r'["\']?\s*[:=]\s*["\']?([^\s"\'#]+)')
DURCISSEMENTS = (('read_only', r'(?m)^\s+read_only:\s*true'), ('cap_drop', r'(?m)^\s+cap_drop:'),
                 ('no-new-privileges', r'no-new-privileges'))


def blocs_services(lignes: list[str]) -> dict[str, list[str]]:
    """Découpe le compose en services, quelle que soit la largeur de l'indentation."""
    services: dict[str, list[str]] = {}
    dans, courant, retrait = False, None, None
    for ligne in lignes:
        if re.match(r'^services:\s*(#.*)?$', ligne):
            dans = True
            continue
        if not dans or not ligne.strip() or ligne.lstrip().startswith('#'):
            continue
        if not ligne.startswith(' '):
            dans = False
            continue
        espaces = len(ligne) - len(ligne.lstrip(' '))
        retrait = espaces if retrait is None else retrait
        m = re.match(r'^\s+([A-Za-z0-9_.-]+):\s*(#.*)?$', ligne)
        if espaces == retrait and m:
            courant = m.group(1)
            services[courant] = []
        elif courant is not None:
            services[courant].append(ligne)
    return services


def ports_ouverts(bloc: list[str]) -> list[str]:
    ouverts, dans_ports = [], False
    for ligne in bloc:
        if re.match(r'^\s+ports:\s*(#.*)?$', ligne):
            dans_ports = True
            continue
        if not dans_ports:
            continue
        m = re.match(r'^\s+-\s*["\']?([^"\'\s#]+)["\']?\s*(#.*)?$', ligne)
        if m and not m.group(1).startswith('127.0.0.1:'):
            ouverts.append(m.group(1))
        elif not m and ligne.strip() and not ligne.strip().startswith('#'):
            dans_ports = False
    return ouverts


# Réglages qui donnent au conteneur la main sur le serveur : toujours refusés.
INTERDITS_COMPOSE = (
    (r'(?m)^\s+privileged:\s*["\']?true', '« privileged » interdit'),
    (r'(?m)^\s+(?:network_mode|pid|ipc|userns_mode):\s*["\']?host', '« network_mode », « pid », « ipc » ou « userns_mode » à « host » interdits'),
    (r'docker\.sock|podman\.sock', 'accès à la socket du moteur de conteneurs interdit (il donne la main sur tout le serveur)'),
    (r'(?m)^\s+-\s*["\']?(?:/|/etc|/root|/home|/var|/usr|/boot|/proc|/sys|/dev)/?:', 'montage d\'un dossier système du serveur interdit'),
    (r'(?m)^\s+cap_add:', '« cap_add » interdit sans exception validée (capacités système ajoutées)'),
    (r'(?m)^\s+devices:', '« devices » interdit (accès direct au matériel du serveur)'),
    (r'(?i)(?:seccomp|apparmor)[:=]unconfined', 'protections du noyau désactivées (seccomp ou apparmor « unconfined »)'),
    (r'(?m)^\s+user:\s*["\']?(?:root|0)(?::\S*)?["\']?\s*(?:#.*)?$', '« user: root » interdit : choisir un utilisateur non root'),
)


def fautes_service(ctx: Contexte, nom: str, bloc: list[str]) -> list[str]:
    """Écarts bloquants d'un service du compose."""
    texte = '\n'.join(bloc)
    fautes = []
    image = re.search(r'(?m)^\s+image:\s*["\']?([^\s"\'#]+)', texte)
    if image:
        reference = image.group(1)
        ctx.images.append(reference)
        if '@sha256:' not in reference and (':' not in reference.split('/')[-1] or reference.endswith(':latest')):
            fautes.append(f'{nom} : image « {reference} » sans version précise (ni « latest », ni absence de version)')
    elif not re.search(r'(?m)^\s+build:', texte):
        fautes.append(f'{nom} : ni image ni build')
    if not re.search(r'(?m)^\s+restart:\s*["\']?always["\']?\s*(#.*)?$', texte):
        fautes.append(f'{nom} : « restart: always » manquant (seule valeur relancée après un redémarrage de la VM)')
    for motif, faute in INTERDITS_COMPOSE:
        if re.search(motif, texte):
            fautes.append(f'{nom} : {faute}')
    fautes += [f'{nom} : port « {port} » publié sur toutes les interfaces (écrire 127.0.0.1:port:port)' for port in ports_ouverts(bloc)]
    for ligne in bloc:
        m = RE_SECRET_COMPOSE.match(ligne)
        if m and not m.group(2).startswith(('${', '$(', '{{')) and not FACTICE.search(m.group(2)):
            fautes.append(f'{nom} : « {m.group(1)} » écrit en clair dans le compose (le mettre dans .env)')
    return fautes


def conseils_service(ctx: Contexte, nom: str, bloc: list[str]) -> None:
    """Durcissements attendus par défaut : absents, ils demandent une exception notée."""
    texte = '\n'.join(bloc)
    if not re.search(r'(?m)^\s+healthcheck:', texte):
        ctx.bilan.alerte(f'{nom} : pas de healthcheck')
    if not re.search(r'(?m)^\s+(mem_limit|mem_reservation):|resources:', texte):
        ctx.bilan.alerte(f'{nom} : pas de limite mémoire')
    for mot, motif in DURCISSEMENTS:
        if not re.search(motif, texte) and not ctx.derogation_notee(mot):
            ctx.bilan.alerte(f'{nom} : « {mot} » absent et aucune exception notée dans docs/derogations.md')
    if not re.search(r'(?m)^\s+user:', texte) and not ctx.derogation_notee('non root', 'user'):
        ctx.bilan.alerte(f'{nom} : pas d\'utilisateur non root et aucune exception notée')


def controle_compose(ctx: Contexte) -> None:
    noms = ('compose.yaml', 'compose.yml', 'docker-compose.yml', 'docker-compose.yaml')
    compose = next((ctx.racine / 'deploy' / n for n in noms if (ctx.racine / 'deploy' / n).exists()), None)
    if compose is None:
        ctx.bilan.erreur('Format B : deploy/compose.yaml absent')
        return
    lignes = (ctx.texte(compose) or '').splitlines()
    services = blocs_services(lignes)
    if not services:
        ctx.bilan.erreur('deploy/compose.yaml : aucun service reconnu')
        return
    fautes = [faute for nom, bloc in services.items() for faute in fautes_service(ctx, nom, bloc)]
    for nom, bloc in services.items():
        conseils_service(ctx, nom, bloc)
    if re.search(r'env_file|\$\{', '\n'.join(lignes)) and not (ctx.racine / 'deploy' / '.env.exemple').exists():
        fautes.append('le compose utilise un fichier d\'environnement mais deploy/.env.exemple est absent')
    for faute in fautes:
        ctx.bilan.erreur('Compose — ' + faute)
    if not fautes:
        ctx.bilan.reussi(f'Compose conforme au socle ({len(services)} service(s))')


def controle_vhost(ctx: Contexte) -> None:
    vhosts = sorted((ctx.racine / 'deploy').glob('*.conf'))
    if not vhosts:
        ctx.bilan.erreur('Format B : aucun vhost nginx (deploy/<nom>.conf)')
    for vhost in vhosts:
        texte = ctx.texte(vhost) or ''
        if not re.search(r'proxy_pass\s+http://127\.0\.0\.1:\d+', texte):
            ctx.bilan.erreur(f'{vhost.name} : proxy_pass doit viser http://127.0.0.1:<port>')
        if not re.search(r'(?m)^\s*deny\s+all\s*;', texte) and not ctx.derogation_notee('ouverture externe', 'accès externe'):
            ctx.bilan.erreur(f'{vhost.name} : pas de « deny all » (réseau interne). Une ouverture externe est une décision écrite : '
                             'noter « ouverture externe » dans docs/derogations.md et lire references/ouverture-externe.md')
        for entete in ('X-Content-Type-Options', 'Strict-Transport-Security', 'Content-Security-Policy'):
            if entete not in texte:
                ctx.bilan.alerte(f'{vhost.name} : en-tête {entete} absent')
        if 'client_max_body_size' not in texte:
            ctx.bilan.alerte(f'{vhost.name} : taille maximale des dépôts (client_max_body_size) non fixée')


def controle_restauration(ctx: Contexte) -> None:
    valeur = champ_fiche(ctx.texte(ctx.racine / 'docs' / 'fiche-dsi.md') or '', 'Dernier essai de restauration')
    date = lire_date(valeur or '')
    if date is None:
        ctx.bilan.alerte('Sauvegarde : aucun essai de restauration daté dans docs/fiche-dsi.md — à faire sur le serveur de test '
                         'avant la mise en production (une sauvegarde jamais restaurée n\'est pas une sauvegarde)')
    elif date < ctx.aujourdhui - datetime.timedelta(days=365):
        ctx.bilan.alerte(f'Sauvegarde : dernier essai de restauration il y a plus d\'un an ({date.isoformat()}) — à refaire')
    else:
        ctx.bilan.reussi(f'Sauvegarde : restauration essayée le {date.isoformat()}')


def controle_integration(ctx: Contexte) -> None:
    controle_compose(ctx)
    controle_vhost(ctx)
    controle_restauration(ctx)


# ================================================================ 11. composants
def etat_composant(ctx: Contexte, cases: list[str]) -> tuple[str | None, str | None]:
    """(faute bloquante, alerte) pour une ligne de docs/composants.md."""
    nom, fin = cases[0], cases[3]
    if not fin:
        return f'{nom} : date de fin de support non renseignée', None
    date = lire_date(fin)
    if date is None:
        if RE_PLUS_MAINTENU.search(fin):
            return f'{nom} : support terminé (« {fin} »)', None
        sans_date = 'sans date' in fin.lower() or 'maintenu' in fin.lower()
        if sans_date and len(cases) >= 5 and cases[4]:
            return None, None
        return (f'{nom} : « {fin} » sans source indiquée' if sans_date
                else f'{nom} : date « {fin} » illisible (écrire AAAA-MM ou AAAA-MM-JJ)'), None
    if date < ctx.aujourdhui:
        return f'{nom} : support terminé depuis le {date.isoformat()}', None
    if date < ctx.aujourdhui + datetime.timedelta(days=183):
        return None, f'{nom} (fin de support {date.isoformat()})'
    return None, None


def controle_composants(ctx: Contexte) -> None:
    texte = ctx.texte(ctx.racine / 'docs' / 'composants.md') or ''
    lignes = [cases for cases in lignes_tableau(texte) if len(cases) >= 4]
    if not lignes:
        ctx.exiger('docs/composants.md : aucun composant listé (bibliothèques embarquées comprises, avec leur version)')
        return
    renseignees = [cases for cases in lignes if not RE_MARQUEUR.search(' '.join(cases))]
    if not renseignees:
        ctx.bilan.alerte('docs/composants.md : composants pas encore renseignés')
        return
    etats = [etat_composant(ctx, cases) for cases in renseignees]
    fautes = [faute for faute, _ in etats if faute]
    for faute in fautes:
        ctx.bilan.erreur('Composant — ' + faute)
    for _, alerte in etats:
        if alerte:
            ctx.bilan.alerte('Composant bientôt sans support (moins de 6 mois) — ' + alerte)
    for image in ctx.images:
        nom_image = re.sub(r'[:@].*$', '', image).split('/')[-1].lower()
        if nom_image and nom_image not in texte.lower():
            ctx.exiger(f'Composant — l\'image « {image} » du compose n\'est pas listée dans docs/composants.md')
    if not fautes:
        ctx.bilan.reussi(f'{len(lignes)} composant(s) listé(s), supports en cours')


# ================================================================ 12. exceptions, périmètre, décisions
def suivi_exceptions(ctx: Contexte) -> None:
    for cases in lignes_tableau(ctx.texte(ctx.racine / 'docs' / 'derogations.md') or ''):
        if len(cases) < 6 or not cases[0] or RE_MARQUEUR.search(' '.join(cases)):
            continue
        date = lire_date(cases[5])
        if date is None:
            ctx.bilan.alerte(f'Exception « {cases[0]} » : date de revue absente ou illisible')
        elif date < ctx.aujourdhui:
            ctx.bilan.alerte(f'Exception « {cases[0]} » : date de revue dépassée ({date.isoformat()}) — à revoir ou à fermer')
        else:
            ctx.bilan.alerte(f'Exception ouverte à signaler à la livraison : « {cases[0]} » (revue avant le {date.isoformat()})')


def suivi_perimetre_et_incidents(ctx: Contexte) -> None:
    for cases in lignes_tableau(ctx.texte(ctx.racine / 'docs' / 'perimetre.md') or ''):
        if len(cases) >= 3 and cases[1] and cases[2].lower().startswith('non'):
            ctx.bilan.alerte(f'Changement de périmètre pas encore dans la SPEC : « {cases[1]} » — à faire valider par la cellule')
    for cases in lignes_tableau(ctx.texte(ctx.racine / 'docs' / 'incidents.md') or ''):
        if len(cases) >= 2 and cases[-1].lower().startswith('ouvert'):
            ctx.bilan.alerte(f'Incident encore ouvert ({cases[0]}) : {cases[2] if len(cases) > 2 else "voir docs/incidents.md"}')


def suivi_decisions(ctx: Contexte) -> None:
    if ctx.niveau == NIVEAU_PARTAGE:
        return                                       # le journal des décisions est demandé à partir du niveau durable
    decisions = ctx.texte(ctx.racine / 'docs' / 'decisions.md')
    if decisions is None:
        ctx.bilan.alerte('docs/decisions.md absent : noter en trois lignes les choix techniques (format, bibliothèques) et leur raison')
    elif not [cases for cases in lignes_tableau(decisions) if cases and cases[0] and not RE_MARQUEUR.search(' '.join(cases))]:
        ctx.bilan.alerte('docs/decisions.md : aucune décision technique notée (au moins le choix du format et sa raison)')


def controle_suivi(ctx: Contexte) -> None:
    suivi_exceptions(ctx)
    suivi_perimetre_et_incidents(ctx)
    suivi_decisions(ctx)


# ================================================================ 13. partage et transmission
def signaler_partage(ctx: Contexte, cellule: str) -> None:
    """Outil réutilisable : la cellule opérationnelle est-elle au courant ? Alerte amicale, jamais bloquante."""
    if a_completer(cellule):
        ctx.bilan.alerte('Cet outil pourrait servir à d\'autres et la cellule opérationnelle n\'en est pas informée : '
                         'un outil caché dans une licence, c\'est un vélo électrique dans un garage. '
                         'Faites-le connaître à la cellule ou dans l\'intranet (la skill propose de rédiger le message).')
    elif cellule.lower().startswith('non'):
        ctx.bilan.reussi('Partage : potentiel de réutilisation déclaré, diffusion non souhaitée pour l\'instant (raison notée)')
    else:
        ctx.bilan.reussi(f'Partage : la cellule opérationnelle a été informée ({cellule})')


def controle_partage(ctx: Contexte) -> None:
    texte = ctx.texte(ctx.racine / 'docs' / 'partage.md')
    if texte is None:
        ctx.bilan.alerte('docs/partage.md absent : fiche de partage et de transmission à créer (voir references/partage-et-transmission.md)')
        return
    potentiel = (champ_fiche(texte, 'Potentiel de réutilisation') or '').lower()
    cellule = champ_fiche(texte, 'Cellule opérationnelle informée') or ''
    if a_completer(potentiel):
        return                                       # déjà signalé par le contrôle des champs à compléter
    if potentiel.startswith('non'):
        ctx.bilan.reussi('Partage : pas de potentiel de réutilisation déclaré')
    elif potentiel.startswith(('oui', 'peut')):
        signaler_partage(ctx, cellule)
    installation = (champ_fiche(texte, 'Demande d\'installation') or '').lower()
    if installation.startswith('oui') and ctx.niveau == NIVEAU_PARTAGE:
        ctx.bilan.alerte('Vous souhaitez une installation par la cellule : le niveau durable est nécessaire. '
                         'Rien n\'est perdu, la skill reprend ce qui existe et complète le dossier avec vous.')
    if champ_fiche(texte, 'Exercice de reprise') == '':
        ctx.bilan.alerte('Transmission : aucun exercice de reprise noté (le suppléant rejoue la mise à jour avec la seule documentation)')


# ================================================================ 15. données réelles de personnes
RE_NIR = re.compile(r'(?<![\dA-Za-z])([12])\s?(\d{2})\s?(0[1-9]|1[0-2]|[2-9]\d)\s?(\d{2}|2[AB])\s?(\d{3})\s?(\d{3})\s?(\d{2})(?![\dA-Za-z])')
RE_IBAN_FR = re.compile(r'(?<![0-9A-Za-z])FR\d{2}(?:\s?[0-9A-Z]{4}){5}\s?[0-9A-Z]{3}(?![0-9A-Za-z])')
IBAN_DOCUMENTAIRES = {'FR7630006000011234567890189', 'FR1420041010050500013M02606'}   # exemples publics des documentations bancaires
EXT_BUREAUTIQUE = {'.xlsx', '.xlsm', '.docx', '.pptx', '.odt', '.ods', '.odp'}     # des archives de fichiers XML : lisibles
EXT_DOCUMENTS_FERMES = {'.pdf', '.xls', '.doc', '.ppt', '.mdb', '.accdb'}            # non lisibles par ce contrôle
DOSSIERS_HORS_DONNEES = {'dist', 'node_modules', '.git', '__pycache__', '.venv', 'venv', '.pytest_cache', '.ruff_cache'}
FICHIER_FICTIFS = 'tests/donnees/exemples-fictifs.txt'


def nir_valide(m: re.Match) -> bool:
    departement = {'2A': '19', '2B': '18'}.get(m.group(4), m.group(4))
    corps = int(m.group(1) + m.group(2) + m.group(3) + departement + m.group(5) + m.group(6))
    return 97 - corps % 97 == int(m.group(7))


def iban_valide(texte: str) -> bool:
    compact = re.sub(r'\s', '', texte).upper()
    chiffres = ''.join(str(int(c, 36)) for c in compact[4:] + compact[:4])
    return compact not in IBAN_DOCUMENTAIRES and int(chiffres) % 97 == 1


def valeurs_a_cle_valide(ligne: str) -> list[tuple[str, str]]:
    valeurs = [('numéro de sécurité sociale', m.group(0)) for m in RE_NIR.finditer(ligne) if nir_valide(m)]
    return valeurs + [('IBAN', m.group(0)) for m in RE_IBAN_FR.finditer(ligne) if iban_valide(m.group(0))]


def fichiers_de_donnees(ctx: Contexte) -> tuple[list[Chemin], list[Chemin], list[str]]:
    """Fichiers où chercher des données de personnes : (textes, documents bureautiques, documents non lisibles).

    Tout le dossier de travail est regardé, y compris data/ qui ne part pas dans le paquet : une donnée réelle n'a rien
    à faire dans un dossier que lit l'IA qui fabrique.
    """
    textes, bureautiques, fermes = [], [], []
    for p in sorted(ctx.racine.rglob('*')):
        parties = p.relative_to(ctx.racine).parts
        if not p.is_file() or p.is_symlink() or DOSSIERS_HORS_DONNEES & set(parties) or ctx.rel(p) == FICHIER_FICTIFS:
            continue
        if p == ctx.racine / 'build' / 'fabriquer.py':
            continue
        suffixe = p.suffix.lower()
        if suffixe in EXT_BUREAUTIQUE and p.stat().st_size <= 40_000_000:
            bureautiques.append(p)
        elif suffixe in EXT_DOCUMENTS_FERMES:
            fermes.append(ctx.rel(p))
        elif p.stat().st_size <= TAILLE_MAX_TEXTE and ctx.est_texte(p):
            textes.append(p)
    return textes, bureautiques, fermes


def textes_bureautiques(p: Chemin) -> list[str]:
    """Texte des parties XML d'un classeur ou d'un document (xlsx, docx, odt…), balises retirées."""
    try:
        with zipfile.ZipFile(p) as archive:
            return [re.sub(r'<[^>]+>', ' ', archive.read(nom).decode('utf-8', errors='replace'))
                    for nom in archive.namelist() if nom.endswith('.xml') and archive.getinfo(nom).file_size <= 40_000_000]
    except (zipfile.BadZipFile, OSError, KeyError, RuntimeError):
        return []


def controle_donnees_personnes(ctx: Contexte) -> None:
    """Un numéro de sécurité sociale ou un IBAN dont la clé est juste est presque toujours réel : on arrête tout.

    Un outil qui a besoin d'exemples à clé juste (contrôle de RIB…) les déclare, un par ligne, dans
    tests/donnees/exemples-fictifs.txt : ils sont alors acceptés, et leur nombre figure au bilan.
    """
    declares = {re.sub(r'\s', '', ligne).upper() for ligne in (ctx.texte(ctx.racine / FICHIER_FICTIFS) or '').splitlines()
                if ligne.strip() and not ligne.lstrip().startswith('#')}
    textes, bureautiques, fermes = fichiers_de_donnees(ctx)
    trouvailles, acceptes = [], 0
    sources = [(ctx.rel(p), numero, ligne) for p in textes for numero, ligne in enumerate((ctx.texte(p) or '').splitlines(), 1)]
    sources += [(ctx.rel(p) + ' (document)', numero, partie) for p in bureautiques for numero, partie in enumerate(textes_bureautiques(p), 1)]
    for ou, numero, ligne in sources:
        for nature, valeur in valeurs_a_cle_valide(ligne):
            if re.sub(r'\s', '', valeur).upper() in declares:
                acceptes += 1
            else:
                trouvailles.append(f'{nature} à clé valide — {ou}, ligne {numero} ({valeur[:4]}…)')
    for trouvaille in trouvailles[:8]:
        ctx.bilan.erreur(f'Donnée de personne possible : {trouvaille}. Une clé juste signale presque toujours une donnée réelle : '
                         f'la retirer. Si c\'est un exemple inventé, changer un chiffre, ou le déclarer dans {FICHIER_FICTIFS}')
    if len(trouvailles) > 8:
        ctx.bilan.erreur(f'Données de personnes possibles : {len(trouvailles) - 8} autre(s) occurrence(s)')
    if acceptes:
        ctx.bilan.alerte(f'{acceptes} exemple(s) à clé valide déclaré(s) fictif(s) dans {FICHIER_FICTIFS} : à faire confirmer par le référent')
    if not trouvailles:
        ctx.bilan.reussi('Aucun numéro de sécurité sociale ni IBAN à clé valide repéré dans le dossier'
                         + (f' ({len(bureautiques)} classeur(s) ou document(s) lus)' if bureautiques else ''))
    if fermes:
        ctx.bilan.non_teste(f'{len(fermes)} document(s) que le contrôle ne sait pas lire ({", ".join(fermes[:5])}) : '
                            'vérifier à la main qu\'ils ne contiennent que des données inventées')


# ================================================================ 16. classe de l'outil (ce que coûte une panne)
def numero_classe(ctx: Contexte) -> int | None:
    m = re.match(r'\s*([123])\b', classe_outil(ctx))
    return int(m.group(1)) if m else None


def controle_classe(ctx: Contexte) -> None:
    """Classe 1 (essentiel) : dossier complet, mode dégradé écrit, restauration essayée dans l'année."""
    classe = numero_classe(ctx)
    if classe != 1:
        return
    if ctx.niveau == NIVEAU_PARTAGE:
        ctx.bilan.erreur('Classe 1 (outil essentiel) : le niveau durable est nécessaire — passer « Niveau : durable » dans le README '
                         '(creer_projet.py, ou remettre_a_niveau.py de la skill d\'entretien)')
        return
    mode = ctx.texte(ctx.racine / 'docs' / 'mode-degrade.md')
    if mode is None:
        ctx.exiger('Classe 1 : docs/mode-degrade.md absent — écrire ce que font les agents si l\'outil est arrêté une journée '
                   '(gabarit : creer_projet.py --classe 1)')
    if ctx.format == 'B':
        date = lire_date(champ_fiche(ctx.texte(ctx.racine / 'docs' / 'fiche-dsi.md') or '', 'Dernier essai de restauration') or '')
        if date is None or date < ctx.aujourdhui - datetime.timedelta(days=365):
            ctx.exiger('Classe 1 : un essai de restauration de moins d\'un an est exigé (docs/fiche-dsi.md)')
    if mode is not None:
        ctx.bilan.reussi('Classe 1 : mode dégradé écrit')


# ================================================================ 14. rôle d'éditeur
RE_LIT_FICHIERS = re.compile(r'FileReader|XLSX\.read|type=["\']file["\']|openpyxl\.load_workbook|\bpd\.read_|pandas\.read_|'
                             r'csv\.(?:reader|DictReader)|readAsArrayBuffer|showOpenFilePicker')
RE_IA = re.compile(r'(?i)\bollama\b|/api/(?:generate|chat)\b|llama[_-]cpp|from transformers|import transformers|\bopenai\b|mistralai|web-llm|@mlc-ai')
RE_PRODUCTION = re.compile(r'jsPDF|Packer\.to(?:Blob|Buffer)|XLSX\.write(?:File)?\(|from docx import|\bimport docx\b|reportlab|'
                           r'Workbook\(\)|window\.print\(|html2pdf|pdfmake')
RE_TRACE = re.compile(r'produitAvec|produit_avec|Produit avec')


def fichiers_qui_contiennent(ctx: Contexte, motif: re.Pattern) -> list[str]:
    """Fichiers du code de l'outil (hors briques communes, module de prise en main et bibliothèques embarquées) qui contiennent le motif."""
    trouves = []
    for p in ctx.fichiers_code(EXT_PYTHON | EXT_WEB):
        relatif = ctx.rel(p)
        if '/briques/' in f'/{relatif}' or p.name in MODULE_PRISE_EN_MAIN:
            continue
        if any(len(ligne) <= LIGNE_MINIFIEE and motif.search(ligne) for ligne in (ctx.texte(p) or '').splitlines()):
            trouves.append(relatif)
    return trouves


def controle_entrees(ctx: Contexte) -> None:
    lit_des_fichiers = fichiers_qui_contiennent(ctx, RE_LIT_FICHIERS)
    texte = ctx.texte(ctx.racine / 'docs' / 'entrees.md')
    lignes = [c for c in lignes_tableau(texte or '') if len(c) >= 4 and c[0] and not RE_MARQUEUR.search(' '.join(c))]
    if not lignes:
        if lit_des_fichiers:
            ctx.bilan.alerte(f'L\'outil lit des fichiers ({", ".join(lit_des_fichiers[:3])}) mais aucune entrée n\'est décrite dans '
                             'docs/entrees.md : décrire chaque format reçu, avec un exemple inventé')
        return
    manques = []
    for cases in lignes:
        exemple = cases[3].strip('` ')
        if not exemple or not (ctx.racine / exemple).exists():
            manques.append(f'« {cases[0]} » ({exemple or "exemple non indiqué"})')
    if manques:
        ctx.exiger('Contrat d\'entrée — fichier exemple absent pour : ' + ', '.join(manques) + ' (un exemple inventé dans tests/donnees/)')
    else:
        ctx.bilan.reussi(f'Contrat d\'entrée : {len(lignes)} format(s) décrit(s), chacun avec son exemple')


def controle_rustine(ctx: Contexte) -> None:
    texte = ctx.texte(ctx.racine / 'docs' / 'rustine.md')
    if texte is None:
        return
    revue = champ_fiche(texte, 'Revue avant le')
    date = lire_date(revue or '')
    signale = (champ_fiche(texte, 'Signalé le') or '').lower()
    if date and date < ctx.aujourdhui:
        ctx.bilan.alerte(f'Rustine à réexaminer (revue prévue le {date.isoformat()}) : le problème de fond est-il réglé ? '
                         'Si oui, l\'outil peut être retiré ; sinon, nouvelle date de revue')
    elif not a_completer(revue) and date is None:
        ctx.bilan.alerte('Fiche rustine : date de revue illisible (écrire JJ/MM/AAAA)')
    if signale.startswith('pas'):
        ctx.bilan.alerte('Le problème de fond n\'est pas encore signalé à qui peut le corriger : le signaler, c\'est préparer le jour '
                         'où cette rustine ne servira plus')
    probleme = champ_fiche(texte, 'Problème de fond')
    if not a_completer(probleme):
        ctx.bilan.reussi(f'Fiche rustine tenue (problème de fond : {probleme})')


def derniere_passe_ia(ctx: Contexte) -> tuple[int, datetime.date | None]:
    lignes = [c for c in lignes_tableau(ctx.texte(ctx.racine / 'tests' / 'ia' / 'questions.md') or '')
              if len(c) >= 4 and c[0] and not RE_MARQUEUR.search(' '.join(c))]
    dates = [d for d in (lire_date(c[3]) for c in lignes) if d]
    return len(lignes), (max(dates) if dates else None)


def controle_ia(ctx: Contexte) -> None:
    usages = fichiers_qui_contiennent(ctx, RE_IA)
    if not usages:
        return
    nombre, derniere = derniere_passe_ia(ctx)
    if not nombre:
        ctx.exiger(f'L\'outil utilise une IA ({", ".join(usages[:3])}) : écrire des questions-tests dans tests/ia/questions.md '
                   '(gabarit : creer_projet.py --ia), à rejouer à chaque changement de modèle')
    elif derniere is None or derniere < ctx.aujourdhui - datetime.timedelta(days=365):
        ctx.bilan.alerte('Questions-tests de la fonction d\'IA : dernier passage absent ou de plus d\'un an — à rejouer')
    else:
        ctx.bilan.reussi(f'Fonction d\'IA : {nombre} question(s)-test(s), rejouées le {derniere.isoformat()}')


def controle_tracabilite(ctx: Contexte) -> None:
    productions = fichiers_qui_contiennent(ctx, RE_PRODUCTION)
    if not productions:
        return
    if fichiers_qui_contiennent(ctx, RE_TRACE):
        ctx.bilan.reussi('Documents produits : mention de traçabilité « Produit avec … » présente')
    else:
        ctx.bilan.alerte(f'L\'outil produit des documents ({", ".join(productions[:3])}) sans la mention « Produit avec <outil> v<version> '
                         'le <date> à partir de … » : utiliser la brique traçabilité (creer_projet.py --briques)')


def controle_editeur(ctx: Contexte) -> None:
    controle_entrees(ctx)
    controle_rustine(ctx)
    controle_ia(ctx)
    controle_tracabilite(ctx)


# ================================================================ fiche DSI, paquet, bilan
def fiche_dsi(ctx: Contexte) -> None:
    fichier = ctx.racine / 'docs' / 'fiche-dsi.md'
    texte = ctx.texte(fichier)
    if texte is None or '<!-- auto:debut -->' not in texte or not ctx.version:
        return
    titre = re.search(r'(?m)^#\s*(.+)$', ctx.texte(ctx.racine / 'README.md') or '')
    vhost = next(iter(sorted((ctx.racine / 'deploy').glob('*.conf'))), None)
    texte_vhost = ctx.texte(vhost) or '' if vhost else ''
    domaine = re.search(r'server_name\s+([^;\s]+)', texte_vhost)
    port = re.search(r'proxy_pass\s+http://127\.0\.0\.1:(\d+)', texte_vhost)
    derogations = [c for c in lignes_tableau(ctx.texte(ctx.racine / 'docs' / 'derogations.md') or '') if c and c[0]]
    composants = [c for c in lignes_tableau(ctx.texte(ctx.racine / 'docs' / 'composants.md') or '') if c and c[0]]
    lignes = ['| Élément | Valeur |', '|---|---|', f'| Nom | {titre.group(1).strip() if titre else ctx.racine.name} |',
              f'| Version | {ctx.version} |', f'| Format | {ctx.format} |']
    if ctx.format == 'B':
        lignes += [f'| Images | {", ".join(ctx.images) or "—"} |', f'| Port local | 127.0.0.1:{port.group(1) if port else "—"} |',
                   f'| Adresse | https://{domaine.group(1) if domaine else "—"} |', f'| Dossier serveur | /data/apps/{ctx.racine.name} |']
    lignes += [f'| Composants listés | {len(composants)} (voir composants.md) |',
               f'| Exceptions ouvertes | {len(derogations)} (voir derogations.md) |',
               f'| Contrôle fabriqué le | {ctx.aujourdhui.isoformat()} |']
    bloc = '<!-- auto:debut -->\n' + '\n'.join(lignes) + '\n<!-- auto:fin -->'
    neuf = re.sub(r'<!-- auto:debut -->.*?<!-- auto:fin -->', lambda _: bloc, texte, flags=re.S)
    if neuf != texte:
        fichier.write_text(neuf, encoding='utf-8')
        ctx.oublier(fichier)
    ctx.bilan.reussi('Fiche DSI : partie automatique mise à jour')


def exclu(nom_relatif: str) -> bool:
    """Vrai si un élément du chemin doit rester hors du paquet (.env réel, données, dépendances…)."""
    parties = pathlib.PurePosixPath(nom_relatif).parts
    if parties and parties[-1] in FICHIERS_ENV_AUTORISES:
        return any(fnmatch.fnmatch(p, motif) for p in parties[:-1] for motif in EXCLUS_PAQUET)
    return any(fnmatch.fnmatch(p, motif) for p in parties for motif in EXCLUS_PAQUET)


NOMS_DE_CLES = ('*.pem', '*.key', '*.p12', '*.pfx', '*.jks', '*.keystore', '*.kdbx', '*.ppk', 'id_rsa', 'id_dsa', 'id_ecdsa', 'id_ed25519')
EXT_EXECUTABLES = {'.exe', '.dll', '.so', '.dylib', '.msi', '.jar', '.class', '.com', '.scr', '.bin', '.pyc', '.pyd'}


def fichiers_du_paquet(ctx: Contexte) -> list[Chemin]:
    """Ce qui part dans le paquet. Le contrôle lit cette même liste : ce qui part est contrôlé, ou signalé comme non contrôlé."""
    return [p for p in sorted(ctx.racine.rglob('*')) if (p.is_file() or p.is_symlink()) and not exclu(ctx.rel(p))]


EXT_ARCHIVES = {'.zip', '.tar', '.gz', '.tgz', '.7z', '.rar', '.bz2', '.xz'}
EXT_CODE_CONNUES = (EXT_PYTHON | EXT_WEB | EXT_PHP | EXT_SHELL | EXT_NON_COUVERTES
                    | {'.css', '.json', '.yml', '.yaml', '.xml', '.md', '.txt', '.sql', '.toml', '.ini', '.cfg', '.conf', '.csv'})
RE_SENS_CACHE = re.compile('[\u202a-\u202e\u2066-\u2069]')   # caractères qui inversent l'affichage : le code lu n'est plus le code exécuté


def nature_fichier_livre(ctx: Contexte, p: Chemin) -> str:
    """Ce que le contrôle peut faire d'un fichier du paquet : lien, cle, certificat, programme, archive, illisible, binaire, gros ou texte."""
    suffixe = p.suffix.lower()
    if p.is_symlink():
        return 'lien'
    if any(fnmatch.fnmatch(p.name.lower(), motif) for motif in NOMS_DE_CLES):
        return 'certificat' if ctx.est_texte(p) and 'PRIVATE KEY' not in (ctx.texte(p) or '') else 'cle'
    if suffixe in EXT_EXECUTABLES:
        return 'programme'
    if suffixe in EXT_ARCHIVES:
        return 'archive'
    if not ctx.est_texte(p):
        return 'illisible' if suffixe in EXT_CODE_CONNUES else 'binaire'
    return 'gros' if p.stat().st_size > TAILLE_MAX_TEXTE else 'texte'


def controle_fichiers_livres(ctx: Contexte) -> None:
    """Passe en revue tout ce qui partirait dans le paquet et dit ce que le contrôle n'a pas pu lire."""
    par_nature: dict[str, list[str]] = {}
    for p in fichiers_du_paquet(ctx):
        if p != ctx.racine / 'build' / 'fabriquer.py':
            nature = nature_fichier_livre(ctx, p)
            par_nature.setdefault(nature, []).append(ctx.rel(p))
            if nature == 'texte' and p.suffix.lower() in EXT_CODE_CONNUES and RE_SENS_CACHE.search(ctx.texte(p) or ''):
                par_nature.setdefault('sens', []).append(ctx.rel(p))
    messages = (
        ('lien', ctx.bilan.erreur, 'Lien symbolique dans le dossier ({}) : le paquet embarquerait un fichier extérieur au projet. Le remplacer par une copie'),
        ('cle', ctx.bilan.erreur, 'Fichier de clé ou de secrets dans le dossier ({}) : il ne doit jamais partir dans un paquet ; les secrets vivent sur le serveur'),
        ('illisible', ctx.bilan.erreur, 'Fichier de code illisible comme du texte ({}) : il contient des octets nuls et échapperait au contrôle. Le réenregistrer en texte'),
        ('sens', ctx.bilan.erreur, 'Caractères cachés qui inversent l\'affichage ({}) : le code affiché n\'est pas celui qui s\'exécute. Les retirer'),
        ('certificat', ctx.bilan.alerte, 'Certificat ou clé publique dans le dossier ({}) : vérifier qu\'il a bien sa place dans le paquet'),
        ('programme', ctx.bilan.alerte, 'Programme compilé livré dans le paquet ({}) : le contrôle ne peut pas le lire. Dire d\'où il vient dans docs/composants.md, ou le retirer'),
        ('archive', ctx.bilan.alerte, 'Archive livrée dans le paquet ({}) : son contenu n\'est pas contrôlé. La décompresser dans le projet, ou la retirer'),
        ('gros', ctx.bilan.alerte, 'Fichier texte trop gros pour être lu ({}) : il part dans le paquet sans avoir été contrôlé'),
    )
    for nature, signaler, message in messages:
        if par_nature.get(nature):
            signaler(message.format(', '.join(par_nature[nature][:5])))
    binaires = par_nature.get('binaire', [])
    if binaires:
        ctx.bilan.non_teste(f'{len(binaires)} fichier(s) livré(s) sans analyse du contenu (images, polices, documents…) : {", ".join(binaires[:6])}')


def fabriquer_paquet(ctx: Contexte) -> Chemin:
    """Fabrique le zip et son empreinte SHA-256 (à comparer après tout transfert)."""
    dist = ctx.racine / 'dist'
    dist.mkdir(exist_ok=True)
    nom = f'{ctx.racine.name}_v{ctx.version}' + ('_brouillon' if ctx.brouillon else '')
    cible = dist / f'{nom}.zip'
    with zipfile.ZipFile(cible, 'w', zipfile.ZIP_DEFLATED) as archive:
        for p in fichiers_du_paquet(ctx):
            if not p.is_symlink():
                archive.write(p, f'{ctx.racine.name}_v{ctx.version}/{ctx.rel(p)}')
    empreinte = hashlib.sha256(cible.read_bytes()).hexdigest()
    (dist / f'{nom}.zip.sha256').write_text(f'{empreinte}  {cible.name}\n', encoding='utf-8')
    return cible


LIMITES_DU_CONTROLE = ('Ce contrôle lit le code à la recherche de défauts connus. Il ne prouve pas leur absence : un code qui '
                       'cache ce qu\'il fait, ou un langage qu\'il ne connaît pas, peut lui échapper. Il ne remplace ni la relecture, '
                       'ni l\'avis de la cybersécurité pour un outil sensible.')


def ecrire_bilan(ctx: Contexte, paquet: Chemin | None) -> None:
    dist = ctx.racine / 'dist'
    dist.mkdir(exist_ok=True)
    bilan = ctx.bilan
    lignes = [f'# Bilan de fabrication — {ctx.racine.name} v{ctx.version or "?"}', '', f'Date : {ctx.aujourdhui.isoformat()}',
              f'Contrôle : fabriquer.py {VERSION_CONTROLE} (empreinte {hashlib.sha256(Chemin(__file__).read_bytes()).hexdigest()[:16]})', '']
    rubriques = (('Réussi', bilan.ok), ('Erreurs (bloquantes)', bilan.erreurs), ('Alertes', bilan.alertes), ('Non testé', bilan.non_testes))
    for titre, elements in rubriques:
        lignes += [f'## {titre}', *([f'- {e}' for e in elements] or ['- aucun']), '']
    lignes += [f'## Exemptions à relire ({len(bilan.exemptions)})', *([f'- {e}' for e in bilan.exemptions] or ['- aucune']), '',
               '## Ce que ce contrôle ne garantit pas', LIMITES_DU_CONTROLE, '']
    lignes.append(f'Paquet : {paquet.name if paquet else "non fabriqué"}')
    (dist / 'bilan-fabrication.md').write_text('\n'.join(lignes) + '\n', encoding='utf-8')


def titre_outil(ctx: Contexte) -> str:
    titre = re.search(r'(?m)^#\s*(.+)$', ctx.texte(ctx.racine / 'README.md') or '')
    return titre.group(1).strip() if titre else ctx.racine.name


def a_quoi_ca_sert(ctx: Contexte) -> str:
    """La première ligne écrite sous « À quoi sert l'outil » dans le README ; chaîne vide si elle reste à compléter."""
    bloc = re.search(r"(?ms)^##\s*À quoi sert l'outil\s*\n(.*?)(?=^##|\Z)", ctx.texte(ctx.racine / 'README.md') or '')
    ligne = next((ligne.strip() for ligne in (bloc.group(1) if bloc else '').splitlines() if ligne.strip()), '')
    return '' if RE_MARQUEUR.search(ligne) else ligne


def statut_transmission(ctx: Contexte) -> str:
    """Où en est l'outil, dit en une phrase pour la cellule opérationnelle."""
    bilan = ctx.bilan
    if ctx.niveau == NIVEAU_PARTAGE:
        return 'À corriger avant de le partager' if bilan.erreurs else 'Utilisable par des collègues (niveau partagé)'
    if bilan.erreurs:
        return 'À retravailler avant installation'
    if ctx.brouillon:
        return 'Brouillon : pas encore transmissible'
    return 'Installable avec réserves' if bilan.alertes else 'Prêt à installer'


def ecrire_dossier(ctx: Contexte, paquet: Chemin | None) -> None:
    """Résumé d'une page pour la cellule opérationnelle : écrit même quand des points restent à corriger."""
    dist = ctx.racine / 'dist'
    dist.mkdir(exist_ok=True)
    partage = ctx.texte(ctx.racine / 'docs' / 'partage.md') or ''
    def champ(libelle: str) -> str:
        valeur = champ_fiche(partage, libelle)
        return 'non renseigné' if a_completer(valeur) else str(valeur)

    exceptions = [c[0] for c in lignes_tableau(ctx.texte(ctx.racine / 'docs' / 'derogations.md') or '')
                  if c and c[0] and not RE_MARQUEUR.search(' '.join(c))]
    bilan = ctx.bilan
    lignes = [f'# Dossier de transmission — {titre_outil(ctx)} v{ctx.version or "?"}', '', f'**Statut : {statut_transmission(ctx)}**', '',
              f'- Niveau : {ctx.niveau} · format {ctx.format} · contrôlé le {ctx.aujourdhui.isoformat()}',
              f'- À quoi il sert : {a_quoi_ca_sert(ctx) or "non renseigné"}',
              f'- Réutilisable par d\'autres : {champ("Potentiel de réutilisation")} · cellule informée : {champ("Cellule opérationnelle informée")}',
              '- Installation souhaitée : ' + champ("Demande d'installation"),
              f'- Exceptions ouvertes : {", ".join(exceptions) or "aucune"}',
              f'- Revue de sécurité : {resume_revue(ctx)}',
              f'- Paquet : {paquet.name if paquet else "non fabriqué"}', '']
    rubriques = (('En ordre', bilan.ok), ('À corriger avant de transmettre', bilan.erreurs),
                 ('À regarder', bilan.alertes), ('Non testé', bilan.non_testes))
    for titre, elements in rubriques:
        lignes += [f'## {titre}', *([f'- {e}' for e in elements] or ['- rien']), '']
    (dist / 'dossier-transmission.md').write_text('\n'.join(lignes) + '\n', encoding='utf-8')


FORMATS_EN_CLAIR = {'A': 'fichier HTML autonome', 'B': 'application web sur serveur',
                    'C': 'programme installé sur les postes (MSI)', 'D': 'document Grist'}


def valeur_readme(ctx: Contexte, libelle: str) -> str:
    """Valeur d'une ligne « - Libellé : valeur » du README ; « à compléter » si elle manque ou reste à remplir."""
    valeur = champ_fiche(ctx.texte(ctx.racine / 'README.md') or '', libelle)
    return 'à compléter' if a_completer(valeur) else str(valeur)


def premiere_ligne_section(ctx: Contexte, titre: str) -> str:
    bloc = re.search(rf'(?ms)^##\s*{titre}\s*\n(.*?)(?=^##|\Z)', ctx.texte(ctx.racine / 'README.md') or '')
    ligne = next((ligne.strip() for ligne in (bloc.group(1) if bloc else '').splitlines() if ligne.strip()), '')
    return 'à compléter' if a_completer(ligne) else ligne


def classe_outil(ctx: Contexte) -> str:
    m = re.search(r'(?im)^Classe\s*:\s*(.*)$', ctx.texte(ctx.racine / 'README.md') or '')
    return 'à compléter' if not m or a_completer(m.group(1)) else m.group(1).strip()


def ou_le_trouver(ctx: Contexte) -> str:
    valeur = valeur_readme(ctx, 'Où le trouver')
    vhost = next(iter(sorted((ctx.racine / 'deploy').glob('*.conf'))), None)
    domaine = re.search(r'server_name\s+([^;\s]+)', ctx.texte(vhost) or '') if vhost and ctx.format == 'B' else None
    return f'https://{domaine.group(1)}' if valeur == 'à compléter' and domaine else valeur


def resume_composants(ctx: Contexte) -> str:
    lignes = [c for c in lignes_tableau(ctx.texte(ctx.racine / 'docs' / 'composants.md') or '')
              if len(c) >= 4 and c[0] and not RE_MARQUEUR.search(' '.join(c))]
    dates = [d for d in (lire_date(c[3]) for c in lignes) if d]
    prochaine = min(dates).isoformat() if dates else 'non renseignée'
    return f'{len(lignes)} listé(s) · prochaine fin de support : {prochaine}'


def ligne_rustine(ctx: Contexte) -> str:
    texte = ctx.texte(ctx.racine / 'docs' / 'rustine.md')
    if texte is None:
        return 'Rustine : non'
    probleme, proprietaire = champ_fiche(texte, 'Problème de fond'), champ_fiche(texte, 'À qui il appartient')
    return (f'Rustine : oui — problème de fond : {"à compléter" if a_completer(probleme) else probleme} '
            f'(appartient à : {"à compléter" if a_completer(proprietaire) else proprietaire})')


def ligne_ia(ctx: Contexte) -> str:
    if not fichiers_qui_contiennent(ctx, RE_IA):
        return 'Fonction d\'IA : non'
    _, derniere = derniere_passe_ia(ctx)
    return f'Fonction d\'IA : oui — questions-tests rejouées le {derniere.strftime("%d/%m/%Y") if derniere else "à faire"}'


def ecrire_fiche_registre(ctx: Contexte, paquet: Chemin | None) -> None:
    """Texte prêt à coller dans la carte de l'outil, sur le registre des outils de la collectivité."""
    partage = ctx.texte(ctx.racine / 'docs' / 'partage.md') or ''
    potentiel = champ_fiche(partage, 'Potentiel de réutilisation')
    exceptions = [c for c in lignes_tableau(ctx.texte(ctx.racine / 'docs' / 'derogations.md') or '')
                  if c and c[0] and not RE_MARQUEUR.search(' '.join(c))]
    lignes = [f'Outil : {titre_outil(ctx)} — version {ctx.version or "?"}',
              'Nature : outil maison (dossier de la skill fabrique-outils)',
              f'À quoi il sert : {a_quoi_ca_sert(ctx) or "à compléter"}',
              f'Format : {FORMATS_EN_CLAIR.get(ctx.format, ctx.format)} · niveau {ctx.niveau}',
              f'Exemptions de contrôle à relire : {len(ctx.bilan.exemptions)}',
              f'Classe : {classe_outil(ctx)}' + ((' · mode dégradé : ' + ('écrit' if (ctx.racine / 'docs' / 'mode-degrade.md').exists() else 'à écrire'))
                                                  if numero_classe(ctx) == 1 else ''),
              f'Service demandeur : {valeur_readme(ctx, "Service demandeur")}',
              f'Référent métier : {valeur_readme(ctx, "Référent")}',
              f'Suppléant : {valeur_readme(ctx, "Suppléant")}',
              f"Chef de projet chargé de l'entretien : {valeur_readme(ctx, 'Chef de projet')}",
              f'Où le trouver : {ou_le_trouver(ctx)}',
              f'Dossier (code et documentation) : {premiere_ligne_section(ctx, "Dépôt du code")}',
              f'Documentation : {valeur_readme(ctx, "Documentation")}',
              f'Contrôle de sécurité : {valeur_readme(ctx, "Niveau du contrôle de sécurité")}',
              f'Composants : {resume_composants(ctx)}',
              f'Exceptions ouvertes : {len(exceptions)}',
              ligne_rustine(ctx),
              ligne_ia(ctx),
              f'Dernier contrôle : {ctx.aujourdhui.strftime("%d/%m/%Y")} — {statut_transmission(ctx)} (contrôle {VERSION_CONTROLE})',
              f"Réutilisable par d'autres : {'à compléter' if a_completer(potentiel) else potentiel}",
              f'Paquet : {paquet.name if paquet else "non fabriqué"}']
    dist = ctx.racine / 'dist'
    dist.mkdir(exist_ok=True)
    (dist / 'fiche-registre.txt').write_text('\n'.join(lignes) + '\n', encoding='utf-8')


def afficher(ctx: Contexte, paquet: Chemin | None) -> int:
    bilan = ctx.bilan
    print(f'\nContrôle de {ctx.racine.name} (format {ctx.format}, version {ctx.version or "?"})\n')
    for signe, messages in (('✓', bilan.ok), ('!', bilan.alertes), ('✗', bilan.erreurs)):
        for message in messages:
            print(f'  {signe} {message}')
    for message in bilan.non_testes:
        print('  · non testé : ' + message)
    for exemption in bilan.exemptions:
        print('  · exemption à relire : ' + exemption)
    print(f'\nStatut : {statut_transmission(ctx)} (résumé pour la cellule : dist/dossier-transmission.md ; '
          'fiche à coller dans la fiche du registre : dist/fiche-registre.txt)')
    if bilan.erreurs:
        print(f'RÉSULTAT : {len(bilan.erreurs)} point(s) à corriger avant de transmettre. Aucun paquet fabriqué. '
              'Ce contrôle ne vous empêche pas d\'utiliser l\'outil : il sert à ce que la cellule puisse l\'installer ensuite.')
        return 1
    bilan_alertes = f'aucun point bloquant, {len(bilan.alertes)} point(s) à regarder' if bilan.alertes else 'tout est cohérent'
    print(f'RÉSULTAT : {bilan_alertes}.' + (f' Paquet fabriqué : {paquet}' if paquet else ' (aucun paquet demandé)'))
    if ctx.brouillon:
        print('Fabriqué en mode brouillon : à compléter avant de le transmettre à la cellule.')
    return 0


# ================================================================ programme principal
def lire_options(argv: list[str]) -> argparse.Namespace:
    analyseur = argparse.ArgumentParser(prog='fabriquer.py', description='Contrôle un projet d\'outil et fabrique son paquet.')
    analyseur.add_argument('dossier', nargs='?', default='.', help='dossier du projet (par défaut : le dossier courant)')
    analyseur.add_argument('--brouillon', action='store_true',
                           help='contrôle d\'étape pour travailler librement : la complétude (champs, SPEC validée, tests, composants) devient une alerte ; '
                                'secrets, appels externes, code dangereux, écriture sur le poste et tests en échec restent bloquants')
    analyseur.add_argument('--sans-paquet', action='store_true', help='contrôle seulement, sans fabriquer le zip')
    analyseur.add_argument('--sans-tests', action='store_true', help='ne lance pas les tests (accepté seulement avec --brouillon)')
    analyseur.add_argument('--exiger-analyses', action='store_true',
                           help='un outil d\'analyse absent (ruff, bandit, gitleaks, pip-audit, node…) devient une erreur')
    analyseur.add_argument('--analyser-images', action='store_true', help='analyse les images du compose avec trivy (long, réseau)')
    analyseur.add_argument('--delai-tests', type=int, default=300, metavar='SECONDES', help='durée maximale d\'une commande de test')
    analyseur.add_argument('--date', type=datetime.date.fromisoformat, default=None, metavar='AAAA-MM-JJ',
                           help='date du jour imposée (pour des contrôles reproductibles)')
    return analyseur.parse_args(argv)


def preparer(options: argparse.Namespace) -> Contexte:
    racine = Chemin(options.dossier).resolve()
    if racine.name == 'build':
        racine = racine.parent
    if not (racine / 'README.md').exists() or not (racine / 'SPEC.md').exists():
        sys.exit(f'Arrêt : {racine} ne ressemble pas à un projet d\'outil (README.md et SPEC.md attendus).')
    ctx = Contexte(racine=racine, format='A', brouillon=options.brouillon, aujourdhui=options.date or datetime.date.today(),
                   exiger_analyses=options.exiger_analyses, sans_tests=options.sans_tests,
                   analyser_images=options.analyser_images, delai=options.delai_tests)
    readme = ctx.texte(racine / 'README.md') or ''
    m = re.search(r'(?im)^Format\s*:\s*([ABCD])\b', readme)
    if m:
        ctx.format = m.group(1).upper()
    else:
        ctx.bilan.erreur('README.md : ligne « Format : A, B, C ou D » absente (contrôles faits comme pour un format A)')
    niveau = re.search(r'(?im)^Niveau\s*:\s*(partag[ée]|durable)\b', readme)
    if niveau and niveau.group(1).lower().startswith('partag'):
        ctx.niveau = NIVEAU_PARTAGE
    if ctx.niveau == NIVEAU_PARTAGE and ctx.format != 'A':
        ctx.bilan.erreur('README.md : le niveau partagé ne convient qu\'au format A (un simple fichier). '
                         'Un outil sur serveur, sur poste ou dans Grist est durable : écrire « Niveau : durable »')
    return ctx


# ================================================================ accessibilité (RGAA)
# La loi (art. 47 de la loi du 11 février 2005) vise aussi les outils internes : intranet, extranet, progiciels.
# Ce contrôle lit le code ; il ne remplace pas un audit. Sans audit, la seule mention exacte est « non conforme ».
MENTION_ACCESSIBILITE = re.compile(r'(?i)Accessibilité\s*:\s*(non|partiellement|totalement)\s+conforme')
FICHE_ACCESSIBILITE = 'docs/accessibilite.md'
EXT_PAGES = {'.html', '.htm', '.xhtml'}
EXT_INTERFACE = EXT_PAGES | {'.js', '.mjs', '.cjs', '.ts', '.jsx', '.tsx', '.vue', '.svelte'}
RE_IMAGE = re.compile(r'(?is)<img\b[^>]*>')
RE_CHAMP = re.compile(r'(?is)<(input|select|textarea)\b[^>]*>')
RE_CADRE = re.compile(r'(?is)<iframe\b[^>]*>')
RE_BOUTON = re.compile(r'(?is)<(button|a)\b([^>]*)>(.*?)</\1\s*>')
RE_ETIQUETTE = re.compile(r'(?is)<label\b[^>]*>.*?</label\s*>')
RE_CLIC_INERTE = re.compile(r'(?is)<(div|span|td|tr|li|p|img|section|article)\b[^>]*\bonclick\s*=[^>]*>')
RE_ZOOM_BLOQUE = re.compile(r'(?is)<meta\b[^>]*name\s*=\s*["\']viewport["\'][^>]*(?:user-scalable\s*=\s*(?:no|0)|maximum-scale\s*=\s*1(?:\.0)?\b)')
RE_TABINDEX_POSITIF = re.compile(r'(?i)\btabindex\s*=\s*["\'{]?[1-9]')
RE_CONTOUR_RETIRE = re.compile(r'(?i)outline\s*:\s*(?:none|0)\b')
RE_CONTOUR_REMPLACE = re.compile(r'(?is):focus(?:-visible|-within)?[^{}]*\{[^}]*(?:outline|box-shadow|border)[^}]*\}')
NOM_LISIBLE = re.compile(r'(?i)\b(?:aria-label|aria-labelledby|title)\s*=\s*(?:["\'][^"\']*\S[^"\']*["\']|\{)')
TYPES_SANS_ETIQUETTE = {'hidden', 'submit', 'button', 'reset', 'image'}
BLOC_MENTION = ('<footer><details><summary>Accessibilité : non conforme</summary><p>Cet outil n\'a pas fait l\'objet d\'un audit '
                'd\'accessibilité.</p></details></footer>')


def attribut(balise: str, nom: str) -> str | None:
    """Valeur d'un attribut d'une balise, ou None s'il est absent."""
    trouve = re.search(r'(?is)\b' + nom + r'\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))', balise)
    return None if not trouve else next(valeur for valeur in trouve.groups() if valeur is not None)


def champs_sans_etiquette(texte: str) -> list[int]:
    """Positions des champs de saisie qu'un lecteur d'écran annoncerait sans dire à quoi ils servent."""
    etiquettes = [(m.start(), m.end()) for m in RE_ETIQUETTE.finditer(texte)]
    positions = []
    for champ in RE_CHAMP.finditer(texte):
        balise = champ.group(0)
        genre = (attribut(balise, 'type') or '').lower()
        if genre in TYPES_SANS_ETIQUETTE or re.search(r'(?i)\shidden\b', balise) or NOM_LISIBLE.search(balise):
            continue
        identifiant = attribut(balise, 'id')
        if identifiant and re.search(r'(?is)<label\b[^>]*\b(?:for|htmlFor)\s*=\s*["\']?' + re.escape(identifiant) + r'(?=["\'\s>])', texte):
            continue
        if not any(debut < champ.start() < fin for debut, fin in etiquettes):
            positions.append(champ.start())
    return positions


def boutons_sans_nom(texte: str) -> list[int]:
    """Positions des boutons et des liens qui n'ont ni texte ni nom lisible (un bouton fait d'une seule icône, par exemple)."""
    positions = []
    for bouton in RE_BOUTON.finditer(texte):
        nom, attributs, contenu = bouton.group(1).lower(), bouton.group(2), bouton.group(3)
        if nom == 'a' and not re.search(r'(?i)\bhref\s*=', attributs):
            continue
        visible = re.sub(r'(?s)<[^>]+>', '', contenu).replace('&nbsp;', ' ').strip()
        dans_contenu = re.search(r'(?is)<img\b[^>]*\balt\s*=\s*["\'][^"\']*\S|aria-label\s*=|<title\b', contenu)
        if not (visible or NOM_LISIBLE.search(attributs) or dans_contenu):
            positions.append(bouton.start())
    return positions


MOTIFS_ACCESSIBILITE = (
    (RE_ZOOM_BLOQUE, 'zoom bloqué : retirer user-scalable=no et maximum-scale=1'),
    (RE_TABINDEX_POSITIF, 'tabindex positif : il casse l\'ordre de parcours au clavier, utiliser 0 ou -1'),
    (re.compile(r'(?i)<(?:marquee|blink)\b'), 'texte défilant ou clignotant : à retirer'),
)


def defauts_de_balises(texte: str) -> list[tuple[int, str]]:
    """Défauts repérables balise par balise, avec leur position dans le texte."""
    defauts = [(m.start(), 'image sans texte de remplacement : ajouter alt="…" (alt="" si l\'image est décorative)')
               for m in RE_IMAGE.finditer(texte) if not re.search(r'(?i)\salt\b|aria-hidden\s*=\s*["\']true', m.group(0))]
    defauts += [(p, 'champ de saisie sans étiquette : ajouter <label for="…">, ou aria-label') for p in champs_sans_etiquette(texte)]
    defauts += [(p, 'bouton ou lien sans nom lisible : mettre un texte, ou aria-label="…"') for p in boutons_sans_nom(texte)]
    defauts += [(m.start(), 'élément cliquable inutilisable au clavier : utiliser <button>') for m in RE_CLIC_INERTE.finditer(texte)
                if not (re.search(r'(?i)\brole\s*=', m.group(0)) and re.search(r'(?i)\btabindex\s*=', m.group(0)))]
    defauts += [(m.start(), 'cadre sans titre : ajouter title="…" à <iframe>') for m in RE_CADRE.finditer(texte)
                if not re.search(r'(?i)\btitle\s*=', m.group(0))]
    for motif, message in MOTIFS_ACCESSIBILITE:
        defauts += [(m.start(), message) for m in motif.finditer(texte)]
    return defauts


def conseils_accessibilite(texte: str, page_entiere: bool) -> list[str]:
    """Points que la lecture du code ne peut pas trancher : à vérifier par une personne."""
    conseils = []
    if page_entiere and not re.search(r'(?i)<h1\b', texte):
        conseils.append('pas de titre principal (<h1>)')
    if re.search(r'(?i)<table\b', texte) and not re.search(r'(?i)<th\b', texte):
        conseils.append('tableau sans cellules d\'en-tête (<th>)')
    if RE_CONTOUR_RETIRE.search(texte) and not RE_CONTOUR_REMPLACE.search(texte):
        conseils.append('contour de focus retiré (outline: none) sans remplacement visible')
    if re.search(r'(?is)<(?:video|audio)\b[^>]*\bautoplay\b', texte):
        conseils.append('son ou vidéo qui démarre seul')
    return conseils


def defauts_accessibilite(texte: str, page_entiere: bool) -> tuple[list[tuple[int, str]], list[str]]:
    """Ce que la lecture du code repère : (défauts à corriger, avec leur position ; conseils)."""
    defauts = defauts_de_balises(texte)
    if page_entiere:
        racine = re.search(r'(?is)<html\b[^>]*>', texte)
        if racine and not re.search(r'(?i)\blang\s*=\s*["\']?[a-z]', racine.group(0)):
            defauts.append((racine.start(), 'langue de la page non indiquée : <html lang="fr">'))
        if not re.search(r'(?is)<title\b[^>]*>\s*[^<\s]', texte):
            defauts.append((0, 'page sans titre : ajouter <title>…</title>'))
    return defauts, conseils_accessibilite(texte, page_entiere)


def audit_accessibilite(ctx: Contexte) -> int | None:
    """Taux de conformité d'un audit RGAA daté, noté dans docs/accessibilite.md ; None s'il n'y en a pas."""
    fiche = ctx.texte(ctx.racine / FICHE_ACCESSIBILITE) or ''
    date = re.search(r'(?im)^[\s*-]*Date de l.audit\s*:\s*\d{1,2}/\d{1,2}/\d{4}', fiche)
    taux = re.search(r'(?im)^[\s*-]*Taux de conformité\s*:\s*(\d{1,3})\s*%', fiche)
    return int(taux.group(1)) if date and taux else None


def controle_mention_accessibilite(ctx: Contexte, pages: list[Chemin], interfaces: list[Chemin], signaler) -> bool:
    """La mention exigée par la loi : présente sur chaque page, et « non conforme » tant qu'aucun audit ne dit mieux.

    Sans page entière, on la cherche dans le code de l'interface ; un programme installé (format C) la porte dans « À propos ».
    Un outil sans aucune interface (un traitement lancé par le serveur) n'a pas de mention à afficher.
    """
    textes = {ctx.rel(p): ctx.texte(p) or '' for p in pages}
    sources = interfaces or (ctx.fichiers_code(EXT_PYTHON) if ctx.format == 'C' else [])
    if not pages and sources:
        textes = {'le code de l\'interface': '\n'.join(ctx.texte(p) or '' for p in sources)}
    sans = [ou for ou, texte in textes.items() if not MENTION_ACCESSIBILITE.search(texte)]
    if sans:
        signaler(f'Mention d\'accessibilité absente — {", ".join(sans[:4])} : la loi demande qu\'elle soit clairement visible. Sans audit, '
                 f'la seule mention exacte est « Accessibilité : non conforme ». Coller en bas de page le bloc de {FICHE_ACCESSIBILITE}, '
                 f'par exemple : {BLOC_MENTION}')
    etats = {m.group(1).lower() for texte in textes.values() for m in MENTION_ACCESSIBILITE.finditer(texte)}
    taux = audit_accessibilite(ctx)
    for etat, minimum in (('partiellement', 50), ('totalement', 100)):
        if etat in etats and (taux is None or taux < minimum):
            ctx.bilan.erreur(f'Mention « Accessibilité : {etat} conforme » sans audit qui la justifie : noter dans {FICHE_ACCESSIBILITE} la date '
                             f'de l\'audit et un taux de conformité d\'au moins {minimum} %, ou revenir à « non conforme »')
            return False
    if not (ctx.racine / FICHE_ACCESSIBILITE).exists():
        signaler(f'{FICHE_ACCESSIBILITE} manquant : c\'est la déclaration d\'accessibilité de l\'outil (état, moyen de signaler une '
                 'difficulté, test de cinq minutes). Le recréer avec remettre_a_niveau.py de la skill d\'entretien')
        return False
    return not sans


def controle_accessibilite(ctx: Contexte) -> None:
    """Tout outil, même petit, doit être utilisable par une personne handicapée, et dire où il en est.

    Bloquant dès qu'un paquet est fabriqué, à tous les niveaux ; simple alerte en brouillon.
    """
    signaler = ctx.bilan.alerte if ctx.brouillon else ctx.bilan.erreur
    interfaces = ctx.fichiers_code(EXT_INTERFACE)
    pages, trouves, conseils = [], [], set()
    for p in interfaces:
        texte = '\n'.join('' if len(ligne) > LIGNE_MINIFIEE else ligne for ligne in (ctx.texte(p) or '').splitlines())
        entiere = p.suffix.lower() in EXT_PAGES and re.search(r'(?i)<html\b', texte) is not None
        if entiere:
            pages.append(p)
        defauts, avis = defauts_accessibilite(texte, entiere)
        trouves += [f'{ctx.rel(p)}:{texte.count(chr(10), 0, position) + 1} : {message}' for position, message in defauts]
        conseils |= {f'{avis_} ({ctx.rel(p)})' for avis_ in avis}
    for trouve in trouves[:12]:
        signaler('Accessibilité — ' + trouve)
    if len(trouves) > 12:
        signaler(f'Accessibilité : {len(trouves) - 12} autre(s) défaut(s) du même genre')
    for conseil in sorted(conseils)[:6]:
        ctx.bilan.alerte('Accessibilité — à vérifier : ' + conseil)
    mention = controle_mention_accessibilite(ctx, pages, interfaces, signaler)
    if mention and not trouves:
        ctx.bilan.reussi('Accessibilité : mention affichée, aucun défaut repéré par la lecture du code'
                         + (f' ({len(pages)} page(s))' if pages else ''))
    ctx.bilan.non_teste('Accessibilité : la lecture du code ne vérifie ni les contrastes, ni l\'usage au clavier, ni le lecteur d\'écran ; '
                        f'faire le test de cinq minutes de {FICHE_ACCESSIBILITE}. Seul un audit RGAA permet une autre mention que « non conforme »')


# ================================================================ non-régression
# Ce qui existait à la version précédente et disparaît sans être annoncé au CHANGELOG est une régression probable.
# L'inventaire est écrit dans build/inventaire.json à chaque paquet fabriqué ; la version suivante y est comparée.
INVENTAIRE = 'build/inventaire.json'
REFERENCES = 'tests/reference'
RE_FONCTION_JS = re.compile(r'\bfunction\s*\*?\s*([A-Za-z_$][\w$]*)\s*\(|\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*'
                            r'(?:async\s+)?(?:function\b|\([^()]*\)\s*=>|[A-Za-z_$][\w$]*\s*=>)')
RE_ID_HTML = re.compile(r'''\bid\s*=\s*["']([A-Za-z][\w:-]*)["']''')
RE_DATA_TUTO = re.compile(r'''\bdata-tuto\s*=\s*["']([^"'<>{}$]+)["']''')
RE_TEST_JS = re.compile(r'''\b(?:test|it)\s*\(\s*(["'`])(.+?)\1''')
RE_BLOC_MODULE = re.compile(r'(?is)<(script|style)\b[^>]*data-module="prise-en-main"[^>]*>.*?</\1\s*>')
STRICTS = ('tests', 'questions d’essai', 'règles', 'réponses du support', 'questions de l’assistant')
PART_REECRITURE = 0.2          # plus d'un cinquième des fonctions ou des éléments d'écran disparus d'un coup : réécriture probable
CROISSANCE_MAX = 1.5           # +50 % de taille du code ou de durée des tests : à regarder


def texte_sans_module(ctx: Contexte, p: Chemin) -> str:
    """Texte d'un fichier sans le module de prise en main intégré (il évolue de son côté, avec sa propre version)."""
    return RE_BLOC_MODULE.sub('', ctx.texte(p) or '')


def code_de_l_outil(ctx: Contexte) -> list[Chemin]:
    return [p for p in ctx.fichiers_code(EXT_PYTHON | EXT_WEB | EXT_PHP) if p.name not in MODULE_PRISE_EN_MAIN]


def fonctions_python(texte: str) -> set[str]:
    try:
        arbre = ast.parse(texte)
    except (SyntaxError, ValueError):
        return set()
    noms: set[str] = set()
    for noeud in arbre.body:
        if isinstance(noeud, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            noms.add(noeud.name)
        if isinstance(noeud, ast.ClassDef):
            noms |= {f'{noeud.name}.{f.name}' for f in noeud.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))}
    return noms


def inventorier_code(ctx: Contexte) -> tuple[set[str], set[str]]:
    fonctions: set[str] = set()
    ecrans: set[str] = set()
    for p in code_de_l_outil(ctx):
        texte = texte_sans_module(ctx, p)
        if p.suffix.lower() in EXT_PYTHON:
            fonctions |= fonctions_python(texte)
        else:
            fonctions |= {a or b for a, b in RE_FONCTION_JS.findall(texte)}
        if p.suffix.lower() in EXT_PAGES:
            ecrans |= {'#' + i for i in RE_ID_HTML.findall(texte)}
        ecrans |= {'data-tuto=' + t for t in RE_DATA_TUTO.findall(texte)}
    return fonctions, ecrans


def inventorier_tests(ctx: Contexte) -> set[str]:
    noms: set[str] = set()
    for p in ctx.fichiers('tests', EXT_PYTHON | EXT_WEB):
        texte = ctx.texte(p) or ''
        if p.suffix.lower() in EXT_PYTHON:
            noms |= {f for f in fonctions_python(texte) if f.split('.')[-1].startswith('test')}
        else:
            noms |= {m[1] for m in RE_TEST_JS.findall(texte)}
            noms |= {n for n in (a or b for a, b in RE_FONCTION_JS.findall(texte)) if n.startswith(('test', 'essai'))}
    return noms


def regles_spec(ctx: Contexte) -> set[str]:
    return {m.group(1) for m in RE_RG_DEF.finditer(ctx.texte(ctx.racine / 'SPEC.md') or '') if 'supprimée' not in m.group(2).lower()}


def fichiers_reference(ctx: Contexte) -> list[Chemin]:
    base = ctx.racine / REFERENCES
    if not base.exists():
        return []
    return [p for p in sorted(base.rglob('*')) if p.is_file() and not p.name.upper().startswith(('LISEZMOI', 'README'))]


def taille_code(ctx: Contexte) -> int:
    return sum(len(texte_sans_module(ctx, p).encode('utf-8')) for p in code_de_l_outil(ctx))


def inventaire(ctx: Contexte) -> dict:
    fonctions, ecrans = inventorier_code(ctx)
    return {
        'version': ctx.version, 'date': ctx.aujourdhui.isoformat(), 'controle': VERSION_CONTROLE,
        'elements': {
            'fonctions': sorted(fonctions), 'éléments d’écran': sorted(ecrans), 'règles': sorted(regles_spec(ctx)),
            'tests': sorted(inventorier_tests(ctx)), 'questions d’essai': sorted(q for q, _ in questions_essai(ctx)),
            'réponses du support': sorted(e['titre'] for e in entrees_support(ctx)),
            'questions de l’assistant': sorted(questions_assistant(ctx)),
        },
        'references': {ctx.rel(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in fichiers_reference(ctx)},
        'taille': taille_code(ctx),
        'duree_tests': round(ctx.duree_tests, 2) if ctx.duree_tests is not None else None,
    }


def lire_inventaire(ctx: Contexte) -> dict | None:
    try:
        donnees = json.loads(ctx.texte(ctx.racine / INVENTAIRE) or '')
    except json.JSONDecodeError:
        return None
    return donnees if isinstance(donnees, dict) and isinstance(donnees.get('elements'), dict) else None


def base_de_comparaison(ctx: Contexte) -> dict | None:
    """Inventaire de la version précédente (même si l'on refabrique plusieurs fois la version en cours)."""
    precedent = lire_inventaire(ctx)
    if precedent and precedent.get('version') == ctx.version:
        return precedent.get('precedente')
    return precedent


def section_changelog(ctx: Contexte) -> str:
    m = re.search(r'(?ms)^##\s*\[?\d+\.\d+\.\d+.*?(?=^##\s*\[?\d+\.\d+\.\d+|\Z)', ctx.texte(ctx.racine / 'CHANGELOG.md') or '')
    return m.group(0) if m else ''


def simplifier(texte: str) -> str:
    return re.sub(r'\s+', ' ', str(texte).lower().replace('’', "'")).strip()


def annonce(nom: str, texte_annonce: str) -> bool:
    return re.search(r'(?<![\w])' + re.escape(simplifier(nom)) + r'(?![\w])', texte_annonce) is not None


def disparitions(ctx: Contexte, base: dict, actuel: dict, texte_annonce: str) -> bool:
    signaler = ctx.bilan.alerte if ctx.brouillon else ctx.bilan.erreur
    rien = True
    for categorie, avant in base.get('elements', {}).items():
        maintenant = set(actuel['elements'].get(categorie, []))
        partis = [x for x in avant if x not in maintenant]
        muets = [x for x in partis if not annonce(x, texte_annonce)]
        if not muets:
            continue
        rien = False
        liste = ', '.join(muets[:6]) + (f' et {len(muets) - 6} autre(s)' if len(muets) > 6 else '')
        if categorie in STRICTS:
            signaler(f'Non-régression — {categorie} présents en {base["version"]}, disparus sans être annoncés : {liste}. '
                     f'Les rétablir, ou écrire leur retrait dans la section {ctx.version} du CHANGELOG')
        elif avant and len(partis) / len(avant) > PART_REECRITURE:
            signaler(f'Non-régression — {len(partis)} {categorie} sur {len(avant)} ont disparu depuis la {base["version"]} : '
                     f'réécriture probable (règle « modifier, jamais réécrire »). Non annoncés : {liste}')
        else:
            ctx.bilan.alerte(f'Non-régression — {categorie} disparus depuis la {base["version"]} sans mention au CHANGELOG : {liste}')
    return rien


def references_modifiees(ctx: Contexte, base: dict, actuel: dict, texte_annonce: str) -> bool:
    avant, maintenant = base.get('references', {}), actuel['references']
    touches = [f for f, h in avant.items() if maintenant.get(f) != h]
    muets = [f for f in touches if not annonce(pathlib.PurePosixPath(f).name, texte_annonce) and not annonce(f, texte_annonce)]
    if muets:
        (ctx.bilan.alerte if ctx.brouillon else ctx.bilan.erreur)(
            f'Non-régression — résultat de référence modifié ou retiré sans être annoncé au CHANGELOG : {", ".join(muets[:5])}. '
            'Une sortie qui change est un changement de comportement : le dire (et pourquoi), ou rétablir le code')
    return not muets


def croissance(ctx: Contexte, base: dict, actuel: dict) -> None:
    mesures = (('Taille du code', base.get('taille'), actuel['taille'], ' octets', 0),
               ('Durée des tests', base.get('duree_tests'), actuel['duree_tests'], ' s', 1))
    for quoi, avant, maintenant, unite, plancher in mesures:
        if avant and maintenant and maintenant > avant * CROISSANCE_MAX and maintenant > plancher:
            ctx.bilan.alerte(f'{quoi} : +{round((maintenant / avant - 1) * 100)} % depuis la {base["version"]} ({avant} → {maintenant}{unite}) : '
                             'vérifier que ce n\'est pas un effet de bord (boucle, copie, dépendance embarquée)')


def controle_non_regression(ctx: Contexte) -> None:
    if not ctx.version:
        return
    ctx.inventaire = inventaire(ctx)
    if ctx.niveau == NIVEAU_DURABLE and not fichiers_reference(ctx) and ctx.format != 'D':
        ctx.bilan.alerte(f'Pas de jeu de référence ({REFERENCES}/) : quelques entrées fictives et la sortie attendue, comparées par un test '
                         'à chaque version, repèrent un changement de résultat que personne n\'a voulu')
    base = base_de_comparaison(ctx)
    if base is None:
        ctx.bilan.reussi('Non-régression : premier inventaire (fonctions, écrans, règles, tests, réponses) ; la version suivante y sera comparée')
        return
    texte_annonce = simplifier(section_changelog(ctx))
    if disparitions(ctx, base, ctx.inventaire, texte_annonce) & references_modifiees(ctx, base, ctx.inventaire, texte_annonce):
        ctx.bilan.reussi(f'Non-régression : rien n\'a disparu ni changé de résultat sans être annoncé depuis la {base["version"]}')
    croissance(ctx, base, ctx.inventaire)


def ecrire_inventaire(ctx: Contexte) -> None:
    """Écrit l'inventaire de la version livrée ; garde celui de la version d'avant pour les refabrications de la même version."""
    if not ctx.inventaire:
        return
    precedent = lire_inventaire(ctx)
    if precedent and precedent.get('version') != ctx.version:
        precedent.pop('precedente', None)
        ctx.inventaire['precedente'] = precedent
    elif precedent:
        ctx.inventaire['precedente'] = precedent.get('precedente')
    (ctx.racine / 'build').mkdir(exist_ok=True)
    (ctx.racine / INVENTAIRE).write_text(json.dumps(ctx.inventaire, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    ctx.oublier(ctx.racine / INVENTAIRE)


# ================================================================ dates : années en dur, bornes, barèmes datés
RE_ANNEE_EN_DUR = re.compile(r'(?<![\w.])20[2-4]\d(?![\w.])')
RE_LIGNE_SANS_ANNEE = re.compile(r'(?i)version|copyright|©|licen[cs]e|valables?\s*_?\s*jusqu|valables?jusquau|dateVersion')
RE_GERE_DATES = re.compile(r'new Date\(|Date\.now\(|\bdatetime\b|\bdate\.today\(|strptime|strftime|toLocaleDate|Intl\.DateTimeFormat|'
                           r'\bdayjs\b|\bmoment\(|date_default_timezone|\bDateTime\b|\bdate\(\s*["\'][dmYy]')
RE_GERE_HEURES = re.compile(r'getHours|setHours|%H|\bhours?\b|timezone|tzinfo|zoneinfo|toLocaleTimeString|getTimezoneOffset')
BORNES_DATES = (
    ('passage d’année (31/12 → 01/01)', re.compile(r'(?i)12-31|31/12|31\.12|\(\s*\d{4}\s*,\s*12\s*,\s*31|passage d.ann[ée]e|nouvel an')),
    ('29 février', re.compile(r'(?i)02-29|29/02|29\.02|\(\s*\d{4}\s*,\s*2\s*,\s*29|bissextile')),
    ('fin de mois (30 et 31)', re.compile(r'(?i)-(?:04|06|09|11)-30|-(?:01|03|05|07|08|10|12)-31|30/(?:04|06|09|11)|31/(?:01|03|05|07|08|10)|fin de mois')),
)
BORNE_HEURE = ('changement d’heure (fin mars, fin octobre)', re.compile(r'(?i)changement d.heure|heure d.[ée]t[ée]|\bDST\b|-03-(?:2[5-9]|3[01])|-10-(?:2[5-9]|3[01])'))
RE_VALABLE = re.compile(r'''(?i)valables?\s+jusqu['’]?\s*(?:au|à)\s*:?\s*\**\s*(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})'''
                        r'''|valables?_?jusqu_?au["']?\s*[:=]\s*["'](\d{4}-\d{2}-\d{2})''')
RE_BAREME = re.compile(r'(?i)\bbar[èe]mes?\b|\btaux\b|\bplafonds?\b|\btarifs?\b|\bseuils?\b|\bSMIC\b|point d.indice')
PREAVIS_BAREME = 60


def annees_en_dur(ctx: Contexte, textes: dict[Chemin, str]) -> None:
    endroits = []
    for p, texte in textes.items():
        for numero, ligne in enumerate(texte.splitlines(), 1):
            if len(ligne) >= LIGNE_MINIFIEE or not RE_ANNEE_EN_DUR.search(ligne) or RE_LIGNE_SANS_ANNEE.search(ligne) or est_commentaire(p, ligne):
                continue
            if not exemptee(ctx, p, numero, ligne, 'nodate'):
                endroits.append(f'{ctx.rel(p)}:{numero}')
    if endroits:
        ctx.bilan.alerte(f'Année écrite en dur dans le code ({len(endroits)} endroit(s), dont {", ".join(endroits[:4])}) : '
                         'la calculer, ou la mettre dans un paramètre daté « valable jusqu\'au » (sinon écrire « nodate : la raison » sur la ligne)')


def bornes_testees(ctx: Contexte, heures: bool) -> None:
    tests = contenu_sans_doc(ctx, 'tests')
    bornes = BORNES_DATES + ((BORNE_HEURE,) if heures else ())
    manquantes = [nom for nom, motif in bornes if not motif.search(tests)]
    if manquantes:
        ctx.exiger('L\'outil calcule avec des dates mais aucun test ne couvre : ' + ', '.join(manquantes)
                   + ' (cas classiques de panne au changement d\'année ou de mois)')
    else:
        ctx.bilan.reussi('Dates : les tests couvrent le passage d\'année, le 29 février et les fins de mois' + (' et le changement d\'heure' if heures else ''))


def parametres_dates(ctx: Contexte, textes: dict[Chemin, str]) -> None:
    signaler = ctx.bilan.alerte if ctx.brouillon else ctx.bilan.erreur
    trouves = []
    for p in ctx.fichiers():
        for m in RE_VALABLE.finditer(ctx.texte(p) or ''):
            jour = lire_date(m.group(1) or m.group(2))
            if jour:
                trouves.append((ctx.rel(p), jour))
    for fichier, jour in trouves:
        if jour < ctx.aujourdhui:
            signaler(f'Barème ou paramètre périmé : valable jusqu\'au {jour.strftime("%d/%m/%Y")} ({fichier}). Mettre à jour les valeurs et la date')
        elif (jour - ctx.aujourdhui).days <= PREAVIS_BAREME:
            ctx.bilan.alerte(f'Barème ou paramètre valable jusqu\'au {jour.strftime("%d/%m/%Y")} ({fichier}) : moins de {PREAVIS_BAREME} jours, préparer la mise à jour')
    if not trouves and any(RE_BAREME.search(t) for t in textes.values()):
        ctx.bilan.alerte('Le code parle de barème, taux, plafond ou seuil sans date de validité : écrire « valable jusqu\'au : AAAA-MM-JJ » '
                         'à côté des valeurs (le contrôle et l\'outil préviennent alors avant qu\'elles soient périmées)')
    elif trouves and all(j >= ctx.aujourdhui for _, j in trouves):
        ctx.bilan.reussi(f'{len(trouves)} barème(s) ou paramètre(s) daté(s), aucun périmé')


def controle_dates(ctx: Contexte) -> None:
    textes = {p: texte_sans_module(ctx, p) for p in code_de_l_outil(ctx)}
    annees_en_dur(ctx, textes)
    if any(RE_GERE_DATES.search(t) for t in textes.values()):
        bornes_testees(ctx, any(RE_GERE_HEURES.search(t) for t in textes.values()))
    parametres_dates(ctx, textes)


# ================================================================ assistant « Une question ? »
RE_ASSISTANT_ACTIF = re.compile(r'\bassistant\s*:\s*(?:\{|true\b)')
RE_QUESTION_ASSISTANT = re.compile(r'''\bq\s*:\s*(["'])(.+?)(?<!\\)\1''')
RE_VERSION_MODULE = re.compile(r"const MODULE = '(\d+\.\d+\.\d+)'")
RE_EXPLOITATION = re.compile(r'(?i)\b(?:sudo|podman|docker|systemctl|journalctl|kubectl|ssh|scp)\s|\\\\\\\\[\w.-]+\\\\|/var/log/|/data/apps/|/etc/[a-z]')
RE_LIGNE_QUESTION = re.compile(r'(?m)^\s*[-*]\s+(.+?)\s*(?:→|->)\s*(.+?)\s*$')
QUESTIONS_ESSAI = 'tests/assistant/questions.md'
MODULE_A_JOUR = (1, 3, 0)
MINI_QUESTIONS, MINI_HORS_SUJET = 20, 3


def blocs_assistant(ctx: Contexte) -> list[tuple[Chemin, str]]:
    blocs = []
    for p in ctx.fichiers_code(EXT_WEB):
        if p.name in MODULE_PRISE_EN_MAIN:
            continue
        texte = texte_sans_module(ctx, p)
        m = RE_ASSISTANT_ACTIF.search(texte) if 'PriseEnMain.init' in texte else None
        if m:
            blocs.append((p, texte[m.start():m.start() + 40_000]))
    return blocs


def questions_assistant(ctx: Contexte) -> set[str]:
    return {m.group(2) for _, bloc in blocs_assistant(ctx) for m in RE_QUESTION_ASSISTANT.finditer(bloc)}


def questions_essai(ctx: Contexte) -> list[tuple[str, str]]:
    return RE_LIGNE_QUESTION.findall(ctx.texte(ctx.racine / QUESTIONS_ESSAI) or '')


def version_module(ctx: Contexte) -> None:
    for p in ctx.fichiers_executables(EXT_WEB):
        m = RE_VERSION_MODULE.search(ctx.texte(p) or '')
        if m and tuple(int(x) for x in m.group(1).split('.')) < MODULE_A_JOUR:
            ctx.bilan.alerte(f'Module de prise en main {m.group(1)} ({ctx.rel(p)}) : l\'accueil peut se rouvrir à chaque lancement et l\'assistant '
                             'manque. Le remplacer par la version de la skill (entretien : remettre_a_niveau.py --module-prise-en-main)')
            return


def controle_assistant(ctx: Contexte) -> None:
    version_module(ctx)
    blocs = blocs_assistant(ctx)
    if not blocs:
        return
    for p, bloc in blocs:
        if RE_EXPLOITATION.search(bloc):
            ctx.bilan.alerte(f'Assistant ({ctx.rel(p)}) : commande, chemin ou nom de serveur dans les réponses vues par les agents. '
                             'Ce contenu va dans docs/support.md, réservé au support')
    questions = questions_essai(ctx)
    hors_sujet = [q for q, attendu in questions if attendu.strip(' «»"').lower().startswith('aucune')]
    if len(questions) < MINI_QUESTIONS or len(hors_sujet) < MINI_HORS_SUJET:
        ctx.exiger(f'Assistant activé : {QUESTIONS_ESSAI} doit lister au moins {MINI_QUESTIONS} questions d\'agents avec la réponse attendue, '
                   f'dont {MINI_HORS_SUJET} hors sujet (« → aucune ») ; trouvé : {len(questions)} dont {len(hors_sujet)} hors sujet')
    else:
        ctx.bilan.reussi(f'Assistant : {len(questions)} questions d\'essai, dont {len(hors_sujet)} hors sujet')
    ctx.bilan.non_teste('Assistant : les questions d\'essai se rejouent dans le navigateur — '
                        f'test_prise_en_main.py <page> --questions {QUESTIONS_ESSAI}')


# ================================================================ fiche du support (lue par la DSI, jamais par les agents)
SUPPORT = 'docs/support.md'
SUPPORT_JSON = 'build/support.json'
RE_CODE_ERREUR = re.compile(r'\bE-[A-Z][A-Z0-9]{1,15}-\d{2,3}\b')
MINI_REPONSES_SUPPORT = 5
CHAMPS_SUPPORT = {
    'versions': 'versions', 'version': 'versions', 'mots-cles': 'motsCles', 'mots cles': 'motsCles',
    'messages': 'messages', 'message': 'messages', 'message affiche': 'messages', 'messages affiches': 'messages',
    'symptome': 'symptome', "ce que dit l'agent": 'symptome', "ce que dit l'utilisateur": 'symptome',
    'causes probables': 'causes', 'causes': 'causes', 'cause': 'causes', 'verifier': 'verifier', 'faire': 'faire',
    "reponse a donner a l'agent": 'reponse', "reponse a l'agent": 'reponse', 'reponse': 'reponse',
    'transmettre a': 'transmettre', 'transmettre': 'transmettre', 'escalader a': 'transmettre',
    'playbook': 'playbook', 'procedure': 'playbook',
}
RE_CHAMP_SUPPORT = re.compile(r'^[-*]\s+([^:]{2,60}?)\s*:\s*(.*)$')


def cle_simple(texte: str) -> str:
    sans_accents = ''.join(c for c in unicodedata.normalize('NFD', texte.lower()) if unicodedata.category(c) != 'Mn')
    return re.sub(r'\s+', ' ', sans_accents.replace('’', "'")).strip(' *_')


def lire_fiche_support(texte: str) -> tuple[dict[str, str], list[dict]]:
    """En-tête (« - Référent : … » avant la première réponse) et réponses (« ### titre » suivi de « - Champ : valeur »)."""
    entete: dict[str, str] = {}
    entrees: list[dict] = []
    courante: dict | None = None
    cle = None
    for ligne in texte.splitlines():
        if ligne.startswith('### '):
            courante, cle = {'titre': ligne[4:].strip()}, None
            entrees.append(courante)
            continue
        m = RE_CHAMP_SUPPORT.match(ligne)
        if m and courante is None:
            entete[m.group(1).strip()] = m.group(2).strip()
        elif m:
            cle = CHAMPS_SUPPORT.get(cle_simple(m.group(1)))
            if cle:
                courante[cle] = m.group(2).strip()
        elif cle and courante is not None and ligne.strip() and not ligne.startswith('#'):
            courante[cle] = (courante[cle] + '\n' + ligne.strip()).strip()
    return entete, entrees


def bornes_versions(texte: str) -> tuple[str | None, str | None] | None:
    """« depuis 1.2 », « jusqu'à 1.4 », « 1.0 à 1.3 », « toutes » ; None si illisible."""
    t = cle_simple(texte)
    if not t or t.startswith('toute'):
        return None, None
    entre = re.match(r'(?:de\s+(?:la\s+)?)?(\d+(?:\.\d+){0,2})\s+a\s+(?:la\s+)?(\d+(?:\.\d+){0,2})$', t)
    if entre:
        return entre.group(1), entre.group(2)
    depuis = re.search(r'depuis\s+(?:la\s+)?(\d+(?:\.\d+){0,2})', t)
    jusqu = re.search(r"jusqu'?\s*a\s+(?:la\s+)?(\d+(?:\.\d+){0,2})", t)
    if not depuis and not jusqu:
        return None
    return (depuis.group(1) if depuis else None), (jusqu.group(1) if jusqu else None)


def entrees_support(ctx: Contexte) -> list[dict]:
    texte = ctx.texte(ctx.racine / SUPPORT)
    return lire_fiche_support(texte)[1] if texte else []


def defauts_support(entrees: list[dict]) -> list[str]:
    defauts = []
    for e in entrees:
        if a_completer(e.get('faire')):
            defauts.append(f'« {e["titre"]} » : champ « Faire » vide')
        if bornes_versions(e.get('versions', '')) is None:
            defauts.append(f'« {e["titre"]} » : « Versions » absent ou illisible (écrire « depuis 1.2 », « jusqu\'à 1.4 », « 1.0 à 1.3 » ou « toutes »)')
    return defauts


def codes_erreur(ctx: Contexte) -> list[str]:
    return sorted({c for p in code_de_l_outil(ctx) for c in RE_CODE_ERREUR.findall(texte_sans_module(ctx, p))})


def ecrire_support_json(ctx: Contexte, entete: dict[str, str], entrees: list[dict], codes: list[str]) -> None:
    """build/support.json : ce que l'assistant du support rassemble pour tous les outils (skill d'entretien)."""
    for e in entrees:
        e['depuis'], e['jusqua'] = bornes_versions(e.get('versions', '')) or (None, None)
    donnees = {'format': 1, 'outil': titre_outil(ctx), 'dossier': ctx.racine.name, 'version': ctx.version,
               'date': ctx.aujourdhui.isoformat(), 'niveau': ctx.niveau, 'format_outil': ctx.format,
               'entete': entete, 'entrees': entrees, 'codes': codes, 'nouveautes': section_changelog(ctx)[:4000]}
    (ctx.racine / 'build').mkdir(exist_ok=True)
    (ctx.racine / SUPPORT_JSON).write_text(json.dumps(donnees, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


def controle_support(ctx: Contexte) -> None:
    texte = ctx.texte(ctx.racine / SUPPORT)
    codes = codes_erreur(ctx)
    if texte is None:
        if ctx.niveau == NIVEAU_DURABLE and ctx.format != 'D':
            ctx.exiger(f'Fiche du support absente : {SUPPORT} (symptôme → causes → vérifier → faire → transmettre ; le support de la DSI répond à partir d\'elle)')
        elif codes:
            ctx.bilan.alerte(f'L\'outil affiche des messages d\'erreur codés ({", ".join(codes[:4])}) mais n\'a pas de fiche du support ({SUPPORT})')
        return
    entete, entrees = lire_fiche_support(texte)
    defauts = defauts_support(entrees)
    manquants = [c for c in codes if c not in texte]
    if len(entrees) < MINI_REPONSES_SUPPORT:
        ctx.exiger(f'Fiche du support : {len(entrees)} réponse(s) ; au moins {MINI_REPONSES_SUPPORT} attendues (« ### symptôme » puis ses champs)')
    for defaut in defauts[:6]:
        ctx.exiger('Fiche du support — ' + defaut)
    if manquants:
        ctx.exiger('Fiche du support : messages d\'erreur de l\'outil sans réponse : ' + ', '.join(manquants[:8]))
    if ctx.version:
        ecrire_support_json(ctx, entete, entrees, codes)
    if len(entrees) >= MINI_REPONSES_SUPPORT and not defauts and not manquants:
        ctx.bilan.reussi(f'Fiche du support : {len(entrees)} réponses, tous les messages d\'erreur couverts ({SUPPORT_JSON} à jour)')


# ================================================================ revue de sécurité (outil durable)
REVUE = 'docs/revue-securite.md'
RE_CONSTAT = re.compile(r'^RS-\d+$')


def lire_revue(ctx: Contexte) -> tuple[dict[str, str | None], list[list[str]]] | None:
    """Les champs d'en-tête et les constats (RS-xx) de la revue de sécurité ; None si elle n'existe pas."""
    texte = ctx.texte(ctx.racine / REVUE)
    if texte is None:
        return None
    champs = {nom: champ_fiche(texte, nom) for nom in ('Version revue', 'Date', 'Périmètre', 'Revue faite par', 'Résultat')}
    constats = [c + [''] * (8 - len(c)) for c in lignes_tableau(texte) if c and RE_CONSTAT.match(c[0].strip())]   # cases manquantes : vides
    return champs, constats


def revue_exigee(ctx: Contexte) -> bool:
    """Seul un outil durable passe la revue ; un document Grist n'a pas de code à relire (ses règles d'accès le sont)."""
    return ctx.niveau == NIVEAU_DURABLE and ctx.format != 'D'


def resume_revue(ctx: Contexte) -> str:
    """Une ligne pour le dossier de transmission."""
    if not revue_exigee(ctx):
        return 'non exigée pour Grist' if ctx.format == 'D' else 'non exigée à ce niveau'
    lu = lire_revue(ctx)
    if lu is None or a_completer(lu[0]['Version revue']):
        return 'à faire'
    champs, constats = lu
    return f"version {champs['Version revue']} · {len(constats)} constat(s) · {champs['Résultat'] or 'résultat non renseigné'}"


def _entete_revue(ctx: Contexte, champs: dict[str, str | None]) -> bool:
    """Vrai si l'en-tête est rempli et porte sur la version livrée ; sinon le dit et renvoie faux."""
    vides = [nom for nom, valeur in champs.items() if a_completer(valeur)]
    if vides:
        ctx.exiger(f'Revue de sécurité à faire ou à compléter ({REVUE}) : ' + ', '.join(vides))
        return False
    revue = re.search(r'\d+\.\d+\.\d+', champs['Version revue'] or '')
    if ctx.version and (not revue or revue.group(0) != ctx.version):
        ctx.exiger(f"Revue de sécurité faite pour la version {champs['Version revue']}, pas pour {ctx.version} : "
                   'revoir les changements depuis la version revue')
        return False
    return True


def _constat_en_ordre(ctx: Contexte, constat: list[str]) -> bool:
    """Un constat est corrigé, ou en exception notée ; le statut est la dernière case (une barre dans le texte ne le décale pas)."""
    numero, fichier, gravite, statut = constat[0], constat[1], constat[2], constat[-1]
    etat = statut.strip().lower()
    if not etat or etat.startswith('ouvert') or a_completer(statut):
        ctx.exiger(f'Revue de sécurité : {numero} ({gravite or "gravité ?"}, {fichier or "fichier ?"}) encore ouvert : '
                   'le corriger avec un test qui rejoue l\'attaque, ou noter une exception')
        return False
    if etat.startswith('exception'):
        ligne = ctx.ligne_derogation(numero)
        if ligne is None:
            ctx.exiger(f'Revue de sécurité : {numero} en exception, mais absent de docs/derogations.md (décideur, raison, date de revue)')
            return False
        if gravite.strip().lower().startswith('élev') and not re.search(r'cyber|rssi', ligne):
            ctx.bilan.alerte(f'Revue de sécurité : {numero}, faille de gravité élevée laissée en exception : c\'est à l\'équipe '
                             'cybersécurité d\'en décider, la nommer dans docs/derogations.md (references/revue-securite.md)')
    elif etat.startswith('corrig') and 'test' not in etat:
        ctx.bilan.alerte(f'Revue de sécurité : {numero} corrigé sans test cité (un défaut corrigé = un test ajouté)')
    return True


def controle_revue_securite(ctx: Contexte) -> None:
    """Outil durable : revue de sécurité de la version livrée, sans constat ouvert (references/revue-securite.md)."""
    if not revue_exigee(ctx):
        return                                             # voie courte : socle de sûreté ; Grist : règles d'accès relues
    lu = lire_revue(ctx)
    if lu is None:
        ctx.exiger(f'Revue de sécurité absente : {REVUE} (references/revue-securite.md : recherche puis contre-examen, '
                   'constats corrigés avec un test avant la livraison)')
        return
    champs, constats = lu
    if not _entete_revue(ctx, champs):
        return
    en_ordre = [_constat_en_ordre(ctx, c) for c in constats]
    if all(en_ordre):
        ctx.bilan.reussi(f"Revue de sécurité de la version {ctx.version} : {len(constats)} constat(s), aucun ouvert")


def controler(ctx: Contexte) -> None:
    controle_fichiers(ctx)
    controle_fichiers_livres(ctx)
    controle_donnees_personnes(ctx)
    controle_version(ctx)
    controle_regles(ctx)
    controle_tests(ctx)
    controle_code(ctx)
    controle_secrets(ctx)
    controle_reseau(ctx)
    controle_csp(ctx)
    controle_accessibilite(ctx)
    controle_assistant(ctx)
    controle_support(ctx)
    controle_revue_securite(ctx)
    controle_dates(ctx)
    requirements, verrous = controle_dependances(ctx)
    if ctx.format == 'B':
        controle_integration(ctx)
    controle_analyses(ctx, requirements, verrous)
    controle_composants(ctx)
    controle_suivi(ctx)
    controle_partage(ctx)
    controle_editeur(ctx)
    controle_classe(ctx)
    controle_non_regression(ctx)
    if ctx.bilan.exemptions:
        ctx.bilan.alerte(f'{len(ctx.bilan.exemptions)} exemption(s) de contrôle posée(s) dans le code : à relire par la cellule '
                         '(liste et raisons dans dist/bilan-fabrication.md)')
    fiche_dsi(ctx)


def main(argv: list[str]) -> int:
    options = lire_options(argv)
    ctx = preparer(options)
    controler(ctx)
    paquet = None
    if not ctx.bilan.erreurs and not options.sans_paquet and ctx.version:
        ecrire_inventaire(ctx)
        paquet = fabriquer_paquet(ctx)
    ecrire_bilan(ctx, paquet)
    ecrire_dossier(ctx, paquet)
    ecrire_fiche_registre(ctx, paquet)
    return afficher(ctx, paquet)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
