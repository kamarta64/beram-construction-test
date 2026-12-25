"""Standalone AppTest process. Credentials are received only on stdin, not argv/logs."""
import json,sys
from pathlib import Path
from streamlit.testing.v1 import AppTest

ROOT=Path(__file__).parent
p=json.load(sys.stdin)
results=[]

def check(label,action):
    try:
        action()
        assert not at.exception, '; '.join(x.message for x in at.exception)
        assert not any("Connexion au schéma" in x.value or "configuration du stockage" in x.value.lower() for x in at.error), "Initialisation Supabase impossible"
        results.append((label,'OK',''))
    except Exception as e:results.append((label,'ÉCHEC',str(e)[:250]))
    print('BERAM_QA_STEP:'+json.dumps(results[-1],ensure_ascii=False),flush=True)

at=AppTest.from_file(str(ROOT/'app.py'),default_timeout=90)
at.secrets['postgres']=p['postgres']
if p.get('storage'):at.secrets['storage']=p['storage']
check('Interface : initialisation',at.run)
at.session_state['beram_project']=p['project_id']
for page in (p.get('only') or ['Tableau de bord','Projets','Articles','Ouvrages','Chiffrage','Comptabilité','GED','Stock','Rapports','Catégories d’articles','Corps de métier','Référentiels','Emplacements','Import Excel','Paramètres e-mail']):
    def go():
        at.session_state['beram_page']=page;at.run()
    check('Interface : '+page,go)
for page,key,sections in [('Articles','catalogue_section',['Articles génériques','Produits / variantes','Tarifs fournisseurs','Fiches techniques','Catalogue enrichi','Qualité et rapprochements']),('Stock','stock_section',['Tableau de bord','Matériaux','Outillage','Mouvements','Inventaires','Import / paramètres']),('GED','ged_section',['Tableau de bord','Documents','Ajouter','Échéances','Catégories']),('Référentiels','referential_section',['Unités','Marques','Fournisseurs','Modèles techniques'])]:
    if p.get('only') and page not in p['only']:continue
    at.session_state['beram_page']=page;at.run()
    for section in sections:check(page+' : '+section,lambda:at.radio(key=key).set_value(section).run())
if p.get('only')==['Comptabilité'] and not at.exception:
    select=at.selectbox(key='expense_edit_select')
    for choice in select.options:
        eid=int(choice.split(' ',1)[0].lstrip('#'))
        check('Comptabilité : fiche '+str(eid),lambda eid=eid:at.selectbox(key='expense_edit_select').set_value(eid).run())
print('BERAM_QA_JSON:'+json.dumps(results,ensure_ascii=False),flush=True)
sys.exit(1 if any(x[1]!='OK' for x in results) else 0)
