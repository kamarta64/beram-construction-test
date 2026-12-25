import streamlit as st
import os
PRODUCTION=os.environ.get("BERAM_PRODUCTION")=="1"

CSS = '''<style>
.block-container {max-width: 1600px; padding-top: 2rem; padding-bottom: 3rem;}
[data-testid="stSidebar"] {background: #142338;}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
[data-testid="stSidebar"] label {color: #F4F6F9;}
[data-testid="stSidebar"] button {background: transparent; color: #F4F6F9; border: 1px solid #40536C; text-align:left;}
[data-testid="stSidebar"] button[kind="primary"] {background:#2563EB; color:white;}
[data-testid="stMetric"] {background:white; border:1px solid #E2E8F0; border-radius:12px; padding:16px; box-shadow:0 2px 6px #14233809;}
[data-testid="stMetricValue"] {font-size:clamp(1.15rem,2vw,1.8rem);}
[data-testid="stForm"] {background:white; border:1px solid #E2E8F0; border-radius:12px; padding:18px;}
[data-testid="stDataFrame"] {border:1px solid #E2E8F0; border-radius:9px; overflow:hidden;}
[data-testid="stTabs"] button {font-weight:600;}
.beram-brand {color:#F4F6F9; font-size:29px; font-weight:800; letter-spacing:3px;}
.beram-sub {color:#B9C9E0; font-size:12px; letter-spacing:1px; margin-bottom:22px;}
.beram-hero {background:#142338; color:white; padding:24px 28px; border-radius:14px; margin-bottom:16px; border-left:5px solid #2563EB;}
.beram-hero h2 {color:white; margin:0; padding:0; font-size:26px;}
.beram-hero p {color:#DCE7F7; margin:8px 0 0;}
</style>'''
GROUPS = {'Pilotage': [('Tableau de bord','▦'),('Projets','◫')], 'Projet actif':[('Chiffrage','▤'),('Comptabilité','▥'),('GED','▣'),('Rapports','▧')], 'Ressources':[('Articles','◇'),('Ouvrages','◈'),('Stock','▣')], 'Administration':[('Catégories d’articles','▸'),('Corps de métier','▸'),('Référentiels','▸'),('Emplacements','▸'),('Import Excel','▸'),('Paramètres e-mail','▸'),('Tests V16','▸')]}
if PRODUCTION:GROUPS['Administration']=[(p,i) for p,i in GROUPS['Administration'] if p!='Tests V16']
LABELS={'Articles':'Catalogue articles','GED':'Documents GED','Stock':'Stock et outillage','Projets':'Mes projets'}
def navigate(page):
    st.session_state['beram_page']=page

def open_project(pid, page):
    st.session_state["beram_project"]=pid
    navigate(page)

def shell(options):
    st.markdown(CSS,unsafe_allow_html=True)
    st.session_state.setdefault('beram_page','Tableau de bord')
    with st.sidebar:
        st.markdown('<div class="beram-brand">BERAM</div><div class="beram-sub">CONSTRUCTION · V16'+('' if PRODUCTION else ' TEST')+'</div>',unsafe_allow_html=True)
        ids=list(options.values()); labels={v:k for k,v in options.items()}
        if st.session_state.get('beram_project') not in ids: st.session_state['beram_project']=ids[0] if ids else None
        if ids: st.selectbox('Projet actif',ids,format_func=lambda i:labels[i],key='beram_project')
        else: st.caption('Aucun projet actif')
        for group,items in GROUPS.items():
            st.markdown(f'**{group.upper()}**')
            for page,icon in items:
                st.button(f'{icon}  {LABELS.get(page,page)}',key='nav_'+page,use_container_width=True,type='primary' if st.session_state['beram_page']==page else 'secondary',on_click=navigate,args=(page,))
        st.caption('Gestion et pilotage immobilier')
    page=st.session_state['beram_page']
    group=next((g for g,items in GROUPS.items() if any(p==page for p,_ in items)), 'Pilotage')
    st.caption(f'BERAM  /  {group}  /  {LABELS.get(page,page)}')
    if ids: st.caption('Projet actif : '+labels[st.session_state['beram_project']])
    return page
