import logging
import os
import time
import unicodedata
from datetime import date, timedelta

import streamlit as st

import navigation_tables as nav
import sauvegarde

PRODUCTION=os.environ.get("BERAM_PRODUCTION")=="1"
# Couleurs, police et arrondis : .streamlit/config.toml. Ici, uniquement les ajustements de mise en page.
CSS = '''<style>
.block-container {max-width:1500px; padding-top:4rem; padding-bottom:3rem;}
/* Menu de gauche */
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {gap:.25rem;}
[data-testid="stSidebar"] .stButton button {justify-content:flex-start; min-height:44px; padding:0 14px; border-color:transparent; background:transparent; color:#C6D1E4;}
[data-testid="stSidebar"] .stButton button > div {justify-content:flex-start;}
[data-testid="stSidebar"] .stButton button:hover {background:#1E3357; color:#FFFFFF;}
[data-testid="stSidebar"] .stButton button[kind="primary"] {background:#1D4ED8; color:#FFFFFF;}
[data-testid="stSidebar"] .stButton button[kind="primary"] p {font-weight:600;}
.beram-brand {font-size:24px; font-weight:700; line-height:1.2;}
.beram-sub {color:#A9B8D1; font-size:13px; margin-bottom:28px;}
.beram-group {color:#A9B8D1; font-size:13px; padding:16px 14px 18px;}
.st-key-beram_create {padding:12px 0 4px;}
.st-key-beram_create button {min-height:46px; background:#FFFFFF; border-color:#FFFFFF; color:#13233F;}
.st-key-beram_create button:hover {background:#DCE6FF; border-color:#DCE6FF; color:#13233F;}
.st-key-beram_create button p {font-weight:600;}
[data-testid="stMenuButtonBody"] [role="menu"] {background:#FFFFFF; border-color:#CBD3DF; min-width:230px; box-shadow:0 12px 30px rgba(19,35,63,.28);}
[data-testid="stMenuButtonBody"] [role="menuitem"] {color:#1B2433; min-height:42px; display:flex; align-items:center;}
[data-testid="stMenuButtonBody"] [role="menuitem"]:is(:hover,[data-focused="true"]) {background:#DCE6FF;}
[data-testid="stSidebar"] .stButton button strong {margin-left:6px; padding:2px 8px; border-radius:6px; background:#FFE3D3; color:#8F3206; font-size:12px; font-weight:600; white-space:nowrap;}
.st-key-beram_top {align-items:center; justify-content:space-between; gap:.5rem 1.5rem; margin-bottom:4px;}
.st-key-beram_search {flex:1 1 320px; max-width:620px;}
[data-testid="stSelectboxVirtualDropdown"] [data-item-hl] {display:block; white-space:pre; height:22px; line-height:22px; padding-top:0; padding-bottom:0;}
/* Onglets : écrans regroupés, sections d'un écran, onglets Streamlit */
.st-key-beram_subnav {border-bottom:1px solid #CBD3DF; margin-bottom:4px; gap:.25rem;}
.st-key-beram_subnav button {min-height:44px; border:0; border-bottom:3px solid transparent; border-radius:0; background:transparent; color:#4A5568; padding:0 14px;}
.st-key-beram_subnav button:hover {background:#E6ECF8; color:#1B2433;}
.st-key-beram_subnav button[kind="primary"] {border-bottom-color:#1D4ED8; color:#1D4ED8;}
.st-key-beram_subnav button p {font-weight:600;}
[data-testid="stMain"] [data-testid="stRadioGroup"][data-orientation="horizontal"] {gap:4px; background:#E3E8F1; border-radius:10px; padding:4px; width:fit-content; max-width:100%;}
[data-testid="stMain"] [data-orientation="horizontal"] [data-testid="stRadioOption"] {min-height:40px; padding:0 14px; margin:0; border-radius:7px; cursor:pointer; display:flex; align-items:center; transition:background .15s ease;}
[data-testid="stMain"] [data-orientation="horizontal"] [data-testid="stRadioOption"] > div > div:not([data-testid="stMarkdownContainer"]) {display:none;}
[data-testid="stMain"] [data-orientation="horizontal"] [data-testid="stRadioOption"]:hover {background:#F2F4F8;}
[data-testid="stMain"] [data-orientation="horizontal"] [data-testid="stRadioOption"][data-selected="true"] {background:#FFFFFF; color:#1D4ED8; box-shadow:0 1px 3px rgba(19,35,63,.2);}
[data-testid="stMain"] [data-orientation="horizontal"] [data-testid="stRadioOption"][data-selected="true"] p {font-weight:600; color:#1D4ED8;}
[data-testid="stMain"] [data-orientation="horizontal"] [data-testid="stRadioOption"]:has(input:focus-visible) {outline:3px solid #93B4F5;}
[data-testid="stTabs"] button {font-weight:600;}
/* Cartes */
[data-testid="stMetric"] {background:#FFFFFF; border-radius:10px; padding:14px 18px; box-shadow:0 1px 3px rgba(19,35,63,.14);}
[data-testid="stMetricValue"] {font-size:clamp(1.15rem,1.9vw,1.7rem); font-weight:700; font-variant-numeric:tabular-nums;}
[data-testid="stForm"] {background:#FFFFFF; border:0; border-radius:10px; padding:20px; box-shadow:0 1px 3px rgba(19,35,63,.14);}
[data-testid="stMain"] [data-testid="stExpander"] details {background:#FFFFFF; border-radius:10px;}
[data-testid="stMain"] [data-testid="stRadioGroup"], [data-testid="stMain"] [data-testid="stTabs"] {scroll-margin-top:96px;}
.beram-hero {background:#13233F; color:#FFFFFF; padding:20px 26px; border-radius:10px; margin-bottom:12px;}
.beram-hero h2 {color:#FFFFFF; margin:0; padding:0; font-size:26px;}
.beram-hero p {color:#C6D1E4; margin:6px 0 0;}
/* Le bandeau de Streamlit ne doit pas cacher le haut de la vue du stock. */
[class*="_zone_"]{scroll-margin-top:4.5rem}
</style>'''

# Menu : (groupe, [(libellé, icône, [écrans])]). Le premier écran s'ouvre au clic ;
# les autres sont proposés en haut de page. Les noms d'écrans restent ceux de app.py.
MENU = [
    ('Projet', [
        ('Vue d’ensemble', 'dashboard', ['Tableau de bord','Rapports']),
        ('Chiffrage', 'calculate', ['Chiffrage']),
        ('Dépenses', 'receipt_long', ['Comptabilité']),
        ('Documents', 'folder_open', ['GED']),
    ]),
    ('Bibliothèque', [
        ('Catalogue', 'category', ['Articles','Ouvrages']),
        ('Stock', 'inventory_2', ['Stock']),
    ]),
    ('Application', [
        ('Réglages', 'settings', ['Catégories d’articles','Corps de métier','Référentiels','Emplacements','Import Excel','Paramètres e-mail','Sauvegarde']+([] if PRODUCTION else ['Tests V16'])),
    ]),
]
LABELS={'Tableau de bord':'Synthèse','Paramètres e-mail':'E-mail'}
PROJECT_PAGES={'Tableau de bord','Rapports','Chiffrage','Comptabilité','GED'}

# Raccourcis « Créer » : ils ouvrent les formulaires existants, avec les clés déjà utilisées par app.py.
# libellé : (écran, réglages de l'écran, repère à afficher, projet nécessaire)
CREATE = {
    'Article générique': ('Articles',{'catalogue_section':'Articles génériques','gen_action15':'Créer'},'[aria-label="Gérer les articles génériques"]',False),
    'Produit / variante': ('Articles',{'catalogue_section':'Produits / variantes','catalogue_action14':'Créer un produit'},'[aria-label="Gestion de la fiche"]',False),
    'Mouvement de stock': ('Stock',{'stock_section':'Mouvements'},None,False),
    'Ligne de chiffrage': ('Chiffrage',{},'[data-testid="stTabs"]',True),
    'Dépense': ('Comptabilité',{'expense_action':'Ajouter une dépense'},'[aria-label="Action"]',True),
    'Document': ('GED',{'ged_section':'Ajouter'},None,True),
}
# Revient en haut à chaque changement d'écran.
TOP = '''<script>(()=>{const m=document.querySelector('[data-testid="stMain"]');if(m)m.scrollTo(0,0);})();</script>'''
# Fait défiler jusqu'au formulaire dès qu'il est affiché ; sans effet s'il n'apparaît pas.
SCROLL = '''<script>(()=>{let n=0;const t=setInterval(()=>{const e=document.querySelector('[data-testid="stMain"] SELECTOR');
if(e){clearInterval(t);setTimeout(()=>e.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'}),350);}
else if(++n>50)clearInterval(t);},100);})();</script>'''

# Recherche : genre -> (libellé, table). Lecture seule.
KINDS = {'article':('Article','articles'),'generique':('Article générique','article_generiques'),'ouvrage':('Ouvrage','ouvrages'),
    'stock':('Stock','stock_articles'),'document':('Document','ged_documents'),'depense':('Dépense','depenses_reelles'),'projet':('Projet','projets')}
SEARCH_SQL = """SELECT 'article' genre,id,COALESCE(article,'') nom,COALESCE(dimensions,'') detail,COALESCE(reference_interne,'') reference,CASE WHEN produit_canonique_id IS NULL THEN CASE WHEN actif=1 THEN '' ELSE 'inactif' END ELSE 'rapproche' END info,0 projet FROM articles
UNION ALL SELECT 'generique',id,COALESCE(nom,''),'',COALESCE(code,''),'',0 FROM article_generiques
UNION ALL SELECT 'ouvrage',id,COALESCE(nom,''),COALESCE(corps_metier,''),COALESCE(code,''),'',0 FROM ouvrages
UNION ALL SELECT 'stock',id,COALESCE(designation,''),COALESCE(emplacement,''),COALESCE(reference,''),COALESCE(type_stock,''),0 FROM stock_articles WHERE actif=1
UNION ALL SELECT 'document',id,COALESCE(titre,''),COALESCE(emetteur,''),COALESCE(reference,''),'',projet_id FROM ged_documents
UNION ALL SELECT 'depense',id,COALESCE(libelle,''),COALESCE(fournisseur,''),COALESCE(reference,''),'',projet_id FROM depenses_reelles
UNION ALL SELECT 'projet',id,COALESCE(nom,''),COALESCE(client,''),'','',0 FROM projets"""
# Mêmes règles que les écrans Comptabilité, GED et Stock.
ALERTS_SQL = """SELECT
(SELECT COUNT(*) FROM depenses_reelles WHERE projet_id=? AND statut<>'Payé' AND date_echeance<>'' AND date_echeance<?) retard,
(SELECT COUNT(*) FROM ged_documents WHERE projet_id=? AND archive=0 AND date_echeance<>'' AND date_echeance<=?) echeances,
(SELECT COUNT(*) FROM stock_articles sa WHERE sa.actif=1 AND sa.type_stock='MATERIAU' AND COALESCE((SELECT SUM(CASE
 WHEN sm.type_mouvement IN ('Entrée','Retour','Stock initial','Ajustement +') THEN sm.quantite
 WHEN sm.type_mouvement IN ('Sortie','Affectation chantier','Mise au rebut','Prêt','Ajustement -') THEN -sm.quantite
 ELSE 0 END) FROM stock_mouvements sm WHERE sm.article_stock_id=sa.id),0)<=sa.stock_minimal) bas"""

def read(qdf, name, sql, params=()):
    """Lecture gardée 30 s, renouvelée à chaque changement d'écran. Une erreur ne bloque jamais l'application."""
    cache=st.session_state.setdefault('beram_cache',{})
    entry=cache.get(name)
    if entry and entry[0]==params and time.monotonic()-entry[1]<30: return entry[2]
    try: rows=[tuple(row) for row in qdf(sql,params).itertuples(index=False)]
    except Exception as error:
        logging.getLogger(__name__).warning('Navigation, lecture %s impossible : %s',name,type(error).__name__); rows=[]
    cache[name]=(params,time.monotonic(),rows)
    return rows

def alerts(qdf, pid):
    """Écran -> mention affichée dans le menu."""
    today=date.today(); pid=int(pid) if pid else 0
    rows=read(qdf,'alertes',ALERTS_SQL,(pid,today.isoformat(),pid,(today+timedelta(days=30)).isoformat()))
    late,due,low=(int(n or 0) for n in rows[0]) if rows else (0,0,0)
    notes={page:text for page,n,text in (('Comptabilité',late,f'{late} en retard'),('GED',due,f'{due} à échéance'),('Stock',low,f'{low} bas')) if n}
    saved=read(qdf,'sauvegarde',"SELECT valeur FROM parametres WHERE cle='derniere_sauvegarde'")
    text=sauvegarde.mention(saved[0][0] if saved else None)
    return {**notes,'Sauvegarde':text} if text else notes

def navigate(page, target='TOP'):
    st.session_state['beram_page']=page
    st.session_state['beram_scroll']=target
    st.session_state.pop('beram_cache',None)

def open_project(pid, page):
    st.session_state["beram_project"]=pid
    navigate(page)

def create():
    choice=st.session_state.get('beram_create')
    if choice not in CREATE: return
    page,state,target,_=CREATE[choice]
    for key,value in state.items(): st.session_state[key]=value
    navigate(page,target or 'TOP')

def open_result(qdf, details):
    choice=st.session_state.get('beram_search'); st.session_state['beram_search']=None
    if not choice: return
    kind,item=choice; info,project=details.get(choice,('',0))
    if qdf(f'SELECT id FROM {KINDS[kind][1]} WHERE id=?',(item,)).empty:
        st.session_state.pop('beram_cache',None); st.toast('Cet élément n’existe plus.'); return
    if project: st.session_state['beram_project']=project
    if kind=='article':
        nav.select_product(item,set() if info=='rapproche' else {item},reset_filters=True,show_inactive=bool(info))
        navigate('Articles','.st-key-extra_aid' if info=='rapproche' else '.st-key-catalogue_edit_pick')
    elif kind=='generique':
        nav.clear_keys('catalogue_v151_filter_')
        st.session_state.update({'catalogue_section':'Articles génériques','gen_action15':'Consulter / modifier','gen_pick15':item})
        navigate('Articles','.st-key-gen_pick15')
    elif kind=='ouvrage':
        nav.set_selection(item,'ouv_pick','ouv_dup'); navigate('Ouvrages','.st-key-ouv_pick')
    elif kind=='stock':
        nav.open_stock_item(item,info); navigate('Stock','.st-key-materials_edit_select' if info=='MATERIAU' else '.st-key-tools_edit_select')
    elif kind=='document':
        nav.open_ged_document(item); navigate('GED','.st-key-ged_pick')
    elif kind=='depense':
        st.session_state.update({'expense_action':'Modifier / supprimer','expense_edit_select':item}); navigate('Comptabilité','.st-key-expense_edit_select')
    else: open_project(item,'Tableau de bord')

def search(qdf):
    names,details={},{}
    for kind,item,name,detail,reference,info,project in read(qdf,'recherche',SEARCH_SQL):
        key=(kind,int(item)); details[key]=(info,int(project or 0))
        label=' · '.join(' '.join(x.split()) for x in (name,detail,reference) if x.strip())+f' ({KINDS[kind][0]})'
        # Seconde ligne sans accents, masquée par le CSS : « cable » trouve aussi « Câble ».
        plain=''.join(c for c in unicodedata.normalize('NFD',label) if not unicodedata.combining(c))
        names[key]=label if plain==label else label+'\n'+plain
    if names:
        st.selectbox('Rechercher partout',sorted(names,key=lambda k:names[k].casefold()),index=None,key='beram_search',format_func=lambda k:names.get(k,''),
            placeholder='Rechercher un article, une facture, un document…',icon=':material/search:',label_visibility='collapsed',on_change=open_result,args=(qdf,details))

def shell(options, qdf=None):
    st.markdown(CSS,unsafe_allow_html=True)
    current=st.session_state.setdefault('beram_page','Tableau de bord')
    ids=list(options.values()); labels={v:k for k,v in options.items()}
    siblings=[]
    with st.sidebar:
        st.markdown('<div class="beram-brand">BERAM</div><div class="beram-sub">Construction V16'+('' if PRODUCTION else ' test')+'</div>',unsafe_allow_html=True)
        if st.session_state.get('beram_project') not in ids: st.session_state['beram_project']=ids[0] if ids else None
        if ids: st.selectbox('Projet actif',ids,format_func=lambda i:labels[i],key='beram_project')
        else: st.caption('Aucun projet actif')
        st.button('Gérer les projets',icon=':material/home_work:',key='nav_Projets',width='stretch',type='primary' if current=='Projets' else 'secondary',on_click=navigate,args=('Projets',))
        st.menu_button('Créer',[label for label,entry in CREATE.items() if ids or not entry[3]],icon=':material/add:',key='beram_create',width='stretch',on_click=create)
        notes=alerts(qdf,st.session_state.get('beram_project')) if qdf else {}
        for group,entries in MENU:
            st.markdown(f'<div class="beram-group">{group}</div>',unsafe_allow_html=True)
            for label,icon,pages in entries:
                active=current in pages
                if active: siblings=pages
                note=next((notes[p] for p in pages if p in notes),'')
                st.button(label+(f' **{note}**' if note else ''),icon=f':material/{icon}:',key='nav_'+pages[0],width='stretch',type='primary' if active else 'secondary',on_click=navigate,args=(pages[0],))
    with st.container(key='beram_anchor'):
        target=st.session_state.pop('beram_scroll',None)
        if target:
            # Le numéro change à chaque fois : un script identique ne serait pas rejoué par le navigateur.
            st.session_state['beram_step']=st.session_state.get('beram_step',0)+1
            script=TOP if target=='TOP' else SCROLL.replace('SELECTOR',target)
            st.html(script.replace('<script>',f'<script>/* {st.session_state["beram_step"]} */'),unsafe_allow_javascript=True)
    with st.container(horizontal=True,key='beram_top'):
        if qdf: search(qdf)
        if current in PROJECT_PAGES and ids: st.caption('Projet : '+labels[st.session_state['beram_project']],width='content')
    if len(siblings)>1:
        with st.container(horizontal=True,key='beram_subnav'):
            for page in siblings:
                st.button(LABELS.get(page,page),key='sub_'+page,type='primary' if page==current else 'secondary',on_click=navigate,args=(page,))
    return current
