"""Nom réel des articles du catalogue, et choix en deux temps : article générique, puis produit.

Le champ `article` reprend l'intitulé générique ; le nom commercial est dans `reference`
(`reference_historique` dans article_catalog). Lecture seule : rien n'est modifié dans la base.
"""
import re
from collections import Counter

import pandas as pd
import streamlit as st

import filtres_catalogue as filters
import navigation_tables as nav
from catalogue_v11 import normalized
from consultation_stock import sans_markdown

SANS_VALEUR = {'', 'nc', 'xx', 'x', 'a renseigner', 'none'}
TOUS = ''


def propre(valeur):
    return '' if valeur is None or pd.isna(valeur) else ' '.join(str(valeur).split()).strip('\u200e\u200f')


def utile(valeur):
    valeur = propre(valeur)
    return '' if normalized(valeur) in SANS_VALEUR else valeur


def nom_reel(historique, article):
    return utile(historique) or propre(article)


def reference(r):
    """Référence du fabricant, sinon code du fournisseur (rangé dans `designation`)."""
    return utile(r.reference_fabricant) or utile(r.designation)


def _compact(valeur):
    # « 10ml » (mètres linéaires) et « 10m » désignent la même longueur.
    return re.sub(r'(\d)ml\b', r'\1m', propre(valeur).casefold()).replace(' ', '').replace('×', 'x').replace('*', 'x')


def libelles(catalogue):
    """{id: « nom réel · dimensions · fournisseur »}, sans répétition, toujours distinct, par ordre alphabétique."""
    base, complements = {}, {}
    for r in catalogue.itertuples():
        nom, item = nom_reel(r.reference_historique, r.article), int(r.id)
        morceaux, dimensions, fournisseur, ref = [nom], utile(r.dimensions), utile(r.fournisseur_moins_cher), reference(r)
        if dimensions and _compact(dimensions) not in _compact(nom): morceaux.append(dimensions)
        ref = '' if ref and _compact(ref) in _compact(nom) else ref
        if fournisseur: morceaux.append(fournisseur)
        elif ref: morceaux.append(f'réf. {ref}'); ref = ''
        base[item], complements[item] = ' · '.join(morceaux), ref
    for complement in (lambda i: f' · réf. {complements[i]}' if complements[i] else '', lambda i: f' · #{i}'):
        doubles = {t for t, n in Counter(base.values()).items() if n > 1}
        base = {i: t + complement(i) if t in doubles else t for i, t in base.items()}
    return dict(sorted(base.items(), key=lambda paire: normalized(paire[1])))


def choisir(catalogue, cle):
    """Renvoie la ligne du produit choisi, ou None tant que rien n'est choisi."""
    noms = libelles(catalogue)
    generiques = catalogue.generique.map(propre)
    nombres = Counter(generiques)
    cle_gen = f'{cle}_generique'
    if st.session_state.get(cle_gen, TOUS) not in nombres: st.session_state[cle_gen] = TOUS
    c1, c2 = st.columns([1, 1.7])
    choix = c1.selectbox('1. Article générique', [TOUS] + sorted(nombres, key=normalized), key=cle_gen,
                         format_func=lambda g: f'Tous ({len(catalogue)})' if g == TOUS else f'{g} ({nombres[g]})')
    produits = catalogue if choix == TOUS else catalogue[generiques == choix]
    retenus = set(produits.id.astype(int))
    ids = [i for i in noms if i in retenus]
    if len(ids) == 1: st.session_state[cle] = ids[0]
    elif st.session_state.get(cle) not in ids: st.session_state[cle] = None
    item = c2.selectbox('2. Produit réel', ids, index=None, key=cle, format_func=lambda i: noms.get(i, str(i)), placeholder=f'Choisir parmi {len(ids)} produits')
    with st.expander('Choisir dans un tableau'):
        lignes = produits.set_index('id').loc[ids].reset_index()
        tableau = pd.DataFrame({'Produit réel': [nom_reel(h, a) for h, a in zip(lignes.reference_historique, lignes.article)], 'Dimensions': lignes.dimensions.map(utile),
            'Référence': [reference(r) for r in lignes.itertuples()], 'Fournisseur': lignes.fournisseur_moins_cher.map(utile), 'Article générique': lignes.generique.map(propre)})
        nav.selectable(tableau, key=f'{cle}_tableau', ids=ids, target=cle, hint=False, whole_row=True,
                       column_config={'Produit réel': st.column_config.TextColumn('Produit réel', width=380)})
    return None if item is None else produits[produits.id == item].iloc[0]


def fiche(r, prix):
    """Contrôle avant l'entrée ou la sortie."""
    st.markdown(f'**{sans_markdown(nom_reel(r.reference_historique, r.article))}**')
    infos = [('Article générique', r.generique), ('Marque', ' '.join(filter(None, (utile(r.marque), utile(r.modele))))), ('Dimensions', utile(r.dimensions)),
             ('Référence', reference(r)), ('Fournisseur', utile(r.fournisseur_moins_cher)), ('Prix HT', prix), ('Unité', r.unite), ('Référence BERAM', r.reference_article)]
    infos = [(t, propre(v)) for t, v in infos if propre(v)]
    milieu = (len(infos) + 1) // 2
    for colonne, partie in zip(st.columns(2), (infos[:milieu], infos[milieu:])):
        colonne.markdown('  \n'.join(f'**{t} :** {sans_markdown(v)}' for t, v in partie))
