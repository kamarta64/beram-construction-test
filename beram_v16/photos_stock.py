"""Photos du stock : réduction, vignettes, ajout sur une fiche et rapprochement de plusieurs photos."""
import base64
import re
import sqlite3
import unicodedata
import uuid
import zipfile
from io import BytesIO
from pathlib import PurePosixPath

import streamlit as st
from PIL import Image, ImageOps

FORMATS = ['jpg', 'jpeg', 'png', 'webp', 'avif']
DOSSIER = 'pieces_jointes/stock'
COTE_MAX, VIGNETTE = 1200, 120
MAX_PHOTOS, MAX_ZIP = 100, 200 * 1024 * 1024
ILLISIBLE = (OSError, ValueError, SyntaxError, Image.DecompressionBombError)


def est_image(chemin):
    return bool(chemin) and str(chemin).lower().rsplit('.', 1)[-1] in FORMATS


def reduire(donnees, cote=COTE_MAX, qualite=82):
    """Image droite, sans données cachées (position GPS), en JPEG léger."""
    try:
        with Image.open(BytesIO(donnees)) as source:
            image = ImageOps.exif_transpose(source).convert('RGBA')
    except ILLISIBLE as exc: raise ValueError('Photo illisible ou format non pris en charge.') from exc
    image.thumbnail((cote, cote))
    fond = Image.new('RGB', image.size, 'white')
    fond.paste(image, mask=image.getchannel('A'))
    sortie = BytesIO()
    fond.save(sortie, 'JPEG', quality=qualite, optimize=True)
    return sortie.getvalue()


def deposer(store, donnees):
    return store.put(f'{DOSSIER}/photo_{uuid.uuid4().hex}.jpg', reduire(donnees), 'image/jpeg')


@st.cache_data(show_spinner=False, max_entries=600)
def _vignette(chemin, _store):
    return 'data:image/jpeg;base64,' + base64.b64encode(reduire(_store.get(chemin), VIGNETTE, 75)).decode()


def vignette(store, chemin):
    if not est_image(chemin): return None
    try: return _vignette(chemin, store)
    except (OSError, ValueError, sqlite3.Error): return None


def associer(db, store, choix):
    """`choix` : {id de fiche: contenu de l'image}. Tout est enregistré, ou rien."""
    nouveaux = {}
    try:
        for item, donnees in choix.items(): nouveaux[item] = deposer(store, donnees)
        with db() as con:
            con.execute('BEGIN IMMEDIATE')
            anciens = []
            for item, chemin in nouveaux.items():
                ligne = con.execute('SELECT photo_chemin FROM stock_articles WHERE id=?', (item,)).fetchone()
                if not ligne: raise ValueError(f'La fiche #{item} n’existe plus.')
                anciens.append(ligne[0])
                con.execute('UPDATE stock_articles SET photo_chemin=? WHERE id=?', (chemin, item))
    except Exception:
        for chemin in nouveaux.values(): store.remove(chemin)
        raise
    for chemin in filter(None, anciens): store.remove(chemin)


def panneau_fiche(db, store, fiche, apercu_document):
    """Photo de la fiche sélectionnée : affichage, ajout, remplacement, suppression."""
    item, chemin = int(fiche.id), fiche.photo_chemin if isinstance(fiche.photo_chemin, str) else ''
    if est_image(chemin):
        try: st.image(store.get(chemin), width=320)
        except FileNotFoundError: st.warning('Photo introuvable.')
    elif chemin: apercu_document()
    with st.expander('Remplacer la photo' if chemin else 'Ajouter une photo', icon=':material/photo_camera:', key=f'photo_bloc_{item}', on_change='rerun'):
        passage = st.session_state.get('photo_passage', 0)
        recu = st.file_uploader('Photo', type=FORMATS, key=f'photo_fiche_{item}_{passage}')
        if chemin and not est_image(chemin): st.caption('Le document actuel de cette fiche sera remplacé.')
        if st.button('Enregistrer la photo', type='primary', disabled=recu is None, key=f'photo_valider_{item}'):
            try: associer(db, store, {item: recu.getvalue()})
            except (ValueError, sqlite3.Error) as exc: st.error(str(exc))
            else: terminer('Photo enregistrée.')
        if est_image(chemin):
            sur = st.checkbox('Confirmer la suppression de la photo', key=f'photo_confirmer_{item}')
            if st.button('Supprimer la photo', disabled=not sur, key=f'photo_supprimer_{item}'):
                with db() as con: con.execute('UPDATE stock_articles SET photo_chemin=NULL WHERE id=?', (item,))
                store.remove(chemin)
                terminer('Photo supprimée.')


def terminer(message):
    st.session_state['stock_notice'] = message
    st.session_state['photo_passage'] = st.session_state.get('photo_passage', 0) + 1
    st.rerun()


def mots(texte):
    simple = unicodedata.normalize('NFKD', str(texte or '')).encode('ascii', 'ignore').decode().lower()
    return re.findall(r'[a-z]+|\d+', simple)


def proposer(nom, fiches):
    """Fiche la plus proche du nom de fichier, ou None en cas de doute. `fiches` : [(id, référence, désignation)]."""
    cherches = set(mots(PurePosixPath(nom).stem))
    notes = []
    for item, reference, designation in fiches:
        exact = max((len(m) for m in (mots(reference), mots(designation)) if m and set(m) == cherches), default=0)
        connus = set(mots(reference)) | set(mots(designation))
        commun = cherches & connus
        if not any(len(m) > 2 for m in commun): continue
        note = 2 if exact else sum(map(len, commun)) / sum(map(len, cherches))
        notes.append((note, len(commun) / len(connus), item))
    notes.sort(reverse=True)
    if not notes or notes[0][0] < 0.6: return None
    if len(notes) > 1 and notes[1][:2] == notes[0][:2]: return None
    return notes[0][2]


def lire(recus):
    """Photos reçues, y compris dans un fichier ZIP : [(nom, contenu)]."""
    photos = []
    for recu in recus:
        if not recu.name.lower().endswith('.zip'):
            photos.append((recu.name, recu.getvalue()))
            continue
        try:
            with zipfile.ZipFile(BytesIO(recu.getvalue())) as archive:
                images = [i for i in archive.infolist() if not i.is_dir() and est_image(i.filename) and not i.filename.startswith('__MACOSX')]
                if len(images) > MAX_PHOTOS or sum(i.file_size for i in images) > MAX_ZIP: raise ValueError('ZIP trop volumineux : 100 photos au maximum.')
                photos += [(PurePosixPath(i.filename).name, archive.read(i)) for i in images]
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc: raise ValueError(f'{recu.name} : fichier ZIP illisible.') from exc
    if len(photos) > MAX_PHOTOS: raise ValueError('100 photos au maximum à la fois.')
    return photos


def panneau_lot(db, store, articles, cle):
    if articles.empty: return
    with st.expander('Associer plusieurs photos', icon=':material/photo_library:', key=f'photo_lot_bloc_{cle}', on_change='rerun'):
        passage = st.session_state.get('photo_passage', 0)
        st.caption('Déposez les photos, ou un fichier ZIP. BERAM propose une fiche d’après le nom de chaque fichier ; vous vérifiez avant d’enregistrer.')
        recus = st.file_uploader('Photos', type=FORMATS + ['zip'], accept_multiple_files=True, key=f'photo_lot_{cle}_{passage}')
        if not recus: return
        try: photos = lire(recus)
        except ValueError as exc: st.error(str(exc)); return
        if not photos: st.info('Aucune photo trouvée.'); return
        libelles = {int(r.id): f"#{r.id} | {r.designation}" + (' (a déjà une photo)' if isinstance(r.photo_chemin, str) and r.photo_chemin else '') for r in articles.itertuples()}
        fiches = [(int(r.id), r.reference, r.designation) for r in articles.itertuples()]
        options, choix, doublons = [None] + list(libelles), {}, set()
        for n, (nom, donnees) in enumerate(photos):
            c1, c2 = st.columns([1, 4], vertical_alignment='center')
            try: c1.image(reduire(donnees, 200, 75), width=90)
            except ValueError as exc: c2.warning(f'{nom} : {exc}'); continue
            propose = proposer(nom, fiches)
            item = c2.selectbox(nom, options, index=options.index(propose), format_func=lambda i: 'Ne pas utiliser' if i is None else libelles[i], key=f'photo_choix_{cle}_{passage}_{n}_{nom}')
            if item is None: continue
            if item in choix: doublons.add(item)
            choix[item] = donnees
        if doublons: st.error('Deux photos visent la même fiche : ' + ', '.join(libelles[i] for i in sorted(doublons)) + '. Gardez-en une seule.')
        n = len(choix)
        if st.button(f"Enregistrer {n} photo{'s' if n > 1 else ''}", type='primary', disabled=not n or bool(doublons), key=f'photo_lot_valider_{cle}'):
            try: associer(db, store, choix)
            except (ValueError, sqlite3.Error) as exc: st.error(f'Aucune photo enregistrée. {exc}')
            else: terminer(f"{n} photo{'s enregistrées' if n > 1 else ' enregistrée'}.")
