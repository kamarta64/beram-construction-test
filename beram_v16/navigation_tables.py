"""Navigation par les lignes des tableaux Streamlit (V15.2).

Le clic ne réalise aucune écriture métier : il transmet uniquement l'identifiant
stable de la ligne à un formulaire existant. Les positions affichées sont
résolues dans l'ordre exact des données transmises au tableau.
"""
from hashlib import sha256
import json
import streamlit as st


def row_id(ids, rows):
    """Résoudre une seule position valide, y compris après un tri à l'écran."""
    if len(rows) != 1:
        return None
    pos = rows[0]
    if not isinstance(pos, int) or isinstance(pos, bool) or not 0 <= pos < len(ids):
        return None
    return ids[pos]


def selectable(frame, *, key, ids=None, target=None, extra=None, on_pick=None, hint=True, whole_row=False, **kwargs):
    """Tableau à sélection unique, avec callback exécuté AVANT les widgets.

    Un changement de filtre, de projet ou d'ordre crée une autre identité de
    widget. Un ancien indice ne peut donc pas ouvrir une autre fiche.
    L'état du formulaire est indépendant de l'état de sélection du tableau.
    whole_row : toucher une cellule suffit, sans viser la case à cocher.
    « single-column » neutralise les en-têtes : sans lui, trier ouvrirait une fiche.
    """
    ids = tuple(frame["id"].tolist() if ids is None else ids)
    if len(ids) != len(frame) or len(set(ids)) != len(ids):
        raise ValueError(f"Identifiants de sélection non uniques ou mal alignés : {key}")
    options = dict(use_container_width=True, hide_index=True)
    options.update(kwargs)
    if not ids:
        st.dataframe(frame, **options)
        return
    signature = sha256(json.dumps(ids, ensure_ascii=False, default=str).encode()).hexdigest()[:20]
    widget_key = f"nav_table_{key}_{signature}"

    def selected():
        state = st.session_state.get(widget_key, {})
        selection = state.get("selection", {})
        rows = selection.get("rows", []) or [cell[0] for cell in selection.get("cells", [])]
        value = row_id(ids, rows)
        if value is None:
            return
        if target is not None:
            st.session_state[target] = value
        for name, val in (extra or {}).items():
            st.session_state[name] = val
        if on_pick is not None:
            on_pick(value)

    if hint:
        st.caption("Sélectionnez une ligne pour ouvrir la fiche correspondante.")
    st.dataframe(frame, key=widget_key, on_select=selected, selection_mode=["single-row", "single-cell", "single-column"] if whole_row else "single-row", **options)


def set_selection(value, *keys):
    for key in keys:
        st.session_state[key] = value


def choose(label, options, key, *, formatter=None):
    """Sélecteur de secours, limité aux identifiants du contexte courant."""
    options = list(options)
    if not options:
        st.session_state.pop(key, None)
        return None
    if st.session_state.get(key) not in options:
        st.session_state[key] = options[0]
    return st.selectbox(label, options, key=key, format_func=formatter or str)


def clear_keys(prefix):
    for key in list(st.session_state):
        if str(key).startswith(prefix):
            del st.session_state[key]


def select_product(aid, editable_ids, *, reset_filters=False, show_inactive=False):
    if reset_filters:
        clear_keys("catalogue_v151_filter_")
    st.session_state["art_inactive"] = bool(show_inactive or st.session_state.get("art_inactive"))
    # Merged products can be consulted but not edited as independent products.
    st.session_state["catalogue_section"] = "Produits / variantes" if aid in editable_ids else "Catalogue enrichi"
    st.session_state["catalogue_action14"] = "Modifier / archiver / dupliquer"
    st.session_state["beram_page"] = "Articles"
    set_selection(aid,"catalogue_edit_pick","offer_article15","docs_article151","extra_aid")


def go_product_section(aid, section, key):
    st.session_state["catalogue_section"] = section
    st.session_state[key] = aid


def product_links(aid):
    cols=st.columns(3)
    for col,section,key in zip(cols,("Tarifs fournisseurs","Fiches techniques","Catalogue enrichi"),("offer_article15","docs_article151","extra_aid")):
        col.button(section,key=f"product_link_{key}_{aid}",on_click=go_product_section,args=(aid,section,key),use_container_width=True)


def product_table(frame, key, target):
    columns=["generique","reference_article","article","Chemin"]
    selectable(frame[columns],key=key,ids=frame.id.tolist(),target=target)


def open_ged_document(doc_id):
    st.session_state["beram_page"]="GED"
    st.session_state["ged_section"]="Documents"
    st.session_state["ged_pick"]=doc_id
    for key,value in {"ged_search":"","ged_cat_filter":"Toutes","ged_status_filter":"Tous","ged_corps_filter":"Tous","ged_archived_filter":True}.items():
        st.session_state[key]=value


def open_stock_item(item_id, stock_type):
    section,prefix=("Matériaux","materials") if stock_type=="MATERIAU" else ("Outillage","tools")
    st.session_state["beram_page"]="Stock"
    st.session_state["stock_section"]=section
    for name,value in {"search":"","f_emplacement":None,"f_categorie":None,"f_etat":None,"f_inactives":False,"vue":"fiche"}.items():
        st.session_state[f"{prefix}_{name}"]=value
    st.session_state["beram_scroll"]=f".st-key-{prefix}_zone_fiche"
    set_selection(item_id,f"{prefix}_edit_select","movement_item14")


def open_movement(item_id):
    st.session_state["stock_section"]="Mouvements"
    st.session_state["movement_item14"]=item_id
