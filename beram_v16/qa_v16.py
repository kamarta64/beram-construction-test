"""Automated functional acceptance on a separate private PostgreSQL schema.
No existing BERAM workspace rows are written. No real email is sent.
"""
from datetime import date
from pathlib import Path
from io import BytesIO
from hashlib import sha256
import types, uuid, traceback
import db_v16 as database
import catalogue_v15 as v15
import referentiels_v14 as refs
from file_store_v16 import FileStore

QA_SCHEMA='beram_v16_qa'
BUSINESS_TABLES='rapprochements_produits article_equivalents article_caracteristiques article_liens article_photos article_fiches tarifs_historique stock_inventaire_lignes stock_inventaires stock_mouvements stock_articles devis_pieces devis_externes depenses_reelles ged_versions ged_documents lignes ouvrage_composants ouvrages articles article_fournisseurs article_generiques projets fournisseurs ref_emplacements ref_marques parametres documents_binaires'.split()

def qa_factory(config):
    p=dict(config);p['schema']=QA_SCHEMA
    return lambda:database.pg_connect(p)

def clean_qa(factory):
    with factory() as c:
        assert c.raw.execute('SELECT current_schema()').fetchone()[0]==QA_SCHEMA
        c.lock();c.raw.execute('SET CONSTRAINTS ALL DEFERRED')
        for table in BUSINESS_TABLES:c.raw.execute('DELETE FROM '+table)
        c.raw.execute("DELETE FROM article_categories WHERE nom LIKE 'QA V16 %'")
        c.raw.execute("DELETE FROM corps_metiers WHERE nom LIKE 'QA V16 %'")
        c.raw.execute("DELETE FROM ged_categories WHERE nom LIKE 'QA V16 %'")
        c.raw.execute("DELETE FROM ref_unites WHERE nom LIKE 'QA V16 %'")

def make_pdf():
    from reportlab.pdfgen import canvas
    out=BytesIO();c=canvas.Canvas(out);c.drawString(40,700,'Fiche technique fictive BERAM V16 QA');c.save();return out.getvalue()

def seed(factory):
    today=date.today().isoformat()
    ids={}
    with factory() as c:
        c.execute('BEGIN IMMEDIATE')
        root=c.execute("SELECT id FROM article_categories WHERE parent_id IS NULL ORDER BY id LIMIT 1").fetchone()[0]
        cat=c.execute('INSERT INTO article_categories(nom,parent_id) VALUES(?,?)',('QA V16 Sous-catégorie',root)).lastrowid
        trade='Terrassement'
        gids=[];aids=[]
        for k in ('A','B'):
            gid=v15.create_generic(c,'QA V16 Générique '+k,cat,trade,'Fictif');gids.append(gid)
            data=dict(generique_id=gid,article='QA V16 Produit '+k,designation='Matériau de test',unite='U',dimensions='20x20',marque='QA V16 Marque',actif=1)
            a=v15.save_product(c,data,{'Dimension':'20x20'});aids.append(a)
            v15.save_offer(c,a,'QA V16 Fournisseur A','SKU-'+k,'Produit',9.50,today)
            v15.save_offer(c,a,'QA V16 Fournisseur B','SKU-'+k,'Produit',7.25,today)
        ids.update(cat=cat,gids=gids,aids=aids)
        projects=[c.execute('INSERT INTO projets(nom,client,commune,surface,taux_imprevus,date_creation) VALUES(?,?,?,?,?,?)',('QA V16 Projet '+x,'Client fictif','Test',100,5,today)).lastrowid for x in ('A','B')];ids['projects']=projects
        works=[c.execute('INSERT INTO ouvrages(nom,corps_metier,unite) VALUES(?,?,?)',('QA V16 Ouvrage '+x,trade,'U')).lastrowid for x in ('A','B')];ids['works']=works
        for x in ('A','B'):c.execute('INSERT INTO ouvrage_composants(ouvrage_id,article_id,libelle,quantite_unitaire,unite,prix_unitaire) VALUES(?,?,?,2,?,7.25)',(works[1],aids[0],'Composant '+x,'U'))
        for lib,group in [('Ligne A',None),('Ligne B',None),('Ouvrage B — Composant A','QA-GROUP')]:c.execute('INSERT INTO lignes(projet_id,corps_metier,zone,article_id,libelle,quantite,prix_unitaire,unite,ouvrage_id,groupe_ouvrage,ouvrage_quantite,ouvrage_coeff_global) VALUES(?,?,?,?,?,2,7.25,?,?,?,?,1)',(projects[0],trade,'Pièce test',aids[0],lib,'U',works[1] if group else None,group,2))
        for x in ('A','B'):
            c.execute('INSERT INTO depenses_reelles(projet_id,date_piece,date_echeance,corps_metier,libelle,montant_ht,montant_tva,montant_ttc) VALUES(?,?,?,?,?,10,2,12)',(projects[0],today,today,trade,'Facture '+x))
            c.execute('INSERT INTO ged_documents(projet_id,titre,date_document,date_echeance,date_modification) VALUES(?,?,?,?,?)',(projects[0],'Plan '+x,today,today,today))
        locs=[c.execute('INSERT INTO ref_emplacements(nom,code) VALUES(?,?)',('QA V16 '+x,'QA-'+x)).lastrowid for x in ('Dépôt A','Dépôt B')]
        ids['locs']=locs; stock=[]
        for k in ('A','B'):
            item=c.execute("INSERT INTO stock_articles(type_stock,designation,emplacement,unite,prix_unitaire,article_id) VALUES('MATERIAU',?,?,?,7.25,?)",('QA Matériau '+k,'QA V16 Dépôt A','U',aids[0] if k=='A' else aids[1])).lastrowid
            c.execute("INSERT INTO stock_mouvements(article_stock_id,type_mouvement,quantite,prix_unitaire,date_mouvement) VALUES(?,'Stock initial',10,7.25,?)",(item,today));stock.append(item)
        tool=c.execute("INSERT INTO stock_articles(type_stock,designation,emplacement,unite,numero_serie,prix_unitaire) VALUES('OUTILLAGE',?,?,?,'QA-SERIE',100)",('QA Perceuse','QA V16 Dépôt A','U')).lastrowid
        c.execute("INSERT INTO stock_mouvements(article_stock_id,type_mouvement,quantite,date_mouvement) VALUES(?,'Stock initial',1,?)",(tool,today));ids.update(stock=stock,tool=tool)
        inv=c.execute("INSERT INTO stock_inventaires(type_stock,date_inventaire) VALUES('MATERIAU',?)",(today,)).lastrowid
        c.execute('INSERT INTO stock_inventaire_lignes(inventaire_id,article_stock_id,quantite_theorique,quantite_comptee) VALUES(?,?,10,9)',(inv,stock[0]));ids['inv']=inv
    return ids

def run_business(ns, config, storage=None, progress=None, only=None):
    factory=qa_factory(config);results=[];keys=[];token=uuid.uuid4().hex;today=date.today().isoformat()
    def run(label,fn):
        try:fn();results.append((label,'OK',''))
        except Exception as e:results.append((label,'ÉCHEC',str(e)[:250]))
        if progress:progress(list(results))
    clean_qa(factory)
    store=FileStore(Path(ns['BASE_DIR']),factory,True,storage)
    try:
        ids=seed(factory);results.append(('Création du jeu fictif : catalogue, offres, projets, ouvrages, stock, GED','OK',''))
        if progress:progress(list(results))
        a=ids['aids'][0];p=ids['projects'][0];g=ids['gids'][0];oid=ids['works'][1]
        def q(query,params=()):
            with factory() as c:return database.query_df(query,params,c)
        def catalogue():
            with factory() as c:
                assert c.execute('SELECT categorie_id FROM article_generiques WHERE id=?',(g,)).fetchone()[0]==ids['cat']
                assert c.execute('SELECT prix_unitaire FROM v15_offres WHERE produit_id=? AND eligible=1 ORDER BY prix_unitaire LIMIT 1',(a,)).fetchone()[0]==7.25
                v15.update_generic(c,g,'QA V16 Générique A modifié',ids['cat'],'Terrassement')
                duplicate=v15.duplicate_product(c,a)
                assert duplicate!=a and c.execute('SELECT actif FROM articles WHERE id=?',(duplicate,)).fetchone()[0]==0
                c.execute('UPDATE articles SET actif=1 WHERE id=?',(duplicate,));v15.merge_products(c,duplicate,a);v15.unmerge_product(c,duplicate)
                assert c.execute('SELECT produit_canonique_id FROM articles WHERE id=?',(duplicate,)).fetchone()[0] is None
                c.execute('DELETE FROM rapprochements_produits WHERE source_id=?',(duplicate,));c.execute('DELETE FROM articles WHERE id=?',(duplicate,))
        run('Catalogue : générique / sous-catégorie / produit / duplication / rapprochement',catalogue)
        def offers():
            with factory() as c:
                o=c.execute('SELECT id FROM v15_offres WHERE produit_id=? ORDER BY prix_unitaire LIMIT 1',(a,)).fetchone()[0]
                c.execute('UPDATE article_fournisseurs SET prix_unitaire=11 WHERE id=?',(o,));assert c.execute('SELECT prix FROM tarifs_historique WHERE offre_id=?',(o,)).fetchone()[0]==7.25
                assert c.execute('SELECT MIN(prix_unitaire) FROM v15_offres WHERE produit_id=? AND eligible=1',(a,)).fetchone()[0]==9.5
                c.execute('UPDATE article_fournisseurs SET actif=0 WHERE id=?',(o,))
        run('Tarifs : sélection du moins cher, modification, historique, désactivation',offers)
        def refs_test():
            with factory() as c:
                c.execute('INSERT OR IGNORE INTO ref_unites VALUES(?)',('QA V16 Unité',));c.execute('INSERT OR IGNORE INTO ref_unites VALUES(?)',('qa v16 unité',));assert c.execute('SELECT COUNT(*) FROM ref_unites WHERE lower(nom)=lower(?)',('QA V16 Unité',)).fetchone()[0]==1
                c.execute('INSERT INTO corps_metiers(nom) VALUES(?)',('QA V16 Métier',));c.execute('UPDATE corps_metiers SET ordre=99 WHERE nom=?',('QA V16 Métier',));c.execute('DELETE FROM corps_metiers WHERE nom=?',('QA V16 Métier',))
                refs.save_location(c,'QA V16 Sous-dépôt',ids['locs'][0],'QA-SUB','');assert any('Sous-dépôt' in s for s in refs.location_paths(c).values())
                c.execute('INSERT OR REPLACE INTO article_caracteristiques VALUES(?,?,?)',(a,'Dimension','25x25'));assert c.execute('SELECT valeur FROM article_caracteristiques WHERE article_id=? AND nom=?',(a,'Dimension')).fetchone()[0]=='25x25'
        run('Référentiels : unités sans doublon, corps de métier, emplacements, caractéristiques',refs_test)
        def proj():
            with factory() as c:
                c.execute('UPDATE projets SET commune=? WHERE id=?',('Commune fictive',p)); new=c.execute('INSERT INTO projets(nom,client,commune,surface,taux_imprevus,date_creation) SELECT ?,client,commune,surface,taux_imprevus,date_creation FROM projets WHERE id=?',('QA V16 Copie',p)).lastrowid
                c.execute('INSERT INTO lignes(projet_id,corps_metier,zone,article_id,libelle,quantite,prix_unitaire,unite) SELECT ?,corps_metier,zone,article_id,libelle,quantite,prix_unitaire,unite FROM lignes WHERE projet_id=?',(new,p));assert c.execute('SELECT COUNT(*) FROM lignes WHERE projet_id=?',(new,)).fetchone()[0]==3
                c.execute('DELETE FROM projets WHERE id=?',(new,));assert c.execute('SELECT COUNT(*) FROM lignes WHERE projet_id=?',(new,)).fetchone()[0]==0
        run('Projets : modification, duplication avec lignes et suppression en cascade',proj)
        def estimate():
            with factory() as c:
                result=c.execute('SELECT SUM(quantite*prix_unitaire*coefficient) FROM lignes WHERE projet_id=?',(p,)).fetchone()[0];assert abs(result-43.5)<1e-8
                line=c.execute('INSERT INTO lignes(projet_id,corps_metier,zone,libelle,quantite,prix_unitaire,coefficient) VALUES(?,?,?,?,?,?,?)',(p,'Terrassement','Pièce test','QA nouvelle ligne',3,4,1.1)).lastrowid
                c.execute('UPDATE lignes SET quantite=4 WHERE id=?',(line,));assert abs(c.execute('SELECT quantite*prix_unitaire*coefficient FROM lignes WHERE id=?',(line,)).fetchone()[0]-17.6)<1e-8
                dup=c.execute('INSERT INTO lignes(projet_id,corps_metier,zone,libelle,quantite,prix_unitaire,coefficient) SELECT projet_id,corps_metier,zone,libelle,quantite,prix_unitaire,coefficient FROM lignes WHERE id=?',(line,)).lastrowid
                c.execute('DELETE FROM lignes WHERE id IN (?,?)',(line,dup))
                base=c.execute('SELECT SUM(quantite_unitaire*prix_unitaire*coefficient) FROM ouvrage_composants WHERE ouvrage_id=?',(oid,)).fetchone()[0];assert base==29
                c.execute('UPDATE lignes SET quantite=3 WHERE projet_id=? AND groupe_ouvrage=?',(p,'QA-GROUP'));assert c.execute('SELECT SUM(quantite_unitaire*prix_unitaire*coefficient) FROM ouvrage_composants WHERE ouvrage_id=?',(oid,)).fetchone()[0]==base
        run('Chiffrage : montants, création, modification, duplication, suppression et ouvrage indépendant',estimate)
        def accounting():
            with factory() as c:
                assert c.execute('SELECT SUM(montant_ht) FROM depenses_reelles WHERE projet_id=?',(p,)).fetchone()[0]==20
                dep=c.execute('SELECT id FROM depenses_reelles WHERE projet_id=? ORDER BY id LIMIT 1',(p,)).fetchone()[0];c.execute("UPDATE depenses_reelles SET statut='Payé',date_reglement=? WHERE id=?",(today,dep));assert c.execute("SELECT SUM(montant_ttc) FROM depenses_reelles WHERE projet_id=? AND statut<>'Payé'",(p,)).fetchone()[0]==12
        run('Comptabilité : budget/réalisé, TVA, statut de paiement',accounting)
        def stock_test():
            with factory() as c:
                c.execute('BEGIN IMMEDIATE');s=ids['stock'][0];dest=refs.transfer_stock(c,s,'QA V16 Dépôt B',3,today)
                assert dest!=s
                amounts=c.execute("SELECT SUM(CASE WHEN type_mouvement IN ('Entrée','Stock initial') THEN quantite WHEN type_mouvement='Sortie' THEN -quantite ELSE 0 END) FROM stock_mouvements WHERE article_stock_id IN (?,?)",(s,dest)).fetchone()[0];assert amounts==10
                refs.transfer_stock(c,ids['tool'],'QA V16 Dépôt B',1,today);assert c.execute('SELECT emplacement FROM stock_articles WHERE id=?',(ids['tool'],)).fetchone()[0]=='QA V16 Dépôt B'
                c.execute("UPDATE stock_inventaires SET statut='Clôturé',date_cloture=? WHERE id=?",(today,ids['inv']));assert c.execute('SELECT statut FROM stock_inventaires WHERE id=?',(ids['inv'],)).fetchone()[0]=='Clôturé'
        run('Stock : matériaux liés, transfert sans perte, outil sérialisé, inventaire clôturé',stock_test)
        pdf=make_pdf();keys=[f'pieces_jointes/qa/{token}_{x}.pdf' for x in ('fiche','devis','ged','facture','stock')]
        def docs():
            for k in keys:store.put(k,pdf,'application/pdf');assert sha256(store.get(k)).digest()==sha256(pdf).digest()
            with factory() as c:
                c.execute('INSERT INTO article_fiches(article_id,nom_fichier,chemin,type_mime,date_ajout) VALUES(?,?,?,?,?)',(a,'fiche.pdf',keys[0],'application/pdf',today))
                quote=c.execute('INSERT INTO devis_externes(projet_id,corps_metier,objet,montant_ht) VALUES(?,?,?,?)',(p,'Terrassement','QA Devis',25)).lastrowid
                c.execute('INSERT INTO devis_pieces(devis_id,nom_fichier,chemin,type_mime) VALUES(?,?,?,?)',(quote,'devis.pdf',keys[1],'application/pdf'))
                doc=c.execute('SELECT id FROM ged_documents WHERE projet_id=? ORDER BY id LIMIT 1',(p,)).fetchone()[0]
                for version in (1,2):c.execute('INSERT INTO ged_versions(document_id,numero_version,nom_fichier,chemin,type_mime) VALUES(?,?,?,?,?)',(doc,version,'plan.pdf',keys[2],'application/pdf'))
                c.execute('UPDATE ged_documents SET version_courante=2,favori=1 WHERE id=?',(doc,));assert c.execute('SELECT COUNT(*) FROM ged_versions WHERE document_id=?',(doc,)).fetchone()[0]==2
                c.execute('UPDATE depenses_reelles SET chemin_justificatif=?,nom_justificatif=? WHERE projet_id=?',(keys[3],'facture.pdf',p))
                c.execute('UPDATE stock_mouvements SET justificatif_chemin=?,justificatif_nom=? WHERE article_stock_id=?',(keys[4],'stock.pdf',ids['stock'][0]))
            fresh=FileStore(Path(ns['BASE_DIR']),factory,True,storage)
            for k in keys:assert fresh.get(k)==pdf
        run('Pièces jointes : fiche, devis, GED versions, justificatif comptable et stock — '+store.mode,docs)
        funcs=dict(ns)
        for n,f in ns.items():
            if isinstance(f,types.FunctionType) and f.__globals__ is ns:funcs[n]=types.FunctionType(f.__code__,funcs,n,f.__defaults__,f.__closure__)
        funcs.update(qdf=q,db=factory,FILESTORE=store)
        def reports():
            import pypdf,openpyxl,docx
            plain=funcs['generate_pdf'](p,False,False);full=funcs['generate_pdf'](p,True,True)
            assert len(pypdf.PdfReader(BytesIO(full)).pages)>len(pypdf.PdfReader(BytesIO(plain)).pages)
            assert 'Synthèse' in openpyxl.load_workbook(BytesIO(funcs['generate_excel_report'](p))).sheetnames
            assert len(docx.Document(BytesIO(funcs['generate_docx_report'](p))).paragraphs)>3
        run('Rapports : PDF synthèse/détail, annexes, Excel et Word',reports)
        def imports():
            import pandas as pd
            x=BytesIO()
            with pd.ExcelWriter(x,engine='openpyxl') as w:
                pd.DataFrame([{'Famille article':'Terrassement','Article':'QA V16 Import article','Designation':'Fictif','Référence':'QA-IMPORT-1','Fournisseur':'QA V16 Fournisseur A','Prix Unitaire':12,'Unité':'U'}]).to_excel(w,sheet_name='BDDArticles',index=False,startrow=1)
            x.seek(0)
            csv=BytesIO('Désignation;Catégorie;Référence;Emplacement;Unité;Stock minimal;Stock initial\nQA V16 Import brique;Matériaux;QA-MAT;QA V16 Dépôt A;U;1;3\nQA V16 Import perceuse;Outils;QA-OUT;QA V16 Dépôt A;U;0;1\n'.encode('cp1252'))
            with factory() as c:
                assert funcs['importer_excel'](c,x)==1
                refs.init(c);v15.init(c)
                imported=c.execute("SELECT id,generique_id FROM articles WHERE article='QA V16 Import article'").fetchone();assert imported and imported[1]
                assert c.execute('SELECT MIN(prix_unitaire) FROM v15_offres WHERE produit_id=? AND eligible=1',(imported[0],)).fetchone()[0]==12
                assert funcs['import_stock_csv'](c,csv)==2
                assert funcs['import_stock_csv'](c,csv)==0
                assert c.execute("SELECT type_stock FROM stock_articles WHERE reference='QA-OUT'").fetchone()[0]=='OUTILLAGE'
        run('Imports : articles Excel, génération générique/offre, stock CSV et dédoublonnage',imports)
        def media():
            from PIL import Image
            out=BytesIO();Image.new('RGB',(16,16),(40,110,80)).save(out,format='PNG');img=out.getvalue();k=f'pieces_jointes/qa/{token}_photo.png';keys.append(k)
            store.put(k,img,'image/png')
            with factory() as c:
                c.execute('INSERT INTO article_photos(article_id,chemin,principal) VALUES(?,?,1)',(a,k))
                c.execute('INSERT INTO article_liens(article_id,titre,url) VALUES(?,?,?)',(a,'Fiche fictive','https://example.invalid/qa'))
                assert c.execute('SELECT chemin FROM article_photos WHERE article_id=?',(a,)).fetchone()[0]==k
            assert store.get(k)==img
            copy=store.copy(k,'pieces_jointes/qa');keys.append(copy);assert store.get(copy)==img
        run('Catalogue enrichi : photo, lien externe, copie de la pièce jointe',media)
        def smtp_mock():
            captured={}
            class FakeSMTP:
                def __init__(self,*args,**kwargs):pass
                def __enter__(self):return self
                def __exit__(self,*args):pass
                def ehlo(self):pass
                def starttls(self,**kwargs):captured['tls']=True
                def login(self,*args):captured['login']=True
                def send_message(self,msg):captured['message']=msg
            settings={'smtp_host':'smtp.example.invalid','smtp_username':'qa@example.invalid','smtp_password':'fictif','smtp_sender':'qa@example.invalid','smtp_security':'STARTTLS'}
            previous=(funcs['get_setting'],funcs['smtplib'])
            try:
                funcs['get_setting']=lambda k,default='':settings.get(k,default)
                funcs['smtplib']=types.SimpleNamespace(SMTP=FakeSMTP,SMTP_SSL=FakeSMTP)
                funcs['send_report_email']('dest@example.invalid','QA','Test fictif',pdf,'rapport.pdf')
                assert captured['tls'] and captured['login']
                assert next(captured['message'].iter_attachments()).get_payload(decode=True)==pdf
            finally:funcs['get_setting'],funcs['smtplib']=previous
        run('Courriel : construction du message, TLS et PDF joint (SMTP simulé)',smtp_mock)
        def persist():
            with factory() as c:assert c.execute('SELECT nom FROM projets WHERE id=?',(p,)).fetchone()[0]=='QA V16 Projet A'
        run('Persistance des données après fermeture et nouvelle connexion',persist)
        # Navigation smoke runs in a distinct Streamlit session over the separate QA schema.
        def nav():
            import json,subprocess,sys
            payload=json.dumps({'postgres':{**config,'schema':QA_SCHEMA},'storage':storage,'project_id':p,'only':only})
            try:cp=subprocess.run([sys.executable,str(Path(ns['BASE_DIR'])/'qa_ui.py')],input=payload,text=True,capture_output=True,timeout=420)
            except subprocess.TimeoutExpired as e:
                partial=e.stdout.decode('utf-8','replace') if isinstance(e.stdout,bytes) else (e.stdout or '')
                results.extend(json.loads(x.removeprefix('BERAM_QA_STEP:')) for x in partial.splitlines() if x.startswith('BERAM_QA_STEP:'))
                raise RuntimeError('Délai de recette UI dépassé ; contrôles partiels conservés.')
            line=next((x for x in reversed(cp.stdout.splitlines()) if x.startswith('BERAM_QA_JSON:')),None)
            if not line:raise RuntimeError('Le processus de recette UI n’a pas donné de résultat exploitable.')
            results.extend(json.loads(line.removeprefix('BERAM_QA_JSON:')))
            if cp.returncode:raise RuntimeError('Certains écrans ont échoué ; voir les observations.')
        run('Navigation AppTest : écrans et sous-écrans',nav)
        return results
    finally:
        for k in keys:
            try:store.remove(k)
            except Exception:pass
        clean_qa(factory)

def run_accounting_ui(ns,config,storage=None,progress=None):
    """Fast, isolated regression for the mixed paid/unpaid dates and optional PDF."""
    import json,subprocess,sys
    factory=qa_factory(config);results=[];today=date.today().isoformat()
    clean_qa(factory);store=FileStore(Path(ns['BASE_DIR']),factory,True,storage)
    k=f'pieces_jointes/qa/{uuid.uuid4().hex}_facture.pdf'
    try:
        store.put(k,make_pdf(),'application/pdf')
        with factory() as c:
            p=c.execute('INSERT INTO projets(nom,client,commune,surface,taux_imprevus,date_creation) VALUES(?,?,?,?,?,?)',('QA V16 Comptabilité','Client fictif','Test',100,5,today)).lastrowid
            c.execute('INSERT INTO lignes(projet_id,corps_metier,zone,libelle,quantite,prix_unitaire,coefficient) VALUES(?,?,?,?,1,100,1)',(p,'Terrassement','Pièce test','Budget fictif'))
            c.execute("INSERT INTO depenses_reelles(projet_id,date_piece,date_echeance,corps_metier,libelle,montant_ht,montant_tva,montant_ttc,statut,date_reglement,chemin_justificatif,nom_justificatif) VALUES(?,?,?,?,?,10,2,12,'Payé',?,?,?)",(p,today,today,'Terrassement','Facture réglée',today,k,'facture.pdf'))
            c.execute("INSERT INTO depenses_reelles(projet_id,date_piece,date_echeance,corps_metier,libelle,montant_ht,montant_tva,montant_ttc,statut,date_reglement) VALUES(?,?,?,?,?,10,2,12,'À payer',NULL)",(p,today,today,'Terrassement','Facture non réglée'))
        results.append(('Données QA : deux factures, date et justificatif facultatifs','OK',''))
        if progress:progress(list(results))
        payload=json.dumps({'postgres':{**config,'schema':QA_SCHEMA},'storage':storage,'project_id':p,'only':['Comptabilité']})
        cp=subprocess.run([sys.executable,str(Path(ns['BASE_DIR'])/'qa_ui.py')],input=payload,text=True,capture_output=True,timeout=180)
        line=next((x for x in reversed(cp.stdout.splitlines()) if x.startswith('BERAM_QA_JSON:')),None)
        if not line:raise RuntimeError('La recette Comptabilité n’a pas donné de résultat exploitable.')
        results.extend(json.loads(line.removeprefix('BERAM_QA_JSON:')))
        if progress:progress(list(results))
        return results
    finally:
        try:store.remove(k)
        finally:clean_qa(factory)
