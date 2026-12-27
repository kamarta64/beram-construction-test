import streamlit as st

import os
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
        ('Réglages', 'settings', ['Catégories d’articles','Corps de métier','Référentiels','Emplacements','Import Excel','Paramètres e-mail']+([] if PRODUCTION else ['Tests V16'])),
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

def navigate(page, target='TOP'):
    st.session_state['beram_page']=page
    st.session_state['beram_scroll']=target

def open_project(pid, page):
    st.session_state["beram_project"]=pid
    navigate(page)

def create():
    choice=st.session_state.get('beram_create')
    if choice not in CREATE: return
    page,state,target,_=CREATE[choice]
    for key,value in state.items(): st.session_state[key]=value
    navigate(page,target or 'TOP')

def shell(options):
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
        for group,entries in MENU:
            st.markdown(f'<div class="beram-group">{group}</div>',unsafe_allow_html=True)
            for label,icon,pages in entries:
                active=current in pages
                if active: siblings=pages
                st.button(label,icon=f':material/{icon}:',key='nav_'+pages[0],width='stretch',type='primary' if active else 'secondary',on_click=navigate,args=(pages[0],))
    with st.container(key='beram_anchor'):
        target=st.session_state.pop('beram_scroll',None)
        if target: st.html(TOP if target=='TOP' else SCROLL.replace('SELECTOR',target),unsafe_allow_javascript=True)
    if current in PROJECT_PAGES and ids:
        st.caption('Projet : '+labels[st.session_state['beram_project']])
    if len(siblings)>1:
        with st.container(horizontal=True,key='beram_subnav'):
            for page in siblings:
                st.button(LABELS.get(page,page),key='sub_'+page,type='primary' if page==current else 'secondary',on_click=navigate,args=(page,))
    return current
