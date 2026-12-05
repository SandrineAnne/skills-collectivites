"""Rassemble les fiches du support et le dossier de tous les outils dans une seule page : l'assistant du support, 100 % local.

Usage : python3 assembler_support.py <outil-ou-dossier>... --sortie assistant-support.html
             [--fabrique CHEMIN] [--articles DOSSIER] [--synonymes FICHIER] [--titre "…"] [--date AAAA-MM-JJ]

Chaque argument est le dossier d'un outil (projet ou paquet décompressé), ou un dossier qui en contient plusieurs.
Pour chaque outil : build/support.json, écrit par fabriquer.py (contrôle 1.4 ou plus) à chaque contrôle ; à défaut,
docs/support.md, lu avec le fabriquer.py de la skill de fabrication. Les outils sans fiche sont listés.
S'y ajoute, quand ils existent, le dossier de fabrication de l'outil : les règles de la SPEC (RG-xx), chaque version du
CHANGELOG, et les sections des documents utiles au support (exploitation, fiche DSI, procédure d'installation, incidents,
décisions, composants, fichiers acceptés, périmètre, accessibilité). Jamais la grille de vigilance ni les dérogations
(sécurité), ni les modèles encore « À COMPLÉTER ».

Mise à jour au fil des versions : relancer ce script après chaque nouvelle version d'un outil (la revue des outils
le rappelle). Si la page de sortie existe déjà, ce qui a changé depuis (outils, versions, réponses ajoutées, modifiées
ou retirées) est écrit dans la nouvelle page et à l'écran ; l'ancienne page est gardée en .precedente.html.

Avec --articles : les réponses en CSV (une ligne par réponse, séparateur « ; », UTF-8), à importer dans la base de
connaissances de l'outil de tickets si la DSI le souhaite. Avec --synonymes : un groupe de mots par ligne
(« registre, inventaire, liste des outils »), le vocabulaire du support.

La page n'appelle rien sur le réseau et n'enregistre aucune question. Elle contient ce que disent les fiches, qui
peuvent citer des serveurs, des chemins et des commandes : elle reste réservée au support, jamais publiée aux agents.
Code de sortie : 0 si la page est écrite, 1 si aucun outil n'a été trouvé.
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import datetime
import html
import importlib.util
import json
import pathlib
import re
import shutil
import sys

for _flux in (sys.stdout, sys.stderr):          # consoles Windows : toujours écrire en UTF-8
    with contextlib.suppress(AttributeError, ValueError):
        _flux.reconfigure(encoding='utf-8', errors='replace')

ICI = pathlib.Path(__file__).resolve().parent
MODELE = ICI.parent / 'assets' / 'assistant-support' / 'modele.html'
RE_BASE = re.compile(r'(?s)<script type="application/json" id="base-support">(.*?)</script>')
CHAMPS = ('titre', 'depuis', 'jusqua', 'versions', 'motsCles', 'messages', 'symptome', 'causes', 'verifier', 'faire', 'reponse', 'transmettre', 'playbook')
PROFONDEUR = 3
DOCUMENTS = [('SPEC.md', 'SPEC'), ('docs/exploitation.md', 'Exploitation'), ('docs/fiche-dsi.md', 'Fiche DSI'),
             ('deploy/procedure-installation.md', 'Procédure d’installation'), ('docs/incidents.md', 'Incidents'),
             ('docs/decisions.md', 'Décisions'), ('docs/composants.md', 'Composants'), ('docs/entrees.md', 'Fichiers acceptés'),
             ('docs/perimetre.md', 'Périmètre'), ('docs/accessibilite.md', 'Accessibilité')]
RE_TITRE_MD = re.compile(r'^(#{2,4})\s+(.+?)\s*#*\s*$')
RE_VERSION_JOURNAL = re.compile(r'^##\s*\[?(\d+\.\d+\.\d+)\]?\s*(?:[—–-]\s*)?(.*)$')
TAILLE_PASSAGE = 2500


def lire(chemin: pathlib.Path) -> str:
    try:
        return chemin.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError):
        return ''


def trouver_fabrique(option: str | None) -> pathlib.Path:
    """La skill de fabrication : option --fabrique, ou dossier voisin (fabrique-outils, fabrique-appli-*)."""
    candidats = [pathlib.Path(option)] if option else sorted(p for p in ICI.parent.parent.glob('fabrique-*') if p.is_dir())
    for candidat in candidats:
        if (candidat / 'scripts' / 'fabriquer.py').exists() and (candidat / 'assets' / 'prise-en-main' / 'prise-en-main.js').exists():
            return candidat
    sys.exit('Arrêt : skill de fabrication introuvable (fabriquer.py et le module prise-en-main.js). L\'indiquer avec --fabrique CHEMIN.')


def charger_fabriquer(fabrique: pathlib.Path):
    """Le lecteur de fiches est celui du contrôle : une seule façon de lire une fiche du support."""
    spec = importlib.util.spec_from_file_location('fabriquer_reference', fabrique / 'scripts' / 'fabriquer.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module               # les dataclasses du contrôle retrouvent ainsi leur module
    spec.loader.exec_module(module)
    if not hasattr(module, 'lire_fiche_support'):
        sys.exit(f'Arrêt : le fabriquer.py de {fabrique} est trop ancien pour lire les fiches du support (contrôle 1.4 ou plus attendu).')
    return module


def est_outil(dossier: pathlib.Path) -> bool:
    return (dossier / 'VERSION').exists() and ((dossier / 'README.md').exists() or (dossier / 'SPEC.md').exists())


def trouver_outils(chemins: list[pathlib.Path]) -> list[pathlib.Path]:
    trouves: list[pathlib.Path] = []

    def parcourir(dossier: pathlib.Path, profondeur: int) -> None:
        if est_outil(dossier):
            trouves.append(dossier)
            return
        if profondeur < PROFONDEUR:
            for sous in sorted(p for p in dossier.iterdir() if p.is_dir() and not p.name.startswith(('.', '_'))):
                parcourir(sous, profondeur + 1)

    for chemin in chemins:
        if chemin.is_dir():
            parcourir(chemin.resolve(), 0)
    return sorted(set(trouves), key=lambda p: p.name)


def nom_outil(dossier: pathlib.Path) -> str:
    m = re.search(r'(?m)^#\s*(.+)$', lire(dossier / 'README.md'))
    return m.group(1).strip() if m else dossier.name


def section_changelog(dossier: pathlib.Path) -> str:
    m = re.search(r'(?ms)^##\s*\[?\d+\.\d+\.\d+.*?(?=^##\s*\[?\d+\.\d+\.\d+|\Z)', lire(dossier / 'CHANGELOG.md'))
    return m.group(0).strip()[:4000] if m else ''


def depuis_markdown(dossier: pathlib.Path, fabriquer, version: str, aujourdhui: datetime.date) -> dict:
    entete, entrees = fabriquer.lire_fiche_support(lire(dossier / 'docs' / 'support.md'))
    for e in entrees:
        e['depuis'], e['jusqua'] = fabriquer.bornes_versions(e.get('versions', '')) or (None, None)
    return {'outil': nom_outil(dossier), 'version': version, 'date': aujourdhui.isoformat(), 'entete': entete,
            'entrees': entrees, 'codes': [], 'nouveautes': section_changelog(dossier)}


def lire_outil(dossier: pathlib.Path, fabriquer, aujourdhui: datetime.date, remarques: list[str]) -> dict | None:
    version = lire(dossier / 'VERSION').strip()
    donnees = None
    with contextlib.suppress(json.JSONDecodeError):
        donnees = json.loads(lire(dossier / 'build' / 'support.json') or 'null')
    if donnees and donnees.get('version') != version:
        remarques.append(f'{dossier.name} : build/support.json date de la version {donnees.get("version")}, l\'outil est en {version} '
                         '(relancer build/fabriquer.py) ; docs/support.md est lu à la place')
        donnees = None
    if not donnees and (dossier / 'docs' / 'support.md').exists():
        donnees = depuis_markdown(dossier, fabriquer, version, aujourdhui)
    if not donnees:
        remarques.append(f'{dossier.name} : pas de fiche du support (docs/support.md) — l\'outil n\'apparaît que par son nom')
        return {'dossier': dossier.name, 'nom': nom_outil(dossier), 'version': version, 'date': aujourdhui.isoformat(),
                'entete': {}, 'entrees': [], 'codes': [], 'nouveautes': section_changelog(dossier)}
    vides = [e.get('titre', '?') for e in donnees.get('entrees', []) if not str(e.get('faire') or '').strip() or 'COMPLÉTER' in str(e.get('faire'))]
    if vides:
        remarques.append(f'{dossier.name} : réponse(s) sans « Faire » : {", ".join(vides[:4])}')
    return {'dossier': dossier.name, 'nom': donnees.get('outil') or nom_outil(dossier), 'version': version,
            'date': donnees.get('date') or aujourdhui.isoformat(), 'entete': donnees.get('entete') or {},
            'entrees': [{k: e.get(k) for k in CHAMPS if e.get(k) not in (None, '')} for e in donnees.get('entrees', [])],
            'codes': donnees.get('codes') or [], 'nouveautes': donnees.get('nouveautes') or ''}


RE_A_REMPLIR = re.compile(
    r'COMPLÉTER'                                   # mention du modèle
    r'|^\s*Version documentée\s*:'
    r'|<[^<>]*\s[^<>]*>'                            # texte à remplacer : <une ligne>, <hôte et raison>
    r'|^\s*[-*]\s[^|]*:\s*$'                        # champ resté vide : « - Profils et nombre : »
    r'|^\s*[-*]\s[^|:]*:[^|]*(\s\|\s[^|]*)+$'        # choix non fait : « - Rustine : non | oui »
    r'|^\s*([-*]|\d+\.)?\s*…'                        # exemple à remplacer : « 1. … (3 à 7 étapes) »
    r'|:\s*…\s*$')


def utile(texte: str, minimum: int = 25) -> str:
    """Le texte d'une section sans les lignes de modèle, ou '' s'il n'apporte rien au support."""
    texte = re.sub(r'(?s)<!--.*?-->', '', texte)
    lignes = [ligne for ligne in texte.splitlines() if not RE_A_REMPLIR.search(re.sub(r'`[^`]*`', '', ligne))]
    texte = re.sub(r'\n{3,}', '\n\n', '\n'.join(lignes)).strip()
    if len(re.sub(r'[\s*#|:.-]', '', re.sub(r'(?m)^#+.*$', '', texte))) < minimum:
        return ''
    return texte[:TAILLE_PASSAGE] + (' …' if len(texte) > TAILLE_PASSAGE else '')


def sections(texte: str) -> list[tuple[str, str]]:
    trouvees: list[tuple[str, list[str]]] = []
    for ligne in texte.splitlines():
        m = RE_TITRE_MD.match(ligne)
        if m:
            trouvees.append((re.sub(r'[*_`]', '', m.group(2)).strip(), []))
        elif trouvees:
            trouvees[-1][1].append(ligne)
    return [(titre, '\n'.join(corps)) for titre, corps in trouvees]


def lire_dossier(dossier: pathlib.Path, fabriquer) -> dict:
    """Règles de la SPEC, versions du CHANGELOG et sections des documents utiles au support, s'ils existent."""
    spec = lire(dossier / 'SPEC.md')
    regles = [{'id': m.group(1), 'texte': m.group(2).strip()} for m in fabriquer.RE_RG_DEF.finditer(spec)
              if m.group(2).strip() and 'supprimée' not in m.group(2).lower() and not RE_A_REMPLIR.search(re.sub(r'`[^`]*`', '', m.group(2)))]
    versions, courante = [], None
    for ligne in lire(dossier / 'CHANGELOG.md').splitlines():
        m = RE_VERSION_JOURNAL.match(ligne)
        if m:
            courante = {'version': m.group(1), 'date': m.group(2).strip(' []'), 'lignes': []}
            versions.append(courante)
        elif courante is not None and not ligne.startswith('# '):
            courante['lignes'].append(ligne)
    versions = [{'version': v['version'], 'date': v['date'], 'texte': t} for v in versions if (t := utile('\n'.join(v['lignes']), minimum=8))]
    passages = []
    for fichier, libelle in DOCUMENTS:
        for titre, corps in sections(lire(dossier / fichier)):
            texte = utile(corps)
            if fichier == 'SPEC.md' and fabriquer.RE_RG_DEF.search(corps):
                continue                                   # les règles sont déjà une par une
            if re.search(r'(?i)vigilance|dérogation', titre):
                continue                                   # réservées à l'équipe cybersécurité et à la cellule
            if texte and not texte.startswith('```'):           # un bloc de code seul s'adresse au développeur
                passages.append({'doc': libelle, 'fichier': fichier, 'titre': titre, 'texte': texte})
    return {'regles': regles, 'versions': versions, 'passages': passages}


def lire_base(sortie: pathlib.Path) -> dict | None:
    m = RE_BASE.search(lire(sortie))
    if not m:
        return None
    with contextlib.suppress(json.JSONDecodeError):
        return json.loads(m.group(1))
    return None


def changements_outil(avant: dict, apres: dict) -> list[str]:
    lignes = []
    if avant.get('version') != apres['version']:
        lignes.append(f'{apres["nom"]} : version {avant.get("version")} → {apres["version"]}')
    docs = sorted({d['doc'] for d in apres.get('passages', []) if d not in avant.get('passages', [])}
                  | {d['doc'] for d in avant.get('passages', []) if d not in apres.get('passages', [])})
    if apres.get('regles', []) != avant.get('regles', []):
        docs = ['SPEC (règles)'] + [d for d in docs if d != 'SPEC']
    if docs:
        lignes.append(f'{apres["nom"]} : dossier mis à jour ({", ".join(docs)})')
    anciennes = {e['titre']: e for e in avant.get('entrees', [])}
    nouvelles = {e['titre']: e for e in apres['entrees']}
    lignes += [f'{apres["nom"]} : nouvelle réponse « {t} »' for t in sorted(nouvelles.keys() - anciennes.keys())]
    lignes += [f'{apres["nom"]} : réponse retirée « {t} »' for t in sorted(anciennes.keys() - nouvelles.keys())]
    lignes += [f'{apres["nom"]} : réponse modifiée « {t} »' for t in sorted(nouvelles.keys() & anciennes.keys()) if nouvelles[t] != anciennes[t]]
    return lignes


def changements(avant: dict, apres: dict) -> list[str]:
    a = {o['dossier']: o for o in avant.get('outils', [])}
    n = {o['dossier']: o for o in apres['outils']}
    lignes = [f'Nouvel outil : {n[d]["nom"]} (version {n[d]["version"]})' for d in sorted(n.keys() - a.keys())]
    lignes += [f'Outil retiré de la base : {a[d]["nom"]}' for d in sorted(a.keys() - n.keys())]
    for d in sorted(n.keys() & a.keys()):
        lignes += changements_outil(a[d], n[d])
    return lignes


def lire_synonymes(chemin: str | None) -> list[str]:
    if not chemin:
        return []
    return [' '.join(x.strip() for x in ligne.split(',') if x.strip()) for ligne in lire(pathlib.Path(chemin)).splitlines()
            if ligne.strip() and not ligne.lstrip().startswith('#')]


def ecrire_page(sortie: pathlib.Path, base: dict, module_js: str, titre: str) -> None:
    donnees = json.dumps(base, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    page = lire(MODELE).replace('@TITRE@', html.escape(titre)).replace('@BASE@', donnees).replace('@MODULE@', module_js)
    if sortie.exists():
        shutil.copy2(sortie, sortie.with_name(sortie.stem + '.precedente.html'))
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(page, encoding='utf-8')


def versions_texte(e: dict) -> str:
    if e.get('depuis') and e.get('jusqua'):
        return f'{e["depuis"]} à {e["jusqua"]}'
    if e.get('depuis'):
        return f'depuis {e["depuis"]}'
    return f'jusqu\'à {e["jusqua"]}' if e.get('jusqua') else 'toutes'


def ecrire_articles(dossier: pathlib.Path, base: dict) -> pathlib.Path:
    dossier.mkdir(parents=True, exist_ok=True)
    cible = dossier / f'articles-support_{base["genere"]}.csv'
    colonnes = ['outil', 'dossier', 'version_en_service', 'versions_concernees', 'titre', 'mots_cles', 'messages', 'ce_que_dit_l_agent',
                'causes', 'verifier', 'faire', 'reponse_a_l_agent', 'transmettre_a', 'procedure']
    with cible.open('w', encoding='utf-8-sig', newline='') as flux:
        ecrivain = csv.writer(flux, delimiter=';')
        ecrivain.writerow(colonnes)
        for o in base['outils']:
            for e in o['entrees']:
                ecrivain.writerow([o['nom'], o['dossier'], o['version'], versions_texte(e), e.get('titre', ''), e.get('motsCles', ''),
                                   e.get('messages', ''), e.get('symptome', ''), e.get('causes', ''), e.get('verifier', ''), e.get('faire', ''),
                                   e.get('reponse', ''), e.get('transmettre', ''), e.get('playbook', '')])
    return cible


def lire_options(argv: list[str]) -> argparse.Namespace:
    analyseur = argparse.ArgumentParser(prog='assembler_support.py', description='Assemble l\'assistant du support à partir des fiches des outils.')
    analyseur.add_argument('chemins', nargs='+', type=pathlib.Path, help='dossiers d\'outils, ou dossiers qui en contiennent')
    analyseur.add_argument('--sortie', required=True, type=pathlib.Path, help='page à écrire (ex. assistant-support.html)')
    analyseur.add_argument('--fabrique', help='skill de fabrication (par défaut : dossier voisin)')
    analyseur.add_argument('--articles', type=pathlib.Path, help='écrit aussi les réponses en CSV dans ce dossier')
    analyseur.add_argument('--synonymes', help='fichier : un groupe de synonymes par ligne, séparés par des virgules')
    analyseur.add_argument('--titre', default='Assistant du support — outils maison')
    analyseur.add_argument('--date', type=datetime.date.fromisoformat, default=None, metavar='AAAA-MM-JJ')
    return analyseur.parse_args(argv)


def afficher(base: dict, remarques: list[str], lignes: list[str], sortie: pathlib.Path, articles: pathlib.Path | None) -> None:
    total = sum(len(o['entrees']) for o in base['outils'])
    passages = sum(len(o.get('regles', [])) + len(o.get('versions', [])) + len(o.get('passages', [])) for o in base['outils'])
    print(f'Assistant du support : {len(base["outils"])} outil(s), {total} réponse(s) du support, {passages} passage(s) des dossiers → {sortie}')
    if articles:
        print(f'Articles pour l\'outil de tickets : {articles}')
    print(f'\nCe qui a changé depuis la base précédente ({len(lignes)}) :' if lignes else '\nAucun changement depuis la base précédente.')
    for ligne in lignes:
        print('  · ' + ligne)
    for remarque in remarques:
        print('  ! ' + remarque)
    print('\nPage réservée au support : elle peut citer des serveurs et des commandes. La déposer là où seul le support y accède.')


def main(argv: list[str]) -> int:
    options = lire_options(argv)
    aujourdhui = options.date or datetime.date.today()
    fabrique = trouver_fabrique(options.fabrique)
    fabriquer = charger_fabriquer(fabrique)
    outils = trouver_outils(options.chemins)
    if not outils:
        print('Aucun outil trouvé (un outil = un dossier avec VERSION et README.md).')
        return 1
    remarques: list[str] = []
    base = {'format': 2, 'genere': aujourdhui.isoformat(), 'synonymes': lire_synonymes(options.synonymes),
            'outils': [lire_outil(d, fabriquer, aujourdhui, remarques) | lire_dossier(d, fabriquer) for d in outils]}
    precedente = lire_base(options.sortie)
    lignes = changements(precedente, base) if precedente else []
    if lignes:
        base['changements'] = {'depuis': precedente.get('genere'), 'lignes': lignes}
    elif precedente and precedente.get('changements'):
        base['changements'] = precedente['changements']
    module_js = lire(fabrique / 'assets' / 'prise-en-main' / 'prise-en-main.js')
    ecrire_page(options.sortie, base, module_js, options.titre)
    articles = ecrire_articles(options.articles, base) if options.articles else None
    afficher(base, remarques, lignes, options.sortie, articles)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
