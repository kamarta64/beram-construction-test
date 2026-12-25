"""Formulaire partagé : création catalogue, modification et création dans le chiffrage."""
import streamlit as st
import pandas as pd
import catalogue_v11 as cv11
import referentiels_v14 as refs
import catalogue_v15 as v15
import navigation_tables as nav

from filtres_catalogue import chain_select, assignment_picker, filter_controls, tree_nodes, add_paths, filter_branch, match_text, GEN_FIELDS, select_value, clear_prefix

def choice(label, options, current, key, free=False, container=None):
    c=container or st
    vals=list(dict.fromkeys(['']+list(options)+([current] if current else [])))
    sentinel='＋ Nouveau nom…'
    if free: vals.append(sentinel)
    selected=c.selectbox(label,vals,index=vals.index(current) if current in vals else 0,format_func=lambda s:s or '— Aucun —',key=key)
    # This field is always rendered so the form also works inside st.form (no conditional rerender needed).
    if free:
        new=c.text_input('Nouveau nom (si sélectionné)',key=key+'_new',help='Sélectionnez « Nouveau nom… » pour enregistrer une nouvelle valeur.')
        if selected==sentinel: return new.strip()
    return selected

def article_form(db,qdf,paths,corps_names, prefix, row=None, default_corps=None, quick=False):
    """Return saved article id (or None). Widgets deliberately outside a batched Streamlit form."""
    aid=None if row is None else int(row['id'])
    get=lambda k: refs.clean(row.get(k)) if row is not None else ''
    version=st.session_state.get(prefix+'_revision',0)
    key=f'{prefix}_{aid or "new"}_{version}'
    if not corps_names:
        st.warning('Créez un corps de métier dans Administration.'); return None
    if row is not None and pd.notna(row.get('produit_canonique_id')):
        st.info("Ce produit est rapproché d’un autre produit. Consultez Qualité et rapprochements pour annuler le rapprochement.")
        return None
    generics=qdf("SELECT * FROM article_generiques ORDER BY nom,id")
    current_gid=int(row['generique_id']) if row is not None and pd.notna(row.get('generique_id')) else None
    tree=qdf('SELECT id,nom,parent_id FROM article_categories')
    with st.expander("Filtrer les génériques à associer",expanded=False):
        selected_cat,selected_trade,query=filter_controls(tree,key+'_generic_filter',sorted(generics.corps_metier.dropna().unique()),description="Nom ou code du générique, catégorie, métier…")
    found=add_paths(filter_branch(generics,tree_nodes(tree),selected_cat),paths)
    if selected_trade is not None: found=found[found.corps_metier.eq(selected_trade)]
    found=found.loc[match_text(found,query,GEN_FIELDS)]
    glabel={int(r.id):f"{r.nom} · {paths.get(r.categorie_id,'Non classé')} · {r.code}" for r in found.itertuples()}
    if current_gid is not None and current_gid not in glabel:
        gcurrent=generics.loc[generics.id==current_gid].iloc[0]
        glabel[current_gid]=f"{gcurrent.nom} · {gcurrent.code} (générique actuel, hors filtres)"
    st.caption(f"{len(found)} générique(s) correspondant aux filtres")
    with st.expander("Choisir un générique dans le tableau"):
        nav.selectable(found[["code","nom","Chemin","corps_metier"]],key=key+"_generics",ids=found.id.tolist(),target=key+"_generic")
    options=[None]+list(glabel)
    gid=select_value("Article générique *",options,key+'_generic',default=current_gid,
            formatter=lambda i:"＋ Créer un nouveau générique" if i is None else glabel[i])
    cols=st.columns(2)
    if gid is None:
        generic_name=cols[0].text_input("Nom de l’article générique *",key=key+'_generic_name')
        corps_options=list(dict.fromkeys(corps_names+([get('corps_metier')] if get('corps_metier') else [])))
        corps_default=get('corps_metier') or default_corps
        corps=cols[1].selectbox('Corps de métier *',corps_options,index=corps_options.index(corps_default) if corps_default in corps_options else 0,key=key+'_trade')
        current=int(row['categorie_id']) if row is not None and pd.notna(row['categorie_id']) else None
        suggestion=cv11.suggest(f'{generic_name} {corps}',paths) if generic_name.strip() else None
        if suggestion is not None and suggestion!=current:
            st.caption('Suggestion : '+paths[suggestion])
            if st.button('Utiliser cette catégorie',key=key+'_suggest'):
                st.session_state[key+'_suggested']=suggestion
                clear_prefix(key+'_assign_')
        cat=assignment_picker(tree,st.session_state.get(key+'_suggested',current),key+'_assign')
    else:
        g=generics.loc[generics.id==gid].iloc[0]
        generic_name=g.nom; corps=g.corps_metier; cat=None if pd.isna(g.categorie_id) else int(g.categorie_id)
        st.caption(f"Corps de métier : {corps} · classement hérité du générique.")
        if cat is None: st.warning("Ce générique doit être classé dans l’onglet Articles génériques.")
    st.markdown("**Produit / variante**")
    cols=st.columns(2)
    name=cols[0].text_input('Désignation du produit *',value=get('article'),key=key+'_name',placeholder="Ex. Prise Dooxie blanche 16 A")
    reference=cols[1].text_input('Référence interne (vide = automatique)',value=get('reference_interne'),key=key+'_ref')
    units=qdf('SELECT nom FROM ref_unites ORDER BY nom').nom.tolist()
    unit_options=list(dict.fromkeys(['U']+units+([get('unite')] if get('unite') else [])))
    unit=cols[1].selectbox('Unité de mesure *',unit_options,index=unit_options.index(get('unite')) if get('unite') in unit_options else 0,key=key+'_unit')
    brand=choice('Marque',qdf('SELECT nom FROM ref_marques ORDER BY nom').nom.tolist(),get('marque'),key+'_brand',True,cols[0])
    model=cols[0].text_input("Modèle / gamme",value=get("modele"),key=key+'_model')
    fabricant=cols[1].text_input("Référence fabricant",value=get("reference_fabricant"),key=key+'_manufacturer')
    dimensions=cols[1].text_input('Dimensions / conditionnement existant',value=get('dimensions'),key=key+'_dim')
    description=st.text_area('Description ou désignation technique',value=get('designation'),key=key+'_desc')
    if row is not None and get('reference') and get('reference')!=get('reference_interne'):
        st.caption('Référence historique conservée : '+get('reference'))
    if cat is not None: st.caption('Classification : '+paths.get(cat,''))
    existing={} if aid is None else dict(qdf('SELECT nom,valeur FROM article_caracteristiques WHERE article_id=?',(aid,)).itertuples(index=False,name=None))
    fields=cv11.fields(paths.get(cat,'')) if cat is not None else []
    # Inherit configurable fields from all ancestors.
    tree=qdf('SELECT id,parent_id FROM article_categories')
    parents={int(r.id):None if pd.isna(r.parent_id) else int(r.parent_id) for r in tree.itertuples()}
    seen=set(); i=cat
    while i is not None and i not in seen:
        seen.add(i); fields+=qdf('SELECT nom FROM ref_modeles_techniques WHERE categorie_id=? ORDER BY nom',(i,)).nom.tolist(); i=parents.get(i)
    fields=list(dict.fromkeys(fields+list(existing)))
    vals={}
    if fields:
        st.markdown('**Caractéristiques techniques**')
        for field in fields:
            vals[field]=st.text_input(field,value=refs.clean(existing.get(field)),key=key+'_feat_'+field)
    actif=True if quick else st.checkbox('Produit actif',value=True if row is None else bool(row['actif']),key=key+'_active')
    offer=None
    if aid is None:
        with st.expander('Premier tarif fournisseur (facultatif)',expanded=quick):
            supplier=choice('Fournisseur',qdf('SELECT nom FROM fournisseurs WHERE actif=1 ORDER BY nom').nom.tolist(),'',key+'_supplier',True)
            ref=st.text_input('Référence fournisseur',key=key+'_supref')
            desc=st.text_input('Désignation fournisseur',key=key+'_supdesc')
            price=st.number_input('Prix fournisseur HT (0 = non renseigné)',min_value=0.,step=.01,key=key+'_price')
            offer={'fournisseur':supplier,'reference':ref,'designation':desc,'prix':price}
    data={'article':name,'reference_interne':reference,'generique_id':gid,'generique_nom':generic_name,'modele':model,'reference_fabricant':fabricant,'corps_metier':corps,'unite':unit,'marque':brand,'dimensions':dimensions,'designation':description,'categorie_id':cat,'actif':int(actif)}
    with db() as con: duplicates=refs.duplicate_articles(con,data,aid) if name.strip() else []
    allow=False
    if duplicates:
        st.warning('Article similaire : '+', '.join(f"#{r['id']} – {r['article']}" for r in duplicates[:5]))
        allow=st.checkbox('Confirmer qu’il s’agit d’une variante distincte',key=key+'_duplicate')
    if st.button('Créer et sélectionner' if quick else ('Enregistrer les modifications' if aid else 'Créer le produit'),key=key+'_save',type='primary'):
        try:
            if offer and not offer['fournisseur'] and (offer['reference'] or offer['designation'] or offer['prix']): raise ValueError('Choisissez un fournisseur pour enregistrer le tarif.')
            with db() as con:
                con.execute('BEGIN IMMEDIATE')
                result=v15.save_product(con,data,vals,aid,offer,allow)
            st.session_state[prefix+'_revision']=version+1
            return result
        except (ValueError, __import__('sqlite3').IntegrityError) as e:
            st.error(str(e))
    return None
