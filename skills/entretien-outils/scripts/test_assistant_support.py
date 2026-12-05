"""Test navigateur de la page de l'assistant du support (assemblée par assembler_support.py).

Usage : python3 test_assistant_support.py <assistant-support.html> [--navigateurs chromium,firefox,webkit]
      (nécessite playwright + le navigateur : pip install playwright && playwright install chromium)

Les questions d'essai sont tirées de la page elle-même (un code d'erreur, une règle de la SPEC, une version du journal),
quelle que soit la base. Vérifie : accueil de la mascotte avec des sujets ; un code d'erreur mène à la réponse du support,
avec « Faire » et la réponse à copier ; une règle et une version du journal mènent au dossier de l'outil ; le choix de la
version de l'agent écarte les réponses qui ne la concernent pas ; une question hors sujet obtient un aveu, est notée et
s'exporte ; la question tapée s'affiche comme du texte ; écran de 320 px utilisable ; aucune requête réseau ; aucune
erreur JavaScript. Un navigateur demandé mais absent est « non testé », jamais réussi. Code de sortie 0 si tout est bon.
"""
from __future__ import annotations

import argparse
import contextlib
import pathlib
import sys

for _flux in (sys.stdout, sys.stderr):          # consoles Windows : toujours écrire en UTF-8
    with contextlib.suppress(AttributeError, ValueError):
        _flux.reconfigure(encoding='utf-8', errors='replace')

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sys.exit('Arrêt : Playwright absent (pip install playwright && playwright install chromium).')

DERNIERE = "(()=>{const b=[...document.querySelectorAll('#fil .bulle')].pop(); return b?b.textContent:''})()"
HORS_SUJET = 'quelle sera la météo à Tombouctou demain'
INJECTION = '<img src=x onerror="window.__pirate=1">'


class Essai:
    def __init__(self, navigateur, url: str) -> None:
        self.contexte = navigateur.new_context(viewport={'width': 1200, 'height': 860}, accept_downloads=True)
        self.sortantes: list[str] = []
        self.erreurs: list[str] = []
        self.echecs: list[str] = []
        self.contexte.route('**/*', self.filtrer)
        self.page = self.contexte.new_page()
        self.page.on('pageerror', lambda e: self.erreurs.append(str(e)))
        self.page.goto(url)
        self.page.wait_for_timeout(400)
        self.base = self.page.evaluate('window.AssistantSupport.base')

    def filtrer(self, route) -> None:
        if route.request.url.startswith(('http://', 'https://')):
            self.sortantes.append(route.request.url)
            route.abort()
        else:
            route.continue_()

    def verifier(self, condition: bool, libelle: str) -> None:
        print(('  ✓ ' if condition else '  ✗ ') + libelle)
        if not condition:
            self.echecs.append(libelle)

    def poser(self, question: str) -> str:
        self.page.fill('#q', question)
        self.page.keyboard.press('Enter')
        self.page.wait_for_timeout(200)
        return self.page.evaluate(DERNIERE)

    def accueil(self) -> None:
        sujets = self.page.locator('#fil .puces button').count()
        self.verifier(self.page.locator('#fil .ligne svg').count() >= 1 and sujets >= 1, f'accueil par la mascotte, {sujets} sujet(s) proposé(s)')
        self.verifier(self.page.get_attribute('#fil', 'role') == 'log' and self.page.locator('label[for="q"]').count() == 1,
                      'conversation annoncée aux lecteurs d’écran, zone de question étiquetée')

    def code_erreur(self) -> None:
        codes = [(o, e) for o in self.base['outils'] for e in o.get('entrees', []) if 'E-' in (e.get('messages') or '')]
        if not codes:
            print('  · aucun code d’erreur dans la base : essai non fait')
            return
        e = codes[0][1]
        code = next(m for m in e['messages'].replace(':', ' ').split() if m.startswith('E-'))
        texte = self.poser(code)
        self.verifier('Fiche du support' in texte and e['titre'] in texte and 'Faire' in texte, f'le code {code} mène à « {e["titre"]} », avec « Faire »')
        if e.get('reponse'):
            self.verifier(self.page.locator('#fil .ligne').last.locator('button', has_text='Copier la réponse').count() == 1,
                          'la réponse pour l’agent se copie en un clic')

    def dossier(self) -> None:
        regles = [(o, g) for o in self.base['outils'] for g in o.get('regles', [])]
        versions = [(o, v) for o in self.base['outils'] for v in o.get('versions', [])]
        if regles:
            o, g = regles[0]
            texte = self.poser(f'{g["id"]} {o["nom"]}')
            self.verifier('SPEC' in texte and g['id'] in texte, f'la règle {g["id"]} de « {o["nom"]} » vient de la SPEC')
        if versions:
            o, v = versions[0]
            texte = self.poser(f'qu’est-ce qui a changé dans la version {v["version"]} de {o["nom"]}')
            self.verifier('Journal des versions' in texte and v['version'] in texte, f'la version {v["version"]} vient du journal des versions')
        if not regles and not versions:
            print('  · aucun dossier (SPEC, CHANGELOG) dans la base : essai non fait')

    def version_agent(self) -> None:
        for io, o in enumerate(self.base['outils']):
            bornees = [e for e in o.get('entrees', []) if e.get('jusqua')]
            if not bornees:
                continue
            e = bornees[0]
            self.page.select_option('#outil', str(io))
            self.page.wait_for_timeout(100)
            self.page.select_option('#version', o['version'])
            self.page.wait_for_timeout(100)
            trouves = self.page.evaluate('q => AssistantSupport.chercher(q)', e['titre'])
            absent = all(t['titre'] != e['titre'] for t in trouves)
            self.page.select_option('#version', e['jusqua'])
            self.page.wait_for_timeout(100)
            trouves = self.page.evaluate('q => AssistantSupport.chercher(q)', e['titre'])
            present = any(t['titre'] == e['titre'] for t in trouves)
            self.verifier(absent and present, f'« {e["titre"]} » (jusqu’à {e["jusqua"]}) : écartée en {o["version"]}, proposée en {e["jusqua"]}')
            self.page.select_option('#outil', '')
            return
        print('  · aucune réponse limitée à d’anciennes versions : essai non fait')

    def aveu(self) -> None:
        texte = self.poser(HORS_SUJET)
        self.verifier('pas de réponse sûre' in texte and self.page.text_content('#nb-sans') == '1', 'question hors sujet : aveu, et question notée pour le référent')
        self.page.click('#voir-sans')
        self.page.wait_for_timeout(150)
        with self.page.expect_download() as telechargement:
            self.page.locator('#fil .ligne').last.locator('button', has_text='Exporter').click()
        contenu = pathlib.Path(telechargement.value.path()).read_text(encoding='utf-8')
        self.verifier('Tombouctou' in contenu, 'les questions sans réponse s’exportent en fichier texte, sans réseau')
        self.poser(INJECTION)
        self.verifier(not self.page.evaluate("window.__pirate === 1 || !!document.querySelector('#fil .moi img')"), 'la question tapée s’affiche comme du texte')

    def petit_ecran(self) -> None:
        self.page.set_viewport_size({'width': 320, 'height': 568})
        self.page.wait_for_timeout(150)
        boite = self.page.locator('#q').bounding_box()
        self.verifier(bool(boite) and boite['x'] >= 0 and boite['x'] + boite['width'] <= 320 and boite['y'] + boite['height'] <= 568,
                      'écran de 320 px : la zone de question reste visible et utilisable')

    def derouler(self) -> list[str]:
        for etape in (self.accueil, self.code_erreur, self.dossier, self.version_agent, self.aveu, self.petit_ecran):
            etape()
        self.verifier(not self.sortantes, f'aucune requête réseau ({len(self.sortantes)})')
        self.verifier(not self.erreurs, 'aucune erreur JavaScript' + (f' : {self.erreurs[0][:120]}' if self.erreurs else ''))
        self.contexte.close()
        return self.echecs


def main(argv: list[str]) -> int:
    analyseur = argparse.ArgumentParser(prog='test_assistant_support.py', description='Test navigateur de l’assistant du support.')
    analyseur.add_argument('page', type=pathlib.Path)
    analyseur.add_argument('--navigateurs', default='chromium')
    options = analyseur.parse_args(argv)
    if not options.page.exists():
        sys.exit(f'Arrêt : page introuvable : {options.page}')
    echecs, non_testes = [], []
    with sync_playwright() as playwright:
        for nom in [n.strip() for n in options.navigateurs.split(',') if n.strip()]:
            try:
                navigateur = getattr(playwright, nom).launch()
            except Exception as erreur:              # navigateur absent : signalé, jamais compté comme réussi
                non_testes.append(f'{nom} ({str(erreur).splitlines()[0][:80]})')
                continue
            print(f'\n— {nom}')
            echecs += [f'{nom} : {e}' for e in Essai(navigateur, options.page.resolve().as_uri()).derouler()]
            navigateur.close()
    for n in non_testes:
        print(f'\n  ⚠ NON TESTÉ : {n}')
    print('\nRÉSULTAT :', 'tout est bon' if not echecs else f'{len(echecs)} point(s) à corriger', f'· non testé(s) : {len(non_testes)}' if non_testes else '')
    return 0 if not echecs and not non_testes else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
