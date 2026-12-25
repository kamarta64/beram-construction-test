"""Filtres partagés du catalogue V15.1 : arborescence illimitée et recherche textuelle."""
from collections import Counter
import pandas as pd
import streamlit as st
from catalogue_v11 import normalized

NON_CLASSES = -1

def tree_nodes(rows):
    return {int(r.id):(str(r.nom),None if pd.isna(r.parent_id) else int(r.parent_id)) for r in rows.itertuples()}

def tree_paths(nodes):
    paths={}
    for i in nodes:
        names=[]; seen=set(); k=i
        while k in nodes and k not in seen:
            seen.add(k); name,k=nodes[k]; names.insert(0,name)
        paths[i]=' / '.join(names)
    return paths

def descendants(nodes, cid):
    if cid is None: return set(nodes)
    found={cid}
    while True:
        new=found|{i for i,(_,p) in nodes.items() if p in found}
        if new==found: return found
        found=new

def filter_branch(frame, nodes, cid, column='categorie_id'):
    if cid is None: return frame.copy()
    if cid==NON_CLASSES: return frame.loc[~frame[column].isin(nodes)].copy()
    return frame.loc[frame[column].isin(descendants(nodes,cid))].copy()

def clear_prefix(prefix):
    for k in list(st.session_state):
        if str(k).startswith(prefix): del st.session_state[k]

def select_value(label, options, key, *, default=None, formatter=None, **kwargs):
    options=list(options)
    if not options: return None
    if key in st.session_state and st.session_state[key] not in options:
        del st.session_state[key]
    return st.selectbox(label,options,index=options.index(default) if default in options else 0,
                        format_func=formatter or str,key=key,**kwargs)

def chain_select(rows, current, prefix, *, filter_mode=False):
    """Choose one node. At each depth, stopping selects the current entire branch."""
    nodes=tree_nodes(rows); paths=tree_paths(nodes)
    current=None if pd.isna(current) else current
    initial=[]; seek=current
    while seek in nodes and seek not in initial:
        initial.insert(0,seek); seek=nodes[seek][1]
    result=None; depth=0; parent=None; seen=set()
    parents={p for _,p in nodes.values() if p is not None}
    while True:
        siblings=[i for i,(_,p) in nodes.items() if p==parent and i not in seen]
        # Expandable roots are easier to distinguish from legacy root-only classifications.
        siblings.sort(key=lambda i:(normalized(nodes[i][0]),i not in parents,i))
        if not siblings and depth: break
        options=[None]+([NON_CLASSES] if filter_mode and depth==0 else [])+siblings
        default=initial[depth] if depth<len(initial) and initial[depth] in siblings else (NON_CLASSES if depth==0 and filter_mode and current==NON_CLASSES else None)
        root=depth==0
        labels={}
        counts={}
        for i in siblings: counts[normalized(nodes[i][0])]=counts.get(normalized(nodes[i][0]),0)+1
        for i in siblings:
            name=nodes[i][0]
            if root and i not in parents: name+=' · sans sous-catégorie'
            if counts[normalized(nodes[i][0])]>1: name+=f' [#{i}]'
            labels[i]=name
        labels[None]=('Toutes les catégories' if root else 'Toutes les sous-catégories de cette branche') if filter_mode else ('— Choisir une catégorie —' if root else '— Classer à ce niveau —')
        labels[NON_CLASSES]='Non classés uniquement'
        label='Catégorie principale' if root else ('Sous-catégorie' if depth==1 else f'Sous-catégorie · niveau {depth+1}')
        if root and not filter_mode: label+=' *'
        chosen=select_value(label,options,f'{prefix}_cat_{depth}_{parent}',default=default,formatter=lambda i, labels=labels: labels[i])
        if chosen is None: break
        if chosen==NON_CLASSES: return chosen
        result=chosen; parent=chosen; seen.add(chosen); depth+=1
        if parent not in parents: break
    return result

def assignment_picker(rows, current, prefix):
    """Two ways to assign the exact same category ID; not a new taxonomy."""
    nodes=tree_nodes(rows); paths=tree_paths(nodes)
    lastkey=prefix+'_selected'
    # This stored value bridges the two modes when the other mode's widgets are hidden.
    prior=st.session_state.get(lastkey,current)
    mode=st.radio('Méthode de classement', ['Par niveaux','Rechercher un chemin complet'],horizontal=True,key=prefix+'_method')
    if mode=='Par niveaux':
        cid=chain_select(rows,prior,prefix)
    else:
        labels={i:paths[i] for i in paths}
        duplicates={p for p,n in Counter(paths.values()).items() if n>1}
        for i in labels:
            if labels[i] in duplicates: labels[i]+=f' [#{i}]'
        cid=select_value('Catégorie ou sous-catégorie *',[None]+sorted(paths,key=lambda i:normalized(paths[i])),prefix+'_full_path',
                         default=prior,formatter=lambda i: '— Choisir le chemin complet —' if i is None else labels[i])
    st.session_state[lastkey]=cid
    if cid in paths:
        st.caption('Classement retenu : '+paths[cid])
        if not any(p==cid for _,p in nodes.values()):
            st.caption('Cette catégorie est au dernier niveau disponible. Pour ajouter une sous-catégorie, utilisez Administration > Catégories d’articles.')
    return cid

def search_tokens(query):
    return normalized(query or '').split()

def searchable(value):
    return '' if pd.isna(value) else str(value)

def match_text(frame, query, columns, extra=None):
    tokens=search_tokens(query)
    if not tokens: return pd.Series(True,index=frame.index,dtype=bool)
    cols=[c for c in columns if c in frame.columns]
    extra=extra or {}
    vals=[]
    for _,r in frame.iterrows():
        text=normalized(' '.join([searchable(r[c]) for c in cols]+[str(extra.get(r.get('id'),''))]))
        vals.append(all(t in text for t in tokens))
    return pd.Series(vals,index=frame.index,dtype=bool)

def supplier_text(qdf):
    # Include every offer, not just the cheapest one displayed in the catalogue.
    data=qdf('SELECT produit_id,fournisseur,reference_fournisseur,designation_fournisseur FROM v15_offres')
    result={}
    for r in data.itertuples():
        result.setdefault(int(r.produit_id),[]).append(' '.join(searchable(x) for x in (r.fournisseur,r.reference_fournisseur,r.designation_fournisseur)))
    return {i:' '.join(v) for i,v in result.items()}

def filter_controls(rows,prefix,trades=None,*,description='Rechercher par nom, référence, marque, fournisseur…'):
    """Controls shared by catalogue and product pickers. No changes to the database."""
    cols=st.columns([3,2,1.5] if trades is not None else [4,1.5],vertical_alignment='bottom')
    search=cols[0].text_input('Rechercher',key=prefix+'_search',placeholder=description)
    trade=None
    if trades is not None:
        with cols[1]:
            trade=select_value('Corps de métier',[None]+list(dict.fromkeys(trades)),prefix+'_trade',formatter=lambda i:'Tous les corps de métier' if i is None else str(i))
    cols[-1].button('Réinitialiser',key=prefix+'_reset',on_click=clear_prefix,args=(prefix+'_',))
    cid=chain_select(rows,None,prefix,filter_mode=True)
    return cid,trade,search

GEN_FIELDS=['nom','code','description','corps_metier','Chemin']
PRODUCT_FIELDS=['generique','code_generique','description_generique','article','reference_article','reference_historique','reference_fabricant',
                'designation','dimensions','unite','marque','modele','corps_metier','famille','fournisseur_moins_cher','fournisseur','reference_fournisseur','reference','Chemin']

def add_paths(frame, paths):
    frame=frame.copy()
    frame['Chemin']=frame['categorie_id'].map(paths).fillna('Non classé')
    return frame

def filtered_catalogue(generics, products, nodes, cid=None, trade=None, query='', offers=None):
    """Filter generics and products together, preserving empty generics and parent matches."""
    paths=tree_paths(nodes)
    g=add_paths(filter_branch(generics,nodes,cid),paths)
    if trade is not None: g=g[g.corps_metier.eq(trade)]
    # The generic is the classification authority in V15; product views inherit it.
    p=add_paths(products.loc[products.generique_id.isin(g.id)],paths)
    if not search_tokens(query): return g.copy(),p.copy()
    gen_match=match_text(g,query,GEN_FIELDS)
    direct=g.loc[gen_match,'id']
    offers=offers or {}
    extras={int(r.id):offers.get(int(r.produit_canonique_id) if pd.notna(r.produit_canonique_id) else int(r.id),'') for r in p.itertuples()}
    matches=match_text(p,query,PRODUCT_FIELDS,extras)|p.generique_id.isin(direct)
    # When a historical alias matches, also show the reference product that owns its offers.
    targets=p.loc[matches,'produit_canonique_id'].dropna()
    p=p.loc[matches|p.id.isin(targets)].copy()
    g=g.loc[gen_match|g.id.isin(p.generique_id)].copy()
    return g,p

def look_up_products(qdf, products, prefix, *, collapse=True):
    rows=qdf('SELECT id,nom,parent_id FROM article_categories')
    nodes=tree_nodes(rows)
    if collapse:
        with st.expander('Filtrer les articles du catalogue',expanded=False):
            cid,_,query=filter_controls(rows,prefix)
    else:
        st.caption('Filtrer les articles du catalogue')
        cid,_,query=filter_controls(rows,prefix)
    shown=add_paths(filter_branch(products,nodes,cid),tree_paths(nodes))
    if search_tokens(query):
        offers=supplier_text(qdf)
        extras={int(r.id):offers.get(int(r.produit_canonique_id) if pd.notna(r.produit_canonique_id) else int(r.id),'') for r in shown.itertuples()}
        shown=shown.loc[match_text(shown,query,PRODUCT_FIELDS,extras)]
    st.caption(f'{len(shown)} produit(s) correspondant aux filtres')
    return shown
