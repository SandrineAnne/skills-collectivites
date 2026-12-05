"""Test navigateur de la prise en main intégrée (module prise-en-main.js de fabrique-outils).

Usage : python3 test_prise_en_main.py <page.html | URL> [--reseau-autorise hote1,hote2]
             [--navigateurs chromium,firefox,webkit] [--questions questions.md]
      (nécessite playwright + le navigateur : pip install playwright && playwright install chromium)

Vérifie, sur grand écran (1440 px) puis sur téléphone (390 px), dans chaque navigateur demandé :
  - chaque cible data-tuto des étapes existe dans la page ;
  - la fenêtre d'accueil s'ouvre seule à la toute première ouverture, et plus jamais ensuite, même fermée sans visite ;
  - si le navigateur ne peut rien retenir (stratégie de poste), rien ne s'ouvre seul et le bouton reste là ;
  - la visite complète : bulle toujours entière à l'écran et sans recouvrir la zone éclairée ;
  - Échap ferme la visite, le bouton « ? Prise en main » la relance ;
  - chaque chapitre du guide s'ouvre ;
  - le contour de focus clavier garde au moins 3 contre 1 avec son fond, en thème clair et en thème sombre ;
  - à la fermeture d'une fenêtre (accueil, nouveautés) ou de la visite, le focus revient au bouton qui l'a ouverte
    (au bouton « ? Prise en main » quand la fenêtre s'est ouverte seule) ;
  - au clavier, Tab reste dans la bulle de la visite, Échap la ferme ;
  - sur un écran minuscule (320 × 256, un écran de 1280 × 1024 zoomé à 400 %) avec un texte d'étape très long,
    la bulle reste entière à l'écran, son texte défile et le bouton « Suivant » reste cliquable ;
  - rien du tutoriel n'apparaît à l'impression de l'outil ;
  - l'encadré « Nouveautés » apparaît après une mise à jour (si l'application en déclare) ;
  - assistant « Une question ? » (s'il est activé) : s'ouvre et se ferme au clavier, propose des sujets, répond,
    avoue quand il ne sait pas, « Montre-moi » éclaire l'écran puis y revient, la question tapée n'est ni
    interprétée comme du code ni enregistrée, panneau utilisable sur un écran minuscule, absent de l'impression ;
    avec --questions : chaque question d'essai mène à la réponse attendue (fichier : « - question → réponse attendue »,
    ou « → aucune » quand l'assistant doit dire qu'il ne sait pas) ;
  - aucune requête vers l'extérieur (hors hôtes déclarés avec --reseau-autorise) ;
  - aucune erreur JavaScript.
Un navigateur demandé mais non installé est signalé « non testé » (jamais compté comme réussi).
Code de sortie 0 si tout est bon, 1 sinon.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import pathlib
import re
import sys
from urllib.parse import urlparse

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sys.exit("Arrêt : Playwright n'est pas installé. Installer avec : pip install playwright && playwright install chromium")

for _flux in (sys.stdout, sys.stderr):          # consoles Windows : toujours écrire en UTF-8
    with contextlib.suppress(AttributeError, ValueError):
        _flux.reconfigure(encoding='utf-8', errors='replace')

ECRANS = ((1440, 900), (390, 780))
MINI_ECRAN = (320, 256)                           # 1280 × 1024 zoomé à 400 %
CONTRASTE_MINI = 3.0                              # WCAG 1.4.11 / RGAA 10.7 : indicateur de focus
TEXTE_LONG = ''.join('<p>Ce texte d’étape est volontairement très long pour vérifier qu’il défile dans la bulle sans la faire sortir de l’écran. '
                     'Une deuxième phrase prolonge encore le propos. Une troisième phrase ferme le paragraphe.</p>' for _ in range(4))
# Avant le chargement de la page : allonge le texte de chaque étape de la configuration passée à PriseEnMain.init
ALLONGER_ETAPES = '''(texte => { let module;
  Object.defineProperty(window, 'PriseEnMain', { configurable: true, get: () => module, set: m => {
    const init = m.init; m.init = config => { config.etapes.forEach(e => { e.texte = texte; }); return init(config); }; module = m; } });
})(%s)'''
LARGEUR_MENU_GUIDE = 760
# donne le focus à l'élément puis relève la couleur de son contour et la couleur du fond derrière lui
MESURE_FOCUS = """(sel)=>{const e=document.querySelector(sel); if(!e) return null; e.focus(); const cs=getComputedStyle(e);
  let f=e.parentElement, fond=null;
  while(f){const c=getComputedStyle(f).backgroundColor, m=c.match(/[\\d.]+/g); if(m&&(m.length<4||+m[3]>0)){fond=c;break} f=f.parentElement}
  return {couleur:cs.outlineColor, style:cs.outlineStyle, fond:fond||'rgb(255, 255, 255)'}}"""
ATTRIBUTS_BULLE = """(()=>{const b=document.getElementById('pem-bulle'), t=document.getElementById(b.getAttribute('aria-labelledby')||'');
  return {role:b.getAttribute('role'), modal:b.getAttribute('aria-modal'), titre:!!t&&t.textContent.trim().length>0}})()"""
FOCUS_DANS_BULLE = "document.getElementById('pem-bulle').contains(document.activeElement)"
HAUT_BULLE = "Math.round(document.getElementById('pem-bulle').getBoundingClientRect().top)"
TEXTE_QUI_DEFILE = "(()=>{const t=document.querySelector('#pem-bulle .pem-texte'); return t.scrollHeight>t.clientHeight})()"
ACTIF = "(()=>{const a=document.activeElement; return a.getAttribute('data-tuto')||a.id||a.tagName})()"
# navigateur qui ne peut rien retenir : toute lecture ou écriture de localStorage échoue, comme sous certaines stratégies de poste
MEMOIRE_BLOQUEE = """Object.defineProperty(window, 'localStorage', { configurable: true, get() { throw new DOMException('bloqué', 'SecurityError'); } });"""
INJECTION = '<img src=x onerror="window.__pirate=1"><b>gras</b>'
HORS_SUJET = 'quelle sera la météo à Tombouctou demain'
ASSISTANT_DANS_ECRAN = """(()=>{const r=document.getElementById('pem-as').getBoundingClientRect(), q=document.getElementById('pem-as-q').getBoundingClientRect(),
  e=document.querySelector('.pem-as-envoyer').getBoundingClientRect();
  return r.top>=0&&r.left>=0&&r.right<=innerWidth+1&&r.bottom<=innerHeight+1&&q.bottom<=innerHeight&&e.right<=innerWidth&&q.width>=80})()"""
DERNIERE_REPONSE = "(()=>{const b=[...document.querySelectorAll('#pem-as-fil .pem-as-lui')].pop(); return b?b.textContent:''})()"
BULLE = """(()=>{const t=document.getElementById('pem-trou').getBoundingClientRect(), b=document.getElementById('pem-bulle').getBoundingClientRect();
  const vide=t.width<2||t.height<2;
  return {titre:document.getElementById('pem-titre-etape').textContent,
          recouvre:!vide && !(b.right<=t.left||b.left>=t.right||b.bottom<=t.top||b.top>=t.bottom),
          entiere:b.left>=0&&b.top>=0&&b.right<=innerWidth&&b.bottom<=innerHeight}})()"""


def luminance(couleur: str) -> float:
    """Luminance relative WCAG d'une couleur « rgb(r, g, b) » ou « rgba(r, g, b, a) »."""
    composantes = []
    for brut in re.findall(r'[\d.]+', couleur)[:3]:
        c = float(brut) / 255
        composantes.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * composantes[0] + 0.7152 * composantes[1] + 0.0722 * composantes[2]


def contraste(a: str, b: str) -> float:
    clair, sombre = sorted((luminance(a), luminance(b)), reverse=True)
    return (clair + 0.05) / (sombre + 0.05)


class Essai:
    """Un passage complet du tutoriel sur une taille d'écran."""

    def __init__(self, navigateur, url: str, autorises: set[str], largeur: int, hauteur: int, questions: list[dict] | None = None):
        self.url, self.largeur, self.questions = url, largeur, questions or []
        self.echecs: list[str] = []
        self.sortantes: list[str] = []
        self.erreurs: list[str] = []
        hote_page = urlparse(url).hostname if url.startswith('http') else None
        self.contexte = navigateur.new_context(viewport={'width': largeur, 'height': hauteur})

        def filtre(route) -> None:                    # toute requête vers l'extérieur est bloquée et signalée
            adresse = urlparse(route.request.url)
            if adresse.scheme in ('http', 'https') and adresse.hostname not in autorises and adresse.hostname != hote_page:
                self.sortantes.append(route.request.url)
                route.abort()
            else:
                route.continue_()

        self.contexte.route('**/*', filtre)
        self.page = self.contexte.new_page()
        self.page.on('pageerror', lambda erreur: self.erreurs.append(str(erreur)))

    def verifier(self, condition: bool, libelle: str) -> None:
        print(('  ✓ ' if condition else '  ✗ ') + libelle)
        if not condition:
            self.echecs.append(libelle)

    def attendre(self, millisecondes: int) -> None:
        self.page.wait_for_timeout(millisecondes)

    def ouverture(self) -> None:
        self.page.goto(self.url)
        self.attendre(900)
        manquantes = self.page.evaluate('PriseEnMain.verifierCibles()')
        self.verifier(not manquantes, 'cibles des étapes présentes' + (f' (manquantes : {manquantes})' if manquantes else ''))
        self.verifier(self.page.is_visible('#pem-accueil'), 'accueil ouvert à la première ouverture')

    def visite(self) -> None:
        self.page.click('#pem-go-visite')
        self.attendre(400)
        prevues = self.page.evaluate('PriseEnMain.etat().etapes')
        vues, a_revoir = 0, []
        for _ in range(prevues + 2):                  # marge : des étapes masquées peuvent être sautées
            if not self.page.is_visible('#pem-visite'):
                break
            self.attendre(350)
            bulle = self.page.evaluate(BULLE)
            vues += 1
            if bulle['recouvre'] or not bulle['entiere']:
                a_revoir.append(bulle['titre'])
            self.page.click('#pem-suiv')
        self.attendre(300)
        self.verifier(vues >= 1 and not self.page.is_visible('#pem-visite'), f'visite parcourue jusqu’au bout ({vues} étape(s) affichée(s) sur {prevues})')
        self.verifier(not a_revoir, 'bulle entière et sans recouvrement' + (f' (à revoir : {a_revoir})' if a_revoir else ''))

    def relance(self) -> None:
        self.page.reload()
        self.attendre(900)
        self.verifier(not self.page.is_visible('#pem-accueil'), 'accueil non reproposé au lancement suivant')
        self.page.click('[data-tuto="aide"]')
        self.attendre(200)
        self.verifier(self.page.is_visible('#pem-accueil'), 'le bouton « ? Prise en main » rouvre l’aide')
        self.page.click('#pem-go-visite')
        self.attendre(300)
        self.page.keyboard.press('ArrowRight')
        self.attendre(300)
        self.page.keyboard.press('Escape')
        self.attendre(200)
        self.verifier(not self.page.is_visible('#pem-visite'), 'flèche puis Échap : la visite se ferme')

    def guide(self) -> None:
        chapitres = self.page.evaluate("PriseEnMain.ouvrirGuide(0), document.querySelectorAll('#pem-guide .pem-ch').length")
        tous_visibles = True
        for i in range(chapitres):
            if self.largeur > LARGEUR_MENU_GUIDE:
                self.page.click(f'#pem-guide nav [data-ch="{i}"]')
            else:
                self.page.evaluate(f"document.querySelector('#pem-guide [data-go=\"{i}\"]') && document.querySelector('#pem-guide [data-go=\"{i}\"]').click()")
            tous_visibles = self.page.is_visible(f'#pem-guide section[data-ch="{i}"]') and tous_visibles
        self.verifier(chapitres >= 2 and tous_visibles, f'guide : {chapitres} chapitres consultables (dont « À propos »)')
        self.page.keyboard.press('Escape')
        self.attendre(150)

    def impression(self) -> None:
        self.page.emulate_media(media='print')
        self.verifier(not self.page.is_visible('[data-tuto="aide"]') and not self.page.is_visible('#pem-guide') and not self.page.is_visible('#pem-as-btn'),
                      'tutoriel et assistant absents de l’impression de l’outil')
        self.page.emulate_media(media='screen')

    def nouveautes(self) -> None:
        self.page.evaluate("Object.keys(localStorage).filter(k=>k.endsWith('-pem-version')).forEach(k=>localStorage.setItem(k,'0.9.0'))")
        self.page.reload()
        self.attendre(900)
        affiche = self.page.is_visible('#pem-nouveautes')
        print('  · encadré « Nouveautés » après mise à jour :', 'affiché' if affiche else 'non affiché (aucune nouveauté déclarée pour cette version ?)')
        if affiche:
            self.page.click('#pem-ok')
            self.attendre(150)
            actif = self.page.evaluate(ACTIF)
            self.verifier(actif == 'aide', f'nouveautés ouvertes seules, fermées par « J’ai compris » : le focus va au bouton d’aide (focus sur : {actif})')
            self.page.reload()
            self.attendre(900)
            self.verifier(not self.page.is_visible('#pem-nouveautes'), 'nouveautés affichées une seule fois')

    def contour_focus(self) -> None:
        """Le contour de focus (bouton d'aide, fenêtre d'accueil, menu du guide) garde au moins 3 contre 1 avec son fond, dans les deux thèmes."""
        for theme in ('light', 'dark'):
            nom = 'clair' if theme == 'light' else 'sombre'
            self.page.emulate_media(color_scheme=theme)
            mesures = {}
            self.page.keyboard.press('Tab')           # le contour n'apparaît qu'au clavier (:focus-visible) ; Firefox ne compte pas Maj seule
            mesures['bouton « ? Prise en main »'] = self.page.evaluate(MESURE_FOCUS, '[data-tuto="aide"]')
            self.page.click('[data-tuto="aide"]')
            self.attendre(200)
            self.page.keyboard.press('Tab')
            mesures['boutons de la fenêtre d’accueil'] = self.page.evaluate(MESURE_FOCUS, '#pem-go-visite')
            self.page.keyboard.press('Escape')
            self.page.evaluate('PriseEnMain.ouvrirGuide(0)')
            if self.largeur > LARGEUR_MENU_GUIDE:
                self.page.keyboard.press('Tab')
                mesures['menu du guide (fond grisé)'] = self.page.evaluate(MESURE_FOCUS, '#pem-guide nav [data-ch="0"]')
            self.page.keyboard.press('Escape')
            self.attendre(150)
            for quoi, m in mesures.items():
                rapport = contraste(m['couleur'], m['fond']) if m and m['style'] != 'none' else 0.0
                self.verifier(rapport >= CONTRASTE_MINI,
                              f'contour de focus lisible (≥ {CONTRASTE_MINI:g} contre 1) en thème {nom} : {quoi} ({rapport:.2f} contre 1)')
        self.page.emulate_media(color_scheme='light')

    def retour_du_focus(self) -> None:
        """À la fermeture, le focus revient au contrôle qui a ouvert la fenêtre, ou au bouton d'aide quand elle s'est ouverte seule."""
        self.page.reload()
        self.attendre(900)
        for fermeture, libelle in (('#pem-plus-tard', 'clic sur « Fermer »'), ('Escape', 'Échap')):
            self.page.click('[data-tuto="aide"]')
            self.attendre(200)
            if fermeture == 'Escape':
                self.page.keyboard.press('Escape')
            else:
                self.page.click(fermeture)
            self.attendre(150)
            actif = self.page.evaluate(ACTIF)
            self.verifier(actif == 'aide', f'accueil ouvert depuis le bouton d’aide, fermé par {libelle} : le focus revient au bouton (focus sur : {actif})')
        for fermeture, libelle in (('Escape', 'Échap'), ('#pem-plus-tard', 'clic sur « Fermer »')):
            self.page.evaluate('localStorage.clear()')
            self.page.reload()
            self.attendre(900)
            if fermeture == 'Escape':
                self.page.keyboard.press('Escape')
            else:
                self.page.click(fermeture)
            self.attendre(150)
            actif = self.page.evaluate(ACTIF)
            self.verifier(actif == 'aide', f'accueil ouvert seul au premier lancement, fermé par {libelle} : le focus va au bouton d’aide (focus sur : {actif})')
            self.page.reload()
            self.attendre(900)
            self.verifier(not self.page.is_visible('#pem-accueil'), f'accueil fermé par {libelle} sans visite : il ne se rouvre plus seul')

    def memoire_bloquee(self) -> None:
        """Navigateur qui ne peut rien retenir : l'accueil ne s'ouvre jamais seul (sinon il reviendrait à chaque lancement)."""
        page = self.contexte.new_page()
        page.on('pageerror', lambda erreur: self.erreurs.append(str(erreur)))
        page.add_init_script(MEMOIRE_BLOQUEE)
        ouvertures = 0
        for _ in range(2):
            page.goto(self.url)
            page.wait_for_timeout(900)
            ouvertures += page.is_visible('#pem-accueil') or page.is_visible('#pem-nouveautes')
        self.verifier(ouvertures == 0, f'mémoire du navigateur bloquée : rien ne s’ouvre seul ({ouvertures} ouverture(s) sur 2 lancements)')
        page.click('[data-tuto="aide"]')
        page.wait_for_timeout(200)
        self.verifier(page.is_visible('#pem-accueil'), 'mémoire du navigateur bloquée : le bouton « ? Prise en main » ouvre toujours l’aide')
        page.close()

    def clavier_visite(self) -> None:
        """Au clavier : dialogue étiqueté, Tab reste dans la bulle (dans les deux sens), Échap ferme et rend le focus au bouton d'aide."""
        self.page.click('[data-tuto="aide"]')
        self.page.click('#pem-go-visite')
        self.attendre(400)
        attributs = self.page.evaluate(ATTRIBUTS_BULLE)
        self.verifier(attributs == {'role': 'dialog', 'modal': 'true', 'titre': True}, f'bulle de la visite : dialogue modal avec un titre ({attributs})')
        for touche in ('Tab', 'Shift+Tab'):
            dedans = []
            for _ in range(6):
                self.page.keyboard.press(touche)
                dedans.append(self.page.evaluate(FOCUS_DANS_BULLE))
            self.verifier(all(dedans), f'visite : {touche} garde le focus dans la bulle')
        self.page.keyboard.press('Escape')
        self.attendre(200)
        actif = self.page.evaluate(ACTIF)
        self.verifier(not self.page.is_visible('#pem-visite') and actif == 'aide', f'visite : Échap la ferme et le focus revient au bouton d’aide (focus sur : {actif})')

    def petit_ecran(self) -> None:
        """320 × 256 avec un texte d'étape très long : bulle entière à l'écran, texte qui défile, « Suivant » cliquable."""
        largeur, hauteur = MINI_ECRAN
        page = self.contexte.new_page()
        page.on('pageerror', lambda erreur: self.erreurs.append(str(erreur)))
        page.set_viewport_size({'width': largeur, 'height': hauteur})
        page.add_init_script(ALLONGER_ETAPES % json.dumps(TEXTE_LONG, ensure_ascii=False))
        page.goto(self.url)
        page.wait_for_timeout(900)
        page.click('[data-tuto="aide"]')
        page.click('#pem-go-visite')
        page.wait_for_timeout(400)
        prevues = page.evaluate('PriseEnMain.etat().etapes')
        debordent, bloquees, defile, tab_dehors = [], [], [], []
        for _ in range(prevues + 2):
            if not page.is_visible('#pem-visite'):
                break
            page.wait_for_timeout(350)
            bulle = page.evaluate(BULLE)
            if not bulle['entiere']:
                debordent.append(f"{bulle['titre']} (haut {page.evaluate(HAUT_BULLE)} px)")
            defile.append(page.evaluate(TEXTE_QUI_DEFILE))
            page.keyboard.press('Tab')
            tab_dehors.append(not page.evaluate(FOCUS_DANS_BULLE))
            try:
                page.click('#pem-suiv', timeout=3000)
            except Exception:                         # bouton masqué, recouvert ou hors de l'écran
                bloquees.append(bulle['titre'])
                break
        page.wait_for_timeout(300)
        self.verifier(not debordent, f'écran {largeur} × {hauteur}, texte long : bulle entière dans l’écran' + (f' (à revoir : {debordent})' if debordent else ''))
        self.verifier(bool(defile) and all(defile), f'écran {largeur} × {hauteur}, texte long : le texte défile dans la bulle')
        self.verifier(not bloquees and not page.is_visible('#pem-visite'),
                      f'écran {largeur} × {hauteur}, texte long : « Suivant » reste cliquable jusqu’à la fin de la visite' + (f' (bloqué à : {bloquees})' if bloquees else ''))
        self.verifier(not any(tab_dehors), f'écran {largeur} × {hauteur}, texte long : Tab garde le focus dans la bulle')
        page.close()

    # ---------- assistant « Une question ? » ----------
    def poser(self, question: str) -> str:
        self.page.fill('#pem-as-q', question)
        self.page.keyboard.press('Enter')
        self.attendre(250)
        return self.page.evaluate(DERNIERE_REPONSE)

    def assistant_ouverture(self) -> bool:
        """Bouton présent, panneau étiqueté qui s'ouvre et se ferme au clavier, sujets proposés d'emblée."""
        self.page.goto(self.url)
        self.attendre(900)
        if self.page.is_visible('#pem-accueil'):
            self.page.keyboard.press('Escape')
        if not self.page.evaluate('PriseEnMain.etat().assistant'):
            print('  · assistant « Une question ? » : non activé dans cet outil')
            return False
        self.verifier(self.page.is_visible('#pem-as-btn') and self.page.get_attribute('#pem-as-btn', 'aria-expanded') == 'false',
                      'assistant : bouton « Une question ? » visible, panneau fermé')
        self.page.focus('#pem-as-btn')
        self.page.keyboard.press('Enter')
        self.attendre(250)
        etiquette = self.page.evaluate("(()=>{const p=document.getElementById('pem-as'); const t=document.getElementById(p.getAttribute('aria-labelledby')); return !!t && t.textContent.trim().length>0})()")
        self.verifier(self.page.is_visible('#pem-as') and etiquette and self.page.evaluate(ACTIF) == 'pem-as-q',
                      'assistant : s’ouvre au clavier, panneau titré, curseur dans la zone de question')
        sujets = self.page.locator('#pem-as-fil .pem-as-puce').count()
        self.verifier(sujets >= 1, f'assistant : {sujets} sujet(s) proposé(s) d’emblée')
        self.page.keyboard.press('Escape')
        self.attendre(150)
        self.verifier(not self.page.is_visible('#pem-as') and self.page.evaluate(ACTIF) == 'assistant',
                      'assistant : Échap le ferme et le focus revient au bouton')
        return True

    def assistant_reponses(self) -> None:
        """Un sujet proposé mène à une réponse ; une question hors sujet obtient un aveu, jamais une réponse inventée."""
        self.page.click('#pem-as-btn')
        self.attendre(200)
        sujet = self.page.locator('#pem-as-fil .pem-as-puce').first
        libelle = sujet.text_content()
        sujet.click()
        self.attendre(250)
        reponse = self.page.evaluate(DERNIERE_REPONSE)
        self.verifier(bool(reponse) and 'pas trouvé' not in reponse, f'assistant : le sujet « {libelle} » obtient une réponse')
        aveu = self.poser(HORS_SUJET)
        self.verifier('pas trouvé' in aveu, 'assistant : question hors sujet, il dit qu’il ne sait pas (pas de réponse inventée)')
        self.poser(INJECTION)
        pirate = self.page.evaluate("window.__pirate === 1 || !!document.querySelector('#pem-as-fil .pem-as-moi img, #pem-as-fil .pem-as-moi b')")
        self.verifier(not pirate, 'assistant : la question tapée s’affiche comme du texte, jamais interprétée comme du code')
        traces = self.page.evaluate("(q=>{const t=[];for(const s of [localStorage,sessionStorage])for(let i=0;i<s.length;i++)t.push(s.key(i)+'='+s.getItem(s.key(i)));return t.join(' ').includes(q)})('Tombouctou')")
        self.verifier(not traces, 'assistant : aucune question enregistrée dans le navigateur')

    def assistant_montrer(self) -> None:
        """« Montre-moi » éclaire l'élément sur l'écran, puis « Revenir à l'assistant » rouvre la conversation."""
        bouton = self.page.locator('#pem-as-fil .pem-as-actions button', has_text='Montre-moi').last
        if not bouton.count():
            print('  · « Montre-moi » : aucune réponse ne vise un élément de l’écran (champ « montrer »)')
            return
        bouton.click()
        self.attendre(500)
        self.verifier(self.page.is_visible('#pem-visite') and self.page.evaluate('PriseEnMain.etat().etapes') == 1,
                      'assistant : « Montre-moi » éclaire l’élément sur l’écran')
        self.page.click('#pem-suiv')
        self.attendre(250)
        self.verifier(self.page.is_visible('#pem-as') and self.page.evaluate(ACTIF) == 'pem-as-q',
                      'assistant : retour à la conversation après « Montre-moi »')
        self.page.keyboard.press('Escape')

    def assistant_focus(self) -> None:
        """Contour de focus de la zone de question et des sujets : au moins 3 contre 1 avec le fond."""
        self.page.click('#pem-as-btn')
        self.attendre(200)
        for sel, quoi in (('#pem-as-q', 'zone de question'), ('#pem-as-fil .pem-as-puce', 'sujets proposés'), ('.pem-as-envoyer', 'bouton « Envoyer »')):
            self.page.keyboard.press('Tab')
            m = self.page.evaluate(MESURE_FOCUS, sel)
            rapport = contraste(m['couleur'], m['fond']) if m and m['style'] != 'none' else 0.0
            self.verifier(rapport >= CONTRASTE_MINI, f'assistant : contour de focus lisible sur {quoi} ({rapport:.2f} contre 1)')
        self.page.keyboard.press('Escape')

    def assistant_questions(self) -> None:
        """Questions d'essai de l'outil (--questions) : chacune mène à la réponse attendue."""
        if not self.questions:
            return
        bilan = self.page.evaluate('t => PriseEnMain.assistant.verifier(t)', self.questions)
        for e in bilan['echecs']:
            attendu = e['attendu'] or 'aucune réponse'
            print(f"    – « {e['question']} » : attendu « {attendu} », obtenu « {e['obtenu'] or 'aucune réponse'} » (score {e['score']})")
        self.verifier(not bilan['echecs'], f"assistant : {bilan['total'] - len(bilan['echecs'])} question(s) d’essai sur {bilan['total']} mènent à la bonne réponse")

    def assistant_petit_ecran(self) -> None:
        """320 × 256 : le panneau tient dans l'écran, la zone de question et « Envoyer » restent atteignables."""
        largeur, hauteur = MINI_ECRAN
        self.page.set_viewport_size({'width': largeur, 'height': hauteur})
        self.page.click('#pem-as-btn')
        self.attendre(250)
        self.verifier(self.page.evaluate(ASSISTANT_DANS_ECRAN), f'assistant : écran {largeur} × {hauteur}, panneau entier et zone de question utilisable')
        self.page.keyboard.press('Escape')
        self.page.set_viewport_size({'width': self.largeur, 'height': ECRANS[0][1] if self.largeur == ECRANS[0][0] else ECRANS[1][1]})

    def assistant(self) -> None:
        if self.assistant_ouverture():
            for etape in (self.assistant_reponses, self.assistant_montrer, self.assistant_focus, self.assistant_questions, self.assistant_petit_ecran):
                etape()

    def derouler(self) -> list[str]:
        for etape in (self.ouverture, self.visite, self.relance, self.guide, self.impression, self.contour_focus,
                      self.retour_du_focus, self.memoire_bloquee, self.clavier_visite, self.nouveautes, self.petit_ecran, self.assistant):
            etape()
        tentees = f' (tentées : {sorted(set(self.sortantes))[:5]})' if self.sortantes else ''
        self.verifier(not self.sortantes, 'aucune requête vers l’extérieur' + tentees)
        self.verifier(not self.erreurs, 'aucune erreur JavaScript' + (f' : {self.erreurs}' if self.erreurs else ''))
        self.contexte.close()
        return self.echecs


NAVIGATEURS = ('chromium', 'firefox', 'webkit')


def lire_questions(chemin: str | None) -> list[dict]:
    """« - question → réponse attendue » (une par ligne) ; « → aucune » : l'assistant doit avouer qu'il ne sait pas."""
    if not chemin:
        return []
    fichier = pathlib.Path(chemin)
    if not fichier.exists():
        sys.exit(f'Arrêt : fichier de questions introuvable : {chemin}')
    tests = []
    for ligne in fichier.read_text(encoding='utf-8').splitlines():
        m = re.match(r'\s*[-*]\s+(.+?)\s*(?:→|->)\s*(.+?)\s*$', ligne)
        if m:
            attendu = m.group(2).strip('«»" ').strip()
            tests.append({'question': m.group(1).strip('«»" ').strip(), 'attendu': None if attendu.lower() in ('aucune', 'aucune réponse') else attendu})
    if not tests:
        sys.exit(f'Arrêt : aucune question au format « - question → réponse attendue » dans {chemin}')
    return tests


def lire_options(argv: list[str]) -> argparse.Namespace:
    analyseur = argparse.ArgumentParser(prog='test_prise_en_main.py', description='Test navigateur du tutoriel de prise en main.')
    analyseur.add_argument('cible', help='page.html ou URL')
    analyseur.add_argument('--reseau-autorise', default='', metavar='HOTES', help='hôtes externes autorisés, séparés par des virgules')
    analyseur.add_argument('--navigateurs', default='chromium', metavar='LISTE', help='navigateurs cibles déclarés dans la SPEC : chromium,firefox,webkit')
    analyseur.add_argument('--questions', metavar='FICHIER', help='questions d’essai de l’assistant (tests/assistant/questions.md)')
    options = analyseur.parse_args(argv)
    est_url = options.cible.startswith(('http://', 'https://'))
    if not est_url and not pathlib.Path(options.cible).exists():
        sys.exit(f'Arrêt : fichier introuvable : {options.cible}')
    options.url = options.cible if est_url else pathlib.Path(options.cible).resolve().as_uri()
    options.autorises = {hote.strip() for hote in options.reseau_autorise.split(',') if hote.strip()}
    options.liste = [n.strip() for n in options.navigateurs.split(',') if n.strip()]
    inconnus = [n for n in options.liste if n not in NAVIGATEURS]
    if inconnus:
        sys.exit(f'Arrêt : navigateur inconnu : {", ".join(inconnus)} (possibles : {", ".join(NAVIGATEURS)})')
    options.tests = lire_questions(options.questions)
    return options


def main(argv: list[str]) -> int:
    options = lire_options(argv)
    echecs: list[str] = []
    non_testes: list[str] = []
    with sync_playwright() as playwright:
        for nom in options.liste:
            try:
                navigateur = getattr(playwright, nom).launch()
            except Exception as erreur:              # navigateur absent du poste : signalé, jamais compté comme réussi
                non_testes.append(f'{nom} ({str(erreur).splitlines()[0][:90]})')
                continue
            for largeur, hauteur in ECRANS:
                print(f'\n— {nom} · écran {largeur} × {hauteur}')
                echecs += [f'{nom} : {e}' for e in Essai(navigateur, options.url, options.autorises, largeur, hauteur, options.tests).derouler()]
            navigateur.close()
    for n in non_testes:
        print(f'\n  ⚠ NON TESTÉ : {n} — installer avec : playwright install {n.split()[0]}')
    print('\nRÉSULTAT :', 'tout est bon' if not echecs else f'{len(echecs)} point(s) à corriger',
          f'· navigateur(s) non testé(s) : {len(non_testes)}' if non_testes else '')
    return 0 if not echecs and not non_testes else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
