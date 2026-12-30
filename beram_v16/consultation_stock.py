"""Consultation du stock : recherche, filtres, liste, fiche de lecture, outils sortis, désactivation et suppression."""
import re
import sqlite3
import unicodedata

import pandas as pd
import streamlit as st

import navigation_tables as nav
import photos_stock

FILTRES = ('search', 'f_emplacement', 'f_categorie', 'f_etat', 'f_inactives')
CHAMPS = ['designation', 'reference', 'categorie', 'emplacement', 'marque', 'modele', 'numero_serie', 'fournisseur', 'responsable', 'etat_outillage']
DETAILS = [('reference', 'Référence'), ('categorie', 'Catégorie'), ('marque', 'Marque'), ('modele', 'Modèle'), ('numero_serie', 'N° de série'),
           ('fournisseur', 'Fournisseur'), ('responsable', 'Responsable / détenteur'), ('date_achat', 'Date d’achat'), ('fin_garantie', 'Fin de garantie')]
SORTIES_OUTIL = ('Prêt', 'Affectation chantier')


def texte(valeur):
    return '' if valeur is None or pd.isna(valeur) else str(valeur).strip()


def simple(valeur):
    """Minuscules, sans accents, espaces réduits."""
    plat = unicodedata.normalize('NFKD', texte(valeur))
    return ' '.join(''.join(c for c in plat if not unicodedata.combining(c)).casefold().replace('’', "'").split())


def sans_markdown(valeur):
    return re.sub(r'([\\`*_{}\[\]()#+\-.!|~$<>:&])', r'\\\1', texte(valeur))


def nombre(valeur):
    return f'{float(valeur or 0):.10g}'.replace('.', ',')


def jour(valeur):
    date = pd.to_datetime(texte(valeur) or None, errors='coerce')
    return texte(valeur) if pd.isna(date) else date.strftime('%d/%m/%Y')


def montant(valeur):
    return f'{float(valeur or 0):,.2f} €'.replace(',', '\u202f').replace('.', ',')


def chercher(data, demande):
    """Tous les mots doivent être présents. Renvoie (fiches trouvées, nombre trouvé seulement grâce aux notes)."""
    mots = simple(demande).split()
    if not mots or data.empty: return data, 0
    visible = data.apply(lambda r: f'#{r.id} ' + ' '.join(simple(r[c]) for c in CHAMPS), axis=1)
    complet = visible + ' ' + data.notes.map(simple)
    trouve = lambda serie: serie.map(lambda t: all(m in t for m in mots)).astype(bool)
    direct, tout = trouve(visible), trouve(complet)
    return pd.concat([data[direct], data[tout & ~direct]]), int((tout & ~direct).sum())


def etat(fiche):
    if not fiche.actif: return 'Désactivée'
    if fiche.type_stock == 'OUTILLAGE': return texte(fiche.etat_outillage) or 'Non renseigné'
    if fiche.stock_actuel <= 0: return 'Épuisé'
    return 'Stock bas' if fiche.stock_actuel <= fiche.stock_minimal else 'Disponible'


def outils_sortis(qdf):
    """Quantités prêtées ou affectées et pas encore rendues : [{id, designation, personne, quantite, depuis, type}].

    Un retour solde d'abord les sorties de la même personne, sinon les plus anciennes.
    """
    mouvements = qdf("""SELECT sm.article_stock_id,sa.designation,sm.type_mouvement,sm.quantite,sm.date_mouvement,sm.responsable,
        sm.fournisseur_tiers,p.nom projet FROM stock_mouvements sm JOIN stock_articles sa ON sa.id=sm.article_stock_id
        LEFT JOIN projets p ON p.id=sm.projet_id WHERE sa.type_stock='OUTILLAGE' AND sa.actif=1
        AND sm.type_mouvement IN ('Prêt','Affectation chantier','Retour') ORDER BY sm.date_mouvement,sm.id""")
    ouvertes = {}
    for m in mouvements.itertuples():
        lignes = ouvertes.setdefault(int(m.article_stock_id), [])
        personne = texte(m.fournisseur_tiers) or texte(m.responsable)
        if m.type_mouvement in SORTIES_OUTIL:
            lignes.append({'id': int(m.article_stock_id), 'designation': m.designation, 'type': m.type_mouvement, 'quantite': float(m.quantite),
                           'personne': personne or texte(m.projet) or 'Non précisé', 'depuis': m.date_mouvement})
            continue
        reste = float(m.quantite)
        for ligne in sorted(lignes, key=lambda l: simple(l['personne']) != simple(personne)):
            rendu = min(reste, ligne['quantite'])
            ligne['quantite'] -= rendu; reste -= rendu
    return [l for lignes in ouvertes.values() for l in lignes if l['quantite'] > 1e-9]


def tableau_sortis(sortis):
    if not sortis: return
    st.subheader('Outils sortis')
    vue = pd.DataFrame([{'Outil': l['designation'], 'Chez / pour': l['personne'], 'Quantité': l['quantite'], 'Depuis le': jour(l['depuis']), 'Motif': l['type']} for l in sortis])
    # Un même outil peut être chez deux personnes : la position sert d'identifiant.
    nav.selectable(vue, key='stock_sortis', ids=list(range(len(vue))), whole_row=True, on_pick=lambda n: nav.open_stock_item(sortis[n]['id'], 'OUTILLAGE'))


def aller(prefixe, vue):
    """À appeler depuis un bouton (on_click) ou juste avant st.rerun()."""
    st.session_state[f'{prefixe}_vue'] = vue
    st.session_state['beram_scroll'] = f'.st-key-{prefixe}_zone_{vue}'


def conserver_filtres(prefixe):
    """Streamlit oublie les champs non affichés : on les garde pendant la lecture d'une fiche.

    À appeler à chaque passage, avant l'affichage des champs, pour qu'ils soient aussi remplis au retour.
    """
    for nom in FILTRES:
        cle = f'{prefixe}_{nom}'
        if cle in st.session_state: st.session_state[cle] = st.session_state[cle]


def effacer_filtres(prefixe):
    for nom in FILTRES:
        st.session_state[f'{prefixe}_{nom}'] = '' if nom == 'search' else False if nom == 'f_inactives' else None


def filtrer(data, prefixe):
    """Applique les filtres mémorisés. Renvoie (fiches, trouvées par les notes)."""
    lire = lambda nom: st.session_state.get(f'{prefixe}_{nom}')
    vue = data if lire('f_inactives') else data[data.actif == 1]
    lieu = lire('f_emplacement')
    if lieu is not None:
        vue = vue[vue.emplacement.map(lambda e: simple(e) == simple(lieu) or bool(simple(lieu)) and simple(e).startswith(simple(lieu) + ' / ')).astype(bool)]
    if lire('f_categorie') is not None: vue = vue[vue.categorie.map(texte) == lire('f_categorie')]
    if lire('f_etat') is not None: vue = vue[vue.apply(etat, axis=1) == lire('f_etat')] if len(vue) else vue
    return chercher(vue, lire('search'))


def liste(data, prefixe, libelle, store, sortis):
    """Recherche, filtres et tableau sur toute la largeur."""
    pluriel = 'matériaux' if libelle == 'matériau' else 'outils'
    if data.empty:
        st.info(f'Aucun {libelle} enregistré.')
        return
    base = data if st.session_state.get(f'{prefixe}_f_inactives') else data[data.actif == 1]
    options = {'f_emplacement': sorted(set(base.emplacement.map(texte))), 'f_categorie': sorted(set(base.categorie.map(texte))),
               'f_etat': sorted(set(base.apply(etat, axis=1))) if len(base) else []}
    for nom, valeurs in options.items():
        if st.session_state.get(f'{prefixe}_{nom}') not in valeurs: st.session_state[f'{prefixe}_{nom}'] = None
    c1, c2, c3, c4 = st.columns([2, 1.3, 1.3, 1])
    c1.text_input('Rechercher', key=f'{prefixe}_search', placeholder='Nom, référence, marque, note…', icon=':material/search:', label_visibility='collapsed')
    for colonne, nom, titre, tous in ((c2, 'f_emplacement', 'Emplacement', 'Tous les emplacements'), (c3, 'f_categorie', 'Catégorie', 'Toutes les catégories'), (c4, 'f_etat', 'État', 'Tous les états')):
        colonne.selectbox(titre, options[nom], index=None, placeholder=tous, format_func=lambda x: x or 'Non renseigné', key=f'{prefixe}_{nom}', label_visibility='collapsed')
    vue, par_notes = filtrer(data, prefixe)
    with st.container(horizontal=True, vertical_alignment='center'):
        n = len(vue)
        total = f"{n} {libelle if n == 1 else pluriel}" + (f' sur {len(base)}' if n != len(base) else '')
        st.caption(total + (f' · dont {par_notes} grâce aux notes' if par_notes else '') + (' · touchez une ligne pour ouvrir sa fiche' if n else ''), width='content')
        if n != len(base): st.button('Effacer les filtres', type='tertiary', key=f'{prefixe}_effacer', on_click=effacer_filtres, args=(prefixe,))
        if (data.actif != 1).any(): st.toggle('Voir les fiches désactivées', key=f'{prefixe}_f_inactives')
    if vue.empty:
        st.info('Aucune fiche ne correspond à cette recherche ou à ces filtres.')
        return
    chez = {}
    for ligne in sortis: chez.setdefault(ligne['id'], []).append(ligne['personne'])
    # Les colonnes masquées (None) gardent l'information disponible dans l'export du tableau.
    tableau = pd.DataFrame({
        'Photo': [photos_stock.vignette(store, p) for p in vue.photo_chemin], 'Désignation': vue.designation.map(texte).values,
        'Quantité': [f'{nombre(q)} {texte(u)}'.strip() for q, u in zip(vue.stock_actuel, vue.unite)], 'Emplacement': vue.emplacement.map(texte).values,
        'État': vue.apply(etat, axis=1).values, 'Chez / pour': [', '.join(dict.fromkeys(chez.get(int(i), []))) for i in vue.id],
        'Référence': vue.reference.map(texte).values, 'Catégorie': vue.categorie.map(texte).values, 'id': vue.id.values})
    masquees = {'id': None}
    if not chez: masquees['Chez / pour'] = None
    if not tableau.Photo.notna().any(): masquees['Photo'] = None
    # Lignes plus hautes dès qu'un nom est long : il passe à la ligne au lieu d'être coupé.
    hauteur = 66 if tableau['Désignation'].str.len().max() > 30 else 44
    nav.selectable(tableau, key=f'stock_{prefixe}', target=f'{prefixe}_edit_select', hint=False, whole_row=True, row_height=hauteur, height=min(len(tableau), 12 if hauteur == 44 else 9) * hauteur + 38,
                   on_pick=lambda item: (nav.set_selection(item, 'movement_item14'), aller(prefixe, 'fiche')),
                   column_config={'Photo': st.column_config.ImageColumn('Photo', width='small'), 'Désignation': st.column_config.TextColumn('Désignation', width=230), **masquees})


def choisir(data, prefixe, libelle):
    """Fiche ouverte. Le sélecteur parcourt la liste filtrée, ou toutes les fiches si celle-ci n'y est pas."""
    cle = f'{prefixe}_edit_select'
    parcours, _ = filtrer(data, prefixe)
    if st.session_state.get(cle) not in set(parcours.id): parcours = data
    noms = {int(r.id): f'#{r.id} | {r.designation}' for r in parcours.itertuples()}
    if st.session_state.get(cle) not in noms: return None
    item = nav.choose(f'Choisir un {libelle}', noms, cle, formatter=noms.get)
    return data[data.id == item].iloc[0]


def attaches(con, item):
    """Ce qui serait perdu en supprimant la fiche : (mouvements autres que le stock initial, lignes d'inventaire)."""
    return (con.execute("SELECT COUNT(*) FROM stock_mouvements WHERE article_stock_id=? AND type_mouvement<>'Stock initial'", (item,)).fetchone()[0],
            con.execute('SELECT COUNT(*) FROM stock_inventaire_lignes WHERE article_stock_id=?', (item,)).fetchone()[0])


def supprimer(db, store, item):
    with db() as con:
        con.execute('BEGIN IMMEDIATE')
        fiche = con.execute('SELECT photo_chemin FROM stock_articles WHERE id=?', (item,)).fetchone()
        if not fiche: raise ValueError('Cette fiche n’existe plus.')
        if any(attaches(con, item)): raise ValueError('Cette fiche a un historique. Désactivez-la plutôt.')
        preuves = [r[0] for r in con.execute('SELECT justificatif_chemin FROM stock_mouvements WHERE article_stock_id=?', (item,)).fetchall()]
        con.execute('DELETE FROM stock_articles WHERE id=?', (item,))
    # Les fichiers partent après la fiche : un échec ne laisse jamais une fiche sans sa photo.
    for chemin in filter(None, [fiche[0]] + preuves): store.remove(chemin)


def activer(db, item, actif):
    with db() as con: con.execute('UPDATE stock_articles SET actif=? WHERE id=?', (int(actif), item))


def historique(qdf, item):
    return qdf("""SELECT sm.date_mouvement,sm.type_mouvement,sm.quantite,sm.emplacement_source,sm.emplacement_destination,sm.fournisseur_tiers,
        sm.responsable,p.nom projet,sm.commentaire FROM stock_mouvements sm LEFT JOIN projets p ON p.id=sm.projet_id
        WHERE sm.article_stock_id=? ORDER BY sm.date_mouvement DESC,sm.id DESC""", (item,))


def fiche(db, qdf, store, row, prefixe, sortis, apercu_document):
    """Lecture de la fiche ; rien n'est modifiable sans action explicite."""
    item, outil = int(row.id), row.type_stock == 'OUTILLAGE'
    st.subheader(sans_markdown(row.designation), anchor=False)
    if not row.actif: st.warning('Fiche désactivée : elle n’apparaît plus dans les listes, les rapports et les inventaires.')
    gauche, droite = st.columns([1, 1.6], gap='large')
    with gauche: photos_stock.panneau_fiche(db, store, row, apercu_document)
    with droite:
        c1, c2 = st.columns(2)
        c1.metric('Quantité', f'{nombre(row.stock_actuel)} {texte(row.unite)}'.strip())
        c2.metric('État', etat(row))
        st.markdown(f"**Emplacement :** {sans_markdown(row.emplacement) or 'non renseigné'}")
        for l in sortis:
            if l['id'] == item: st.info(f"{'Prêté à' if l['type'] == 'Prêt' else 'Affecté à'} {sans_markdown(l['personne'])} depuis le {jour(l['depuis'])} ({nombre(l['quantite'])} {texte(row.unite)})".strip())
        champs = [d for d in DETAILS if outil or d[0] in ('reference', 'categorie', 'fournisseur') or texte(row[d[0]])]
        lignes, vides = [], []
        for champ, titre in champs:
            valeur = jour(row[champ]) if champ in ('date_achat', 'fin_garantie') else texte(row[champ])
            if valeur: lignes.append(f'**{titre} :** {sans_markdown(valeur)}')
            else: vides.append(titre)
        if row.prix_unitaire: lignes.append(f'**Prix unitaire HT :** {montant(row.prix_unitaire)} · **Valeur :** {montant(row.valeur_stock)}')
        else: vides.append('Prix')
        if not outil: lignes.append(f'**Stock minimal :** {nombre(row.stock_minimal)} {sans_markdown(row.unite)}')
        st.markdown('  \n'.join(lignes))
        if vides: st.caption('Non renseigné : ' + ', '.join(vides) + '.')
        with st.container(horizontal=True):
            st.button('Modifier la fiche', icon=':material/edit:', type='primary', key=f'{prefixe}_modifier_{item}', on_click=aller, args=(prefixe, 'modification'))
            if row.actif: st.button('Enregistrer un mouvement', icon=':material/swap_horiz:', key=f'stock_goto_move_{item}', on_click=nav.open_movement, args=(item,))
    notes = texte(row.notes)
    if notes:
        st.markdown('**Notes**')
        with st.container(border=True, height=260 if len(notes) > 900 else 'content'):
            st.markdown('  \n'.join(sans_markdown(l) for l in notes.splitlines()))
    mouvements = historique(qdf, item)
    st.markdown('**Mouvements**')
    if mouvements.empty: st.caption('Aucun mouvement.')
    else:
        vue = pd.DataFrame({'Date': mouvements.date_mouvement.map(jour), 'Type': mouvements.type_mouvement, 'Quantité': mouvements.quantite.map(nombre),
            'De': mouvements.emplacement_source.map(texte), 'Vers': mouvements.emplacement_destination.map(texte),
            'Personne / tiers': [' · '.join(filter(None, (texte(a), texte(b)))) for a, b in zip(mouvements.fournisseur_tiers, mouvements.responsable)],
            'Projet': mouvements.projet.map(texte), 'Commentaire': mouvements.commentaire.map(texte)})
        vue = vue[[c for c in vue if c in ('Date', 'Type', 'Quantité') or (vue[c] != '').any()]]
        st.dataframe(vue, hide_index=True, width='stretch', height=min(len(vue), 8) * 35 + 38)
    with st.expander('Désactiver ou supprimer' if row.actif else 'Réactiver ou supprimer', icon=':material/archive:', key=f'{prefixe}_retrait_{item}', on_change='rerun'):
        if row.actif:
            st.caption('Désactiver retire la fiche des listes, alertes, rapports et inventaires, sans rien effacer. Vous pourrez la réactiver.')
            if abs(row.stock_actuel) > 1e-9: st.caption(f'Il reste {nombre(row.stock_actuel)} {sans_markdown(row.unite)} en stock : cette quantité ne sera plus comptée.')
        if st.button('Désactiver la fiche' if row.actif else 'Réactiver la fiche', key=f'{prefixe}_actif_{item}'):
            activer(db, item, not row.actif)
            fin(prefixe, 'Fiche désactivée.' if row.actif else 'Fiche réactivée.', 'liste' if row.actif else 'fiche')
        con = db()
        try: mvt, inventaires = attaches(con, item)
        finally: con.close()
        if mvt or inventaires:
            st.caption(f"Suppression impossible : la fiche a un historique ({mvt} mouvement{'s' if mvt > 1 else ''} hors stock initial, {inventaires} ligne{'s' if inventaires > 1 else ''} d’inventaire).")
            return
        sur = st.checkbox('Confirmer la suppression définitive de la fiche, de sa photo et de son stock initial', key=f'{prefixe}_delete_confirm_{item}')
        if st.button('Supprimer', disabled=not sur, key=f'{prefixe}_delete_{item}'):
            try: supprimer(db, store, item)
            except (ValueError, sqlite3.Error) as exc: st.error(str(exc))
            else: fin(prefixe, 'Fiche supprimée.', 'liste')


def fin(prefixe, message, vue):
    st.session_state['stock_notice'] = message
    st.session_state.pop('beram_cache', None)
    aller(prefixe, vue)
    st.session_state['beram_scroll'] = 'TOP'  # le message s'affiche en haut
    st.rerun()
