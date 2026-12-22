"""Fiche pour rejouer à la main les cas d'essai d'une skill (evals/evals.json).

À rejouer à chaque changement de la skill et à chaque nouvelle version de Claude : un modèle plus récent peut suivre
autrement la même consigne. Sans accès à l'API, les essais se font dans Claude, à la main : une conversation neuve
par cas, la skill activée, la demande collée telle quelle.

Usage : python3 fiche_essais_claude.py <dossier-de-la-skill> [--modele "Claude …"] [--sortie fiche.md]
                                      [--precedente evals/passages/ancienne.md] [--date AAAA-MM-JJ]

La fiche liste chaque cas (demande, fichiers à joindre, comportement attendu) avec « conforme » ou « écart » à cocher
et une note. La ranger dans evals/passages/AAAA-MM-JJ_<modèle>.md : avec --precedente, la fiche rappelle pour chaque cas
le résultat du passage précédent, pour voir ce qu'un changement de skill ou de modèle a déplacé.
Bibliothèque standard uniquement. Code de sortie 0.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import json
import pathlib
import re
import sys

for _flux in (sys.stdout, sys.stderr):          # consoles Windows : toujours écrire en UTF-8
    with contextlib.suppress(AttributeError, ValueError):
        _flux.reconfigure(encoding='utf-8', errors='replace')


def lire_cas(skill: pathlib.Path) -> tuple[str, str, list[dict]]:
    fichier = skill / 'evals' / 'evals.json'
    if not fichier.exists():
        sys.exit(f'Arrêt : {fichier} introuvable.')
    donnees = json.loads(fichier.read_text(encoding='utf-8'))
    texte = (skill / 'SKILL.md').read_text(encoding='utf-8') if (skill / 'SKILL.md').exists() else ''
    version = re.search(r'(?m)^\s*version:\s*"?([\d.]+)', texte)
    return donnees.get('skill_name', skill.name), version.group(1) if version else '?', donnees.get('evals', [])


def resultats_precedents(chemin: str | None) -> dict[str, str]:
    """Cas déjà joués : « ### Cas 3 » suivi d'une case cochée « [x] conforme » ou « [x] écart »."""
    if not chemin:
        return {}
    texte = pathlib.Path(chemin).read_text(encoding='utf-8')
    resultats = {}
    for bloc in re.split(r'(?m)^### Cas ', texte)[1:]:
        trouve = re.match(r'\s*([^\s—]+)', bloc)
        if trouve is None:                                  # titre « ### Cas » sans numéro : bloc ignoré
            continue
        numero = trouve.group(1)
        if re.search(r'(?i)\[x\]\s*conforme', bloc):
            resultats[numero] = 'conforme'
        elif re.search(r'(?i)\[x\]\s*écart', bloc):
            note = re.search(r'(?im)^- Note\s*:\s*(.+)$', bloc)
            resultats[numero] = 'écart' + (f' ({note.group(1).strip()[:120]})' if note else '')
    return resultats


def rediger(nom: str, version: str, cas: list[dict], modele: str, jour: datetime.date, avant: dict[str, str]) -> str:
    lignes = [f'# Passage des cas d\'essai — {nom} {version}', '',
              f'- Date : {jour.isoformat()}', f'- Modèle : {modele}', '- Par : À COMPLÉTER', '',
              'Pour chaque cas : conversation neuve, skill activée, demande collée telle quelle (et fichiers joints s\'il y en a).',
              'Cocher « conforme » si le comportement attendu est tenu sur l\'essentiel ; sinon « écart », avec une note courte.', '']
    for c in cas:
        numero = str(c.get('id', '?'))
        lignes += [f'### Cas {numero}', '', '> ' + str(c.get('prompt', '')).replace('\n', '\n> '), '']
        if c.get('files'):
            lignes += ['Fichiers à joindre : ' + ', '.join(c['files']), '']
        lignes += [f'Attendu : {c.get("expected_output", "")}', '']
        if numero in avant:
            lignes += [f'Passage précédent : {avant[numero]}', '']
        lignes += ['- [ ] conforme', '- [ ] écart', '- Note : ', '']
    lignes += ['## Bilan', '', f'- Cas conformes : … sur {len(cas)}', '- Écarts à corriger dans la skill (ou à signaler) : …',
               '- Décision : garder la version de la skill · corriger · attendre', '']
    return '\n'.join(lignes)


def main(argv: list[str]) -> int:
    analyseur = argparse.ArgumentParser(prog='fiche_essais_claude.py', description='Fiche de passage manuel des cas d\'essai d\'une skill.')
    analyseur.add_argument('skill', type=pathlib.Path, help='dossier de la skill (celui qui contient SKILL.md et evals/)')
    analyseur.add_argument('--modele', default='À COMPLÉTER (nom et version du modèle Claude utilisé)')
    analyseur.add_argument('--sortie', type=pathlib.Path, help='fichier Markdown à écrire (sinon : affiché)')
    analyseur.add_argument('--precedente', help='fiche d\'un passage précédent, pour comparer')
    analyseur.add_argument('--date', type=datetime.date.fromisoformat, default=None, metavar='AAAA-MM-JJ')
    options = analyseur.parse_args(argv)
    nom, version, cas = lire_cas(options.skill)
    fiche = rediger(nom, version, cas, options.modele, options.date or datetime.date.today(), resultats_precedents(options.precedente))
    if options.sortie:
        options.sortie.parent.mkdir(parents=True, exist_ok=True)
        options.sortie.write_text(fiche, encoding='utf-8')
        print(f'Fiche écrite : {options.sortie} ({len(cas)} cas)')
    else:
        print(fiche)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
