/* ==========================================================================
   PRISE EN MAIN INTÉGRÉE — module générique (skill fabrique-outils)
   Version du module : voir MODULE ci-dessous
   Origine : la visite guidée d'un premier outil, rendue indépendante
   de l'outil qui l'accueille.

   Ce que fait le module :
   1. fenêtre d'accueil qui s'ouvre seule UNE fois, à la toute première utilisation
      (jamais si le navigateur ne peut rien retenir : on ne la rouvre pas à chaque lancement) ;
   2. visite guidée sur l'écran réel : zone éclairée, bulle, clavier ← → Échap ;
   3. guide complet en chapitres, imprimable en A4 portrait ;
   4. encadré « Nouveautés de la version x.y » une fois après une mise à jour ;
   5. bouton permanent « ? Prise en main » : l'aide reste toujours là, mais sur demande ;
   6. assistant « Une question ? » (facultatif, avec sa mascotte) : répond avec les mots de l'agent à partir
      du guide, de la visite et des questions fournies. Pas d'IA, aucune donnée de l'outil lue,
      la question tapée n'est ni enregistrée ni envoyée.

   Aucune dépendance, aucun appel réseau, aucune donnée de l'outil modifiée.
   L'application fournit ses textes et ses étapes : PriseEnMain.init({...}).
   Les éléments visés portent un attribut stable data-tuto="<nom>".
   ========================================================================== */
(function (global) {
  'use strict';

  const MODULE = '1.3.1';
  let C = null;                                   // configuration fournie par l'application
  const T = { i: 0, etapes: [], couche: null, raf: 0, retour: null, apres: null, perso: false };

  /* ---------- petits outils ---------- */
  const lsGet = k => { try { return global.localStorage.getItem(k); } catch (e) { return null; } };
  const lsSet = (k, v) => { try { global.localStorage.setItem(k, String(v)); } catch (e) { /* navigation privée */ } };
  const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
  const attendre = ms => new Promise(r => setTimeout(r, ms));
  // Durcissement : la configuration vient du développeur, jamais d'un utilisateur ; on échappe tout de même les textes simples
  // et on n'accepte dans un lien que http(s) ou un chemin relatif (jamais « javascript: »).
  const esc = t => String(t == null ? '' : t).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const urlSure = u => /^(https?:\/\/|\/|\.{0,2}\/|#)/i.test(String(u || '')) ? esc(u) : '';
  const majeure = v => String(v || '1').split('.')[0];
  const mineure = v => { const p = String(v || '1.0').split('.'); return p[0] + '.' + (p[1] || '0'); };
  const cleVu = () => C.appli + '-pem-vu';
  const cleVuAncienne = () => C.appli + '-pem-v' + majeure(C.version);   // modules 1.0 à 1.2 : outil déjà ouvert
  /* Le navigateur peut-il retenir quelque chose ? (stratégie de poste, navigation privée stricte : parfois non) */
  function memoireDisponible() {
    try { const k = '__pem_essai'; global.localStorage.setItem(k, '1'); global.localStorage.removeItem(k); return true; } catch (e) { return false; }
  }
  const cleVersion = () => C.appli + '-pem-version';
  /* « import » vise [data-tuto="import"] ; un sélecteur CSS (#, ., [) est accepté tel quel */
  const selecteur = c => (/^[#.\[]/.test(c) ? c : '[data-tuto="' + c + '"]');
  function visible(c) {
    for (const e of document.querySelectorAll(selecteur(c))) {
      const r = e.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) return e;
    }
    return null;
  }
  const FOCUSABLES = 'button:not([disabled]),a[href],input:not([disabled]),select,textarea,[tabindex]:not([tabindex="-1"])';
  function pieger(e, boite) {                      // garde le focus clavier dans la fenêtre ouverte
    if (e.key !== 'Tab' || !boite) return;
    const f = [...boite.querySelectorAll(FOCUSABLES)].filter(x => x.offsetParent !== null);
    if (!f.length) return;
    const premier = f[0], dernier = f[f.length - 1];
    if (e.shiftKey && document.activeElement === premier) { e.preventDefault(); dernier.focus(); }
    else if (!e.shiftKey && document.activeElement === dernier) { e.preventDefault(); premier.focus(); }
  }
  function fermerTout() { fermerVisite(true); fermerFenetre('pem-accueil'); fermerFenetre('pem-nouveautes'); fermerGuide(); fermerAssistant(); }

  /* ---------- fenêtres simples (accueil, nouveautés) ---------- */
  /* Contrôle où rendre le focus à la fermeture d'une fenêtre : celui qui l'a ouverte (s'il reste dans la page),
     sinon le bouton permanent « ? Prise en main » (ouverture automatique au premier lancement). */
  function ouvreur() {
    const a = document.activeElement;
    if (a && a !== document.body && a !== document.documentElement && a.isConnected && !a.closest('.pem-couche, #pem-guide')) return a;
    return document.querySelector('[data-tuto="aide"]');
  }
  function ouvrirFenetre(id, html, focusSel) {
    const retour = ouvreur();
    fermerTout();
    const L = el('div', 'pem-couche'); L.id = id; L._retour = retour;
    L.appendChild(el('div', 'pem-voile'));
    const b = el('div', 'pem-fenetre', html);
    b.setAttribute('role', 'dialog'); b.setAttribute('aria-modal', 'true'); b.setAttribute('aria-labelledby', id + '-titre');
    L.appendChild(b); document.body.appendChild(L);
    L.addEventListener('keydown', e => { pieger(e, b); });
    const f = b.querySelector(focusSel); if (f) f.focus();
    return b;
  }
  function fermerFenetre(id, rendreFocus) {
    const L = document.getElementById(id); if (!L) return;
    L.remove(); document.removeEventListener('keydown', L._echap || (() => {}));
    if (rendreFocus) {   // l'ouvreur a pu quitter la page entre-temps : on se rabat sur le bouton d'aide
      const cible = L._retour && L._retour.isConnected ? L._retour : document.querySelector('[data-tuto="aide"]');
      if (cible) cible.focus({ preventScroll: true });
    }
  }
  function surEchap(id, fn) {
    const L = document.getElementById(id);
    L._echap = e => { if (e.key === 'Escape') { e.stopPropagation(); fn(); } };
    document.addEventListener('keydown', L._echap);
  }

  /* ---------- 1. accueil ---------- */
  /* Ouverte seule (auto), la fenêtre est notée « vue » dès son affichage : quoi que fasse l'agent
     (visite, guide, Fermer, Échap), elle ne se rouvrira plus seule. Le bouton « ? Prise en main » la rouvre à la demande. */
  function ouvrirAccueil(auto) {
    const a = C.accueil || {};
    const idees = (a.idees || []).slice(0, 3).map((x, k) =>
      '<div class="pem-idee"><span class="pem-n">' + (k + 1) + '</span><b>' + x.titre + '</b>' + x.texte + '</div>').join('');
    const b = ouvrirFenetre('pem-accueil',
      '<h2 id="pem-accueil-titre">Bienvenue dans ' + C.nom + '</h2>' +
      (a.intro ? '<p class="pem-intro">' + a.intro + '</p>' : '') +
      (idees ? '<div class="pem-idees">' + idees + '</div>' : '') +
      '<div class="pem-actions">' +
        '<button type="button" class="pem-b pri" id="pem-go-visite">Faire la visite guidée' + (a.duree ? ' (' + a.duree + ')' : '') + '</button>' +
        '<button type="button" class="pem-b" id="pem-go-guide">Lire le guide complet</button>' +
        '<button type="button" class="pem-b lien" id="pem-plus-tard">Fermer</button>' +
      '</div>' +
      '<p class="pem-pied">' + (auto ? 'Cette fenêtre ne s’ouvre seule qu’à la première utilisation. ' : '') +
      'L’aide reste disponible à tout moment avec le bouton <b>? Prise en main</b>' +
      (C.assistant ? ', et le bouton <b>Une question ?</b> répond avec vos mots' : '') + '.</p>',
      '#pem-go-visite');
    if (auto) { lsSet(cleVu(), '1'); lsSet(cleVersion(), C.version); }
    const fermer = () => fermerFenetre('pem-accueil', true);
    surEchap('pem-accueil', fermer);
    b.querySelector('#pem-go-visite').addEventListener('click', () => { fermerFenetre('pem-accueil'); lancerVisite(); });
    b.querySelector('#pem-go-guide').addEventListener('click', () => { fermerFenetre('pem-accueil'); ouvrirGuide(0); });
    b.querySelector('#pem-plus-tard').addEventListener('click', fermer);
  }

  /* ---------- 2. nouveautés ---------- */
  function ouvrirNouveautes() {
    const html = (C.nouveautes || {})[mineure(C.version)];
    lsSet(cleVersion(), C.version);
    if (!html) return false;
    const b = ouvrirFenetre('pem-nouveautes',
      '<h2 id="pem-nouveautes-titre">Nouveautés de la version ' + mineure(C.version) + '</h2>' + html +
      '<div class="pem-actions"><button type="button" class="pem-b pri" id="pem-ok">J’ai compris</button>' +
      '<button type="button" class="pem-b" id="pem-nv-guide">Ouvrir le guide</button></div>', '#pem-ok');
    const fermer = () => fermerFenetre('pem-nouveautes', true);
    surEchap('pem-nouveautes', fermer);
    b.querySelector('#pem-ok').addEventListener('click', fermer);
    b.querySelector('#pem-nv-guide').addEventListener('click', () => { fermerFenetre('pem-nouveautes'); ouvrirGuide(0); });
    return true;
  }

  /* ---------- 3. visite guidée ---------- */
  /* perso : étapes fournies à la volée (« Montre-moi » de l'assistant) ; apres : appelée à la fermeture */
  function lancerVisite(perso, apres) {
    fermerTout();
    T.retour = document.querySelector('[data-tuto="aide"]');
    T.perso = Array.isArray(perso);
    T.apres = typeof apres === 'function' ? apres : null;
    /* une étape dont l'élément n'existe pas du tout (fonction absente, profil) est retirée ;
       un élément présent mais masqué reste : la fonction « avant » de l'étape peut l'afficher */
    T.etapes = (T.perso ? perso : C.etapes).filter(s => !s.cible || document.querySelector(selecteur(s.cible)));
    T.i = 0;
    const L = el('div', 'pem-couche'); L.id = 'pem-visite';
    L.innerHTML = '<div class="pem-bloc"></div><div class="pem-trou" id="pem-trou"></div>' +
      '<div class="pem-bulle" id="pem-bulle" role="dialog" aria-modal="true" aria-labelledby="pem-titre-etape"></div>';
    document.body.appendChild(L); T.couche = L;
    global.addEventListener('resize', placer); document.addEventListener('scroll', placer, true);
    document.addEventListener('keydown', clavier, true);
    const boucle = () => { if (!T.couche) return; placer(); T.raf = requestAnimationFrame(boucle); }; boucle();
    afficher(1);
  }
  function clavier(e) {
    if (!T.couche) return;
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); fermerVisite(); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); aller(1); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); aller(-1); }
    else pieger(e, document.getElementById('pem-bulle'));
  }
  function aller(sens) {
    const j = T.i + sens;
    if (j < 0) return;
    if (j >= T.etapes.length) return fermerVisite();
    T.i = j; afficher(sens);
  }
  async function afficher(sens) {
    const s = T.etapes[T.i]; if (!s) return fermerVisite();
    if (typeof s.avant === 'function') { try { await s.avant(); } catch (e) { /* l'étape reste lisible */ } await attendre(80); }
    if (!T.couche) return;
    const cible = s.cible ? visible(s.cible) : null;
    if (s.cible && !cible) {                       // toujours masqué : on passe à l'étape suivante
      const j = T.i + (sens || 1);
      if (j < 0 || j >= T.etapes.length) return fermerVisite();
      T.i = j; return afficher(sens);
    }
    const n = T.etapes.length, dernier = T.i === n - 1;
    const bulle = document.getElementById('pem-bulle');
    if (T.perso && n === 1) {                       // « Montre-moi » : une seule bulle, retour à l'assistant
      bulle.innerHTML = '<div class="pem-num">Ici, sur l’écran</div><h3 id="pem-titre-etape">' + s.titre + '</h3><div class="pem-texte">' + s.texte + '</div>' +
        '<div class="pem-nav"><span class="pem-points"></span><button type="button" class="pem-b pri" id="pem-suiv">' + (T.apres ? 'Revenir à l’assistant' : 'Compris') + '</button></div>';
      bulle.querySelector('#pem-suiv').addEventListener('click', () => fermerVisite());
      if (cible) { const r = cible.getBoundingClientRect(); if (r.top < 60 || r.bottom > innerHeight - 20) { cible.scrollIntoView({ block: 'center' }); await attendre(60); } }
      placer(); bulle.querySelector('#pem-suiv').focus({ preventScroll: true });
      return;
    }
    bulle.innerHTML =
      '<div class="pem-num">Étape ' + (T.i + 1) + ' sur ' + n + '</div>' +
      '<h3 id="pem-titre-etape">' + s.titre + '</h3><div class="pem-texte">' + s.texte + '</div>' +
      '<div class="pem-nav"><span class="pem-points" aria-hidden="true">' +
        T.etapes.map((_, k) => '<i class="' + (k === T.i ? 'on' : '') + '"></i>').join('') + '</span>' +
        (T.i ? '<button type="button" class="pem-b" id="pem-prec">Précédent</button>' : '') +
        '<button type="button" class="pem-b pri" id="pem-suiv">' + (dernier ? 'Terminer' : 'Suivant') + '</button></div>' +
      '<div class="pem-quitter"><button type="button" class="pem-b lien" id="pem-stop">Quitter la visite</button></div>';
    bulle.querySelector('#pem-suiv').addEventListener('click', () => aller(1));
    const p = bulle.querySelector('#pem-prec'); if (p) p.addEventListener('click', () => aller(-1));
    bulle.querySelector('#pem-stop').addEventListener('click', () => fermerVisite());
    if (cible) {
      const r = cible.getBoundingClientRect();
      if (r.top < 60 || r.bottom > innerHeight - 20) { cible.scrollIntoView({ block: 'center' }); await attendre(60); }
    }
    placer();
    bulle.querySelector('#pem-suiv').focus({ preventScroll: true });
  }
  function placer() {
    if (!T.couche) return;
    const s = T.etapes[T.i], trou = document.getElementById('pem-trou'), bulle = document.getElementById('pem-bulle');
    if (!s || !trou || !bulle) return;
    const cible = s.cible ? visible(s.cible) : null;
    const vw = innerWidth, vh = innerHeight, m = 12;
    let r = null;
    if (cible) {
      const q = cible.getBoundingClientRect(), pad = s.marge || 6;
      const L = Math.max(4, q.left - pad), H = Math.max(4, q.top - pad), R = Math.min(vw - 4, q.right + pad), B = Math.min(vh - 4, q.bottom + pad);
      Object.assign(trou.style, { display: 'block', left: L + 'px', top: H + 'px', width: Math.max(0, R - L) + 'px', height: Math.max(0, B - H) + 'px' });
      r = { left: L, top: H, right: R, bottom: B };
    } else {
      Object.assign(trou.style, { display: 'block', left: (vw / 2) + 'px', top: (vh / 2) + 'px', width: '0px', height: '0px' });
    }
    const w = bulle.offsetWidth, h = bulle.offsetHeight;
    let x, y;
    if (!r) { x = (vw - w) / 2; y = (vh - h) / 2; }
    else if (r.bottom + 14 + h < vh - m) { y = r.bottom + 14; x = r.left; }
    else if (r.top - 14 - h > m) { y = r.top - 14 - h; x = r.left; }
    else if (r.left - 14 - w > m) { x = r.left - 14 - w; y = r.top; }
    else if (r.right + 14 + w < vw - m) { x = r.right + 14; y = r.top; }
    else { x = (vw - w) / 2; y = vh - h - m; }
    x = Math.min(Math.max(m, x), vw - w - m); y = Math.min(Math.max(m, y), vh - h - m);
    bulle.style.left = x + 'px'; bulle.style.top = y + 'px';
    /* texte plus haut que la bulle : il défile, et on peut le faire défiler au clavier (zone atteignable par Tab) */
    const texte = bulle.querySelector('.pem-texte');
    if (texte) {
      const defile = texte.scrollHeight > texte.clientHeight + 1;
      if (defile !== texte.hasAttribute('tabindex')) {
        if (defile) { texte.tabIndex = 0; texte.setAttribute('role', 'region'); texte.setAttribute('aria-labelledby', 'pem-titre-etape'); }
        else { texte.removeAttribute('tabindex'); texte.removeAttribute('role'); texte.removeAttribute('aria-labelledby'); }
      }
    }
  }
  function fermerVisite(silencieux) {
    if (!T.couche) return;
    T.couche.remove(); T.couche = null; cancelAnimationFrame(T.raf);
    global.removeEventListener('resize', placer); document.removeEventListener('scroll', placer, true);
    document.removeEventListener('keydown', clavier, true);
    const apres = T.apres, perso = T.perso; T.apres = null; T.perso = false;
    if (!perso && typeof C.surFin === 'function') { try { C.surFin(); } catch (e) { /* remise en état facultative */ } }
    if (apres && !silencieux) { apres(); return; }
    if (!silencieux && T.retour) T.retour.focus({ preventScroll: true });
  }

  /* ---------- 4. guide complet ---------- */
  function chapitres() {
    const apropos = ['À propos', 'Version, référent et confidentialité',
      '<p><b>' + esc(C.nom) + '</b>, version ' + esc(C.version) + '.</p>' +
      (C.referent ? '<p>Référent : ' + esc(C.referent) + (C.suppleant ? ' · suppléant : ' + esc(C.suppleant) : '') + '.</p>' : '') +
      (C.confidentialite ? '<div class="pem-encadre">' + C.confidentialite + '</div>' : '') +
      (urlSure(C.lienDoc) ? '<p>Documentation complète : <a href="' + urlSure(C.lienDoc) + '" target="_blank" rel="noopener noreferrer">page de l’outil sur le wiki</a>.</p>' : '') +
      (urlSure(C.signalement) ? '<p>Un problème, une idée ? <a href="' + urlSure(C.signalement) + '" target="_blank" rel="noopener noreferrer">Signaler un problème</a> (le référent est prévenu).</p>' : '')];
    return (C.guide || []).map(c => [c.titre, c.intro || '', c.html || '']).concat([apropos]);
  }
  function construireGuide() {
    if (document.getElementById('pem-guide')) return;
    const CH = chapitres();
    const g = el('div', ''); g.id = 'pem-guide'; g.hidden = true;
    g.innerHTML = '<div class="pem-guide" role="dialog" aria-modal="true" aria-labelledby="pem-guide-titre">' +
      '<div class="pem-guide-tete"><h2 id="pem-guide-titre">Guide de prise en main<span>' + C.nom + ' · version ' + C.version + '</span></h2>' +
        '<button type="button" class="pem-b" id="pem-g-visite">Visite guidée</button>' +
        '<button type="button" class="pem-b" id="pem-g-imprimer">Imprimer le guide</button>' +
        '<button type="button" class="pem-b pri" id="pem-g-fermer">Fermer</button></div>' +
      '<nav class="pem-guide-nav" aria-label="Chapitres">' +
        CH.map((c, i) => '<button type="button" data-ch="' + i + '"><span class="pem-n">' + (i + 1) + '</span><span>' + c[0] + '</span></button>').join('') + '</nav>' +
      '<div class="pem-guide-corps" id="pem-guide-corps">' + CH.map((c, i) =>
        '<section class="pem-ch" data-ch="' + i + '"><h3>' + (i + 1) + '. ' + c[0] + '</h3>' + (c[1] ? '<p class="pem-ch-intro">' + c[1] + '</p>' : '') + c[2] +
        '<div class="pem-pager">' + (i ? '<button type="button" class="pem-b" data-go="' + (i - 1) + '">← ' + CH[i - 1][0] + '</button>' : '<span></span>') +
        (i < CH.length - 1 ? '<button type="button" class="pem-b pri" data-go="' + (i + 1) + '">' + CH[i + 1][0] + ' →</button>' : '<span></span>') +
        '</div></section>').join('') + '</div></div>';
    document.body.appendChild(g);
    g.addEventListener('click', e => { if (e.target === g) fermerGuide(); });
    g.querySelectorAll('nav [data-ch]').forEach(b => b.addEventListener('click', () => chapitre(+b.dataset.ch)));
    g.querySelectorAll('[data-go]').forEach(b => b.addEventListener('click', () => chapitre(+b.dataset.go)));
    g.querySelector('#pem-g-fermer').addEventListener('click', fermerGuide);
    g.querySelector('#pem-g-visite').addEventListener('click', () => { fermerGuide(); lancerVisite(); });
    g.querySelector('#pem-g-imprimer').addEventListener('click', imprimerGuide);
    g.addEventListener('keydown', e => { if (e.key === 'Escape') { e.stopPropagation(); fermerGuide(); } else pieger(e, g.firstChild); });
  }
  function chapitre(i) {
    document.querySelectorAll('#pem-guide .pem-ch').forEach(s => { s.style.display = (+s.dataset.ch === i) ? 'block' : 'none'; });
    document.querySelectorAll('#pem-guide nav button').forEach(b => b.setAttribute('aria-current', +b.dataset.ch === i ? 'true' : 'false'));
    document.getElementById('pem-guide-corps').scrollTop = 0;
  }
  function ouvrirGuide(i) {
    fermerTout(); construireGuide();
    document.getElementById('pem-guide').hidden = false; chapitre(i || 0);
    document.getElementById('pem-g-fermer').focus();
  }
  function fermerGuide() { const g = document.getElementById('pem-guide'); if (g) g.hidden = true; }
  function imprimerGuide() {
    const ds = [...document.querySelectorAll('#pem-guide details')], ouverts = ds.map(d => d.open);
    ds.forEach(d => { d.open = true; });
    document.body.classList.add('pem-impression');
    /* A4 portrait posé le temps de l'impression seulement : les autres impressions de l'outil ne changent pas */
    const st = document.createElement('style'); st.textContent = '@page{size:A4 portrait;margin:14mm 15mm}'; document.head.appendChild(st);
    const fin = () => { document.body.classList.remove('pem-impression'); st.remove(); ds.forEach((d, k) => { d.open = ouverts[k]; }); global.removeEventListener('afterprint', fin); };
    global.addEventListener('afterprint', fin);
    try { global.print(); } catch (e) { /* impression indisponible */ }
    setTimeout(() => { if (!global.matchMedia('print').matches) fin(); }, 1500);
  }

  /* ---------- 6. assistant de l'outil : 100 % local, sans IA ---------- */
  /* Il cherche dans ce que l'application a écrit (questions, messages d'erreur, guide, visite), avec les mots
     de l'agent : accents, majuscules, pluriels, fautes de frappe et synonymes courants sont tolérés.
     Il ne lit aucune donnée de l'outil ; la question tapée n'est ni enregistrée ni envoyée. */
  const A = { index: null, panneau: null, fil: null, saisie: null, bouton: null, derniere: '' };
  const SEUIL = 1.4;                                // en dessous : « pas de réponse sûre »
  const MOTS_VIDES = new Set(('a ai as au aux avec c ca cela ce ces cet cette comment d dans de des dois doit donc du elle elles en est et etre ' +
    'faire fais fait faut il ils j je l la le les leur lui m ma me mes moi mon n ne nous on ou par pas peut peux pour pourquoi puis qu quand que ' +
    'quel quelle quelles quels qui quoi s sa se ses si son sur t ta te tes toi ton tu un une va vais veux voudrais vos votre vous y svp stp').split(' '));
  const SYNONYMES = [
    'enregistrer sauvegarder garder conserver sauver', 'imprimer impression papier',
    'exporter export telecharger extraire extraction sortir sortie generer', 'importer import deposer depot charger glisser ajouter',
    'supprimer effacer retirer enlever', 'modifier corriger changer editer rectifier', 'rechercher recherche chercher trouver retrouver filtrer',
    'bug probleme plante bloque panne impossible', 'erreur message alerte avertissement', 'word docx traitement', 'excel xlsx tableur calc csv', 'pdf acrobat',
    'aide tutoriel visite guide didacticiel', 'contact referent responsable joindre signaler support', 'donnees confidentialite rgpd personnelles securite',
    'version nouveautes nouveau', 'annuler retour revenir defaire', 'valider confirmer', 'fichier document piece', 'ligne rangee enregistrement',
    'outil logiciel application appli programme'];
  const SUFFIXES = ['issement', 'ement', 'ation', 'atrice', 'ateur', 'ance', 'ence', 'able', 'ible', 'ique', 'iste', 'euse', 'eur', 'ment',
    'ite', 'ion', 'ee', 'er', 'ez', 'ent', 'ait', 'ai', 'e'];
  const normaliser = t => String(t == null ? '' : t).toLowerCase().replace(/œ/g, 'oe').replace(/æ/g, 'ae')
    .normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^a-z0-9]+/g, ' ').trim();
  function racine(m) {                              // racine très simple : pluriel puis suffixe courant
    if (m.length <= 3 || /\d/.test(m)) return m;
    if (/[sx]$/.test(m) && m.length >= 4) m = m.slice(0, -1);
    for (const s of SUFFIXES) if (m.endsWith(s) && m.length - s.length >= (s === 'ion' ? 5 : 4)) return m.slice(0, -s.length);
    return m;
  }
  const mots = t => normaliser(t).split(' ').filter(m => m && !MOTS_VIDES.has(m)).map(racine);
  const texteDe = html => { const t = document.createElement('template'); t.innerHTML = String(html || ''); return t.content.textContent.replace(/\s+/g, ' ').trim(); };
  function distance(a, b, max) {                    // distance d'édition, arrêtée dès qu'elle dépasse max
    if (Math.abs(a.length - b.length) > max) return max + 1;
    let prec = Array.from({ length: b.length + 1 }, (_, j) => j);
    for (let i = 1; i <= a.length; i++) {
      const cour = [i]; let mini = i;
      for (let j = 1; j <= b.length; j++) {
        cour[j] = Math.min(prec[j] + 1, cour[j - 1] + 1, prec[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
        if (cour[j] < mini) mini = cour[j];
      }
      if (mini > max) return max + 1;
      prec = cour;
    }
    return prec[b.length];
  }

  /* ----- ce que l'assistant sait : rassemblé une fois, à la première ouverture ----- */
  function numChapitre(x) {
    if (x == null) return undefined;
    if (typeof x === 'number') return x;
    const n = normaliser(x), k = chapitres().findIndex(c => normaliser(c[0]) === n);
    return k >= 0 ? k : undefined;
  }
  function recolterChapitre(E, titre, intro, html, i) {
    const t = document.createElement('template'); t.innerHTML = String(html || '');
    t.content.querySelectorAll('details').forEach(d => {             // chaque question repliable du guide
      const s = d.querySelector('summary'); if (!s) return;
      const corps = d.cloneNode(true); corps.querySelector('summary').remove();
      E.push({ titre: s.textContent.trim(), r: corps.innerHTML, chapitre: i, source: 'faq', poids: 1.1 });
    });
    t.content.querySelectorAll('h4').forEach(h => {                  // chaque intertitre du guide
      const parts = []; let n = h.nextElementSibling;
      while (n && !/^H[1-4]$/.test(n.tagName)) { parts.push(n.outerHTML); n = n.nextElementSibling; }
      if (parts.length && texteDe(parts.join('')).length > 3) E.push({ titre: h.textContent.trim(), contexte: titre, r: parts.join(''), chapitre: i, source: 'section', poids: 0.95 });
    });
    E.push({ titre, motsCles: texteDe(intro), texteIndex: texteDe(html), chapitre: i, source: 'chapitre', poids: 0.8,
      r: (intro ? '<p>' + intro + '</p>' : '') + '<p>Le chapitre « ' + esc(titre) + ' » du guide en parle en détail.</p>' });
  }
  function nouveautesHtml() { const h = (C.nouveautes || {})[mineure(C.version)]; return h ? '<p>Nouveautés de cette version :</p>' + h : ''; }
  function entreesIntegrees() {
    const contact = (C.referent ? '<p>Référent : <b>' + esc(C.referent) + '</b>' + (C.suppleant ? ', suppléant : ' + esc(C.suppleant) : '') + '.</p>' : '') +
      (urlSure(C.signalement) ? '<p><a href="' + urlSure(C.signalement) + '" target="_blank" rel="noopener noreferrer">Signaler un problème ou proposer une idée</a> : le référent est prévenu.</p>' : '');
    const date = new Date(C.dateVersion || '');
    return [
      { titre: 'Faire la visite guidée', variantes: ['par où commencer', 'découvrir l’outil', 'tutoriel', 'je débute', 'comment ça marche', 'première utilisation'],
        r: '<p>La visite guidée montre l’essentiel directement sur l’écran, étape par étape.</p>', action: 'visite', source: 'aide', poids: 1 },
      { titre: 'Ouvrir ou imprimer le guide complet', variantes: ['mode d’emploi', 'documentation', 'notice', 'manuel', 'imprimer le guide'],
        r: '<p>Le guide complet reprend tout, chapitre par chapitre ; il s’imprime en A4.</p>', action: 'guide', source: 'aide', poids: 1 },
      contact ? { titre: 'Qui contacter en cas de problème ?', variantes: ['signaler un problème', 'l’outil plante', 'bug', 'référent', 'demander de l’aide à quelqu’un', 'contacter le support'],
        motsCles: 'panne', r: contact, source: 'aide', poids: 1.1 } : null,
      { titre: 'Quelle est la version de l’outil ?', variantes: ['numéro de version', 'nouveautés', 'quoi de neuf', 'mise à jour'],
        r: '<p>' + esc(C.nom) + ', version <b>' + esc(C.version) + '</b>' + (isNaN(date) ? '' : ' du ' + date.toLocaleDateString('fr-FR')) + '.</p>' + nouveautesHtml(), source: 'aide', poids: 1.1 },
      { titre: 'Où vont mes données ?', variantes: ['confidentialité', 'données personnelles', 'RGPD', 'sécurité', 'qui voit mes fichiers', 'l’assistant voit-il mes chiffres'],
        r: (C.confidentialite ? '<p>' + C.confidentialite + '</p>' : '') + '<p>Cet assistant ne lit pas vos données : il cherche seulement dans le guide de l’outil. Votre question n’est ni enregistrée ni envoyée.</p>', source: 'aide', poids: 1.1 },
      { titre: 'Que sait faire cet assistant ?', variantes: ['qui es-tu', 'es-tu une IA', 'intelligence artificielle', 'comment poser une question'],
        r: '<p>Il retrouve la bonne réponse du guide à partir de vos mots, même avec une faute de frappe, et peut vous <b>montrer</b> l’endroit sur l’écran. Ce n’est pas une IA : il ne voit pas vos chiffres et ne devine rien. Posez une question courte, une idée à la fois.</p>', source: 'aide', poids: 0.9 },
    ].filter(Boolean);
  }
  function entreesAssistant() {
    const as = typeof C.assistant === 'object' ? C.assistant : {}, E = [];
    (as.questions || []).forEach(x => E.push({ titre: x.q, variantes: x.variantes || [], motsCles: x.motsCles || '', r: x.r, montrer: x.montrer,
      chapitre: numChapitre(x.chapitre), action: x.action, source: 'question', poids: 1.15 }));
    Object.keys(as.erreurs || {}).forEach(code => {
      const v = as.erreurs[code], o = typeof v === 'string' ? { r: v } : v;
      E.push({ titre: o.titre ? code + ' : ' + o.titre : 'Message ' + code, cle: o.titre || code, variantes: [code].concat(o.variantes || []),
        motsCles: o.motsCles || '', r: o.r, montrer: o.montrer, chapitre: numChapitre(o.chapitre), code, source: 'erreur', poids: 1.05 });
    });
    chapitres().forEach((c, i) => recolterChapitre(E, c[0], c[1], c[2], i));
    C.etapes.forEach(s => { if (s.cible && s.titre) E.push({ titre: s.titre, r: s.texte, montrer: s.cible, source: 'etape', poids: 0.95 }); });
    const vus = new Set();                          // une même question écrite deux fois : la première l'emporte
    return E.concat(entreesIntegrees()).filter(e => {
      const k = normaliser(e.titre); if (!k || (!e.r && !e.action) || vus.has(k)) return false; vus.add(k); return true;
    });
  }
  function groupesSynonymes(cfg) {                 // [['a','b'], 'c d', …] ou { a: ['b','c'] }
    if (!cfg) return [];
    if (Array.isArray(cfg)) return cfg.map(g => (Array.isArray(g) ? g.join(' ') : String(g)));
    return Object.keys(cfg).map(k => k + ' ' + [].concat(cfg[k]).join(' '));
  }
  function indexer(entrees, synonymes) {
    const docs = entrees.map(e => {
      const tf = new Map(); let lg = 0;
      const compter = (texte, p) => mots(texte).forEach(m => { tf.set(m, (tf.get(m) || 0) + p); lg += p; });
      const phrases = [e.cle || e.titre].concat(e.variantes || []);
      compter(phrases.join(' '), 3);
      if (phrases.some(x => PANNE.test(normaliser(x)))) compter('panne', 3);
      compter((e.motsCles || '') + ' ' + (e.contexte || ''), 2);
      compter(e.texteIndex || texteDe(e.r), 1);
      return { e, tf, lg, phrases: phrases.map(normaliser).filter(p => p.length > 6) };
    });
    const df = new Map();
    docs.forEach(d => d.tf.forEach((_, m) => df.set(m, (df.get(m) || 0) + 1)));
    const syn = new Map();
    SYNONYMES.concat(groupesSynonymes(synonymes)).forEach(g => {
      const rs = [...new Set(mots(g))];
      rs.forEach(r => { const s = syn.get(r) || new Set(); rs.forEach(x => { if (x !== r) s.add(x); }); syn.set(r, s); });
    });
    return { docs, df, syn, candidats: [...new Set([...df.keys(), ...syn.keys()])], moy: docs.reduce((s, d) => s + d.lg, 0) / Math.max(1, docs.length) };
  }
  function variantesMot(I, m) {                     // le mot, ses synonymes, et les mots proches (préfixe, faute de frappe)
    const v = new Map([[m, 1]]);
    const ajouter = (x, w) => { if ((v.get(x) || 0) < w) v.set(x, w); };
    (I.syn.get(m) || []).forEach(s => ajouter(s, 0.8));
    const connu = I.df.has(m) || I.syn.has(m);
    for (const x of I.candidats) {
      if (x === m) continue;
      if (m.length >= 5 && x.length >= 5 && (x.startsWith(m) || m.startsWith(x))) { ajouter(x, 0.7); continue; }
      const max = connu ? 0 : (m.length >= 8 ? 2 : (m.length >= 5 ? 1 : 0));
      if (max && distance(m, x, max) <= max) ajouter(x, 0.6);
    }
    [...v].forEach(([x, w]) => { if (x !== m && w < 0.8) (I.syn.get(x) || []).forEach(s => ajouter(s, w * 0.8)); });
    return v;
  }
  /* « ne marche pas », « n'arrive pas », « plante »… : un signe de panne, qu'on note par un mot commun
     aux questions et aux réponses (« Le dépôt ne réagit pas » est ainsi rapproché de « le dépôt ne marche pas ») */
  const PANNE = /\b(ne|n)\b.*\b(pas|plus|rien)\b|\b(marche|fonctionne|veut|arrive) pas\b|\bimpossible\b|\bbloque|\bplante/;
  function preparerQuestion(t) {
    const n = normaliser(t);
    let m = mots(n);
    if (PANNE.test(n)) {
      m = m.filter(x => !['march', 'fonctionn', 'arriv', 'veut'].includes(x)); m.push(racine('panne'));
    }
    return [...new Set(m)];
  }
  function chercher(I, question, avecEcran) {
    const q = preparerQuestion(question);
    if (!q.length) return [];
    const vars = q.map(m => variantesMot(I, m)), qn = normaliser(question);
    const N = I.docs.length, k1 = 1.2, b = 0.75, res = [];
    for (const d of I.docs) {
      let s = 0, couverts = 0;
      vars.forEach(v => {
        let meilleur = 0;
        v.forEach((w, x) => {
          const tf = d.tf.get(x); if (!tf) return;
          const df = I.df.get(x), idf = Math.log(1 + (N - df + 0.5) / (df + 0.5));
          meilleur = Math.max(meilleur, w * idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * d.lg / I.moy)));
        });
        if (meilleur > 0) { s += meilleur; couverts++; }
      });
      if (!s) continue;
      const couverture = couverts / vars.length;
      let score = s * (0.4 + 0.6 * couverture) * (d.e.poids || 1);
      if (d.phrases.some(p => p === qn)) score *= 1.5; else if (d.phrases.some(p => qn.includes(p) || p.includes(qn))) score *= 1.2;
      if (avecEcran && d.e.montrer && visible(d.e.montrer)) score *= 1.1;   // ce qui est à l'écran passe devant
      res.push({ e: d.e, score, couverture, nb: vars.length });
    }
    return res.sort((x, y) => y.score - x.score);
  }
  /* réponse sûre : assez de points, et les mots de la question retrouvés (tous s'il y en a un ou deux, la moitié au-delà) */
  /* La mascotte des assistants : une bulle de dialogue souriante, la même dans l'outil et chez le support. */
  let nMascotte = 0;
  function mascotte(classe) {
    const id = 'pem-m' + (++nMascotte);
    return '<svg class="' + (classe || 'pem-mascotte') + '" viewBox="0 0 300 290" aria-hidden="true" focusable="false">' +
      '<defs><radialGradient id="' + id + '" cx="34%" cy="28%" r="85%"><stop offset="0" stop-color="#FFD866"/><stop offset=".55" stop-color="#FAB40A"/>' +
      '<stop offset="1" stop-color="#E09300"/></radialGradient></defs>' +
      '<path d="M70 30h160a50 50 0 0 1 50 50v90a50 50 0 0 1-50 50h-90l-48 36 10-36h-32a50 50 0 0 1-50-50V80a50 50 0 0 1 50-50z" fill="url(#' + id + ')"/>' +
      '<ellipse cx="92" cy="66" rx="34" ry="16" fill="#fff" opacity=".35" transform="rotate(-18 92 66)"/>' +
      '<ellipse cx="115" cy="118" rx="17" ry="23" fill="#1d2766"/><ellipse cx="185" cy="118" rx="17" ry="23" fill="#1d2766"/>' +
      '<circle cx="121" cy="108" r="6" fill="#fff"/><circle cx="191" cy="108" r="6" fill="#fff"/>' +
      '<ellipse cx="88" cy="154" rx="15" ry="9" fill="#ED6E6C" opacity=".6"/><ellipse cx="212" cy="154" rx="15" ry="9" fill="#ED6E6C" opacity=".6"/>' +
      '<path d="M122 160Q150 188 178 160" stroke="#1d2766" stroke-width="10" stroke-linecap="round" fill="none"/></svg>';
  }
  const sure = r => !!r && r.score >= SEUIL && (r.couverture >= 0.999 || (r.nb >= 3 && r.couverture >= 0.5));

  /* ----- le panneau ----- */
  function indexPret() { if (!A.index) A.index = indexer(entreesAssistant(), (C.assistant || {}).synonymes); return A.index; }
  function creerAssistant() {
    if (document.getElementById('pem-as')) return;
    const as = typeof C.assistant === 'object' ? C.assistant : {};
    document.body.classList.add('pem-avec-assistant');
    const btn = el('button', 'pem-as-btn', mascotte('pem-as-icone') + '<span>' + esc(as.libelle || 'Une question ?') + '</span>');
    btn.type = 'button'; btn.id = 'pem-as-btn'; btn.setAttribute('data-tuto', 'assistant');
    btn.setAttribute('aria-expanded', 'false'); btn.setAttribute('aria-controls', 'pem-as');
    const p = el('section', 'pem-as'); p.id = 'pem-as'; p.hidden = true;
    p.setAttribute('role', 'dialog'); p.setAttribute('aria-modal', 'false'); p.setAttribute('aria-labelledby', 'pem-as-titre');
    p.innerHTML =
      '<div class="pem-as-tete">' + mascotte('pem-as-tete-mascotte') + '<h2 id="pem-as-titre">' + esc(as.titre || 'Assistant de l’outil') + '</h2>' +
        '<button type="button" class="pem-as-x" id="pem-as-fermer" aria-label="Fermer l’assistant">×</button>' +
        '<p>Répond à partir du guide de l’outil, sans connexion : rien ne quitte ce poste. Ce n’est pas une IA, il ne voit pas vos chiffres.</p></div>' +
      '<div class="pem-as-fil" id="pem-as-fil" role="log" aria-live="polite" aria-relevant="additions"></div>' +
      '<form class="pem-as-saisie" id="pem-as-form" autocomplete="off"><label for="pem-as-q" class="pem-vh">Votre question</label>' +
        '<input id="pem-as-q" type="text" maxlength="300" enterkeyhint="send" placeholder="' + esc('Ex. ' + (as.exemple || 'comment enregistrer mon travail ?')) + '">' +
        '<button type="submit" class="pem-as-envoyer">Envoyer</button></form>';
    document.body.appendChild(btn); document.body.appendChild(p);
    Object.assign(A, { panneau: p, fil: p.querySelector('#pem-as-fil'), saisie: p.querySelector('#pem-as-q'), bouton: btn });
    btn.addEventListener('click', () => (p.hidden ? ouvrirAssistant() : fermerAssistant(true)));
    p.querySelector('#pem-as-fermer').addEventListener('click', () => fermerAssistant(true));
    p.addEventListener('keydown', e => { if (e.key === 'Escape') { e.stopPropagation(); fermerAssistant(true); } });
    p.querySelector('#pem-as-form').addEventListener('submit', e => {
      e.preventDefault(); const q = A.saisie.value.trim(); if (!q) return; A.saisie.value = ''; poser(q);
    });
    A.saisie.addEventListener('keydown', e => {      // flèche haut : reprendre la dernière question pour la corriger
      if (e.key === 'ArrowUp' && !A.saisie.value && A.derniere) { e.preventDefault(); A.saisie.value = A.derniere; }
    });
  }
  function ouvrirAssistant() {
    if (!A.panneau) return;
    if (A.panneau.hidden) fermerTout();
    indexPret();
    if (!A.fil.childNodes.length) accueillir();
    A.panneau.hidden = false; A.bouton.setAttribute('aria-expanded', 'true');
    A.saisie.focus();
  }
  function fermerAssistant(rendreFocus) {
    if (!A.panneau || A.panneau.hidden) return;
    A.panneau.hidden = true; A.bouton.setAttribute('aria-expanded', 'false');
    if (rendreFocus) A.bouton.focus({ preventScroll: true });
  }
  function bulleAssistant(html) {                  // réponse : la mascotte à gauche, la bulle à droite
    const ligne = el('div', 'pem-as-ligne', mascotte('pem-as-avatar')), b = el('div', 'pem-as-lui', html);
    ligne.appendChild(b); A.fil.appendChild(ligne);
    const avant = ligne.previousElementSibling, debut = avant && avant.classList.contains('pem-as-moi') ? avant : ligne;
    A.fil.scrollTop = Math.max(0, debut.offsetTop - 8);   // le début de la réponse reste visible, même longue
    return b;
  }
  function bouton(zone, libelle, fn, classe) {
    const b = el('button', 'pem-b' + (classe ? ' ' + classe : '')); b.type = 'button'; b.textContent = libelle;
    b.addEventListener('click', () => fn(b)); zone.appendChild(b); return b;
  }
  function puces(b, items, titre) {                // items : questions (texte) ou réponses déjà trouvées ({ e })
    if (!items.length) return;
    const z = el('div', 'pem-as-puces');
    if (titre) { const t = el('p', 'pem-as-mini'); t.textContent = titre; z.appendChild(t); }
    items.forEach(x => {
      const c = el('button', 'pem-as-puce'); c.type = 'button'; c.textContent = typeof x === 'string' ? x : x.e.titre;
      c.addEventListener('click', () => (typeof x === 'string' ? poser(x) : (bulleMoi(x.e.titre), afficherReponse(x, []))));
      z.appendChild(c);
    });
    b.appendChild(z);
  }
  function bulleMoi(t) { const b = el('div', 'pem-as-moi'); b.textContent = t; A.fil.appendChild(b); }
  function suggestions() {
    const as = typeof C.assistant === 'object' ? C.assistant : {};
    const aLEcran = (as.questions || []).filter(x => x.ecran && visible(x.ecran)).map(x => x.q);
    const base = typeof as.suggestions === 'function' ? as.suggestions() : (as.suggestions || (as.questions || []).map(x => x.q));
    const liste = [...new Set(aLEcran.concat(base || []))].slice(0, 6);
    return liste.length ? liste : ['Faire la visite guidée', 'Ouvrir ou imprimer le guide complet', 'Où vont mes données ?'];
  }
  function accueillir() {
    const as = typeof C.assistant === 'object' ? C.assistant : {};
    puces(bulleAssistant('<p>' + esc(as.bonjour || 'Bonjour ! Posez votre question sur l’outil avec vos mots, ou choisissez un sujet :') + '</p>'), suggestions());
  }
  function poser(q) {
    q = String(q).slice(0, 300); A.derniere = q;
    bulleMoi(q);
    const n = normaliser(q), nb = n.split(' ').length;
    if (/^(bonjour|salut|hello|coucou|bonsoir)\b/.test(n) && nb <= 3) { puces(bulleAssistant('<p>Bonjour ! Que voulez-vous faire dans l’outil ?</p>'), suggestions()); return; }
    if (/^(merci|super|parfait|top|genial|ok|d accord)\b/.test(n) && nb <= 3) { bulleAssistant('<p>Avec plaisir. Une autre question ? Tapez-la ci-dessous.</p>'); return; }
    const R = chercher(indexPret(), q, true);
    if (sure(R[0])) {
      afficherReponse(R[0], R.slice(1).filter(r => r.score >= R[0].score * 0.55).slice(0, 3));
    } else if (R[0] && R[0].score >= SEUIL / 2) {
      puces(bulleAssistant('<p>Je ne suis pas sûr d’avoir compris. Vous cherchez peut-être :</p>'), R.slice(0, 3));
    } else sansReponse(q, R);
  }
  function afficherReponse(r, proches) {
    const e = r.e, ch = chapitres();
    const b = bulleAssistant('<p class="pem-as-titre-r">' + esc(e.titre) + '</p>' + (e.r || ''));
    const act = el('div', 'pem-as-actions');
    if (e.montrer && document.querySelector(selecteur(e.montrer))) bouton(act, 'Montre-moi', () => montrer(e), 'pri');
    if (e.action === 'visite') bouton(act, 'Lancer la visite', () => lancerVisite(), 'pri');
    if (e.action === 'guide') bouton(act, 'Ouvrir le guide', () => ouvrirGuide(0), 'pri');
    if (e.chapitre != null && ch[e.chapitre] && e.action !== 'guide') bouton(act, 'Lire « ' + texteDe(ch[e.chapitre][0]) + ' »', () => ouvrirGuide(e.chapitre));
    if (act.childNodes.length) b.appendChild(act);
    puces(b, proches, 'Questions proches :');
  }
  function sansReponse(q, R) {
    const b = bulleAssistant('<p>Je n’ai pas trouvé de réponse sûre dans le guide.</p><p class="pem-as-mini">Essayez avec d’autres mots, une idée à la fois. Sinon :</p>');
    const act = el('div', 'pem-as-actions');
    bouton(act, 'Ouvrir le guide', () => ouvrirGuide(0));
    if (urlSure(C.signalement)) {
      const a = el('a', 'pem-b'); a.href = C.signalement; a.target = '_blank'; a.rel = 'noopener noreferrer';
      a.textContent = 'Demander au référent'; act.appendChild(a);
    }
    bouton(act, 'Copier ma question', x => { if (copier(q)) x.textContent = 'Question copiée'; });
    b.appendChild(act);
    if (C.referent) { const p = el('p', 'pem-as-mini'); p.textContent = 'Référent de l’outil : ' + C.referent + '.'; b.appendChild(p); }
    puces(b, R.slice(0, 3), R.length ? 'Les sujets les plus proches :' : '');
  }
  function copier(t) {                              // sans réseau ; repli pour les navigateurs anciens
    const z = document.createElement('textarea'); z.value = t; z.setAttribute('readonly', '');
    z.style.position = 'fixed'; z.style.opacity = '0'; document.body.appendChild(z); z.select();
    let ok = false; try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    z.remove();
    if (!ok && global.navigator.clipboard) { global.navigator.clipboard.writeText(t).catch(() => {}); ok = true; }
    A.saisie.focus();
    return ok;
  }
  function montrer(e) {                             // éclaire l'élément sur l'écran, puis revient à l'assistant
    const etape = C.etapes.find(s => s.cible === e.montrer) || {};
    lancerVisite([{ cible: e.montrer, titre: esc(e.titre), texte: etape.texte || e.r, avant: etape.avant, marge: etape.marge }], ouvrirAssistant);
  }
  function expliquer(code) {                        // pour l'outil : PriseEnMain.assistant.expliquer('E-DEPOT-01')
    if (!A.panneau) return false;
    ouvrirAssistant();
    const d = A.index.docs.find(x => x.e.code === code);
    if (d) afficherReponse({ e: d.e }, []); else poser(String(code));
    return !!d;
  }
  /* pour les tests : chaque question doit mener à la réponse attendue (attendu null : aucune réponse sûre) */
  function verifierAssistant(tests) {
    const I = indexPret(), echecs = [];
    (tests || []).forEach(t => {
      const r = chercher(I, t.question, false)[0], ok = sure(r);
      const reussi = t.attendu == null ? !ok : ok && normaliser(r.e.titre).includes(normaliser(t.attendu));
      if (!reussi) echecs.push({ question: t.question, attendu: t.attendu, obtenu: ok ? r.e.titre : null, score: r ? Math.round(r.score * 100) / 100 : 0 });
    });
    return { total: (tests || []).length, echecs };
  }

  /* ---------- 5. bouton et démarrage ---------- */
  function creerBouton() {
    if (document.querySelector('[data-tuto="aide"]')) return;
    const b = el('button', 'pem-btn', '<span class="pem-q" aria-hidden="true">?</span>Prise en main');
    b.type = 'button'; b.setAttribute('data-tuto', 'aide');
    b.title = 'Visite guidée et guide complet, pour découvrir l’outil pas à pas';
    const parent = C.bouton ? document.querySelector(C.bouton) : null;
    if (parent) parent.appendChild(b); else { b.classList.add('pem-btn-flottant'); document.body.appendChild(b); }
    b.addEventListener('click', () => ouvrirAccueil(false));
  }
  // Outil local : rien ne le met à jour tout seul. Passé « peremptionMois » (6 par défaut) après « dateVersion »,
  // un bandeau discret invite à vérifier qu'il n'existe pas une version plus récente. Aucun appel réseau.
  function avertirPeremption() {
    const date = new Date(C.dateVersion || '');
    if (isNaN(date) || lsGet(C.appli + '-pem-perime-' + C.version)) return;
    const limite = new Date(date); limite.setMonth(limite.getMonth() + (Number(C.peremptionMois) || 6));
    if (new Date() < limite) return;
    const b = document.createElement('div');
    b.className = 'pem-perime'; b.setAttribute('role', 'status');
    const texte = document.createElement('span');
    texte.textContent = 'Cette version de ' + C.nom + ' date du ' + date.toLocaleDateString('fr-FR') + '. Vérifiez qu’il n’en existe pas une plus récente.';
    b.appendChild(texte);
    const lien = urlSure(C.lienDerniereVersion);
    if (lien) {
      const a = document.createElement('a');
      a.href = C.lienDerniereVersion; a.target = '_blank'; a.rel = 'noopener noreferrer'; a.textContent = 'Voir la dernière version';
      b.appendChild(a);
    }
    const fermer = document.createElement('button');
    fermer.type = 'button'; fermer.textContent = 'Compris';
    fermer.addEventListener('click', () => { lsSet(C.appli + '-pem-perime-' + C.version, '1'); b.remove(); });
    b.appendChild(fermer);
    document.body.insertBefore(b, document.body.firstChild);
  }
  /* Ouverture automatique : l'accueil une seule fois, à la toute première utilisation ; puis, après une mise à jour,
     l'encadré des nouveautés une seule fois. Si le navigateur ne peut rien retenir, rien ne s'ouvre seul
     (sinon l'accueil reviendrait à chaque lancement) : le bouton « ? Prise en main » reste toujours là. */
  /* Barèmes, taux, plafonds datés : parametres: { valablesJusquAu: 'AAAA-MM-JJ', libelle: 'barèmes 2026' }.
     Passé la date, un bandeau prévient à chaque lancement que les résultats peuvent être faux (rien n'est retenu). */
  function avertirParametres() {
    const P = C.parametres || {}, fin = new Date((P.valablesJusquAu || '') + 'T23:59:59');
    if (isNaN(fin) || new Date() <= fin) return;
    const b = document.createElement('div');
    b.className = 'pem-perime pem-bareme'; b.setAttribute('role', 'alert');
    const t = document.createElement('span');
    t.textContent = 'Attention : ' + (P.libelle || 'les barèmes de cet outil') + ' étai' + (/^les\b|s$/i.test(P.libelle || 'les') ? 'ent' : 't') +
      ' valable' + (/^les\b|s$/i.test(P.libelle || 'les') ? 's' : '') + ' jusqu’au ' + fin.toLocaleDateString('fr-FR') +
      '. Les résultats peuvent être faux : ne les diffusez pas et prévenez ' + (C.referent ? 'le référent (' + C.referent + ')' : 'le référent') + '.';
    b.appendChild(t);
    const x = document.createElement('button'); x.type = 'button'; x.textContent = 'Masquer';
    x.addEventListener('click', () => b.remove()); b.appendChild(x);
    document.body.insertBefore(b, document.body.firstChild);
  }
  function demarrer() {
    creerBouton();
    if (C.assistant) creerAssistant();
    avertirPeremption();
    avertirParametres();
    if (C.accueilAuto === false || !memoireDisponible()) return;
    if (!lsGet(cleVu()) && !lsGet(cleVuAncienne())) { setTimeout(() => ouvrirAccueil(true), 300); return; }
    lsSet(cleVu(), '1');
    if (lsGet(cleVersion()) !== C.version) setTimeout(ouvrirNouveautes, 300);
  }
  function verifierCibles() {                      // pour les tests : cibles introuvables dans la page
    return C.etapes.filter(s => s.cible && !s.facultatif && !document.querySelector(selecteur(s.cible))).map(s => s.cible);
  }
  function init(config) {
    const manque = ['appli', 'nom', 'version', 'etapes', 'guide'].filter(k => !config || config[k] == null);
    if (manque.length) { console.error('PriseEnMain.init : paramètre(s) manquant(s) : ' + manque.join(', ')); return; }
    C = config;
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', demarrer); else demarrer();
  }

  global.PriseEnMain = {
    init, ouvrirAccueil: () => ouvrirAccueil(false), lancerVisite: () => lancerVisite(), ouvrirGuide, verifierCibles,
    etat: () => ({ module: MODULE, etape: T.couche ? T.i : null, etapes: T.etapes.length, assistant: !!A.panneau }),
    assistant: {
      ouvrir: ouvrirAssistant, fermer: () => fermerAssistant(true), expliquer, verifier: verifierAssistant,
      poser: q => { ouvrirAssistant(); if (A.panneau) poser(q); },
      chercher: q => chercher(indexPret(), q, false).slice(0, 5).map(r => ({ titre: r.e.titre, source: r.e.source, score: Math.round(r.score * 100) / 100, couverture: r.couverture, sure: sure(r) })),
      sujets: () => indexPret().docs.length,
    },
    outils: { normaliser, mots, indexer, chercher, sure, mascotte },   // réutilisés par l'assistant du support (skill d'entretien)
  };
})(window);
