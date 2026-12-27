"""Integration tests using Streamlit's test runner and a disposable SQLite DB.

Run: python tests/test_navigation.py
The table selection is sent through the same WidgetStates protocol as the
browser, because AppTest does not expose a public dataframe click method.
"""
import json
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from datetime import date
from streamlit.testing.v1 import AppTest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from navigation_tables import row_id
from interface_v12 import MENU

def smoke():
    assert row_id((8, 2, 99), [1]) == 2
    assert row_id((8, 2), []) is None
    assert row_id((8, 2), [2]) is None
    assert row_id((8, 2), [-1]) is None
    assert row_id((8, 2), [0,1]) is None
    with tempfile.TemporaryDirectory(prefix="beram_navigation_") as folder:
        tmp=Path(folder)
        for f in ROOT.glob("*.py"):
            shutil.copy2(f,tmp/f.name)
        # Use demo fixtures only, never the existing chiffrage.db.
        if (ROOT/"data").exists(): shutil.copytree(ROOT/"data",tmp/"data")
        sys.path.insert(0,str(tmp))
        at=AppTest.from_file(str(tmp/"app.py"),default_timeout=45)
        def checked(label):
            assert not at.exception, (label, [e.message for e in at.exception])
            print("OK",label,flush=True)
        def go(page):
            # Un écran secondaire s'ouvre depuis son entrée de menu, puis en haut de page.
            if "nav_"+page not in {b.key for b in at.button}:
                parent=next(pages[0] for _,entries in MENU for _,_,pages in entries if page in pages)
                at.button(key="nav_"+parent).click().run()
                at.button(key="sub_"+page).click().run()
            else:
                at.button(key="nav_"+page).click().run()
            assert at.session_state["beram_page"]==page
            checked(page)
        def radio(key, value):
            at.radio(key=key).set_value(value).run()
            checked(key+" "+value)
        def table(prefix):
            return next(x for x in at.dataframe if (x.key or "").startswith("nav_table_"+prefix+"_"))
        def click(prefix,index):
            t=table(prefix)
            states=at._tree.get_widget_states()
            # Preserve the other widgets, but replace the selection of this table.
            matches=[w for w in states.widgets if w.id==t.proto.id]
            w=matches[0] if matches else states.widgets.add()
            w.id=t.proto.id
            w.string_value=json.dumps({"selection":{"rows":[index],"columns":[],"cells":[]}})
            at._run(states)
            checked("click "+prefix+" "+str(index))
        def expect(key,expected):
            assert at.session_state[key]==expected,(key,at.session_state[key],expected)
        try:
            at.run();checked("initialisation")
            with sqlite3.connect(tmp/"chiffrage.db") as con:
                if not con.execute("SELECT COUNT(*) FROM article_generiques").fetchone()[0]:
                    raise RuntimeError("Les fichiers de démo du catalogue sont requis pour ce test.")
                today=date.today().isoformat()
                pids=[con.execute("INSERT INTO projets(nom,client,date_creation) VALUES(?,?,?)",(name,"Test",today)).lastrowid for name in ("Projet A","Projet B")]
                oid=con.execute("INSERT INTO ouvrages(nom,corps_metier,unite) VALUES('Ouvrage A','Terrassement','U')").lastrowid
                oid2=con.execute("INSERT INTO ouvrages(nom,corps_metier,unite) VALUES('Ouvrage B','Terrassement','U')").lastrowid
                for lib in ("Composant A","Composant B"):
                    con.execute("INSERT INTO ouvrage_composants(ouvrage_id,libelle,quantite_unitaire,unite,prix_unitaire) VALUES(?,?,1,'U',9)",(oid2,lib))
                for lid,group in [("Ligne A",None),("Ligne B",None),("Ouvrage B — Composant A","group-demo")]:
                    con.execute("INSERT INTO lignes(projet_id,corps_metier,zone,libelle,quantite,prix_unitaire,ouvrage_id,groupe_ouvrage,ouvrage_quantite,ouvrage_coeff_global) VALUES(?,?,?,?,1,10,?,?,1,1)",(pids[0],"Terrassement","Pièce test",lid,oid2 if group else None,group))
                for name in ("Facture 1","Facture 2"):
                    con.execute("INSERT INTO depenses_reelles(projet_id,date_piece,date_echeance,corps_metier,libelle,montant_ht,montant_ttc) VALUES(?,?,?,'Terrassement',?,10,12)",(pids[0],today,today,name))
                for name in ("Plan 1","Plan 2"):
                    con.execute("INSERT INTO ged_documents(projet_id,titre,date_echeance,date_modification) VALUES(?,?,?,?)",(pids[0],name,today,today))
                con.execute("INSERT INTO stock_inventaires(type_stock,date_inventaire) VALUES('MATERIAU',?)",(today,))
            # No code additions or edits on real data: all fixtures above are temporary.
            go("Projets")
            click("projects",1); expect("project_edit_select",pids[0]); expect("beram_project",pids[0])
            assert any(x.value=="Projet A" for x in at.text_input if x.label=="Nom du projet *")
            go("Articles")
            generic=table("generics").value.iloc[1].nom
            click("generics",1)
            assert any(x.value==generic for x in at.text_input if x.label=="Désignation générique *")
            # Switch from a selected generic variant directly to its product.
            v=next(x for x in at.dataframe if (x.key or "").startswith("nav_table_generic_variants_"))
            prefix=v.key.rsplit("_",1)[0].removeprefix("nav_table_")
            click(prefix,0)
            expect("catalogue_section","Produits / variantes")
            product=table("catalogue_products").value.iloc[1].article
            click("catalogue_products",1)
            assert any(x.value==product for x in at.text_input if x.label=="Désignation du produit *")
            # Filter changes invalidate the old table widget identity.
            previous=table("catalogue_products").key
            at.text_input(key="catalogue_v151_filter_search").set_value("requete sans resultat xyz").run()
            checked("filtre sans résultat")
            assert not any((t.key or "")==previous for t in at.dataframe)
            at.text_input(key="catalogue_v151_filter_search").set_value("").run();checked("réinitialisation filtre")
            for section in ["Tarifs fournisseurs","Fiches techniques","Catalogue enrichi","Qualité et rapprochements"]:
                radio("catalogue_section",section)
            radio("catalogue_section","Tarifs fournisseurs")
            click("offers_products",1)
            offers=[x for x in at.dataframe if (x.key or "").startswith("nav_table_offers_") and not x.key.startswith("nav_table_offers_products_")]
            if offers:
                oid=int(offers[0].value.iloc[-1].id)
                click(offers[0].key.rsplit("_",1)[0].removeprefix("nav_table_"),len(offers[0].value)-1)
                expect("offer_edit_select15_"+str(at.session_state["offer_article15"]),oid)
            go("Ouvrages")
            click("ouvrages",1); expect("ouv_pick",oid2)
            click("components_"+str(oid2),1)
            go("Corps de métier"); click("trades",1)
            go("Catégories d’articles"); click("categories",1)
            go("Référentiels"); click("ref_unites",1)
            radio("referential_section","Fournisseurs"); click("suppliers",1)
            go("Emplacements"); click("locations",1)
            go("Chiffrage")
            # Select another line in the same piece, then an entire work.
            at.selectbox(key="chiffrage_corps").set_value("Terrassement").run();checked("corps Terrassement")
            t=table(f"estimate_{pids[0]}_Terrassement_Pièce test")
            line_id=int(t.value.iloc[1].id)
            click(f"estimate_{pids[0]}_Terrassement_Pièce test",1);expect("manage_line",line_id)
            click(f"estimate_groups_{pids[0]}_Pièce test",0);expect("manage_type","Ouvrage complet");expect("manage_ouvrage","group-demo")
            go("Stock")
            radio("stock_section","Matériaux")
            material=table("stock_materials").value.iloc[1]
            click("stock_materials",1);expect("materials_edit_select",int(material.id))
            radio("stock_section","Outillage")
            if any((x.key or "").startswith("nav_table_stock_tools_") for x in at.dataframe):
                click("stock_tools",0)
            radio("stock_section","Mouvements")
            radio("stock_section","Inventaires");click("inventories",0)
            radio("stock_section","Import / paramètres")
            go("GED")
            click(f"ged_recent_{pids[0]}",1)
            expect("ged_section","Documents")
            click(f"ged_docs_{pids[0]}",0)
            radio("ged_section","Échéances");click(f"ged_deadlines_{pids[0]}",1)
            expect("ged_section","Documents")
            radio("ged_section","Catégories");click("ged_categories",1)
            go("Comptabilité")
            t=table(f"expenses_{pids[0]}")
            eid=int(t.value.iloc[1].id)
            click(f"expenses_{pids[0]}",1);expect("expense_edit_select",eid)
            t=table(f"unpaid_{pids[0]}"); eid=int(t.value.iloc[1].id)
            click(f"unpaid_{pids[0]}",1);expect("payment_select",eid)
            go("Rapports")
            # All selections were navigation only; no fixture deletion/payment changes.
            with sqlite3.connect(tmp/"chiffrage.db") as con:
                assert con.execute("SELECT COUNT(*) FROM projets").fetchone()[0]==2
                assert con.execute("SELECT COUNT(*) FROM lignes").fetchone()[0]==3
                assert con.execute("SELECT COUNT(*) FROM depenses_reelles WHERE statut='À payer'").fetchone()[0]==2
            print("SUCCÈS : tests de navigation et intégrité des données",flush=True)
        finally:
            sys.path.remove(str(tmp))

if __name__=="__main__":
    smoke()
