"""Transfert de plusieurs fiches de stock vers un même emplacement, en une seule opération."""
from datetime import date
import sqlite3
import uuid

import pandas as pd
import streamlit as st

import referentiels_v14 as refs

TOUS = 'Tous les emplacements'
SOLDE = """SELECT COALESCE(SUM(CASE WHEN type_mouvement IN ('Entrée','Retour','Stock initial','Ajustement +') THEN quantite
    WHEN type_mouvement IN ('Sortie','Affectation chantier','Mise au rebut','Prêt','Ajustement -') THEN -quantite ELSE 0 END),0)
    FROM stock_mouvements WHERE article_stock_id=?"""


def fiches_a_destination(con, fiche, destination):
    """Même règle de correspondance que refs.transfer_stock."""
    if fiche['article_id'] is not None and fiche['type_stock'] == 'MATERIAU':
        return con.execute("""SELECT id FROM stock_articles WHERE article_id IN (SELECT id FROM v15_produits_lies
            WHERE produit_id=(SELECT produit_id FROM v15_produits_lies WHERE id=?)) AND type_stock='MATERIAU'
            AND lower(trim(emplacement))=lower(trim(?)) AND id<>?""", (fiche['article_id'], destination, fiche['id'])).fetchall()
    origine = fiche['origine_stock_id'] or fiche['id']
    return con.execute("""SELECT id FROM stock_articles WHERE origine_stock_id=? AND lower(trim(emplacement))=lower(trim(?))
        AND id<>?""", (origine, destination, fiche['id'])).fetchall()


def transferer(con, attendus, destination, jour, responsable='', commentaire=''):
    """Déplace tout le stock de chaque fiche. `attendus` : {id: emplacement affiché à l'écran}.

    Lève ValueError au premier problème ; l'appelant annule alors toute la transaction.
    """
    destination = refs.clean(destination)
    if not attendus: raise ValueError('Cochez au moins un article.')
    if destination not in refs.location_paths(con).values(): raise ValueError('Emplacement de destination inconnu.')
    for item, depart in attendus.items():
        fiche = con.execute('SELECT * FROM stock_articles WHERE id=? AND actif=1', (item,)).fetchone()
        if not fiche: raise ValueError(f'Fiche #{item} inactive ou supprimée. Rechargez la page.')
        nom = f"{fiche['designation']} (#{item})"
        source = refs.clean(fiche['emplacement'])
        if refs.folded(source) != refs.folded(depart): raise ValueError(f'{nom} a changé d’emplacement entre-temps. Rechargez la page.')
        if refs.folded(source) == refs.folded(destination): raise ValueError(f'{nom} se trouve déjà à cet emplacement.')
        quantite = float(con.execute(SOLDE, (item,)).fetchone()[0])
        if quantite <= 0: raise ValueError(f'{nom} n’a pas de stock à déplacer.')
        if fiches_a_destination(con, fiche, destination):
            # Une fiche existe déjà là-bas : on regroupe, avec la règle de valorisation existante.
            try: refs.transfer_stock(con, item, destination, quantite, jour, responsible=responsable, comment=commentaire)
            except ValueError as exc: raise ValueError(f'{nom} : {exc}') from exc
            continue
        # Sinon la fiche entière change de place : pas de fiche vide laissée au départ.
        con.execute("""INSERT INTO stock_mouvements(article_stock_id,type_mouvement,quantite,prix_unitaire,emplacement_source,
            emplacement_destination,date_mouvement,responsable,commentaire,transfert_id) VALUES(?,'Transfert',?,?,?,?,?,?,?,?)""",
            (item, quantite, float(fiche['prix_unitaire'] or 0), source, destination, jour, responsable, commentaire, uuid.uuid4().hex))
        con.execute('UPDATE stock_articles SET emplacement=? WHERE id=?', (destination, item))
    return len(attendus)


def panneau(db, articles, destinations):
    with st.expander('Déplacer plusieurs articles', icon=':material/move_down:', key='tg_bloc', on_change='rerun'):
        dispo = articles[articles.stock_actuel > 0].copy()
        dispo['emplacement'] = dispo.emplacement.fillna('')
        if dispo.empty: st.info('Aucun article en stock à déplacer.'); return
        passage = st.session_state.setdefault('tg_passage', 0)
        c1, c2 = st.columns(2)
        depart = c1.selectbox('Emplacement de départ', [TOUS] + sorted(set(dispo.emplacement)), format_func=lambda x: x or 'Non renseigné', key='tg_depart')
        destination = c2.selectbox('Nouvel emplacement', [d for d in destinations if d and d != depart], index=None, placeholder='Choisir', key=f'tg_destination_{passage}')
        if depart != TOUS: dispo = dispo[dispo.emplacement == depart]
        dispo = dispo.sort_values(['emplacement', 'designation']).reset_index(drop=True)
        tout = st.checkbox(f'Tout cocher ({len(dispo)})', key=f'tg_tout_{passage}')
        vue = pd.DataFrame({'Déplacer': tout, 'Article': dispo.designation, 'Référence': dispo.reference.fillna(''),
                            'Emplacement actuel': dispo.emplacement, 'Stock': dispo.stock_actuel, 'Unité': dispo.unite.fillna('')})
        choix = st.data_editor(vue, hide_index=True, width='stretch', disabled=[c for c in vue if c != 'Déplacer'],
                               key=f'tg_liste_{passage}_{depart}_{tout}')
        coches = dispo[choix['Déplacer'].to_numpy(dtype=bool)]
        if destination:
            deja = coches.emplacement.map(refs.folded) == refs.folded(destination)
            if deja.any(): st.caption(f'Déjà à cet emplacement, donc ignorés : {int(deja.sum())}.')
            coches = coches[~deja]
        c1, c2, c3 = st.columns(3)
        jour = c1.date_input('Date du transfert', value=date.today(), key='tg_date')
        responsable = c2.text_input('Responsable', key=f'tg_responsable_{passage}')
        commentaire = c3.text_input('Commentaire', key=f'tg_commentaire_{passage}')
        st.caption('Tout le stock de chaque article coché est déplacé. Pour une partie seulement, utilisez le type « Transfert » ci-dessous. Si un article pose problème, aucun n’est déplacé.')
        n = len(coches)
        texte = f"Déplacer {n} article{'s' if n > 1 else ''} vers {destination}" if n and destination else 'Déplacer les articles cochés'
        if st.button(texte, type='primary', disabled=not (n and destination), key='tg_valider'):
            try:
                with db() as con:
                    con.execute('BEGIN IMMEDIATE')
                    transferer(con, dict(zip(coches.id.astype(int).tolist(), coches.emplacement)), destination, jour.isoformat(), responsable.strip(), commentaire.strip())
            except (ValueError, sqlite3.Error) as exc: st.error(f'Aucun article déplacé. {exc}')
            else:
                st.session_state['stock_notice'] = f"{n} article{'s déplacés' if n > 1 else ' déplacé'} vers {destination}."
                st.session_state['tg_passage'] = passage + 1
                st.rerun()
