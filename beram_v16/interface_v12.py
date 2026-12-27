import streamlit as st

import os
PRODUCTION=os.environ.get("BERAM_PRODUCTION")=="1"
# Couleurs, police et arrondis : .streamlit/config.toml. Ici, uniquement les ajustements de mise en page.
CSS = '''<style>
.block-container {max-width:1500px; padding-top:4.25rem; padding-bottom:3rem;}
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {gap:.3rem;}
[data-testid="stSidebar"] .stButton button {justify-content:flex-start; min-height:44px; padding:0 12px; border-color:transparent; background:transparent;}
[data-testid="stSidebar"] .stButton button > div {justify-content:flex-start;}
[data-testid="stSidebar"] .stButton button:hover {background:#DFE2DC; color:#20272A;}
[data-testid="stSidebar"] .stButton button[kind="primary"] {background:#20272A; color:#FFFFFF;}
[data-testid="stSidebar"] .stButton button[kind="primary"] p {font-weight:600;}
.beram-brand {font-size:24px; font-weight:700; line-height:1.2;}
.beram-sub {color:#566063; font-size:13px; margin-bottom:28px;}
.beram-group {color:#566063; font-size:13px; padding:18px 12px 18px;}
.st-key-beram_subnav {border-bottom:1px solid #DDE1DA; padding-bottom:12px; margin-bottom:4px;}
.st-key-beram_subnav button {min-height:44px;}
.st-key-beram_subnav button[kind="primary"] {background:#DBE5FF; border-color:#DBE5FF; color:#10204F;}
.st-key-beram_subnav button[kind="primary"] p {font-weight:600;}
[data-testid="stMetric"] {border-top:2px solid #20272A; padding:12px 0 6px;}
[data-testid="stMetricValue"] {font-size:clamp(1.2rem,2vw,1.75rem); font-weight:600; font-variant-numeric:tabular-nums;}
[data-testid="stForm"] {background:#F4F5F2; border:0; border-radius:10px; padding:20px;}
[data-testid="stForm"] input, [data-testid="stForm"] textarea, [data-testid="stForm"] [data-baseweb="select"] > div, [data-testid="stForm"] [data-testid="stDateInput"] [role="group"] {background:#FFFFFF;}
[data-testid="stTabs"] button {font-weight:600;}
.beram-hero {background:#20272A; color:#FFFFFF; padding:22px 28px; border-radius:10px; margin-bottom:12px;}
.beram-hero h2 {color:#FFFFFF; margin:0; padding:0; font-size:28px;}
.beram-hero p {color:#D5DAD3; margin:6px 0 0;}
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

def navigate(page):
    st.session_state['beram_page']=page

def open_project(pid, page):
    st.session_state["beram_project"]=pid
    navigate(page)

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
        for group,entries in MENU:
            st.markdown(f'<div class="beram-group">{group}</div>',unsafe_allow_html=True)
            for label,icon,pages in entries:
                active=current in pages
                if active: siblings=pages
                st.button(label,icon=f':material/{icon}:',key='nav_'+pages[0],width='stretch',type='primary' if active else 'secondary',on_click=navigate,args=(pages[0],))
    if current in PROJECT_PAGES and ids:
        st.caption('Projet : '+labels[st.session_state['beram_project']])
    if len(siblings)>1:
        with st.container(horizontal=True,key='beram_subnav'):
            for page in siblings:
                st.button(LABELS.get(page,page),key='sub_'+page,type='primary' if page==current else 'secondary',on_click=navigate,args=(page,))
    return current
