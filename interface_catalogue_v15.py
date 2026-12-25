"""Écrans V15 d'administration du catalogue."""
from datetime import date
import sqlite3
import streamlit as st
import pandas as pd
import catalogue_v15 as v15
import catalogue_v11 as cv11
import navigation_tables as nav
from filtres_catalogue import (assignment_picker, filter_controls, tree_nodes, filtered_catalogue,
    supplier_text, search_tokens, select_value, clear_prefix)

def safe(val):
    return "" if pd.isna(val) else str(val)

def generic_rows(qdf):
    return qdf("""SELECT g.*,COUNT(a.id) nb_produits,
        SUM(CASE WHEN a.actif=1 AND a.produit_canonique_id IS NULL THEN 1 ELSE 0 END) actifs
        FROM article_generiques g LEFT JOIN articles a ON a.generique_id=g.id GROUP BY g.id ORDER BY g.nom""")
def catalogue_filters(qdf,paths,trades,products):
    g=generic_rows(qdf)
    tree=qdf('SELECT id,nom,parent_id FROM article_categories')
    with st.container(border=True):
        st.markdown("**Rechercher et filtrer le catalogue**")
        st.caption("Ces filtres s’appliquent aux listes et sélecteurs des cinq onglets de consultation et gestion. Une branche inclut toutes ses sous-catégories.")
        cid,trade,query=filter_controls(tree,'catalogue_v151_filter',list(dict.fromkeys(trades+g.corps_metier.dropna().tolist())))
        shown,filtered=filtered_catalogue(g,products,tree_nodes(tree),cid,trade,query,supplier_text(qdf) if search_tokens(query) else None)
        st.caption(f"{len(shown)} / {len(g)} génériques · {len(filtered)} / {len(products)} produits (actifs et archivés)")
    return shown,filtered

def generic_screen(db,qdf,paths,trades,shown,products_shown):
    nav.selectable(shown[['code','nom','Chemin','corps_metier','nb_produits','actifs']],key='generics',ids=shown.id.tolist(),target='gen_pick15',extra={'gen_action15':'Consulter / modifier'},
        column_config={'code':'Code générique','nom':'Désignation','Chemin':st.column_config.TextColumn('Catégorie / Sous-catégories',width='large'),'corps_metier':'Corps de métier','nb_produits':'Produits','actifs':'Actifs'})
    action=st.radio('Gérer les articles génériques',['Consulter / modifier','Créer'],horizontal=True,key='gen_action15')
    labels={int(r.id):f"{r.code} · {r.nom} · {r.Chemin}" for r in shown.itertuples()}
    if not trades: st.warning('Créez un corps de métier.'); return
    if action=='Consulter / modifier':
        if not labels:
            st.info('Aucun générique ne correspond aux filtres. Réinitialisez-les ou choisissez Créer.')
            return
        gid=select_value('Article générique',labels,'gen_pick15',formatter=labels.get)
        row=shown.loc[shown.id==gid].iloc[0]
        variants=qdf("""SELECT id,reference_interne,article,marque,modele,reference_fabricant,dimensions,unite,actif,produit_canonique_id
            FROM articles WHERE generique_id=? ORDER BY actif DESC,id""",(gid,))
        filtered_variants=variants.loc[variants.id.isin(products_shown.id)]
        all_variants=False
        if len(filtered_variants)<len(variants):
            all_variants=st.checkbox('Afficher aussi les variantes hors recherche de ce générique',key=f'gen_all_variants_{gid}')
            if all_variants: filtered_variants=variants
        st.caption(f'{len(filtered_variants)} / {len(variants)} variantes rattachées')
        editable=set(filtered_variants.loc[filtered_variants.produit_canonique_id.isna(),'id'].tolist())
        nav.selectable(filtered_variants.drop(columns='id'),key=f'generic_variants_{gid}',ids=filtered_variants.id.tolist(),on_pick=lambda aid: nav.select_product(aid,editable,reset_filters=all_variants,show_inactive=True))
        st.subheader('Fiche générique : '+str(row.nom))
        name=st.text_input('Désignation générique *',row.nom,key=f'gen_name_{gid}')
        corps=list(dict.fromkeys(trades+[row.corps_metier]))
        trade=st.selectbox('Corps de métier',corps,index=corps.index(row.corps_metier),key=f'gen_trade_{gid}')
        desc=st.text_area('Description générique',safe(row.description),key=f'gen_desc_{gid}')
        current=None if pd.isna(row.categorie_id) else int(row.categorie_id)
        sugg=cv11.suggest(f'{name} {trade}',paths)
        if sugg is not None and sugg!=current:
            if st.button('Appliquer la suggestion : '+paths[sugg],key=f'gen_sugg_{gid}'):
                st.session_state[f'gen_suggested_{gid}']=sugg
                clear_prefix(f'gen_class_{gid}_')
        st.markdown('**Catégorie et sous-catégories du générique**')
        cat=assignment_picker(qdf('SELECT id,nom,parent_id FROM article_categories'),st.session_state.get(f'gen_suggested_{gid}',current),f'gen_class_{gid}')
        if st.button('Enregistrer le générique et classer ses produits',type='primary',key=f'gen_save_{gid}'):
            try:
                with db() as con: v15.update_generic(con,gid,name,cat,trade,desc)
                st.session_state['stock_notice']='Article générique mis à jour.'
                st.rerun()
            except (ValueError,sqlite3.IntegrityError) as e: st.error(str(e))
        if not row.nb_produits and st.button('Supprimer ce générique vide',key=f'gen_del_{gid}'):
            with db() as con: con.execute('DELETE FROM article_generiques WHERE id=?',(gid,))
            st.rerun()
    else:
        name=st.text_input('Désignation générique *',key='gen_new_name')
        trade=st.selectbox('Corps de métier',trades,key='gen_new_trade')
        st.markdown('**Catégorie et sous-catégories du nouveau générique**')
        cat=assignment_picker(qdf('SELECT id,nom,parent_id FROM article_categories'),None,'gen_new_class')
        desc=st.text_area('Description',key='gen_new_desc')
        if st.button('Créer le générique',type='primary',key='gen_new_save'):
            try:
                with db() as con: gid=v15.create_generic(con,name,cat,trade,desc)
                clear_prefix('gen_new_class_')
                st.session_state['stock_notice']='Générique créé ou déjà présent.'
                st.rerun()
            except (ValueError,sqlite3.IntegrityError) as e: st.error(str(e))

def quality_screen(db,qdf,paths):
    st.subheader('Qualité et rapprochements')
    rows=qdf("""SELECT a.id,a.generique_id,g.nom generique,a.reference_interne,a.article,a.marque,a.modele,a.reference_fabricant,
        a.reference reference_historique,a.designation,a.dimensions,a.unite,a.categorie_id,a.actif,a.produit_canonique_id,
        (SELECT COUNT(*) FROM v15_offres o WHERE o.produit_id=a.id AND o.eligible=1) tarifs,
        (SELECT COUNT(*) FROM article_fiches f WHERE f.article_id=a.id) fiches,
        (SELECT COUNT(*) FROM lignes l WHERE l.article_id=a.id) utilisations,
        (SELECT COUNT(*) FROM stock_articles s WHERE s.article_id=a.id) stocks
        FROM articles a JOIN article_generiques g ON g.id=a.generique_id ORDER BY g.nom,a.id""")
    active=rows[rows.actif.eq(1)&rows.produit_canonique_id.isna()].copy()
    active['Catégorie']=active.categorie_id.map(paths)
    roots=qdf('SELECT id FROM article_categories WHERE parent_id IS NULL').id.tolist()
    masks={'Tarif manquant / invalide':active.tarifs.eq(0),'Classement à affiner':active.categorie_id.isna()|active.categorie_id.isin(roots),
        'Référence fabricant manquante':active.reference_fabricant.fillna('').str.strip().eq(''),'Marque manquante':active.marque.fillna('').str.strip().eq(''),
        'Fiche technique manquante':active.fiches.eq(0)}
    c=st.columns(3)
    c[0].metric('Produits actifs',len(active)); c[1].metric('Sans tarif valable',int(masks['Tarif manquant / invalide'].sum())); c[2].metric('Classement à affiner',int(masks['Classement à affiner'].sum()))
    issue=st.selectbox('Contrôle',list(masks),key='qc_issue15')
    flagged=active.loc[masks[issue],['id','generique','reference_interne','article','marque','reference_fabricant','Catégorie','dimensions','unite','tarifs']].copy()
    nav.selectable(flagged,key="quality_issues",on_pick=lambda aid: nav.select_product(aid,set(active.id.tolist()),reset_filters=True))
    st.download_button('Exporter les anomalies CSV',flagged.to_csv(index=False,sep=';').encode('utf-8-sig'),file_name='controle_catalogue.csv',mime='text/csv',key='qc_csv15')
    st.divider()
    st.markdown('**Rapprocher des fiches d’un produit strictement identique**')
    st.caption('Un même générique peut regrouper des produits différents. Vérifiez la marque, le modèle, les caractéristiques et le conditionnement avant tout rapprochement. Les identifiants, documents, stocks et chiffrages restent sur leurs fiches historiques ; seules les offres sont comparées ensemble pour le produit cible.')
    group_counts=active.groupby('generique_id').size()
    gids=group_counts[group_counts>1].index.tolist()
    if gids:
        names=active.drop_duplicates('generique_id').set_index('generique_id').generique.to_dict()
        gid=st.selectbox('Générique avec plusieurs produits',gids,format_func=lambda i:f'{names[i]} ({group_counts[i]})',key='qc_group15')
        candidates=active[active.generique_id==gid]
        compare=qdf('SELECT article_id,fournisseur,reference_fournisseur,designation_fournisseur,prix_unitaire FROM article_fournisseurs WHERE article_id IN ('+','.join('?'*len(candidates))+') ORDER BY article_id',tuple(int(i) for i in candidates.id))
        nav.selectable(candidates[['id','reference_interne','article','marque','modele','reference_fabricant','reference_historique','designation','dimensions','unite','utilisations','stocks']],key=f'quality_candidates_{gid}',target=f'qc_target_{gid}')
        st.dataframe(compare,hide_index=True,use_container_width=True)
        labels={int(r.id):f'#{r.id} · {r.reference_interne} · {r.article} · {safe(r.dimensions)} · {safe(r.designation)}' for r in candidates.itertuples()}
        ids=list(labels)
        target=nav.choose('Produit de référence à conserver',ids,f'qc_target_{gid}',formatter=labels.get)
        others=[i for i in ids if i!=target]
        source=st.selectbox('Fiche à rapprocher',others,format_func=labels.get,key=f'qc_source_{gid}_{target}')
        s=candidates.loc[candidates.id==source].iloc[0]; t=candidates.loc[candidates.id==target].iloc[0]
        if safe(s.designation) and v15.norm(s.designation)==v15.norm(t.designation): st.info('Indice : désignation/référence historique identique. Ce n’est pas une preuve d’identité.')
        confirm=st.checkbox('Je confirme qu’il s’agit exactement du même produit, dans la même unité et le même conditionnement.',key=f'qc_confirm_{source}_{target}')
        note=st.text_input('Justification du rapprochement',key=f'qc_note_{source}_{target}')
        if st.button('Rapprocher et conserver les fiches historiques',disabled=not confirm,type='primary',key=f'qc_merge_{source}_{target}'):
            try:
                with db() as con: v15.merge_products(con,source,target,note)
                st.session_state['stock_notice']='Rapprochement enregistré. Les offres sont regroupées ; opération réversible.'
                st.rerun()
            except (ValueError,sqlite3.IntegrityError) as e: st.error(str(e))
    else: st.info('Aucun groupe comportant plusieurs produits actifs.')
    merged=rows[rows.produit_canonique_id.notna()]
    if not merged.empty:
        st.markdown('**Rapprochements existants**')
        nav.selectable(merged[['id','reference_interne','article','produit_canonique_id','utilisations','stocks']],key='merged',target='qc_undo15')
        labels={int(r.id):f'#{r.id} {r.article} → #{int(r.produit_canonique_id)}' for r in merged.itertuples()}
        source=nav.choose('Annuler le rapprochement de',labels,'qc_undo15',formatter=labels.get)
        if st.button('Rétablir la fiche séparée',key='qc_undo_btn15'):
            with db() as con: v15.unmerge_product(con,source)
            st.session_state['stock_notice']='Fiche réactivée et offres séparées.'; st.rerun()
    st.divider()
    st.markdown('**Vérifier les références importées de l’ancien Excel**')
    offers=qdf('SELECT * FROM article_fournisseurs ORDER BY id')
    probable=[r for r in offers.to_dict('records') if v15.probable_reference_inversion(r)]
    if probable:
        st.caption('L’ancien Excel contenait parfois le code fournisseur dans « Désignation ». Inversion proposée, jamais appliquée automatiquement.')
        tab=pd.DataFrame(probable)
        st.dataframe(tab[['id','article_id','fournisseur','reference_fournisseur','designation_fournisseur']],hide_index=True,use_container_width=True)
        labels={r['id']:f"#{r['id']} · {r['fournisseur']} · {r['designation_fournisseur']}" for r in probable}
        oid=nav.choose('Offre à corriger',labels,'qc_invert15',formatter=labels.get)
        if st.button('Intervertir référence et désignation de cette offre',key='qc_invert_btn15'):
            try:
                with db() as con: v15.correct_offer_reference(con,oid)
                st.session_state['stock_notice']='Référence corrigée ; valeurs d’origine conservées.'; st.rerun()
            except (ValueError,sqlite3.IntegrityError) as e: st.error(str(e))
    else: st.info('Aucune inversion probable détectée.')
    with st.expander('Journal des rapprochements'):
        st.dataframe(qdf('SELECT date_action,source_id,cible_id,action,commentaire FROM rapprochements_produits ORDER BY id DESC'),hide_index=True)
