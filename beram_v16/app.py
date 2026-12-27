import referentiels_v14 as refs
import transfert_groupe
import photos_stock
import catalogue_v15 as v15
import interface_catalogue_v15 as catui
import filtres_catalogue as filters
import interface_articles_v14 as artui
import interface_v12 as ui
import navigation_tables as nav
import catalogue_v11 as cv11
import io
import os
import tempfile
import db_v16 as database
from file_store_v16 import FileStore
import base64
import mimetypes
import smtplib
import ssl
import sqlite3
import shutil
import uuid
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
import matplotlib.pyplot as plt
from docx import Document
from docx.shared import Inches
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
    Image,
)
from pypdf import PdfReader, PdfWriter

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "chiffrage.db"
EXCEL_PATH = BASE_DIR / "data" / "base_initiale.xlsx"
ATTACHMENTS_DIR = BASE_DIR / "pieces_jointes"
TECH_DIR = ATTACHMENTS_DIR / "fiches_techniques"
QUOTE_DIR = ATTACHMENTS_DIR / "devis_externes"
ACCOUNTING_DIR = ATTACHMENTS_DIR / "comptabilite"
GED_DIR = ATTACHMENTS_DIR / "ged"
STOCK_DIR = ATTACHMENTS_DIR / "stock"
STOCK_IMPORT_PATH = BASE_DIR / "data" / "Stock-bdd.csv"
for _d in (ATTACHMENTS_DIR, TECH_DIR, QUOTE_DIR, ACCOUNTING_DIR, GED_DIR, STOCK_DIR):
    _d.mkdir(parents=True, exist_ok=True)

DEFAULT_CORPS_METIERS = [
    "Terrassement", "Assainissement", "Maçonnerie", "Charpente / couverture",
    "Menuiseries extérieures", "Menuiseries intérieures", "Plâtrerie / isolation",
    "Électricité", "Plomberie / sanitaires", "Chauffage / ventilation",
    "Revêtements de sols", "Peinture", "Cuisine", "VRD / extérieurs",
    "Matériels", "Autre"
]
UNITES = ["U", "PC", "m", "ml", "m²", "m³", "kg", "t", "h", "forfait", "lot"]

PRODUCTION=os.environ.get("BERAM_PRODUCTION")=="1"
st.set_page_config(page_title="BERAM Construction — V16" if PRODUCTION else "BERAM Construction — V16 TEST", page_icon="🏗️", layout="wide")


def section_secrets(name):
    try: return dict(st.secrets[name])
    except (KeyError,FileNotFoundError,st.errors.StreamlitSecretNotFoundError): return None

PG_CONFIG=section_secrets('postgres')
CLOUD=PG_CONFIG is not None
if PRODUCTION:
    if not CLOUD or PG_CONFIG.get('schema')!='beram_v16_reprise' or str(PG_CONFIG.get('user','')).split('.')[0]!='beram_prod_app' or PG_CONFIG.get('sslmode')!='verify-full':
        st.error('Accès de production non configuré : compte dédié, schéma privé et TLS verify-full obligatoires.');st.stop()
if os.environ.get('BERAM_REQUIRE_SUPABASE')=='1' and not CLOUD:
    st.error('Connexion Supabase obligatoire. Configurez les Secrets Streamlit.'); st.stop()

def db():
    return database.pg_connect(PG_CONFIG) if CLOUD else database.sqlite_connect(DB_PATH)


def qdf(query, params=()):
    con=db()
    try: return database.query_df(query,params,con)
    finally: con.close()


def exec_sql(query, params=()):
    con = db()
    try:
        cur = con.execute(query, params)
        con.commit()
        return cur.lastrowid
    finally:
        con.close()


def norm(x):
    if pd.isna(x):
        return ""
    return str(x).strip()


def optional_date(v, default=None):
    if not norm(v):return default or date.today()
    return date.fromisoformat(norm(v)[:10])


def money(v):
    value = float(v or 0)
    return f"{value:,.2f} €".replace(",", " ").replace(".", ",")


try:
    FILESTORE=FileStore(BASE_DIR,db,CLOUD,section_secrets('storage') if CLOUD else None)
except Exception:
    st.error("Configuration du stockage documentaire invalide. Vérifiez les Secrets."); st.stop()

def save_uploaded_file(uploaded, target_dir, prefix=""):
    if uploaded is None:return None,None
    return FILESTORE.upload(uploaded,Path(target_dir).relative_to(BASE_DIR).as_posix(),prefix)


def delete_stored_file(relative_path):
    if relative_path: FILESTORE.remove(relative_path)


def display_pdf_file(relative_path, height=620, key=None):
    try: data=FILESTORE.get(relative_path)
    except FileNotFoundError: st.warning('Fichier introuvable.');return
    path=Path(relative_path)
    if path.suffix.lower()!='.pdf':
        st.download_button(f'Télécharger {path.name}',data,file_name=path.name,key=key or uuid.uuid4().hex);return
    pdf_b64=base64.b64encode(data).decode('utf-8')
    components.html('<iframe src="data:application/pdf;base64,'+pdf_b64+f'#toolbar=1&navpanes=0" width="100%" height="{height}" style="border:1px solid #d1d5db;border-radius:8px"></iframe>',height=height+12,scrolling=False)


def attachment_download_and_preview(relative_path,original_name,widget_prefix):
    try: data=FILESTORE.get(relative_path)
    except FileNotFoundError: st.warning(f'Fichier introuvable : {original_name}');return
    c1,c2=st.columns([1,3]);c1.download_button('Télécharger',data,file_name=original_name,key=f'{widget_prefix}_download')
    suffix=Path(relative_path).suffix.lower()
    if suffix=='.pdf' and c2.checkbox('Afficher le PDF',key=f'{widget_prefix}_show'):
        display_pdf_file(relative_path,height=560,key=f'{widget_prefix}_pdf')
    elif suffix in {'.png','.jpg','.jpeg','.webp'} and c2.checkbox('Afficher l’image',key=f'{widget_prefix}_show'):
        st.image(data,caption=original_name,use_container_width=True)


def merge_pdf_attachments(base_pdf,paths):
    writer=PdfWriter()
    for page in PdfReader(io.BytesIO(base_pdf)).pages:writer.add_page(page)
    for rel in paths:
        if Path(rel).suffix.lower()=='.pdf':
            try:
                for page in PdfReader(io.BytesIO(FILESTORE.get(rel))).pages:writer.add_page(page)
            except (FileNotFoundError,ValueError):pass
    out=io.BytesIO();writer.write(out);return out.getvalue()


def get_setting(key, default=""):
    if CLOUD and key=="smtp_password": return (section_secrets("smtp") or {}).get("password",default)
    con = db()
    try:
        row = con.execute("SELECT valeur FROM parametres WHERE cle=?", (key,)).fetchone()
        return row[0] if row else default
    finally:
        con.close()


def set_setting(key, value):
    if CLOUD and key=="smtp_password":return
    exec_sql(
        "INSERT INTO parametres(cle,valeur) VALUES(?,?) "
        "ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur",
        (key, str(value)),
    )


def get_corps_metiers(active_only=True):
    where = "WHERE actif=1" if active_only else ""
    df = qdf(f"SELECT id, nom, ordre, actif FROM corps_metiers {where} ORDER BY ordre, nom")
    return df


def mapper_corps(famille, available=None):
    f = norm(famille).lower()
    mappings = {
        "assain": "Assainissement", "maçon": "Maçonnerie", "macon": "Maçonnerie",
        "chauff": "Chauffage / ventilation", "elect": "Électricité",
        "revet": "Revêtements de sols", "peint": "Peinture",
        "platr": "Plâtrerie / isolation", "menuiserie int": "Menuiseries intérieures",
        "sanit": "Plomberie / sanitaires", "cuisine": "Cuisine", "mater": "Matériels",
    }
    available = set(get_corps_metiers()["nom"].tolist()) if available is None else available
    for key, value in mappings.items():
        if key in f and value in available:
            return value
    return famille if famille in available else "Autre"


def importer_excel(con, path):
    try:
        df = pd.read_excel(path, sheet_name="BDDArticles", header=1)
    except Exception:
        return 0
    df.columns = [norm(c) for c in df.columns]
    count = 0
    available={r[0] for r in con.execute("SELECT nom FROM corps_metiers WHERE actif=1")}
    for _, r in df.iterrows():
        article = norm(r.get("Article"))
        famille = norm(r.get("Famille article"))
        designation = norm(r.get("Designation"))
        reference = norm(r.get("Référence"))
        fournisseur = norm(r.get("Fournisseur"))
        if not article and not reference and not designation:
            continue
        prix = pd.to_numeric(r.get("Prix Unitaire"), errors="coerce")
        prix = 0.0 if pd.isna(prix) else float(prix)
        unite = norm(r.get("Unité")) or "U"
        try:
            before = con.total_changes
            con.execute(
                """INSERT OR IGNORE INTO articles
                (reference, corps_metier, famille, article, fournisseur, designation,
                 dimensions, prix_unitaire, unite, actif)
                VALUES (?,?,?,?,?,?,?,?,?,1)""",
                (
                    reference, mapper_corps(famille,available), famille,
                    article or reference or designation, fournisseur, designation,
                    norm(r.get("Dimensions")), prix, unite,
                ),
            )
            if con.total_changes > before:
                count += 1
        except Exception:
            pass
    con.commit()
    return count



def classify_stock_type(category, designation):
    """Classe automatiquement les lignes importées entre matériaux et outillage."""
    text = f"{category or ''} {designation or ''}".lower()
    tool_words = (
        "outil", "electroport", "perceuse", "visseuse", "meuleuse", "scie", "ponceuse",
        "marteau", "pince", "clé", "cle ", "tournevis", "niveau", "laser", "escabeau",
        "échelle", "echelle", "coupe tube", "sertissage", "malaxeur", "compresseur",
        "aspirateur", "multimètre", "multimetre", "détecteur", "detecteur"
    )
    return "OUTILLAGE" if any(word in text for word in tool_words) else "MATERIAU"


def import_stock_csv(con, path):
    """Importe la base Stock-Pratique sans doublonner les références/désignations."""
    if isinstance(path,(str,Path)) and not Path(path).exists():
        return 0
    imported = 0
    # Le fichier source est généralement encodé Windows-1252.
    df = None
    for encoding in ("cp1252", "latin1", "utf-8-sig"):
        try:
            if hasattr(path,"seek"): path.seek(0)
            df = pd.read_csv(path, sep=";", encoding=encoding)
            break
        except Exception:
            continue
    if df is None or df.empty:
        return 0
    df.columns = [norm(c) for c in df.columns]
    for _, row in df.iterrows():
        designation = norm(row.get("Désignation"))
        if not designation:
            continue
        category = norm(row.get("Catégorie")) or "Autres"
        reference = norm(row.get("Référence"))
        location = norm(row.get("Emplacement"))
        unit = norm(row.get("Unité")) or "U"
        minimum_num = pd.to_numeric(row.get("Stock minimal"), errors="coerce")
        initial_num = pd.to_numeric(row.get("Stock initial"), errors="coerce")
        minimum = 0.0 if pd.isna(minimum_num) else float(minimum_num)
        initial = 0.0 if pd.isna(initial_num) else float(initial_num)
        notes = norm(row.get("Notes"))
        item_type = classify_stock_type(category, designation)
        existing = con.execute(
            "SELECT id FROM stock_articles WHERE type_stock=? AND COALESCE(reference,'')=? AND designation=?",
            (item_type, reference, designation),
        ).fetchone()
        if existing:
            continue
        cur = con.execute(
            """INSERT INTO stock_articles(type_stock,categorie,emplacement,reference,designation,unite,
            stock_minimal,prix_unitaire,notes,actif,date_creation,etat_outillage)
            VALUES(?,?,?,?,?,?,?,?,?,1,?,?)""",
            (item_type, category, location, reference, designation, unit, minimum, 0.0, notes,
             date.today().isoformat(), "Bon" if item_type == "OUTILLAGE" else None),
        )
        item_id = cur.lastrowid
        if initial:
            con.execute(
                """INSERT INTO stock_mouvements(article_stock_id,type_mouvement,quantite,prix_unitaire,
                emplacement_destination,date_mouvement,reference_piece,commentaire)
                VALUES(?,?,?,?,?,?,?,?)""",
                (item_id, "Stock initial", initial, 0.0, location, date.today().isoformat(),
                 "IMPORT STOCK-PRATIQUE", "Import du fichier Stock-bdd.csv"),
            )
        imported += 1
    con.commit()
    return imported


def stock_balance_expr(alias="sa"):
    return f"""COALESCE((SELECT SUM(CASE
        WHEN sm.type_mouvement IN ('Entrée','Retour','Stock initial') THEN sm.quantite
        WHEN sm.type_mouvement IN ('Sortie','Affectation chantier','Mise au rebut','Prêt') THEN -sm.quantite
        WHEN sm.type_mouvement='Ajustement +' THEN sm.quantite
        WHEN sm.type_mouvement='Ajustement -' THEN -sm.quantite
        ELSE 0 END)
        FROM stock_mouvements sm WHERE sm.article_stock_id={alias}.id),0)"""


def get_stock_items(stock_type=None, active_only=True):
    where = []
    params = []
    if stock_type:
        where.append("sa.type_stock=?")
        params.append(stock_type)
    if active_only:
        where.append("sa.actif=1")
    clause = "WHERE " + " AND ".join(where) if where else ""
    balance = stock_balance_expr("sa")
    return qdf(f"""SELECT sa.*, {balance} AS stock_actuel,
        ({balance}) * COALESCE(sa.prix_unitaire,0) AS valeur_stock
        FROM stock_articles sa {clause} ORDER BY sa.categorie,sa.designation""", tuple(params))


def get_best_offer(article_id):
    d=qdf("""SELECT id,article_id,produit_id,fournisseur,reference_fournisseur,designation_fournisseur,
        prix_unitaire,date_prix,actif FROM v15_offres WHERE produit_id=(SELECT produit_id FROM v15_produits_lies WHERE id=?)
        AND eligible=1 ORDER BY prix_unitaire,id LIMIT 1""",(article_id,))
    return None if d.empty else d.iloc[0]


def article_catalog(corps_metier=None, active_only=True):
    where=[]; params=[]
    if active_only: where+=["a.actif=1","a.produit_canonique_id IS NULL"]
    if corps_metier: where.append("a.corps_metier=?"); params.append(corps_metier)
    clause="WHERE "+" AND ".join(where) if where else ""
    return qdf(f"""SELECT a.id,a.generique_id,g.nom generique,g.code code_generique,g.categorie_id,g.description description_generique,a.corps_metier,a.famille,
        a.article,a.reference_interne reference_article,a.reference reference_historique,a.reference_fabricant,
        a.designation,a.dimensions,a.unite,a.actif,a.marque,a.modele,a.produit_canonique_id,
        b.fournisseur fournisseur_moins_cher,b.reference_fournisseur,
        COALESCE(b.prix_unitaire,0) prix_unitaire,CASE WHEN b.id IS NULL THEN 0 ELSE 1 END tarif_disponible
        FROM articles a JOIN article_generiques g ON g.id=a.generique_id
        LEFT JOIN v15_offres b ON b.id=(SELECT id FROM v15_offres o WHERE o.produit_id=COALESCE(a.produit_canonique_id,a.id) AND o.eligible=1 ORDER BY o.prix_unitaire,o.id LIMIT 1)
        {clause} ORDER BY g.nom,a.article,a.id""",tuple(params))


def catalogue_price(row):
    return money(row.prix_unitaire) if row.tarif_disponible else "À renseigner"


def init_db():
    con = db()
    cur = con.cursor()
    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS articles (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          reference TEXT, corps_metier TEXT NOT NULL, famille TEXT, article TEXT NOT NULL,
          fournisseur TEXT, designation TEXT, dimensions TEXT, prix_unitaire REAL DEFAULT 0,
          unite TEXT, actif INTEGER DEFAULT 1, UNIQUE(reference, fournisseur, designation)
        );
        CREATE TABLE IF NOT EXISTS article_fournisseurs (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          article_id INTEGER NOT NULL, fournisseur TEXT NOT NULL,
          reference_fournisseur TEXT, designation_fournisseur TEXT,
          prix_unitaire REAL DEFAULT 0, date_prix TEXT, actif INTEGER DEFAULT 1,
          commentaire TEXT,
          FOREIGN KEY(article_id) REFERENCES articles(id) ON DELETE CASCADE,
          UNIQUE(article_id,fournisseur,reference_fournisseur)
        );
        CREATE INDEX IF NOT EXISTS idx_article_fournisseurs_article_prix
          ON article_fournisseurs(article_id,actif,prix_unitaire);
        CREATE TABLE IF NOT EXISTS projets (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          nom TEXT NOT NULL, client TEXT, commune TEXT, surface REAL DEFAULT 0,
          date_creation TEXT, taux_imprevus REAL DEFAULT 5, commentaire TEXT
        );
        CREATE TABLE IF NOT EXISTS lignes (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          projet_id INTEGER NOT NULL, corps_metier TEXT NOT NULL, zone TEXT,
          article_id INTEGER, libelle TEXT NOT NULL, fournisseur TEXT, reference TEXT,
          quantite REAL DEFAULT 1, unite TEXT, prix_unitaire REAL DEFAULT 0,
          coefficient REAL DEFAULT 1, commentaire TEXT,
          FOREIGN KEY(projet_id) REFERENCES projets(id) ON DELETE CASCADE,
          FOREIGN KEY(article_id) REFERENCES articles(id) ON DELETE SET NULL
        );
        CREATE TABLE IF NOT EXISTS ouvrages (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          code TEXT, nom TEXT NOT NULL, corps_metier TEXT NOT NULL,
          unite TEXT DEFAULT 'U', description TEXT, actif INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS ouvrage_composants (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          ouvrage_id INTEGER NOT NULL, article_id INTEGER, libelle TEXT NOT NULL,
          quantite_unitaire REAL DEFAULT 1, unite TEXT, prix_unitaire REAL DEFAULT 0,
          coefficient REAL DEFAULT 1, ordre INTEGER DEFAULT 0,
          FOREIGN KEY(ouvrage_id) REFERENCES ouvrages(id) ON DELETE CASCADE,
          FOREIGN KEY(article_id) REFERENCES articles(id) ON DELETE SET NULL
        );
        CREATE TABLE IF NOT EXISTS corps_metiers (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          nom TEXT NOT NULL UNIQUE,
          ordre INTEGER DEFAULT 0,
          actif INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS parametres (
          cle TEXT PRIMARY KEY,
          valeur TEXT
        );
        CREATE TABLE IF NOT EXISTS article_fiches (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          article_id INTEGER NOT NULL, nom_fichier TEXT NOT NULL, chemin TEXT NOT NULL,
          type_mime TEXT, date_ajout TEXT,
          FOREIGN KEY(article_id) REFERENCES articles(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS devis_externes (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          projet_id INTEGER NOT NULL, corps_metier TEXT NOT NULL, zone TEXT,
          fournisseur TEXT, reference TEXT, objet TEXT NOT NULL, montant_ht REAL DEFAULT 0,
          commentaire TEXT, ligne_id INTEGER, date_ajout TEXT,
          FOREIGN KEY(projet_id) REFERENCES projets(id) ON DELETE CASCADE,
          FOREIGN KEY(ligne_id) REFERENCES lignes(id) ON DELETE SET NULL
        );
        CREATE TABLE IF NOT EXISTS devis_pieces (
          id INTEGER PRIMARY KEY AUTOINCREMENT, devis_id INTEGER NOT NULL,
          nom_fichier TEXT NOT NULL, chemin TEXT NOT NULL, type_mime TEXT, date_ajout TEXT,
          FOREIGN KEY(devis_id) REFERENCES devis_externes(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS depenses_reelles (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          projet_id INTEGER NOT NULL, date_piece TEXT NOT NULL, date_echeance TEXT,
          corps_metier TEXT NOT NULL, zone TEXT, fournisseur TEXT, reference TEXT,
          libelle TEXT NOT NULL, montant_ht REAL DEFAULT 0, taux_tva REAL DEFAULT 20,
          montant_tva REAL DEFAULT 0, montant_ttc REAL DEFAULT 0,
          statut TEXT DEFAULT 'À payer', date_reglement TEXT, mode_reglement TEXT,
          commentaire TEXT, chemin_justificatif TEXT, nom_justificatif TEXT, date_creation TEXT,
          FOREIGN KEY(projet_id) REFERENCES projets(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS fournisseurs (
          id INTEGER PRIMARY KEY AUTOINCREMENT, nom TEXT NOT NULL UNIQUE,
          email TEXT, telephone TEXT, adresse TEXT, commentaire TEXT, actif INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS ged_categories (
          id INTEGER PRIMARY KEY AUTOINCREMENT, nom TEXT NOT NULL UNIQUE,
          description TEXT, ordre INTEGER DEFAULT 0, actif INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS ged_documents (
          id INTEGER PRIMARY KEY AUTOINCREMENT, projet_id INTEGER NOT NULL,
          categorie_id INTEGER, titre TEXT NOT NULL, type_document TEXT, reference TEXT,
          emetteur TEXT, corps_metier TEXT, zone TEXT, date_document TEXT, date_echeance TEXT,
          statut TEXT DEFAULT 'Valide', tags TEXT, confidentialite TEXT DEFAULT 'Interne',
          favori INTEGER DEFAULT 0, archive INTEGER DEFAULT 0, version_courante INTEGER DEFAULT 1,
          description TEXT, date_creation TEXT, date_modification TEXT,
          FOREIGN KEY(projet_id) REFERENCES projets(id) ON DELETE CASCADE,
          FOREIGN KEY(categorie_id) REFERENCES ged_categories(id) ON DELETE SET NULL
        );
        CREATE TABLE IF NOT EXISTS ged_versions (
          id INTEGER PRIMARY KEY AUTOINCREMENT, document_id INTEGER NOT NULL,
          numero_version INTEGER NOT NULL, nom_fichier TEXT NOT NULL, chemin TEXT NOT NULL,
          type_mime TEXT, commentaire_version TEXT, date_ajout TEXT,
          FOREIGN KEY(document_id) REFERENCES ged_documents(id) ON DELETE CASCADE,
          UNIQUE(document_id, numero_version)
        );
        CREATE TABLE IF NOT EXISTS stock_articles (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          type_stock TEXT NOT NULL CHECK(type_stock IN ('MATERIAU','OUTILLAGE')),
          categorie TEXT, emplacement TEXT, reference TEXT, designation TEXT NOT NULL,
          unite TEXT DEFAULT 'U', stock_minimal REAL DEFAULT 0, prix_unitaire REAL DEFAULT 0,
          fournisseur TEXT, marque TEXT, modele TEXT, numero_serie TEXT,
          date_achat TEXT, fin_garantie TEXT, etat_outillage TEXT,
          responsable TEXT, notes TEXT, photo_chemin TEXT,
          actif INTEGER DEFAULT 1, date_creation TEXT
        );
        CREATE TABLE IF NOT EXISTS stock_mouvements (
          id INTEGER PRIMARY KEY AUTOINCREMENT, article_stock_id INTEGER NOT NULL,
          projet_id INTEGER, type_mouvement TEXT NOT NULL, quantite REAL NOT NULL,
          prix_unitaire REAL DEFAULT 0, emplacement_source TEXT, emplacement_destination TEXT,
          date_mouvement TEXT NOT NULL, fournisseur_tiers TEXT, reference_piece TEXT,
          responsable TEXT, commentaire TEXT, justificatif_chemin TEXT, justificatif_nom TEXT,
          FOREIGN KEY(article_stock_id) REFERENCES stock_articles(id) ON DELETE CASCADE,
          FOREIGN KEY(projet_id) REFERENCES projets(id) ON DELETE SET NULL
        );
        CREATE TABLE IF NOT EXISTS stock_inventaires (
          id INTEGER PRIMARY KEY AUTOINCREMENT, projet_id INTEGER,
          type_stock TEXT NOT NULL, date_inventaire TEXT NOT NULL, statut TEXT DEFAULT 'Brouillon',
          emplacement TEXT, responsable TEXT, commentaire TEXT, date_cloture TEXT,
          FOREIGN KEY(projet_id) REFERENCES projets(id) ON DELETE SET NULL
        );
        CREATE TABLE IF NOT EXISTS stock_inventaire_lignes (
          id INTEGER PRIMARY KEY AUTOINCREMENT, inventaire_id INTEGER NOT NULL,
          article_stock_id INTEGER NOT NULL, quantite_theorique REAL DEFAULT 0,
          quantite_comptee REAL DEFAULT 0, etat_constate TEXT, observation TEXT,
          FOREIGN KEY(inventaire_id) REFERENCES stock_inventaires(id) ON DELETE CASCADE,
          FOREIGN KEY(article_stock_id) REFERENCES stock_articles(id) ON DELETE CASCADE,
          UNIQUE(inventaire_id, article_stock_id)
        );
        """
    )
    for index, nom in enumerate(DEFAULT_CORPS_METIERS, start=1):
        cur.execute(
            "INSERT OR IGNORE INTO corps_metiers(nom,ordre,actif) VALUES(?,?,1)",
            (nom, index),
        )
    default_ged_categories = [
        ("Administratif et foncier", "Titres, permis, autorisations et urbanisme"),
        ("Études et diagnostics", "Études de sol, diagnostics, relevés et rapports techniques"),
        ("Plans et conception", "Plans, notices, coupes, détails et pièces de conception"),
        ("Marchés et contrats", "Contrats, devis signés, avenants et ordres de service"),
        ("Factures et comptabilité", "Factures, situations de travaux, règlements et pièces comptables"),
        ("Assurances et garanties", "DO, décennale, attestations et garanties"),
        ("Suivi de chantier", "Comptes rendus, photos, réserves et procès-verbaux"),
        ("Réception et conformité", "DOE, DIUO, attestations, certificats et réception"),
        ("Correspondances", "Courriers, e-mails et échanges liés au projet"),
        ("Autres documents", "Documents non classés dans les catégories précédentes"),
    ]
    for index, (nom, description) in enumerate(default_ged_categories, start=1):
        cur.execute(
            "INSERT OR IGNORE INTO ged_categories(nom,description,ordre,actif) VALUES(?,?,?,1)",
            (nom, description, index),
        )

    existing_names = set()
    for table in ("articles", "lignes"):
        try:
            existing_names.update(
                r[0] for r in cur.execute(
                    f"SELECT DISTINCT corps_metier FROM {table} WHERE corps_metier IS NOT NULL AND TRIM(corps_metier)<>''"
                ).fetchall()
            )
        except sqlite3.Error:
            pass
    max_order = cur.execute("SELECT COALESCE(MAX(ordre),0) FROM corps_metiers").fetchone()[0]
    for nom in sorted(existing_names):
        max_order += 1
        cur.execute(
            "INSERT OR IGNORE INTO corps_metiers(nom,ordre,actif) VALUES(?,?,1)",
            (nom, max_order),
        )
    # Migrations compatibles avec les bases des versions précédentes
    columns = {r[1] for r in cur.execute("PRAGMA table_info(lignes)").fetchall()}
    if "ouvrage_id" not in columns:
        cur.execute("ALTER TABLE lignes ADD COLUMN ouvrage_id INTEGER")
    if "groupe_ouvrage" not in columns:
        cur.execute("ALTER TABLE lignes ADD COLUMN groupe_ouvrage TEXT")
    if "ouvrage_quantite" not in columns:
        cur.execute("ALTER TABLE lignes ADD COLUMN ouvrage_quantite REAL")
    if "ouvrage_coeff_global" not in columns:
        cur.execute("ALTER TABLE lignes ADD COLUMN ouvrage_coeff_global REAL")
    stock_columns = {r[1] for r in cur.execute("PRAGMA table_info(stock_articles)").fetchall()}
    if "article_id" not in stock_columns:
        cur.execute("ALTER TABLE stock_articles ADD COLUMN article_id INTEGER REFERENCES articles(id) ON DELETE SET NULL")
    con.commit()
    n = cur.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
    if n == 0 and EXCEL_PATH.exists():
        importer_excel(con, EXCEL_PATH)
    cur.execute("CREATE TABLE IF NOT EXISTS migration_offres_v10(id INTEGER PRIMARY KEY)")
    if not cur.execute("SELECT 1 FROM migration_offres_v10").fetchone():
        cur.execute("""INSERT OR IGNORE INTO article_fournisseurs(article_id,fournisseur,reference_fournisseur,designation_fournisseur,prix_unitaire,date_prix,actif)
        SELECT id,COALESCE(NULLIF(TRIM(fournisseur),''),'Fournisseur historique'),reference,designation,COALESCE(prix_unitaire,0),date('now'),1
        FROM articles WHERE (COALESCE(prix_unitaire,0)>0 OR COALESCE(TRIM(fournisseur),'')<>'') AND NOT EXISTS(SELECT 1 FROM article_fournisseurs af WHERE af.article_id=articles.id)""")
        cur.execute("INSERT INTO migration_offres_v10 VALUES(1)")
    con.commit()
    stock_count = cur.execute("SELECT COUNT(*) FROM stock_articles").fetchone()[0]
    if stock_count == 0 and STOCK_IMPORT_PATH.exists():
        import_stock_csv(con, STOCK_IMPORT_PATH)
    con.close()


def project_options():
    df = qdf("SELECT id, nom, client FROM projets ORDER BY id DESC")
    return {
        f"{r.nom} - {r.client or 'sans client'} (#{r.id})": int(r.id)
        for r in df.itertuples()
    }


def project_summary(pid):
    project = qdf("SELECT * FROM projets WHERE id=?", (pid,))
    if project.empty:
        return None, pd.DataFrame(), pd.DataFrame(), 0.0, 0.0, 0.0
    detail = qdf(
        """SELECT id, article_id, corps_metier, zone, libelle, fournisseur, reference,
        quantite, unite, prix_unitaire, coefficient,
        quantite*prix_unitaire*coefficient AS total_ht, commentaire
        FROM lignes WHERE projet_id=? ORDER BY corps_metier,id""",
        (pid,),
    )
    synthese = qdf(
        """SELECT corps_metier, SUM(quantite*prix_unitaire*coefficient) total_ht
        FROM lignes WHERE projet_id=? GROUP BY corps_metier ORDER BY total_ht DESC""",
        (pid,),
    )
    base = float(synthese["total_ht"].sum()) if not synthese.empty else 0.0
    taux = float(project.iloc[0]["taux_imprevus"] or 0)
    imp = base * taux / 100
    return project.iloc[0], synthese, detail, base, imp, base + imp


def safe_pdf_text(value):
    text = "" if value is None else str(value)
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def generate_pdf(pid, include_tech_sheets=False, include_quote_attachments=False):
    project, synthese, detail, base, imp, total = project_summary(pid)
    if project is None:
        raise ValueError("Projet introuvable")

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=14 * mm,
        leftMargin=14 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        title=f"Rapport de chiffrage - {project['nom']}",
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="TitleCenter", parent=styles["Title"], alignment=TA_CENTER, fontSize=18, leading=22))
    styles.add(ParagraphStyle(name="RightSmall", parent=styles["Normal"], alignment=TA_RIGHT, fontSize=8))
    styles.add(ParagraphStyle(name="Cell", parent=styles["Normal"], fontSize=7.3, leading=9))
    styles.add(ParagraphStyle(name="CellRight", parent=styles["Cell"], alignment=TA_RIGHT))
    story = []

    story.append(Paragraph("RAPPORT DE CHIFFRAGE", styles["TitleCenter"]))
    story.append(Spacer(1, 5 * mm))
    info = [
        ["Projet", safe_pdf_text(project["nom"]), "Date du rapport", datetime.now().strftime("%d/%m/%Y")],
        ["Client", safe_pdf_text(project["client"]), "Commune", safe_pdf_text(project["commune"])],
        ["Surface", f"{float(project['surface'] or 0):,.2f} m²".replace(",", " ").replace(".", ","), "Imprévus", f"{float(project['taux_imprevus'] or 0):.2f} %".replace(".", ",")],
    ]
    info_table = Table(info, colWidths=[25*mm, 65*mm, 30*mm, 55*mm])
    info_table.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (0,-1), colors.HexColor("#E9EEF5")),
        ("BACKGROUND", (2,0), (2,-1), colors.HexColor("#E9EEF5")),
        ("GRID", (0,0), (-1,-1), 0.35, colors.grey),
        ("FONTNAME", (0,0), (-1,-1), "Helvetica"),
        ("FONTNAME", (0,0), (0,-1), "Helvetica-Bold"),
        ("FONTNAME", (2,0), (2,-1), "Helvetica-Bold"),
        ("FONTSIZE", (0,0), (-1,-1), 8.5),
        ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
        ("LEFTPADDING", (0,0), (-1,-1), 5),
        ("RIGHTPADDING", (0,0), (-1,-1), 5),
    ]))
    story.append(info_table)
    if project["commentaire"]:
        story.append(Spacer(1, 3 * mm))
        story.append(Paragraph(f"<b>Commentaire :</b> {safe_pdf_text(project['commentaire'])}", styles["Normal"]))

    story.append(Spacer(1, 7 * mm))
    story.append(Paragraph("1. Synthèse par corps de métier", styles["Heading1"]))
    summary_rows = [["Corps de métier", "Montant HT"]]
    for row in synthese.itertuples():
        summary_rows.append([safe_pdf_text(row.corps_metier), money(row.total_ht)])
    summary_rows += [
        ["Sous-total HT", money(base)],
        [f"Imprévus ({float(project['taux_imprevus'] or 0):.2f} %)".replace(".", ","), money(imp)],
        ["TOTAL PROJET HT", money(total)],
    ]
    if float(project["surface"] or 0) > 0:
        summary_rows.append(["Coût HT / m²", money(total / float(project["surface"]))])
    summary_table = Table(summary_rows, colWidths=[125*mm, 50*mm], repeatRows=1)
    summary_table.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#2F5597")),
        ("TEXTCOLOR", (0,0), (-1,0), colors.white),
        ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
        ("ALIGN", (1,1), (1,-1), "RIGHT"),
        ("GRID", (0,0), (-1,-1), 0.35, colors.grey),
        ("FONTSIZE", (0,0), (-1,-1), 8.5),
        ("BACKGROUND", (0,-1), (-1,-1), colors.HexColor("#D9EAD3")),
        ("FONTNAME", (0,-1), (-1,-1), "Helvetica-Bold"),
        ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
    ]))
    story.append(summary_table)
    chart = generate_chart_png(synthese)
    if chart:
        story.append(Spacer(1, 6 * mm))
        story.append(Paragraph("Répartition graphique", styles["Heading2"]))
        story.append(Image(chart, width=175*mm, height=88*mm))
    story.append(PageBreak())
    story.append(Paragraph("2. Détail du chiffrage", styles["Heading1"]))

    if detail.empty:
        story.append(Paragraph("Aucune ligne de chiffrage n'a été enregistrée.", styles["Normal"]))
    else:
        headers = ["Corps de métier", "Zone", "Désignation", "Qté", "Unité", "PU HT", "Coef.", "Total HT"]
        rows = [[Paragraph(h, styles["Cell"]) for h in headers]]
        for r in detail.itertuples():
            designation = safe_pdf_text(r.libelle)
            if r.reference:
                designation += f"<br/><font size='6'>Réf. {safe_pdf_text(r.reference)}</font>"
            rows.append([
                Paragraph(safe_pdf_text(r.corps_metier), styles["Cell"]),
                Paragraph(safe_pdf_text(r.zone), styles["Cell"]),
                Paragraph(designation, styles["Cell"]),
                Paragraph(f"{float(r.quantite or 0):,.2f}".replace(",", " ").replace(".", ","), styles["CellRight"]),
                Paragraph(safe_pdf_text(r.unite), styles["Cell"]),
                Paragraph(money(r.prix_unitaire), styles["CellRight"]),
                Paragraph(f"{float(r.coefficient or 0):.2f}".replace(".", ","), styles["CellRight"]),
                Paragraph(money(r.total_ht), styles["CellRight"]),
            ])
        detail_table = Table(rows, colWidths=[26*mm, 18*mm, 58*mm, 13*mm, 13*mm, 22*mm, 13*mm, 25*mm], repeatRows=1)
        detail_table.setStyle(TableStyle([
            ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#2F5597")),
            ("TEXTCOLOR", (0,0), (-1,0), colors.white),
            ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
            ("GRID", (0,0), (-1,-1), 0.25, colors.HexColor("#B7B7B7")),
            ("VALIGN", (0,0), (-1,-1), "TOP"),
            ("LEFTPADDING", (0,0), (-1,-1), 3),
            ("RIGHTPADDING", (0,0), (-1,-1), 3),
            ("TOPPADDING", (0,0), (-1,-1), 3),
            ("BOTTOMPADDING", (0,0), (-1,-1), 3),
        ]))
        story.append(detail_table)

    if include_tech_sheets:
        article_ids = [int(x) for x in detail["article_id"].dropna().unique().tolist()] if "article_id" in detail.columns else []
        if article_ids:
            marks = ",".join("?" for _ in article_ids)
            sheets = qdf(f"SELECT af.*,a.article FROM article_fiches af JOIN articles a ON a.id=af.article_id WHERE af.article_id IN (SELECT id FROM v15_produits_lies WHERE produit_id IN (SELECT produit_id FROM v15_produits_lies WHERE id IN ({marks}))) ORDER BY a.article,af.id", article_ids)
            image_sheets = sheets[~sheets["chemin"].str.lower().str.endswith(".pdf", na=False)] if not sheets.empty else sheets
            if not image_sheets.empty:
                story.append(PageBreak())
                story.append(Paragraph("3. Fiches techniques", styles["Heading1"]))
                for sheet in image_sheets.itertuples():
                    path = sheet.chemin
                    story.append(Paragraph(f"<b>{safe_pdf_text(sheet.article)}</b> — {safe_pdf_text(sheet.nom_fichier)}", styles["Normal"]))
                    try:
                        story.append(Image(io.BytesIO(FILESTORE.get(path)), width=170*mm, height=220*mm, kind="proportional"))
                    except Exception:
                        story.append(Paragraph("Fichier non intégrable directement.", styles["Normal"]))
                    story.append(Spacer(1, 4*mm))

    if include_quote_attachments:
        devis = qdf("SELECT objet,fournisseur,reference,montant_ht,zone FROM devis_externes WHERE projet_id=? ORDER BY id", (pid,))
        if not devis.empty:
            story.append(PageBreak())
            story.append(Paragraph("4. Devis externes", styles["Heading1"]))
            rows = [["Objet","Fournisseur","Référence","Pièce","Montant HT"]]
            for r in devis.itertuples():
                rows.append([safe_pdf_text(r.objet),safe_pdf_text(r.fournisseur),safe_pdf_text(r.reference),safe_pdf_text(r.zone),money(r.montant_ht)])
            t=Table(rows,colWidths=[55*mm,40*mm,30*mm,25*mm,30*mm],repeatRows=1)
            t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#2F5597")),("TEXTCOLOR",(0,0),(-1,0),colors.white),("GRID",(0,0),(-1,-1),0.3,colors.grey),("FONTSIZE",(0,0),(-1,-1),8)]))
            story.append(t)

    def footer(canvas, doc_obj):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.drawString(14*mm, 8*mm, f"Rapport généré par Chiffrage Construction - {project['nom']}")
        canvas.drawRightString(196*mm, 8*mm, f"Page {doc_obj.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    buffer.seek(0)
    pdf = buffer.getvalue()
    merge_paths = []
    if include_tech_sheets and not detail.empty and "article_id" in detail.columns:
        article_ids = [int(x) for x in detail["article_id"].dropna().unique().tolist()]
        if article_ids:
            marks = ",".join("?" for _ in article_ids)
            dfp = qdf(f"SELECT chemin FROM article_fiches WHERE article_id IN ({marks}) AND LOWER(chemin) LIKE '%.pdf'", article_ids)
            merge_paths.extend(dfp["chemin"].tolist())
    if include_quote_attachments:
        dfp = qdf("SELECT dp.chemin FROM devis_pieces dp JOIN devis_externes d ON d.id=dp.devis_id WHERE d.projet_id=? AND LOWER(dp.chemin) LIKE '%.pdf'", (pid,))
        merge_paths.extend(dfp["chemin"].tolist())
    return merge_pdf_attachments(pdf, merge_paths) if merge_paths else pdf



def generate_chart_png(synthese):
    if synthese.empty:
        return None
    fig, ax = plt.subplots(figsize=(8, 4.5))
    data = synthese.sort_values("total_ht", ascending=True)
    ax.barh(data["corps_metier"], data["total_ht"])
    ax.set_xlabel("Montant HT (€)")
    ax.set_title("Répartition du coût par corps de métier")
    ax.grid(axis="x", alpha=0.25)
    fig.tight_layout()
    out = io.BytesIO()
    fig.savefig(out, format="png", dpi=160, bbox_inches="tight")
    plt.close(fig)
    out.seek(0)
    return out


def generate_excel_report(pid):
    project, synthese, detail, base, imp, total = project_summary(pid)
    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        pd.DataFrame({
            "Information": ["Projet", "Client", "Commune", "Surface m²", "Taux imprévus %", "Sous-total HT", "Imprévus", "Total HT", "Coût HT / m²"],
            "Valeur": [project["nom"], project["client"], project["commune"], float(project["surface"] or 0), float(project["taux_imprevus"] or 0), base, imp, total, total / float(project["surface"]) if float(project["surface"] or 0) else None]
        }).to_excel(writer, sheet_name="Projet", index=False)
        synthese.to_excel(writer, sheet_name="Synthèse", index=False)
        detail.to_excel(writer, sheet_name="Détail", index=False)
        for ws in writer.book.worksheets:
            ws.freeze_panes = "A2"
            for col in ws.columns:
                width = min(max(len(str(c.value or "")) for c in col) + 2, 45)
                ws.column_dimensions[col[0].column_letter].width = width
    out.seek(0)
    return out.getvalue()


def generate_docx_report(pid):
    project, synthese, detail, base, imp, total = project_summary(pid)
    doc = Document()
    title = doc.add_heading("Rapport de chiffrage", 0)
    title.alignment = 1
    doc.add_paragraph(f"Projet : {project['nom']}")
    doc.add_paragraph(f"Client : {project['client'] or '-'}")
    doc.add_paragraph(f"Commune : {project['commune'] or '-'}")
    doc.add_paragraph(f"Date du rapport : {datetime.now().strftime('%d/%m/%Y')}")
    doc.add_page_break()
    doc.add_heading("Synthèse", level=1)
    table = doc.add_table(rows=1, cols=2)
    table.style = "Table Grid"
    table.rows[0].cells[0].text = "Corps de métier"
    table.rows[0].cells[1].text = "Montant HT"
    for r in synthese.itertuples():
        cells = table.add_row().cells
        cells[0].text = str(r.corps_metier)
        cells[1].text = money(r.total_ht)
    for label, value in [("Sous-total HT", base), ("Imprévus", imp), ("TOTAL HT", total)]:
        cells = table.add_row().cells
        cells[0].text = label
        cells[1].text = money(value)
    if float(project['surface'] or 0):
        doc.add_paragraph(f"Coût HT / m² : {money(total / float(project['surface']))}")
    chart = generate_chart_png(synthese)
    if chart:
        doc.add_picture(chart, width=Inches(6.5))
    doc.add_page_break()
    doc.add_heading("Détail du chiffrage", level=1)
    cols = ["Corps de métier", "Zone", "Désignation", "Qté", "Unité", "PU HT", "Coef.", "Total HT"]
    t = doc.add_table(rows=1, cols=len(cols))
    t.style = "Table Grid"
    for i, h in enumerate(cols):
        t.rows[0].cells[i].text = h
    for r in detail.itertuples():
        cells = t.add_row().cells
        vals = [r.corps_metier, r.zone or "", r.libelle, f"{float(r.quantite or 0):.2f}", r.unite or "", money(r.prix_unitaire), f"{float(r.coefficient or 0):.2f}", money(r.total_ht)]
        for i, v in enumerate(vals): cells[i].text = str(v)
    out = io.BytesIO()
    doc.save(out)
    out.seek(0)
    return out.getvalue()


def send_report_email(recipient, subject, body, pdf_bytes, filename):
    host = get_setting("smtp_host")
    port = int(get_setting("smtp_port", "587") or 587)
    username = get_setting("smtp_username")
    password = get_setting("smtp_password")
    sender = get_setting("smtp_sender", username)
    security = get_setting("smtp_security", "STARTTLS")
    if not host or not sender:
        raise ValueError("Le serveur SMTP et l'adresse expéditeur doivent être configurés.")

    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.set_content(body)
    msg.add_attachment(pdf_bytes, maintype="application", subtype="pdf", filename=filename)

    if CLOUD and security not in ("SSL/TLS","STARTTLS"):raise ValueError("Transport SMTP sécurisé obligatoire.")
    if security == "SSL/TLS":
        with smtplib.SMTP_SSL(host, port, timeout=30, context=ssl.create_default_context()) as server:
            if username:
                server.login(username, password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=30) as server:
            server.ehlo()
            if security == "STARTTLS":
                server.starttls(context=ssl.create_default_context())
                server.ehlo()
            if username:
                server.login(username, password)
            server.send_message(msg)



def init_catalogue():
    with db() as con:
        con.executescript("""CREATE TABLE IF NOT EXISTS article_categories(id INTEGER PRIMARY KEY, nom TEXT NOT NULL, parent_id INTEGER REFERENCES article_categories(id));
        CREATE TABLE IF NOT EXISTS catalogue_meta(cle TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS article_photos(id INTEGER PRIMARY KEY, article_id INTEGER REFERENCES articles(id) ON DELETE CASCADE, chemin TEXT NOT NULL, principal INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS article_liens(id INTEGER PRIMARY KEY, article_id INTEGER REFERENCES articles(id) ON DELETE CASCADE, titre TEXT, url TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS tarifs_historique(id INTEGER PRIMARY KEY, offre_id INTEGER, article_id INTEGER, fournisseur TEXT, prix REAL, date_modification TEXT);
        CREATE TABLE IF NOT EXISTS article_caracteristiques(article_id INTEGER REFERENCES articles(id) ON DELETE CASCADE, nom TEXT, valeur TEXT, PRIMARY KEY(article_id,nom));
        CREATE TABLE IF NOT EXISTS article_equivalents(article_id INTEGER REFERENCES articles(id) ON DELETE CASCADE, equivalent_id INTEGER REFERENCES articles(id) ON DELETE CASCADE, PRIMARY KEY(article_id,equivalent_id));
        """)
        for table,col,typ in [('articles','categorie_id','INTEGER REFERENCES article_categories(id)'),('articles','favori','INTEGER DEFAULT 0'),('articles','mots_cles','TEXT'),('article_fournisseurs','url','TEXT')]:
            if col not in [r[1] for r in con.execute(f'PRAGMA table_info({table})')]: con.execute(f'ALTER TABLE {table} ADD COLUMN {col} {typ}')
        if not con.execute("SELECT 1 FROM catalogue_meta WHERE cle='migration10'").fetchone():
            for famille, in con.execute("SELECT DISTINCT TRIM(famille) FROM articles WHERE TRIM(famille)<>''").fetchall():
                cid=con.execute('INSERT INTO article_categories(nom) VALUES(?)',(famille,)).lastrowid
                con.execute('UPDATE articles SET categorie_id=? WHERE TRIM(famille)=?',(cid,famille))
            con.execute("INSERT INTO catalogue_meta VALUES('migration10')")
        con.executescript("""CREATE TRIGGER IF NOT EXISTS historique_tarif AFTER UPDATE OF prix_unitaire ON article_fournisseurs WHEN OLD.prix_unitaire IS NOT NEW.prix_unitaire BEGIN INSERT INTO tarifs_historique(offre_id,article_id,fournisseur,prix,date_modification) VALUES(OLD.id,OLD.article_id,OLD.fournisseur,OLD.prix_unitaire,datetime('now')); END;""")

def category_paths():
    rows={int(r.id):(r.nom, None if pd.isna(r.parent_id) else int(r.parent_id)) for r in qdf('SELECT * FROM article_categories').itertuples()}
    def path(i):
        names=[]; seen=set()
        while i in rows and i not in seen:
            seen.add(i); name,i=rows[i]; names.insert(0,name)
        return ' / '.join(names)
    return {i:path(i) for i in rows}

def descendants(cid):
    rows=qdf('SELECT * FROM article_categories'); result={cid}
    while True:
        new=result | {int(r.id) for r in rows.itertuples() if r.parent_id in result}
        if new==result: return result
        result=new

def category_select(label,key,current=None,exclude=()):
    paths=category_paths(); options=[None]+sorted([i for i in paths if i not in exclude],key=lambda i:paths[i].casefold())
    return st.selectbox(label,options,index=options.index(current) if current in options else 0,format_func=lambda i: '— Non classé / racine —' if i is None else paths[i],key=key)

def filter_categories(d,key):
    return filters.look_up_products(qdf,d,key)

def article_media(aid,key):
    if aid is None: return
    photos=qdf('SELECT * FROM article_photos WHERE article_id IN (SELECT id FROM v15_produits_lies WHERE produit_id=(SELECT produit_id FROM v15_produits_lies WHERE id=?)) ORDER BY principal DESC,id',(int(aid),))
    for r in photos.head(1).itertuples():
        if FILESTORE.exists(r.chemin): st.image(FILESTORE.get(r.chemin),width=160)
    for r in qdf('SELECT * FROM article_liens WHERE article_id IN (SELECT id FROM v15_produits_lies WHERE produit_id=(SELECT produit_id FROM v15_produits_lies WHERE id=?))',(int(aid),)).itertuples():
        if r.url.startswith(('https://','http://')): st.link_button(r.titre or 'Lien article',r.url)
    offer=get_best_offer(int(aid))
    if offer is not None:
        u=qdf('SELECT url FROM article_fournisseurs WHERE id=?',(int(offer.id),)).iloc[0,0]
        if u and u.startswith(('https://','http://')): st.link_button('Meilleure offre fournisseur',u)
    stock=qdf('SELECT id FROM stock_articles WHERE article_id IN (SELECT id FROM v15_produits_lies WHERE produit_id=(SELECT produit_id FROM v15_produits_lies WHERE id=?))',(int(aid),))
    if not stock.empty: st.caption(f'{len(stock)} référence(s) de stock associée(s)')


def location_values(current=""):
    with db() as con: values=sorted(refs.location_paths(con).values(),key=str.casefold)
    return list(dict.fromkeys([""]+values+([norm(current)] if norm(current) else [])))

def location_widget(label,key,current="",container=None):
    c=container or st
    options=location_values(current)
    return c.selectbox(label,options,index=options.index(norm(current)),format_func=lambda x:x or "— Non renseigné —",key=key)

def stock_article_panel(aid, key):
    row = qdf('SELECT * FROM articles WHERE id=? AND actif=1',(int(aid),))
    if row.empty: return
    a=row.iloc[0]; aid=int(aid)
    stock=get_stock_items('MATERIAU')
    related=qdf('SELECT id FROM v15_produits_lies WHERE produit_id=?',(aid,)).id.tolist()
    stock=stock[stock.article_id.isin(related)]
    if len(related)>1: st.caption('Stock des fiches rapprochées inclus ; identifiants historiques conservés.')
    totals = stock.groupby("unite", dropna=False).stock_actuel.sum()
    st.caption("Stock total : " + (" · ".join(f"{qty:g} {norm(unit)}" for unit, qty in totals.items()) if not totals.empty else f"0 {norm(a.unite)}"))
    if not stock.empty:
        nav.selectable(stock[["article_id","emplacement","stock_actuel","unite","stock_minimal","prix_unitaire"]],key=f"related_stock_{key}",ids=stock.id.tolist(),on_pick=lambda item: nav.open_stock_item(item,"MATERIAU"))
    with st.expander('Ajouter au stock / mouvement rapide'):
        offer=get_best_offer(aid)
        default_price=float(offer.prix_unitaire or 0) if offer is not None else 0.0
        if offer is None: st.caption('Aucun tarif fournisseur valide ; saisissez le coût d’achat réel si connu.')
        with st.form('stock_quick_'+key):
            loc=location_widget('Emplacement',f'quick_loc_{key}')
            qty=st.number_input('Quantité',min_value=0.0,value=1.0)
            price=st.number_input('Prix réel d’achat HT',min_value=0.0,value=max(0.0,default_price))
            minimum=st.number_input('Seuil minimal (nouvelle fiche)',min_value=0.0,value=0.0)
            action=st.radio('Opération',['Entrée / création','Sortie'],horizontal=True)
            if st.form_submit_button('Valider le mouvement',type='primary'):
                if not loc.strip(): st.error('Indiquez un emplacement.')
                else:
                    con=db(); copied=None
                    try:
                        con.execute('BEGIN IMMEDIATE')
                        matches=con.execute("SELECT id,actif,unite FROM stock_articles WHERE type_stock='MATERIAU' AND article_id IN (SELECT id FROM v15_produits_lies WHERE produit_id=(SELECT produit_id FROM v15_produits_lies WHERE id=?)) AND lower(trim(coalesce(emplacement,'')))=lower(trim(?))",(aid,loc)).fetchall()
                        if len(matches)>1: raise ValueError('Plusieurs fiches existent à cet emplacement : utilisez le module Stock pour choisir la fiche.')
                        if matches and not matches[0]['actif']: raise ValueError('Une fiche inactive existe à cet emplacement.')
                        if matches and v15.unit_key(matches[0]['unite']) != v15.unit_key(a.unite): raise ValueError('Unité différente de celle du catalogue. Utilisez le module Stock pour gérer cette fiche.')
                        if matches: item=int(matches[0]['id'])
                        else:
                            if action=='Sortie': raise ValueError('Aucune fiche à cet emplacement.')
                            category=category_paths().get(a.categorie_id,norm(a.famille))
                            photo=con.execute('SELECT chemin FROM article_photos WHERE article_id=? ORDER BY principal DESC,id LIMIT 1',(aid,)).fetchone()
                            if photo and FILESTORE.exists(photo[0]):
                                copied=FILESTORE.copy(photo[0],STOCK_DIR.relative_to(BASE_DIR).as_posix())
                            item=con.execute("INSERT INTO stock_articles(type_stock,categorie,emplacement,reference,designation,unite,stock_minimal,prix_unitaire,fournisseur,photo_chemin,actif,date_creation,article_id) VALUES('MATERIAU',?,?,?,?,?,?,?,?,?,1,?,?)",(category,loc.strip(),norm(a.reference_interne),norm(a.article),norm(a.unite),minimum,price,norm(offer.fournisseur) if offer is not None else '',copied if copied else None,date.today().isoformat(),aid)).lastrowid
                        current=con.execute(f'SELECT {stock_balance_expr("sa")} FROM stock_articles sa WHERE id=?',(item,)).fetchone()[0]
                        if action=='Sortie' and (qty<=0 or qty>current): raise ValueError('Quantité de sortie invalide ou stock insuffisant.')
                        if matches and qty<=0: raise ValueError('Quantité positive requise pour un mouvement.')
                        if qty>0:
                            typ='Sortie' if action=='Sortie' else ('Entrée' if matches else 'Stock initial')
                            con.execute('INSERT INTO stock_mouvements(article_stock_id,type_mouvement,quantite,prix_unitaire,emplacement_source,emplacement_destination,date_mouvement,commentaire) VALUES(?,?,?,?,?,?,?,?)',(item,typ,qty,price,loc.strip() if typ=='Sortie' else None,loc.strip() if typ!='Sortie' else None,date.today().isoformat(),'Depuis le catalogue'))
                        con.commit()
                    except Exception as e:
                        con.rollback()
                        if copied: FILESTORE.remove(copied)
                        st.error(str(e))
                    else:
                        st.session_state['stock_notice']='Stock enregistré.'; st.rerun()
                    finally: con.close()

def backup_before_v15():
    """SQLite backup includes committed WAL data, before any schema change."""
    if not DB_PATH.exists() or DB_PATH.stat().st_size==0: return
    with sqlite3.connect(DB_PATH) as source:
        present=source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='catalogue_meta'").fetchone()
        if present and source.execute("SELECT 1 FROM catalogue_meta WHERE cle='migration15'").fetchone(): return
        backup_dir=BASE_DIR/"sauvegardes"; backup_dir.mkdir(exist_ok=True)
        target=backup_dir/f"chiffrage_avant_v15_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.db"
        with sqlite3.connect(target) as destination: source.backup(destination)

if CLOUD:
    try:
        with db() as con:
            if not con.execute("SELECT 1 FROM catalogue_meta WHERE cle='migration16'").fetchone(): raise ValueError('Migration V16 absente.')
    except Exception:
        st.error('Connexion au schéma V16 impossible. Vérifiez la configuration Supabase. Aucun basculement local automatique.');st.stop()
else:
    try: backup_before_v15()
    except (OSError,sqlite3.Error) as e:
        st.error(f'Sauvegarde préalable impossible : {e}. Migration interrompue.');st.stop()
    init_db();init_catalogue()
    with db() as con:cv11.init(con);refs.init(con);v15.init(con)

available_units = qdf("SELECT nom FROM ref_unites ORDER BY nom").nom.tolist()
UNITES = [u for u in UNITES if u in available_units] + [u for u in available_units if u not in UNITES]
page = ui.shell(project_options(),qdf)
if CLOUD: st.sidebar.info(("V16 · PostgreSQL · " if PRODUCTION else "V16 TEST · PostgreSQL · ")+FILESTORE.mode)
if st.session_state.get("stock_notice"): st.success(st.session_state.pop("stock_notice"))

def active_project_label(options):
    return next((k for k,v in options.items() if v==st.session_state.get('beram_project')),next(iter(options)))

if page == "Tableau de bord":
    st.markdown('<div class="beram-hero"><h2>Tableau de bord</h2><p>Budget, dépenses et ressources de votre projet immobilier.</p></div>',unsafe_allow_html=True)
    pid=st.session_state.get('beram_project')
    if pid is not None:
        project,synthese,detail,base,imp,total=project_summary(pid)
        actual=qdf("SELECT COALESCE(SUM(montant_ht),0) ht, COALESCE(SUM(CASE WHEN statut<>'Payé' THEN montant_ttc ELSE 0 END),0) impaye FROM depenses_reelles WHERE projet_id=?",(pid,)).iloc[0]
        spent=float(actual.ht); rate=spent/total if total else 0
        c=st.columns(4); c[0].metric('Budget HT avec imprévus',money(total)); c[1].metric('Dépenses HT',money(spent)); c[2].metric('Budget restant HT',money(total-spent)); c[3].metric('Consommation',f'{rate:.1%}' if total else '—')
        if total: st.progress(max(0.,min(1.,rate)))
        c=st.columns(3); c[0].metric('Factures à payer TTC',money(actual.impaye)); c[1].metric('Budget HT / m²',money(total/float(project.surface)) if float(project.surface or 0)>0 else '—'); c[2].metric('Imprévus HT',money(imp))
        left,right=st.columns(2)
        with left:
            st.subheader('Budget et réalisé par métier')
            real=qdf('SELECT corps_metier,SUM(montant_ht) AS "Réalisé" FROM depenses_reelles WHERE projet_id=? GROUP BY corps_metier',(pid,))
            chart=synthese.rename(columns={'total_ht':'Budget'}).merge(real,on='corps_metier',how='outer').fillna(0)
            if not chart.empty: st.bar_chart(chart.set_index('corps_metier'))
            else: st.info('Aucun montant enregistré.')
        with right:
            st.subheader('Dépenses mensuelles HT')
            monthly=qdf('SELECT substr(date_piece,1,7) mois,SUM(montant_ht) dépenses FROM depenses_reelles WHERE projet_id=? GROUP BY mois ORDER BY mois',(pid,))
            if not monthly.empty: st.line_chart(monthly.set_index('mois'))
            else: st.info('Aucune dépense enregistrée.')
        st.subheader('Échéances documentaires')
        due=qdf("SELECT id,titre,date_echeance,statut FROM ged_documents WHERE projet_id=? AND archive=0 AND date_echeance<>'' AND date_echeance<=? ORDER BY date_echeance",(pid,(date.today()+timedelta(days=30)).isoformat()))
        if due.empty: st.success('Aucune échéance documentaire dans les 30 prochains jours ou en retard.')
        else: nav.selectable(due,key=f"dashboard_due_{pid}",on_pick=nav.open_ged_document)
    else: st.info('Créez un projet pour afficher son pilotage financier.')
    st.subheader('Ressources globales')
    mats=get_stock_items('MATERIAU'); tools=get_stock_items('OUTILLAGE')
    c=st.columns(4); c[0].metric('Articles actifs',int(qdf('SELECT COUNT(*) FROM articles WHERE actif=1').iloc[0,0])); c[1].metric('Valeur stock matériaux',money(mats.valeur_stock.sum() if not mats.empty else 0)); c[2].metric('Références outillage',len(tools)); c[3].metric('Stocks faibles',int((mats.stock_actuel<=mats.stock_minimal).sum()) if not mats.empty else 0)
    st.subheader('Accès rapides')
    for col,target in zip(st.columns(4),['Projets','Chiffrage','Comptabilité','Stock']):
        col.button(target,key='dash_'+target,on_click=ui.navigate,args=(target,),use_container_width=True)

elif page == "Projets":
    st.header("Gestion des projets")
    tab_list, tab_add, tab_duplicate = st.tabs(["Liste et gestion", "Ajouter", "Dupliquer"])
    tab_edit = tab_list

    with tab_list:
        d = qdf(
            """SELECT p.id, p.nom, p.client, p.commune, p.surface, p.date_creation,
            p.taux_imprevus, COALESCE(SUM(l.quantite*l.prix_unitaire*l.coefficient),0) total_ht
            FROM projets p LEFT JOIN lignes l ON l.projet_id=p.id
            GROUP BY p.id ORDER BY p.id DESC"""
        )
        if d.empty:
            st.info("Aucun projet enregistré.")
        else:
            nav.selectable(
                d, key="projects", target="project_edit_select",
                on_pick=lambda pid: nav.set_selection(pid,"project_duplicate_select","beram_project"),
                use_container_width=True,
                hide_index=True,
                column_config={
                    "id": "ID", "nom": "Projet", "client": "Client", "commune": "Commune",
                    "surface": st.column_config.NumberColumn("Surface m²", format="%.2f"),
                    "date_creation": "Créé le",
                    "taux_imprevus": st.column_config.NumberColumn("Imprévus %", format="%.2f"),
                    "total_ht": st.column_config.NumberColumn("Total HT", format="%.2f €"),
                },
            )

    with tab_add:
        with st.form("project_add", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            nom = c1.text_input("Nom du projet *")
            client = c2.text_input("Client / maître d’ouvrage")
            commune = c3.text_input("Commune")
            surface = c1.number_input("Surface habitable (m²)", min_value=0.0, step=1.0)
            taux = c2.number_input("Imprévus (%)", min_value=0.0, max_value=100.0, value=5.0, step=0.5)
            commentaire = st.text_area("Commentaire")
            if st.form_submit_button("Ajouter le projet", type="primary"):
                if not nom.strip():
                    st.error("Le nom du projet est obligatoire.")
                else:
                    exec_sql(
                        "INSERT INTO projets(nom,client,commune,surface,date_creation,taux_imprevus,commentaire) VALUES(?,?,?,?,?,?,?)",
                        (nom.strip(), client.strip(), commune.strip(), surface, date.today().isoformat(), taux, commentaire.strip()),
                    )
                    st.success("Projet ajouté.")
                    st.rerun()

    with tab_edit:
        options = project_options()
        if not options:
            st.info("Aucun projet à modifier.")
        else:
            labels = {v:k for k,v in options.items()}
            pid = nav.choose("Projet à consulter / modifier",labels,"project_edit_select",formatter=labels.get)
            st.subheader(labels[pid])
            st.button("Ouvrir le chiffrage de ce projet",key=f"project_open_{pid}",on_click=ui.open_project,args=(pid,"Chiffrage"))
            row = qdf("SELECT * FROM projets WHERE id=?", (pid,)).iloc[0]
            with st.form(f"project_edit_{pid}"):
                c1, c2, c3 = st.columns(3)
                nom = c1.text_input("Nom du projet *", value=row["nom"] or "")
                client = c2.text_input("Client / maître d’ouvrage", value=row["client"] or "")
                commune = c3.text_input("Commune", value=row["commune"] or "")
                surface = c1.number_input("Surface habitable (m²)", min_value=0.0, value=float(row["surface"] or 0), step=1.0)
                taux = c2.number_input("Imprévus (%)", min_value=0.0, max_value=100.0, value=float(row["taux_imprevus"] or 0), step=0.5)
                commentaire = st.text_area("Commentaire", value=norm(row["commentaire"]))
                if st.form_submit_button("Enregistrer les modifications", type="primary"):
                    if not nom.strip():
                        st.error("Le nom du projet est obligatoire.")
                    else:
                        exec_sql(
                            "UPDATE projets SET nom=?,client=?,commune=?,surface=?,taux_imprevus=?,commentaire=? WHERE id=?",
                            (nom.strip(), client.strip(), commune.strip(), surface, taux, commentaire.strip(), pid),
                        )
                        st.success("Projet modifié.")
                        st.rerun()
            st.warning("La suppression efface également toutes les lignes de chiffrage du projet.")
            confirm = st.checkbox("Je confirme la suppression définitive", key=f"confirm_project_delete_{pid}")
            if st.button("Supprimer le projet", disabled=not confirm, type="secondary"):
                exec_sql("DELETE FROM projets WHERE id=?", (pid,))
                st.success("Projet supprimé.")
                st.rerun()

    with tab_duplicate:
        options = project_options()
        if not options:
            st.info("Aucun projet à dupliquer.")
        else:
            labels = {v:k for k,v in options.items()}
            source_id = nav.choose("Projet source",labels,"project_duplicate_select",formatter=labels.get)
            source = qdf("SELECT * FROM projets WHERE id=?", (source_id,)).iloc[0]
            with st.form(f"project_duplicate_{source_id}"):
                new_name = st.text_input("Nom du nouveau projet", value=f"Copie de {source['nom']}")
                copy_lines = st.checkbox("Recopier toutes les lignes de chiffrage", value=True)
                if st.form_submit_button("Dupliquer le projet", type="primary"):
                    if not new_name.strip():
                        st.error("Le nom du nouveau projet est obligatoire.")
                    else:
                        con = db()
                        try:
                            cur = con.execute(
                                "INSERT INTO projets(nom,client,commune,surface,date_creation,taux_imprevus,commentaire) VALUES(?,?,?,?,?,?,?)",
                                (new_name.strip(), source["client"], source["commune"], source["surface"], date.today().isoformat(), source["taux_imprevus"], source["commentaire"]),
                            )
                            new_id = cur.lastrowid
                            if copy_lines:
                                con.execute(
                                    """INSERT INTO lignes(projet_id,corps_metier,zone,article_id,libelle,fournisseur,reference,quantite,unite,prix_unitaire,coefficient,commentaire)
                                    SELECT ?,corps_metier,zone,article_id,libelle,fournisseur,reference,quantite,unite,prix_unitaire,coefficient,commentaire
                                    FROM lignes WHERE projet_id=?""",
                                    (new_id, source_id),
                                )
                            con.commit()
                        finally:
                            con.close()
                        st.success("Projet dupliqué.")
                        st.rerun()

elif page == "Articles":
    st.header("Catalogue articles")
    st.caption("Articles génériques → produits et variantes → offres fournisseurs. Les prix sont comparés pour un même produit validé, jamais pour des variantes différentes.")
    corps_names = get_corps_metiers()["nom"].tolist()
    paths=category_paths()
    generics_shown, products_shown=catui.catalogue_filters(qdf,paths,corps_names,article_catalog(None,False))
    section=st.radio("Section du catalogue",["Articles génériques", "Produits / variantes", "Tarifs fournisseurs", "Fiches techniques", "Catalogue enrichi", "Qualité et rapprochements"],horizontal=True,key="catalogue_section",label_visibility="collapsed")
    if section=="Articles génériques":
        catui.generic_screen(db,qdf,paths,corps_names,generics_shown,products_shown)
    elif section=="Qualité et rapprochements":
        st.caption("Contrôle global du catalogue, indépendant des filtres de consultation.")
        catui.quality_screen(db,qdf,paths)

    elif section=="Produits / variantes":
        c1,c2=st.columns(2)
        show_inactive=c1.checkbox("Afficher les inactifs / rapprochés",key="art_inactive")
        d=products_shown.copy()
        if not show_inactive: d=d[d.actif.eq(1)&d.produit_canonique_id.isna()]
        d["Catégorie"]=d["Chemin"]
        if c2.checkbox("Favoris uniquement"): d=d[d.id.isin(qdf("SELECT id FROM articles WHERE favori=1").id)]
        mode=st.radio('Affichage',['Liste','Galerie'],horizontal=True)
        st.caption(f'{len(d)} produit(s) correspondant aux filtres')
        editable_ids=set(d.loc[d.produit_canonique_id.isna(),"id"].tolist())
        if mode=='Liste':
            table=d[["generique","reference_article","article","marque","modele","reference_fabricant","dimensions","unite","Catégorie","fournisseur_moins_cher","prix_unitaire","tarif_disponible","actif"]].copy()
            table.loc[table.tarif_disponible.eq(0),"prix_unitaire"]=None
            # Les fiches rapprochées restent consultables ; leur gestion passe par Qualité.
            nav.selectable(table,key="catalogue_products",ids=d.id.tolist(),on_pick=lambda aid: nav.select_product(aid,editable_ids),column_config={"generique":"Article générique","reference_article":"Référence interne","article":"Produit / variante","prix_unitaire":st.column_config.NumberColumn("Meilleur prix HT",format="%.2f €"),"tarif_disponible":st.column_config.CheckboxColumn("Tarif valide"),"actif":st.column_config.CheckboxColumn("Actif")})
        else:
            size=24
            pages=max(1,(len(d)+size-1)//size)
            number=filters.select_value('Page',range(1,pages+1),'gallery_page')
            subset=d.iloc[(number-1)*size:number*size]
            for start in range(0,len(subset),3):
                for col,r in zip(st.columns(3),subset.iloc[start:start+3].itertuples()):
                    with col:
                        with st.container(border=True):
                            st.markdown('**'+str(r.article)+'**')
                            st.caption(str(r.fournisseur_moins_cher or 'Sans fournisseur'))
                            st.metric('Prix HT',catalogue_price(r))
                            if st.button("Ouvrir la fiche",key=f"gallery_pick_{r.id}",on_click=nav.select_product,args=(r.id,editable_ids)):
                                pass
                            article_media(r.id,f'gallery{r.id}')
                            stock_article_panel(r.id,f'gallery{r.id}')

        st.divider()
        action=st.radio("Gestion de la fiche",["Modifier / archiver / dupliquer","Créer un produit"],horizontal=True,key="catalogue_action14")
        if action=="Créer un produit":
            st.subheader("Ajouter un produit ou une variante")
            result=artui.article_form(db,qdf,category_paths(),corps_names,"catalogue_add")
            if result is not None:
                st.session_state["stock_notice"]="Produit créé et rattaché à son générique."
                st.rerun()
        else:
            all_a=d[d.produit_canonique_id.isna()]
            if not all_a.empty:
                labels={int(r.id):f"{r.generique} · {r.article} · {r.reference_article} · {norm(r.dimensions)}" for r in all_a.itertuples()}
                aid=filters.select_value("Produit à modifier",labels,"catalogue_edit_pick",formatter=labels.get)
                row=qdf("SELECT * FROM articles WHERE id=?",(aid,)).iloc[0].to_dict()
                st.subheader(f"Fiche produit : {row['article']}")
                nav.product_links(aid)
                result=artui.article_form(db,qdf,category_paths(),corps_names,f"catalogue_edit_{aid}",row=row)
                if result is not None:
                    st.session_state["stock_notice"]="Article modifié."
                    st.rerun()
                st.caption("L’archivage conserve les offres, documents, projets et stocks. Un produit archivé peut être réactivé en cochant Produit actif.")
                if st.button("Archiver le produit",disabled=not bool(row['actif']),key=f"generic_archive_{aid}"):
                    exec_sql("UPDATE articles SET actif=0 WHERE id=?",(aid,)); st.rerun()
                if st.button("Dupliquer la fiche (sans tarifs, stock ni documents)",key=f"generic_duplicate_{aid}"):
                    try:
                        with db() as con: v15.duplicate_product(con,aid)
                        st.session_state["stock_notice"]="Copie créée, inactive jusqu’à validation."; st.rerun()
                    except (ValueError,sqlite3.IntegrityError) as e: st.error(str(e))
            else: st.info("Aucun produit modifiable ne correspond aux filtres. Pour un produit archivé, cochez Afficher les inactifs.")

    elif section=="Tarifs fournisseurs":
        all_a=products_shown[products_shown.produit_canonique_id.isna()]
        if all_a.empty: st.info("Aucun produit ne correspond aux filtres.")
        else:
            labels={int(r.id):f"{r.generique} · {r.article} · {r.reference_article} ({norm(r.dimensions)})" for r in all_a.itertuples()}
            nav.product_table(all_a,"offers_products","offer_article15")
            aid=filters.select_value("Produit / variante",labels,"offer_article15",formatter=labels.get)
            st.subheader(labels[aid])
            offers=qdf("SELECT * FROM v15_offres WHERE produit_id=? ORDER BY eligible DESC,prix_unitaire,id",(aid,))
            if not offers.empty:
                show=offers[["id","article_id","fournisseur","reference_fournisseur","designation_fournisseur","prix_unitaire","date_prix","actif","eligible","url"]].copy()
                show.loc[show.prix_unitaire.le(0),"prix_unitaire"]=None
                nav.selectable(show,key=f"offers_{aid}",target=f"offer_edit_select15_{aid}",column_config={"prix_unitaire":st.column_config.NumberColumn("Prix HT",format="%.2f €"),"actif":st.column_config.CheckboxColumn("Actif"),"eligible":st.column_config.CheckboxColumn("Comparé")})
            best=get_best_offer(aid)
            st.metric("Meilleur tarif valable",money(best.prix_unitaire) if best is not None else "À renseigner")
            st.caption("Seules les offres actives, à prix positif, dont le fournisseur est actif et identifié sont comparées. Vérifiez le conditionnement ; la conversion d’unités viendra en V16.")
            c1,c2=st.columns(2)
            with c1:
                st.subheader("Ajouter une offre")
                with st.form(f"offer_add15_{aid}",clear_on_submit=True):
                    fournisseur=artui.choice("Fournisseur *",qdf("SELECT nom FROM fournisseurs WHERE actif=1 ORDER BY nom").nom.tolist(),"",f"offer_supplier_{aid}",True)
                    ref=st.text_input("Référence fournisseur"); designation=st.text_input("Désignation fournisseur")
                    prix=st.number_input("Prix HT (0 = non renseigné)",min_value=0.,step=.01)
                    date_prix=st.date_input("Date du prix",value=date.today()); url=st.text_input("Lien web"); commentaire=st.text_area("Commentaire")
                    if st.form_submit_button("Ajouter l’offre",type="primary"):
                        try:
                            with db() as con: v15.save_offer(con,aid,fournisseur,ref,designation,prix,date_prix.isoformat(),comment=commentaire,url=url)
                            st.rerun()
                        except (ValueError,sqlite3.IntegrityError) as e: st.error(str(e))
            with c2:
                st.subheader("Modifier / désactiver une offre")
                if not offers.empty:
                    ol={int(r.id):f"#{r.id} · {r.fournisseur} · {norm(r.reference_fournisseur)} · {money(r.prix_unitaire) if r.prix_unitaire else 'À renseigner'}" for r in offers.itertuples()}
                    oid=filters.select_value("Offre",ol,f"offer_edit_select15_{aid}",formatter=ol.get)
                    o=offers.loc[offers.id==oid].iloc[0]
                    if int(o.article_id)!=aid: st.caption(f"Offre issue de la fiche rapprochée #{int(o.article_id)}.")
                    with st.form(f"offer_edit15_{oid}"):
                        fournisseur=artui.choice("Fournisseur",qdf("SELECT nom FROM fournisseurs WHERE actif=1 ORDER BY nom").nom.tolist(),norm(o.fournisseur),f"offer_supplier_edit_{oid}",True)
                        ref=st.text_input("Référence fournisseur",value=norm(o.reference_fournisseur)); designation=st.text_input("Désignation",value=norm(o.designation_fournisseur))
                        prix=st.number_input("Prix HT (0 = non renseigné)",min_value=0.,value=max(0.,float(o.prix_unitaire or 0)),step=.01)
                        try: olddate=date.fromisoformat(norm(o.date_prix)[:10])
                        except ValueError: olddate=date.today()
                        when=st.date_input("Date du prix",value=olddate); url=st.text_input("Lien web",norm(o.url)); comment=st.text_area("Commentaire",norm(o.commentaire))
                        actif=st.checkbox("Offre active",value=bool(o.actif))
                        if st.form_submit_button("Enregistrer"):
                            try:
                                with db() as con: v15.save_offer(con,int(o.article_id),fournisseur,ref,designation,prix,when.isoformat(),actif,comment,url,oid)
                                st.rerun()
                            except (ValueError,sqlite3.IntegrityError) as e: st.error(str(e))
                    if st.button("Désactiver l’offre",key=f"offer_archive_{oid}",disabled=not bool(o.actif)):
                        exec_sql("UPDATE article_fournisseurs SET actif=0 WHERE id=?",(oid,)); st.rerun()

    elif section=="Fiches techniques":
        all_a=products_shown
        if not all_a.empty:
            labels={int(r.id):f"{r.generique} · {r.article} · {r.reference_article}" for r in all_a.itertuples()}
            nav.product_table(all_a,"docs_products","docs_article151")
            aid=filters.select_value("Article",labels,"docs_article151",formatter=labels.get)
            st.subheader(labels[aid])
            up=st.file_uploader("Ajouter une fiche technique",type=["pdf","png","jpg","jpeg"],key=f"docs_upload_{aid}")
            if st.button("Enregistrer la fiche",disabled=up is None,key=f"doc_save_{aid}"):
                chemin,original=save_uploaded_file(up,TECH_DIR,f"article_{aid}_"); exec_sql("INSERT INTO article_fiches(article_id,nom_fichier,chemin,type_mime,date_ajout) VALUES(?,?,?,?,?)",(aid,original,chemin,up.type,datetime.now().isoformat())); st.rerun()
            fiches=qdf("SELECT * FROM article_fiches WHERE article_id=? ORDER BY id DESC",(aid,))
            for f in fiches.itertuples():
                attachment_download_and_preview(f.chemin,f.nom_fichier,f"article_doc_{f.id}")
                if st.button("Supprimer",key=f"article_doc_del_{f.id}"): delete_stored_file(f.chemin); exec_sql("DELETE FROM article_fiches WHERE id=?",(f.id,)); st.rerun()

        else: st.info("Aucun produit ne correspond aux filtres.")

    elif section=="Catalogue enrichi":
        catalog=products_shown
        if not catalog.empty:
            labels={int(r.id):f"{r.generique} · {r.article} · {r.reference_article}" for r in catalog.itertuples()}
            nav.product_table(catalog,"extra_products","extra_aid")
            aid=filters.select_value("Article à enrichir",labels,"extra_aid",formatter=labels.get)
            st.subheader(labels[aid])
            row=qdf('SELECT * FROM articles WHERE id=?',(aid,)).iloc[0]
            st.caption("Catégorie héritée du générique : "+category_paths().get(row.categorie_id,"Non classé")+". Modifiez-la dans Articles génériques.")
            with st.form(f"classification_{aid}"):
                fav=st.checkbox("Favori",value=bool(row.favori)); tags=st.text_input("Mots-clés",value=norm(row.mots_cles))
                if st.form_submit_button("Enregistrer la classification"):
                    exec_sql("UPDATE articles SET favori=?,mots_cles=? WHERE id=?",(int(fav),tags,aid)); st.rerun()
            stock_article_panel(aid,f"extra{aid}")
            st.subheader("Photos")
            up=st.file_uploader("Photo",type=['png','jpg','jpeg','webp'],key=f"photo_{aid}")
            if st.button("Ajouter la photo",disabled=up is None):
                folder=ATTACHMENTS_DIR/'photos_articles'; folder.mkdir(exist_ok=True)
                chemin,_=save_uploaded_file(up,folder,f'{aid}_'); exec_sql('INSERT INTO article_photos(article_id,chemin) VALUES(?,?)',(aid,chemin)); st.rerun()
            for r in qdf('SELECT * FROM article_photos WHERE article_id=? ORDER BY principal DESC,id',(aid,)).itertuples():
                if FILESTORE.exists(r.chemin): st.image(FILESTORE.get(r.chemin),width=180)
                a,b=st.columns(2)
                if a.button('Définir principale',key=f'primary{r.id}'):
                    with db() as con: con.execute('UPDATE article_photos SET principal=(id=?) WHERE article_id=?',(r.id,aid))
                    st.rerun()
                if b.button('Supprimer photo',key=f'delphoto{r.id}'):
                    exec_sql('DELETE FROM article_photos WHERE id=?',(r.id,)); delete_stored_file(r.chemin); st.rerun()
            st.subheader('Liens externes')
            with st.form(f'link_{aid}'):
                title=st.text_input('Titre du lien'); url=st.text_input('Adresse web')
                if st.form_submit_button('Ajouter le lien'):
                    if url.startswith(('https://','http://')): exec_sql('INSERT INTO article_liens(article_id,titre,url) VALUES(?,?,?)',(aid,title,url)); st.rerun()
                    else: st.error('Adresse HTTP ou HTTPS requise.')
            for r in qdf('SELECT * FROM article_liens WHERE article_id=?',(aid,)).itertuples():
                st.link_button(r.titre or r.url,r.url)
                if st.button('Supprimer lien',key=f'dellink{r.id}'): exec_sql('DELETE FROM article_liens WHERE id=?',(r.id,)); st.rerun()
            st.subheader('Caractéristiques techniques')
            path=category_paths().get(row.categorie_id,'')
            fields=cv11.fields(path)
            if fields:
                existing=dict(qdf('SELECT nom,valeur FROM article_caracteristiques WHERE article_id=?',(aid,)).itertuples(index=False,name=None))
                with st.form(f'template_{aid}'):
                    values={f:st.text_input(f,value=existing.get(f,'') or '') for f in fields}
                    if st.form_submit_button('Enregistrer les caractéristiques du modèle'):
                        with db() as con:
                            con.executemany('INSERT OR REPLACE INTO article_caracteristiques VALUES(?,?,?)',[(aid,f,v) for f,v in values.items()])
                        st.rerun()
            st.caption('Référence interne : '+norm(row.reference_interne))

            with st.form(f'carac{aid}'):
                name=st.text_input('Caractéristique'); value=st.text_input('Valeur')
                if st.form_submit_button('Enregistrer') and name.strip(): exec_sql('INSERT OR REPLACE INTO article_caracteristiques VALUES(?,?,?)',(aid,name.strip(),value)); st.rerun()
            st.dataframe(qdf('SELECT nom,valeur FROM article_caracteristiques WHERE article_id=?',(aid,)),hide_index=True)
            st.subheader('Articles équivalents')
            equivalent_labels={int(r.id):f'{r.article} · {r.reference_interne}' for r in qdf('SELECT id,article,reference_interne FROM articles ORDER BY article,id').itertuples()}
            options=[i for i in equivalent_labels if i!=aid]; existing=qdf('SELECT equivalent_id FROM article_equivalents WHERE article_id=?',(aid,)).equivalent_id.tolist()
            eq=st.multiselect('Équivalents',options,default=[i for i in existing if i in options],format_func=equivalent_labels.get,key=f'eq{aid}')
            if st.button('Enregistrer les équivalents'):
                with db() as con:
                    con.execute('DELETE FROM article_equivalents WHERE article_id=?',(aid,)); con.executemany('INSERT INTO article_equivalents VALUES(?,?)',[(aid,i) for i in eq])
                st.rerun()
            st.subheader('Historique des tarifs')
            st.dataframe(qdf('SELECT fournisseur,prix,date_modification FROM tarifs_historique WHERE article_id IN (SELECT id FROM v15_produits_lies WHERE produit_id=(SELECT produit_id FROM v15_produits_lies WHERE id=?)) ORDER BY id DESC',(aid,)),hide_index=True)
            st.subheader('Liens fournisseurs')
            for r in qdf('SELECT * FROM v15_offres WHERE produit_id=(SELECT produit_id FROM v15_produits_lies WHERE id=?)',(aid,)).itertuples():
                with st.form(f'offerurl{r.id}'):
                    u=st.text_input(f'Lien {r.fournisseur}',value=norm(r.url))
                    if st.form_submit_button('Enregistrer le lien'):
                        if not u or u.startswith(('http://','https://')): exec_sql('UPDATE article_fournisseurs SET url=? WHERE id=?',(u,r.id)); st.rerun()
                        else: st.error('Adresse HTTP ou HTTPS requise.')

        else: st.info("Aucun produit ne correspond aux filtres.")

elif page == "Catégories d’articles":
    st.header('Arborescence du catalogue')
    paths=category_paths()
    tree_table=pd.DataFrame([{'ID':i,'Chemin':v} for i,v in sorted(paths.items(),key=lambda x:x[1])],columns=["ID","Chemin"])
    nav.selectable(tree_table,key="categories",ids=tree_table.ID.tolist(),target="category_edit_pick")
    st.download_button('Exporter l’arborescence CSV',cv11.export_paths(paths),'categories.csv','text/csv')
    upload=st.file_uploader('Importer une arborescence CSV (colonne Chemin, séparateur ;)',type=['csv'],key='tree_import')
    if upload is not None and st.button('Importer les branches'):
        try:
            import csv, io
            rows=list(csv.DictReader(io.StringIO(upload.getvalue().decode('utf-8-sig')),delimiter=';'))
            if not rows or 'Chemin' not in rows[0]: raise ValueError('Colonne Chemin requise')
            with db() as con:
                for r in rows:
                    parts=[v.strip() for v in r['Chemin'].split('/') if v.strip()]
                    if parts: cv11.ensure(con,parts)
            st.rerun()
        except Exception as e: st.error(str(e))
    with st.expander('Préclassement et classement en masse'):
        arts=qdf('SELECT g.id,g.nom article,g.corps_metier famille,g.categorie_id FROM article_generiques g ORDER BY g.nom')
        labels={int(r.id):f'#{r.id} — {r.article}' for r in arts.itertuples()}
        proposed=[]
        for r in arts.itertuples():
            target=cv11.suggest(f'{r.article} {r.famille}',paths)
            if target is not None and target!=r.categorie_id:
                proposed.append({'ID':int(r.id),'Article':r.article,'Actuel':paths.get(r.categorie_id,''),'Proposition':paths[target],'Cible':target,'Valider':False})
        if proposed:
            reviewed=st.data_editor(pd.DataFrame(proposed),disabled=['ID','Article','Actuel','Proposition','Cible'],hide_index=True,key='review11')
            if st.button('Appliquer les propositions cochées'):
                with db() as con:
                    for r in reviewed.itertuples():
                        if r.Valider:
                            con.execute('UPDATE article_generiques SET categorie_id=? WHERE id=?',(int(r.Cible),int(r.ID))); v15.sync_generic(con,int(r.ID))
                st.rerun()
        else: st.info('Aucune proposition certaine selon les mots-clés.')
        selected=st.multiselect('Articles génériques à reclasser',list(labels),format_func=labels.get)
        target=category_select('Nouvelle catégorie','bulk11')
        if st.button('Reclasser la sélection',disabled=not selected or target is None):
            with db() as con:
                for i in selected:
                    con.execute('UPDATE article_generiques SET categorie_id=? WHERE id=?',(target,i)); v15.sync_generic(con,i)
            st.rerun()
    with st.form('category_add'):
        name=st.text_input('Nom de la catégorie'); parent=category_select('Catégorie parente','cat_parent')
        if st.form_submit_button('Ajouter') and name.strip(): exec_sql('INSERT INTO article_categories(nom,parent_id) VALUES(?,?)',(name.strip(),parent)); st.rerun()
    if paths:
        cid=nav.choose('Catégorie à modifier',paths,'category_edit_pick',formatter=paths.get)
        row=qdf('SELECT * FROM article_categories WHERE id=?',(cid,)).iloc[0]
        with st.form(f'cat_edit{cid}'):
            name=st.text_input('Nom',value=row.nom); parent=category_select('Déplacer vers',f'cat_move{cid}',None if pd.isna(row.parent_id) else int(row.parent_id),descendants(cid))
            if st.form_submit_button('Enregistrer') and name.strip():
                with db() as con:
                    con.execute('UPDATE article_categories SET nom=?,parent_id=? WHERE id=?',(name.strip(),parent,cid))
                    for (gid,) in con.execute('SELECT id FROM article_generiques WHERE categorie_id=?',(cid,)).fetchall(): v15.sync_generic(con,gid)
                st.rerun()
        if st.button('Dupliquer la branche (sans articles)'):
            with db() as con:
                def clone(old,parent,root=False):
                    name=con.execute('SELECT nom FROM article_categories WHERE id=?',(old,)).fetchone()[0]
                    children=con.execute('SELECT id FROM article_categories WHERE parent_id=?',(old,)).fetchall()
                    new=con.execute('INSERT INTO article_categories(nom,parent_id) VALUES(?,?)',(name+(' (copie)' if root else ''),parent)).lastrowid
                    for child in children: clone(child[0],new)
                clone(cid,None if pd.isna(row.parent_id) else int(row.parent_id),True)
            st.rerun()
        destination=category_select('Fusionner vers (articles et enfants)',f'merge11{cid}',exclude=descendants(cid))
        if st.button('Fusionner la catégorie',disabled=destination is None):
            with db() as con:
                ids=[r[0] for r in con.execute('SELECT id FROM article_generiques WHERE categorie_id=?',(cid,))]
                con.execute('UPDATE article_generiques SET categorie_id=? WHERE categorie_id=?',(destination,cid))
                for gid in ids: v15.sync_generic(con,gid)
                con.execute('UPDATE article_categories SET parent_id=? WHERE parent_id=?',(destination,cid))
                con.execute('DELETE FROM article_categories WHERE id=?',(cid,))
            st.rerun()
        used=not qdf('SELECT id FROM article_generiques WHERE categorie_id=?',(cid,)).empty or len(descendants(cid))>1
        if used: st.info('Déplacez les articles et sous-catégories avant suppression.')
        if st.button('Supprimer la catégorie',disabled=used): exec_sql('DELETE FROM article_categories WHERE id=?',(cid,)); st.rerun()

elif page == "Référentiels":
    st.header("Référentiels")
    ref_section=st.radio("Référentiels",["Unités","Marques","Fournisseurs","Modèles techniques"],horizontal=True,key="referential_section",label_visibility="collapsed")
    for section,table,label in [("Unités","ref_unites","Unité"),("Marques","ref_marques","Marque")]:
        if ref_section==section:
            entries=qdf(f"SELECT nom FROM {table} ORDER BY nom")
            nav.selectable(entries,key=table,ids=entries.nom.tolist(),target=table+"_old")
            with st.form(f"{table}_new",clear_on_submit=True):
                name=st.text_input(f"{label} à ajouter")
                if st.form_submit_button("Ajouter"):
                    if name.strip():
                        exec_sql(f"INSERT OR IGNORE INTO {table} VALUES(?)",(name.strip(),)); st.rerun()
                    else: st.error("Nom obligatoire.")
            if not entries.empty:
                old=nav.choose("Valeur à retirer",entries.nom.tolist(),table+"_old")
                field="unite" if table=="ref_unites" else "marque"
                tables=["articles","stock_articles","ouvrages","lignes","ouvrage_composants"] if field=="unite" else ["articles","stock_articles"]
                used=any(not qdf(f"SELECT 1 FROM {t} WHERE {field}=? COLLATE NOCASE LIMIT 1",(old,)).empty for t in tables)
                if used: st.caption("Valeur utilisée : conservation obligatoire.")
                if st.button("Retirer",disabled=used or (table=="ref_unites" and old=="U"),key=table+"_del"):
                    exec_sql(f"DELETE FROM {table} WHERE nom=?",(old,)); st.rerun()
    if ref_section=="Fournisseurs":
        suppliers=qdf("SELECT * FROM fournisseurs ORDER BY nom")
        nav.selectable(suppliers,key="suppliers",target="supplier_edit_pick")
        with st.form("supplier_admin_add",clear_on_submit=True):
            name=st.text_input("Nouveau fournisseur")
            if st.form_submit_button("Ajouter") and name.strip():
                with db() as con: refs.register_supplier(con,name)
                st.rerun()
        if not suppliers.empty:
            labels={int(r.id):r.nom for r in suppliers.itertuples()}
            sid=nav.choose("Fournisseur à modifier",labels,"supplier_edit_pick",formatter=labels.get)
            r=suppliers.loc[suppliers.id==sid].iloc[0]
            with st.form(f"supplier_admin_edit_{sid}"):
                email=st.text_input("E-mail",norm(r.email)); tel=st.text_input("Téléphone",norm(r.telephone)); adr=st.text_area("Adresse",norm(r.adresse)); actif=st.checkbox("Actif",bool(r.actif))
                if st.form_submit_button("Enregistrer"):
                    exec_sql("UPDATE fournisseurs SET email=?,telephone=?,adresse=?,actif=? WHERE id=?",(email,tel,adr,int(actif),sid)); st.rerun()
            st.caption("Le nom est conservé dans les anciennes offres et écritures ; la désactivation masque le fournisseur dans les nouvelles sélections.")
    if ref_section=="Modèles techniques":
        cid=category_select("Catégorie des caractéristiques","ref_feature_cat")
        if cid is not None:
            st.caption("Les champs définis sur cette catégorie sont proposés à ses descendants.")
            with st.form(f"ref_feature_add_{cid}"):
                name=st.text_input("Nom du champ")
                if st.form_submit_button("Ajouter le champ") and name.strip():
                    exec_sql("INSERT OR IGNORE INTO ref_modeles_techniques VALUES(?,?)",(cid,name.strip())); st.rerun()
            names=qdf("SELECT nom FROM ref_modeles_techniques WHERE categorie_id=?",(cid,)).nom.tolist()
            for name in names:
                col1,col2=st.columns([3,1]); col1.write(name)
                if col2.button("Retirer",key=f"feature_del_{cid}_{name}"):
                    exec_sql("DELETE FROM ref_modeles_techniques WHERE categorie_id=? AND nom=?",(cid,name)); st.rerun()

elif page == "Emplacements":
    st.header("Emplacements de stockage")
    with db() as con: paths=refs.location_paths(con)
    items=get_stock_items()
    st.metric("Emplacements enregistrés",len(paths))
    locs=qdf("SELECT * FROM ref_emplacements")
    if paths:
        view=locs.copy(); view["Chemin"]=view.id.map(paths)
        view=view.sort_values("Chemin")
        nav.selectable(view[["code","Chemin","description"]],key="locations",ids=view.id.tolist(),target="location_admin_select")
    label=lambda i:"— Racine —" if i is None else paths[i]
    with st.form("location_admin_create",clear_on_submit=True):
        name=st.text_input("Nom *"); parent=st.selectbox("Parent",[None]+list(paths),format_func=label)
        code=st.text_input("Code"); desc=st.text_area("Description")
        if st.form_submit_button("Créer l’emplacement"):
            try:
                with db() as con: refs.save_location(con,name,parent,code,desc)
                st.rerun()
            except (ValueError,sqlite3.Error) as e: st.error(str(e))
    if paths:
        cid=nav.choose("Consulter / modifier",paths,"location_admin_select",formatter=paths.get)
        row=locs.loc[locs.id==cid].iloc[0]
        path=paths[cid]
        subset=items[items.emplacement.fillna('').map(lambda x:refs.folded(x)==refs.folded(path) or refs.folded(x).startswith(refs.folded(path)+' / '))]
        st.metric("Valeur du contenu HT",money(subset.valeur_stock.sum()))
        types=subset.set_index("id").type_stock.to_dict()
        nav.selectable(subset[["type_stock","designation","emplacement","stock_actuel","unite","valeur_stock"]],key=f"location_contents_{cid}",ids=subset.id.tolist(),on_pick=lambda item: nav.open_stock_item(item,types[item]))
        with db() as con: excluded=refs.location_descendants(con,cid)
        options=[None]+[i for i in paths if i not in excluded]
        with st.form(f"location_admin_edit_{cid}"):
            name=st.text_input("Nom",norm(row.nom)); current=None if pd.isna(row.parent_id) else int(row.parent_id)
            parent=st.selectbox("Parent",options,index=options.index(current) if current in options else 0,format_func=label)
            code=st.text_input("Code",norm(row.code)); desc=st.text_area("Description",norm(row.description))
            if st.form_submit_button("Enregistrer / déplacer"):
                try:
                    with db() as con: refs.save_location(con,name,parent,code,desc,cid)
                    st.rerun()
                except (ValueError,sqlite3.Error) as e: st.error(str(e))
        used=not qdf("SELECT id FROM stock_articles WHERE trim(emplacement)=? COLLATE NOCASE",(path,)).empty or not qdf("SELECT id FROM stock_inventaires WHERE trim(emplacement)=? COLLATE NOCASE",(path,)).empty or len(excluded)>1
        if st.button("Supprimer l’emplacement vide",disabled=used,key=f"location_del_{cid}"):
            exec_sql("DELETE FROM ref_emplacements WHERE id=?",(cid,)); st.rerun()
        if used: st.caption("Suppression bloquée : emplacement utilisé ou comportant des sous-emplacements.")

elif page == "Ouvrages":
    st.header("Gestion des ouvrages")
    st.caption("Un ouvrage regroupe plusieurs articles et consommations unitaires. Exemple : 1 ml de semelle filante avec béton, acier, coffrage et main-d’œuvre.")
    corps_names = get_corps_metiers()["nom"].tolist()
    tab_list, tab_add, tab_dup = st.tabs(["Liste et gestion", "Ajouter", "Dupliquer"])
    tab_edit = tab_list
    tab_components = tab_list

    with tab_list:
        d = qdf("""SELECT o.id,o.code,o.nom,o.corps_metier,o.unite,o.description,o.actif,
            COUNT(c.id) composants, COALESCE(SUM(c.quantite_unitaire*c.prix_unitaire*c.coefficient),0) prix_unitaire_calcule
            FROM ouvrages o LEFT JOIN ouvrage_composants c ON c.ouvrage_id=o.id
            GROUP BY o.id ORDER BY o.corps_metier,o.nom""")
        nav.selectable(d,key="ouvrages",target="ouv_pick",on_pick=lambda oid: nav.set_selection(oid,"ouv_dup"),
            column_config={"actif": st.column_config.CheckboxColumn("Actif"), "prix_unitaire_calcule": st.column_config.NumberColumn("Prix ouvrage HT", format="%.2f €")})

    with tab_add:
        with st.form("ouvrage_add", clear_on_submit=True):
            c1,c2,c3,c4=st.columns(4)
            code=c1.text_input("Code")
            nom=c2.text_input("Nom de l’ouvrage *")
            corps=c3.selectbox("Corps de métier", corps_names)
            unite=c4.selectbox("Unité de l’ouvrage", UNITES)
            desc=st.text_area("Description")
            if st.form_submit_button("Ajouter l’ouvrage", type="primary"):
                if not nom.strip(): st.error("Le nom est obligatoire.")
                else:
                    exec_sql("INSERT INTO ouvrages(code,nom,corps_metier,unite,description,actif) VALUES(?,?,?,?,?,1)",(code.strip(),nom.strip(),corps,unite,desc.strip()))
                    st.success("Ouvrage ajouté. Ajoutez maintenant ses composants dans l’onglet Composition.")
                    st.rerun()

    ouvrages=qdf("SELECT * FROM ouvrages ORDER BY corps_metier,nom")
    labels={int(r.id):f"{r.nom} | {r.corps_metier} (#{r.id})" for r in ouvrages.itertuples()}
    with tab_edit:
        if not labels: st.info("Aucun ouvrage.")
        else:
            oid=nav.choose("Ouvrage à consulter / modifier",labels,"ouv_pick",formatter=labels.get)
            row=ouvrages[ouvrages.id==oid].iloc[0]
            st.subheader(row.nom)
            with st.form(f"ouvrage_edit_{oid}"):
                c1,c2,c3,c4=st.columns(4)
                code=c1.text_input("Code",value=row.code or "")
                nom=c2.text_input("Nom *",value=row.nom)
                corps=c3.selectbox("Corps de métier",corps_names,index=corps_names.index(row.corps_metier) if row.corps_metier in corps_names else 0)
                unite=c4.selectbox("Unité",UNITES,index=UNITES.index(row.unite) if row.unite in UNITES else 0)
                desc=st.text_area("Description",value=row.description or "")
                actif=st.checkbox("Actif",value=bool(row.actif))
                if st.form_submit_button("Enregistrer",type="primary"):
                    exec_sql("UPDATE ouvrages SET code=?,nom=?,corps_metier=?,unite=?,description=?,actif=? WHERE id=?",(code.strip(),nom.strip(),corps,unite,desc.strip(),int(actif),oid))
                    st.success("Ouvrage modifié."); st.rerun()
            if st.checkbox("Je confirme la suppression définitive",key=f"del_ouv_confirm_{oid}") and st.button("Supprimer l’ouvrage"):
                exec_sql("DELETE FROM ouvrages WHERE id=?",(oid,)); st.success("Ouvrage supprimé."); st.rerun()

    with tab_components:
        if not labels: st.info("Créez d’abord un ouvrage.")
        else:
            oid=st.session_state["ouv_pick"]
            st.subheader("Composition — "+labels[oid])
            comps=qdf("""SELECT c.id,c.article_id,c.libelle,c.quantite_unitaire,c.unite,c.prix_unitaire,c.coefficient,c.ordre,
                c.quantite_unitaire*c.prix_unitaire*c.coefficient total_ht
                FROM ouvrage_composants c WHERE c.ouvrage_id=? ORDER BY c.ordre,c.id""",(oid,))
            nav.selectable(comps,key=f"components_{oid}",target=f"comp_del_{oid}",column_config={"prix_unitaire":st.column_config.NumberColumn("PU HT",format="%.2f €"),"total_ht":st.column_config.NumberColumn("Total unitaire HT",format="%.2f €")})
            arts=article_catalog().rename(columns={"fournisseur_moins_cher":"fournisseur","reference_fournisseur":"reference"})
            arts=filter_categories(arts,"ouvrage_cat")
            art_labels={0:"— Composant libre —",**{int(r.id):f"{r.article} · {r.reference_article} | {r.fournisseur or '-'} | {catalogue_price(r)} / {r.unite}" for r in arts.itertuples()}}
            with st.expander("Choisir un article dans le tableau"):
                nav.selectable(arts[["article","reference_article","unite","prix_unitaire"]],key=f"ouvrage_article_{oid}",ids=arts.id.tolist(),target=f"ouv_art_{oid}")
            aid=nav.choose("Article",art_labels,f"ouv_art_{oid}",formatter=art_labels.get)
            sel=None if aid==0 else arts.loc[arts.id==aid].iloc[0]
            article_media(None if sel is None else sel.id,"ouvrage_media")
            with st.form(f"component_add_{oid}_{None if sel is None else int(sel.id)}"):
                c1,c2,c3,c4=st.columns(4)
                lib=c1.text_input("Libellé *",value="" if sel is None else str(sel.article))
                qty=c2.number_input("Consommation par unité d’ouvrage",min_value=0.0,value=1.0,step=0.01)
                unit=c3.text_input("Unité",value="U" if sel is None else str(sel.unite or "U"))
                pu=c4.number_input("Prix unitaire HT",min_value=0.0,value=0.0 if sel is None else float(sel.prix_unitaire or 0),step=0.01)
                coef=c1.number_input("Coefficient",min_value=0.0,value=1.0,step=0.05)
                ordre=c2.number_input("Ordre",min_value=0,value=len(comps)+1,step=1)
                zero_ok=st.checkbox("Confirmer un prix nul",key=f"comp_zero_{oid}") if sel is not None else False
                if st.form_submit_button("Ajouter le composant",type="primary"):
                    if not lib.strip(): st.error("Le libellé est obligatoire.")
                    elif sel is not None and pu<=0 and not zero_ok: st.error("Renseignez le prix HT ou confirmez un prix nul.")
                    else:
                        exec_sql("INSERT INTO ouvrage_composants(ouvrage_id,article_id,libelle,quantite_unitaire,unite,prix_unitaire,coefficient,ordre) VALUES(?,?,?,?,?,?,?,?)",(oid,None if sel is None else int(sel.id),lib.strip(),qty,unit.strip(),pu,coef,int(ordre)))
                        st.success("Composant ajouté."); st.rerun()
            if not comps.empty:
                comp_labels={int(r.id):f"#{r.id} - {r.libelle}" for r in comps.itertuples()}
                cl=nav.choose("Composant à gérer",comp_labels,f"comp_del_{oid}",formatter=comp_labels.get)
                comp=comps.loc[comps.id==cl].iloc[0]
                with st.form(f"component_edit_{cl}"):
                    col1,col2,col3,col4=st.columns(4)
                    lib=col1.text_input("Libellé",value=comp.libelle)
                    qty=col2.number_input("Consommation",min_value=0.,value=float(comp.quantite_unitaire))
                    price=col3.number_input("Prix HT",min_value=0.,value=float(comp.prix_unitaire))
                    coeff=col4.number_input("Coefficient",min_value=0.,value=float(comp.coefficient))
                    if st.form_submit_button("Modifier le composant"):
                        if lib.strip():
                            exec_sql("UPDATE ouvrage_composants SET libelle=?,quantite_unitaire=?,prix_unitaire=?,coefficient=? WHERE id=? AND ouvrage_id=?",(lib.strip(),qty,price,coeff,cl,oid)); st.rerun()
                        else: st.error("Le libellé est obligatoire.")
                if st.button("Supprimer ce composant",key=f"comp_remove_{cl}"):
                    exec_sql("DELETE FROM ouvrage_composants WHERE id=? AND ouvrage_id=?",(cl,oid)); st.success("Composant supprimé."); st.rerun()

    with tab_dup:
        if not labels: st.info("Aucun ouvrage à dupliquer.")
        else:
            oid=nav.choose("Ouvrage source",labels,"ouv_dup",formatter=labels.get)
            source=ouvrages[ouvrages.id==oid].iloc[0]
            with st.form(f"ouvrage_dup_{oid}"):
                new_name=st.text_input("Nom du nouvel ouvrage",value=f"Copie de {source.nom}")
                new_code=st.text_input("Nouveau code",value=f"{source.code or ''}-COPIE".strip("-"))
                if st.form_submit_button("Dupliquer avec ses composants",type="primary"):
                    con=db()
                    cur=con.execute("INSERT INTO ouvrages(code,nom,corps_metier,unite,description,actif) VALUES(?,?,?,?,?,1)",(new_code.strip(),new_name.strip(),source.corps_metier,source.unite,source.description))
                    newid=cur.lastrowid
                    con.execute("""INSERT INTO ouvrage_composants(ouvrage_id,article_id,libelle,quantite_unitaire,unite,prix_unitaire,coefficient,ordre)
                        SELECT ?,article_id,libelle,quantite_unitaire,unite,prix_unitaire,coefficient,ordre FROM ouvrage_composants WHERE ouvrage_id=?""",(newid,oid))
                    con.commit(); con.close(); st.success("Ouvrage et composants dupliqués."); st.rerun()

elif page == "Corps de métier":
    st.header("Paramétrage des corps de métier")
    st.caption("Les corps de métier alimentent les listes proposées dans les articles et les chiffrages.")
    tab_list, tab_add = st.tabs(["Liste et gestion", "Ajouter"])
    tab_edit = tab_list

    with tab_list:
        d = get_corps_metiers(active_only=False)
        nav.selectable(d,key="trades",target="trade_edit_select",column_config={"actif": st.column_config.CheckboxColumn("Actif")})

    with tab_add:
        with st.form("trade_add", clear_on_submit=True):
            nom = st.text_input("Nom du corps de métier *")
            ordre = st.number_input("Ordre d’affichage", min_value=0, value=int(qdf("SELECT COALESCE(MAX(ordre),0)+1 n FROM corps_metiers").iloc[0,0]), step=1)
            if st.form_submit_button("Ajouter", type="primary"):
                if not nom.strip():
                    st.error("Le nom est obligatoire.")
                else:
                    try:
                        exec_sql("INSERT INTO corps_metiers(nom,ordre,actif) VALUES(?,?,1)", (nom.strip(), int(ordre)))
                        st.success("Corps de métier ajouté.")
                        st.rerun()
                    except sqlite3.IntegrityError:
                        st.error("Ce corps de métier existe déjà.")

    with tab_edit:
        d = get_corps_metiers(active_only=False)
        if d.empty:
            st.info("Aucun corps de métier.")
        else:
            labels = {int(r.id):f"{r.nom} (#{r.id})" for r in d.itertuples()}
            cid = nav.choose("Corps de métier",labels,"trade_edit_select",formatter=labels.get)
            row = d[d["id"] == cid].iloc[0]
            with st.form(f"trade_edit_{cid}"):
                nom = st.text_input("Nom *", value=row["nom"])
                ordre = st.number_input("Ordre d’affichage", min_value=0, value=int(row["ordre"] or 0), step=1)
                actif = st.checkbox("Actif", value=bool(row["actif"]))
                if st.form_submit_button("Enregistrer", type="primary"):
                    if not nom.strip():
                        st.error("Le nom est obligatoire.")
                    else:
                        old_name = row["nom"]
                        try:
                            con = db()
                            con.execute("UPDATE corps_metiers SET nom=?,ordre=?,actif=? WHERE id=?", (nom.strip(), int(ordre), int(actif), cid))
                            if nom.strip() != old_name:
                                for table in ("articles","article_generiques","lignes","ouvrages","depenses_reelles","devis_externes","ged_documents"):
                                    con.execute(f"UPDATE {table} SET corps_metier=? WHERE corps_metier=?", (nom.strip(), old_name))
                            con.commit()
                            con.close()
                            st.success("Corps de métier modifié dans les paramètres, les articles et les chiffrages.")
                            st.rerun()
                        except sqlite3.IntegrityError:
                            st.error("Ce nom est déjà utilisé.")
            uses_articles = sum(int(qdf(f"SELECT COUNT(*) n FROM {table} WHERE corps_metier=?", (row["nom"],)).iloc[0,0]) for table in ("articles","article_generiques","ouvrages","depenses_reelles","devis_externes","ged_documents"))
            uses_lines = int(qdf("SELECT COUNT(*) n FROM lignes WHERE corps_metier=?", (row["nom"],)).iloc[0,0])
            if uses_articles or uses_lines:
                st.warning(f"Suppression impossible : {uses_articles} article(s) et {uses_lines} ligne(s) de chiffrage utilisent ce corps de métier. Vous pouvez le désactiver ou le renommer.")
            else:
                confirm = st.checkbox("Je confirme la suppression définitive", key=f"confirm_trade_delete_{cid}")
                if st.button("Supprimer le corps de métier", disabled=not confirm):
                    exec_sql("DELETE FROM corps_metiers WHERE id=?", (cid,))
                    st.success("Corps de métier supprimé.")
                    st.rerun()

elif page == "Chiffrage":
    st.header("Chiffrage d’un projet")
    options = project_options()
    if not options:
        st.warning("Créez d’abord un projet.")
        st.stop()

    if hasattr(st, "dialog"):
        @st.dialog("Créer un nouvel article",width="large")
        def quick_article_dialog(default_corps):
            result=artui.article_form(db,qdf,category_paths(),get_corps_metiers()["nom"].tolist(),"chiffrage_add",default_corps=default_corps,quick=True)
            if result is not None:
                st.session_state["new_article_id"]=result
                st.session_state["stock_notice"]="Article créé et sélectionné dans le chiffrage."
                st.rerun()
    pending=st.session_state.get("new_article_id")
    if pending is not None:
        created=qdf("SELECT corps_metier FROM articles WHERE id=?",(pending,))
        if not created.empty:
            st.session_state["chiffrage_corps"]=created.iloc[0,0]
            filters.clear_prefix("chif_cat_")

    choice = active_project_label(options)
    pid = options[choice]
    corps_names = get_corps_metiers()["nom"].tolist()
    if not corps_names:
        st.warning("Aucun corps de métier actif.")
        st.stop()

    if st.session_state.get("chiffrage_corps") not in corps_names:
        st.session_state["chiffrage_corps"] = corps_names[0]
    selected_corps = st.selectbox(
        "Corps de métier à afficher",
        corps_names,
        key="chiffrage_corps",
    )

    trade_lines = qdf(
        """SELECT id,corps_metier,COALESCE(NULLIF(TRIM(zone),''),'Sans pièce') AS zone,
        article_id,libelle,fournisseur,reference,quantite,unite,prix_unitaire,coefficient,
        quantite*prix_unitaire*coefficient AS total_ht,commentaire,ouvrage_id,groupe_ouvrage,
        ouvrage_quantite,ouvrage_coeff_global
        FROM lignes WHERE projet_id=? AND corps_metier=?
        ORDER BY zone,COALESCE(groupe_ouvrage,''),id""",
        (pid, selected_corps),
    )

    total_trade = float(trade_lines["total_ht"].sum()) if not trade_lines.empty else 0.0
    c1, c2, c3 = st.columns(3)
    c1.metric("Corps de métier", selected_corps)
    c2.metric("Nombre de lignes", len(trade_lines))
    c3.metric("Sous-total HT", money(total_trade))

    st.subheader("Chiffrage par pièce")
    if trade_lines.empty:
        st.info("Aucune ligne pour ce corps de métier.")
    else:
        for zone_name, zone_df in trade_lines.groupby("zone", sort=False):
            subtotal = float(zone_df["total_ht"].sum())
            with st.expander(f"📍 {zone_name} — Sous-total : {money(subtotal)}", expanded=True):
                display = zone_df[["id","libelle","fournisseur","reference","quantite","unite","prix_unitaire","coefficient","total_ht","groupe_ouvrage"]].copy()
                display["type"] = display["groupe_ouvrage"].apply(lambda x: "Ouvrage" if pd.notna(x) and str(x).strip() else "Article")
                display = display[["id","type","libelle","fournisseur","reference","quantite","unite","prix_unitaire","coefficient","total_ht"]]
                nav.selectable(
                    display, key=f"estimate_{pid}_{selected_corps}_{zone_name}", target="manage_line",
                    extra={"manage_type":"Ligne d’article / composant"},
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "id": st.column_config.NumberColumn("N°", format="%d"),
                        "prix_unitaire": st.column_config.NumberColumn("PU HT", format="%.2f €"),
                        "total_ht": st.column_config.NumberColumn("Total HT", format="%.2f €"),
                    },
                )
                group_rows=zone_df[zone_df.groupe_ouvrage.notna() & zone_df.groupe_ouvrage.astype(str).str.strip().ne("")]
                if not group_rows.empty:
                    gs=group_rows.groupby("groupe_ouvrage",as_index=False).agg(libelle=("libelle","first"),quantite=("ouvrage_quantite","first"),total_ht=("total_ht","sum"))
                    gs["libelle"]=gs.libelle.str.split(" — ").str[0]
                    st.markdown("**Ouvrages complets de cette pièce**")
                    nav.selectable(gs[["libelle","quantite","total_ht"]],ids=gs.groupe_ouvrage.tolist(),key=f"estimate_groups_{pid}_{zone_name}",target="manage_ouvrage",extra={"manage_type":"Ouvrage complet"},column_config={"total_ht":st.column_config.NumberColumn("Total HT",format="%.2f €")})
                st.markdown(f"**Sous-total {zone_name} : {money(subtotal)} HT**")

                article_ids = [int(x) for x in zone_df["article_id"].dropna().unique().tolist()]
                if article_ids:
                    marks = ",".join("?" for _ in article_ids)
                    fiches_zone = qdf(
                        f"""SELECT af.id,af.article_id,af.nom_fichier,af.chemin,a.article
                        FROM article_fiches af JOIN articles a ON a.id=af.article_id
                        WHERE af.article_id IN (SELECT id FROM v15_produits_lies WHERE produit_id IN (SELECT produit_id FROM v15_produits_lies WHERE id IN ({marks}))) ORDER BY a.article,af.id""",
                        article_ids,
                    )
                    if not fiches_zone.empty:
                        with st.expander("📄 Fiches techniques des articles de cette pièce"):
                            for fiche in fiches_zone.itertuples():
                                st.markdown(f"**{fiche.article}** — {fiche.nom_fichier}")
                                attachment_download_and_preview(fiche.chemin, fiche.nom_fichier, f"zone_{zone_name}_{fiche.id}")
                                st.divider()

                devis_zone = qdf(
                    "SELECT id,objet,fournisseur,reference,montant_ht FROM devis_externes WHERE projet_id=? AND corps_metier=? AND COALESCE(NULLIF(TRIM(zone),''),'Sans pièce')=? ORDER BY id DESC",
                    (pid, selected_corps, zone_name),
                )
                if not devis_zone.empty:
                    with st.expander("📎 Devis externes de cette pièce"):
                        for devis in devis_zone.itertuples():
                            st.markdown(f"**{devis.objet}** — {devis.fournisseur or '-'} — {money(devis.montant_ht)}")
                            pieces_zone = qdf("SELECT * FROM devis_pieces WHERE devis_id=? ORDER BY id", (devis.id,))
                            if pieces_zone.empty:
                                st.caption("Aucune pièce jointe.")
                            for pc in pieces_zone.itertuples():
                                attachment_download_and_preview(pc.chemin, pc.nom_fichier, f"zone_devis_{pc.id}")
                            st.divider()

    st.divider()
    tab_actions = st.container(border=True)
    tab_article, tab_ouvrage, tab_devis = st.tabs(["➕ Ajouter un article", "🏗️ Ajouter un ouvrage", "📎 Devis externe"])

    with tab_article:
        arts = filter_categories(article_catalog(selected_corps, True),"chif_cat")
        art_labels={int(r.id):f"{r.article} | {r.reference_article} | {norm(r.dimensions)} | {r.fournisseur_moins_cher or 'aucune offre'} | {catalogue_price(r)} / {r.unite}" for r in arts.itertuples()}
        with st.expander("Choisir un article dans le tableau"):
            nav.selectable(arts[["article","reference_article","dimensions","unite","fournisseur_moins_cher","prix_unitaire"]],key=f"estimate_article_{pid}_{selected_corps}",ids=arts.id.tolist(),target="article_choice14")
        article_options=[0]+list(art_labels)
        new_aid=st.session_state.pop("new_article_id",None)
        if new_aid is not None and int(new_aid) in art_labels:
            st.session_state["article_choice14"]=int(new_aid)
        if st.session_state.get("article_choice14") not in article_options:
            st.session_state["article_choice14"]=0
        choice_art=st.selectbox("Article de la base",article_options,format_func=lambda i:"— Ligne libre —" if i==0 else art_labels[i],key="article_choice14")
        if st.button("Créer un nouvel article…",key="quick_article_open14",type="secondary"):
            if hasattr(st,"dialog"): quick_article_dialog(selected_corps)
            else: st.warning("Mettez Streamlit à jour pour ouvrir la fenêtre.")
        if choice_art in article_options:
            selected=None if choice_art==0 else arts.loc[arts.id==choice_art].iloc[0]
            article_media(None if selected is None else selected.id,"chif_media")
            if selected is not None and not selected.tarif_disponible: st.warning("Aucun tarif fournisseur valable. Renseignez manuellement le prix HT.")
            with st.form(f"line_add_{pid}_{selected_corps}_{choice_art}", clear_on_submit=False):
                c1, c2, c3, c4 = st.columns(4)
                zone = c1.text_input("Pièce / zone *")
                libelle = c2.text_input("Libellé", value="" if selected is None else str(selected.article))
                qte = c3.number_input("Quantité", min_value=0.0, value=1.0, step=0.1)
                unite = c4.text_input("Unité", value="U" if selected is None else str(selected.unite or "U"))
                fournisseur = c1.text_input("Fournisseur", value="" if selected is None else str(selected.fournisseur_moins_cher or ""))
                reference = c2.text_input("Référence", value="" if selected is None else str(selected.reference_fournisseur or selected.reference_article or ""))
                pu = c3.number_input("Prix unitaire HT", min_value=0.0, value=0.0 if selected is None else float(selected.prix_unitaire or 0), step=0.01)
                coeff = c4.number_input("Coefficient", min_value=0.0, value=1.0, step=0.05)
                commentaire = st.text_input("Commentaire")
                zero_ok=st.checkbox("Confirmer un prix nul (gratuité / stock offert)",key=f"line_zero_{choice_art}") if selected is not None else False
                unit_override=st.checkbox("Confirmer un prix adapté à une unité différente du catalogue",key=f"line_unit_{choice_art}") if selected is not None else False
                if st.form_submit_button("Ajouter au chiffrage", type="primary"):
                    if not zone.strip() or not libelle.strip():
                        st.error("La pièce et le libellé sont obligatoires.")
                    elif selected is not None and pu<=0 and not zero_ok: st.error("Un prix HT doit être renseigné ou explicitement confirmé.")
                    elif selected is not None and v15.unit_key(unite)!=v15.unit_key(selected.unite) and not unit_override: st.error("Vérifiez la conversion du tarif et confirmez la nouvelle unité.")
                    else:
                        aid = None if selected is None else int(selected.id)
                        exec_sql(
                            """INSERT INTO lignes(projet_id,corps_metier,zone,article_id,libelle,fournisseur,reference,quantite,unite,prix_unitaire,coefficient,commentaire)
                            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (pid, selected_corps, zone.strip(), aid, libelle.strip(), fournisseur.strip(), reference.strip(), qte, unite.strip(), pu, coeff, commentaire.strip()),
                        )
                        st.success("Ligne ajoutée.")
                        st.rerun()

    with tab_ouvrage:
        ouvrages = qdf(
            """SELECT o.id,o.code,o.nom,o.corps_metier,o.unite,
            COALESCE(SUM(c.quantite_unitaire*c.prix_unitaire*c.coefficient),0) prix_unitaire
            FROM ouvrages o LEFT JOIN ouvrage_composants c ON c.ouvrage_id=o.id
            WHERE o.actif=1 AND o.corps_metier=? GROUP BY o.id ORDER BY o.nom""",
            (selected_corps,),
        )
        if ouvrages.empty:
            st.info("Aucun ouvrage actif pour ce corps de métier. Créez-en dans Administration > Ouvrages.")
        else:
            ouv_labels = {int(r.id):f"{r.nom} | {money(r.prix_unitaire)} / {r.unite}" for r in ouvrages.itertuples()}
            nav.selectable(ouvrages,key=f"estimate_works_{pid}_{selected_corps}",target="insert_ouvrage")
            oid = nav.choose("Ouvrage",ouv_labels,"insert_ouvrage",formatter=ouv_labels.get)
            selected_ouv = ouvrages[ouvrages.id == oid].iloc[0]
            comps = qdf("SELECT article_id,libelle,quantite_unitaire,unite,prix_unitaire,coefficient,ordre FROM ouvrage_composants WHERE ouvrage_id=? ORDER BY ordre,id", (oid,))
            c1,c2,c3=st.columns(3)
            zone = c1.text_input("Pièce / zone *", key=f"ouv_zone_{oid}")
            qty = c2.number_input(f"Quantité d’ouvrage ({selected_ouv.unite})", min_value=0.0, value=1.0, step=0.1, key=f"ouv_qty_{oid}")
            coef_global = c3.number_input("Coefficient global", min_value=0.0, value=1.0, step=0.05, key=f"ouv_coef_{oid}")
            commentaire = st.text_input("Commentaire", key=f"ouv_comment_{oid}")
            with st.expander("Déplier et personnaliser le détail de l’ouvrage", expanded=True):
                edit = comps.copy()
                fallback=0
                for ix,component in edit.iterrows():
                    if pd.notna(component.article_id):
                        current=get_best_offer(int(component.article_id))
                        if current is not None and float(current.prix_unitaire)>0:
                            ar=qdf("SELECT unite FROM articles WHERE id=?",(int(component.article_id),))
                            if not ar.empty and v15.unit_key(ar.iloc[0,0])==v15.unit_key(component.unite):
                                edit.at[ix,"prix_unitaire"]=float(current.prix_unitaire)
                            else: fallback+=1
                        else: fallback+=1
                if fallback: st.warning(f"{fallback} composant(s) sans tarif fournisseur valable dans l’unité du modèle : prix du modèle conservé, à vérifier.")
                edit["inclure"] = True
                edit["quantite_unitaire"] = edit["quantite_unitaire"].astype(float)
                custom = st.data_editor(
                    edit[["inclure","article_id","libelle","quantite_unitaire","unite","prix_unitaire","coefficient","ordre"]],
                    use_container_width=True, hide_index=True, num_rows="dynamic", key=f"ouv_editor_{oid}",
                    column_config={
                        "inclure": st.column_config.CheckboxColumn("Inclure"),
                        "article_id": st.column_config.NumberColumn("ID article"),
                        "quantite_unitaire": st.column_config.NumberColumn("Quantité / unité ouvrage", min_value=0.0, format="%.3f"),
                        "prix_unitaire": st.column_config.NumberColumn("PU HT", min_value=0.0, format="%.2f €"),
                        "coefficient": st.column_config.NumberColumn("Coefficient", min_value=0.0, format="%.3f"),
                    },
                )
                st.caption("Vous pouvez modifier les quantités, supprimer une ligne ou ajouter une ligne libre. Ces changements concernent uniquement ce projet.")
                arts_ouv = filters.look_up_products(qdf,article_catalog(selected_corps,True),f"ouvrage_custom_filter_{oid}",collapse=False)
                if not arts_ouv.empty:
                    add_labels={f"{r.article} · {r.reference_article} | {catalogue_price(r)} / {r.unite}":int(r.id) for r in arts_ouv.itertuples()}
                    add_lab=st.selectbox("Ajouter un autre article au détail", ["— Aucun —"]+list(add_labels), key=f"ouv_add_article_{oid}")
                    if st.button("Ajouter cet article au tableau", key=f"ouv_add_btn_{oid}") and add_lab != "— Aucun —":
                        ar=arts_ouv[arts_ouv.id==add_labels[add_lab]].iloc[0]
                        st.session_state[f"extra_ouv_{oid}"]=st.session_state.get(f"extra_ouv_{oid}",[])+[{"inclure":True,"article_id":int(ar.id),"libelle":ar.article,"quantite_unitaire":1.0,"unite":ar.unite,"prix_unitaire":float(ar.prix_unitaire or 0),"coefficient":1.0,"ordre":999}]
                        st.rerun()
                extras=st.session_state.get(f"extra_ouv_{oid}",[])
                if extras:
                    extra_df=pd.DataFrame(extras)
                    extra_edit=st.data_editor(extra_df,use_container_width=True,hide_index=True,num_rows="dynamic",key=f"ouv_extra_editor_{oid}")
                else:
                    extra_edit=pd.DataFrame(columns=custom.columns)
            zero_components=st.checkbox("Confirmer les composants dont le prix est nul",key=f"ouv_zero_{oid}")
            if st.button("Insérer l’ouvrage personnalisé", type="primary", key=f"insert_custom_ouv_{oid}"):
                final=pd.concat([custom,extra_edit],ignore_index=True)
                final=final[final.get("inclure",True).fillna(True)]
                final=final[final["libelle"].fillna("").astype(str).str.strip()!=""]
                if not zone.strip():
                    st.error("La pièce est obligatoire.")
                elif final.empty:
                    st.error("L’ouvrage doit contenir au moins un composant.")
                elif not zero_components and (pd.to_numeric(final["prix_unitaire"],errors="coerce").fillna(0)<=0).any():
                    st.error("Renseignez les prix manquants ou confirmez les prix nuls.")
                else:
                    group=f"OUV-{oid}-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
                    con=db()
                    for _,c in final.iterrows():
                        aid=None if pd.isna(c.get("article_id")) else int(c.get("article_id"))
                        pu_component=0.0 if pd.isna(c.get("prix_unitaire")) else float(c.get("prix_unitaire") or 0)
                        supplier_component=""; ref_component=""
                        if aid is not None:
                            offer=get_best_offer(aid)
                            if offer is not None and abs(pu_component-float(offer["prix_unitaire"]))<1e-8:
                                supplier_component=norm(offer["fournisseur"])
                                ref_component=norm(offer["reference_fournisseur"])
                        con.execute("""INSERT INTO lignes(projet_id,corps_metier,zone,article_id,libelle,fournisseur,reference,quantite,unite,prix_unitaire,coefficient,commentaire,ouvrage_id,groupe_ouvrage,ouvrage_quantite,ouvrage_coeff_global) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (pid,selected_corps,zone.strip(),aid,f"{selected_ouv.nom} — {str(c.get('libelle','')).strip()}",supplier_component,ref_component,qty*float(c.get("quantite_unitaire") or 0),str(c.get("unite") or ""),pu_component,float(c.get("coefficient") or 1)*coef_global,commentaire.strip(),oid,group,qty,coef_global))
                    con.commit();con.close()
                    st.session_state.pop(f"extra_ouv_{oid}",None)
                    st.success("Ouvrage personnalisé inséré sans modifier l’ouvrage modèle.")
                    st.rerun()

    with tab_devis:
        st.subheader("Ajouter un devis externe")
        with st.form("devis_external_add", clear_on_submit=True):
            c1,c2,c3=st.columns(3)
            zone_d=c1.text_input("Pièce / zone *")
            fournisseur_d=c2.text_input("Fournisseur / entreprise")
            reference_d=c3.text_input("Référence du devis")
            objet_d=st.text_input("Objet du devis *")
            montant_d=st.number_input("Montant HT",min_value=0.0,step=100.0)
            commentaire_d=st.text_area("Commentaire")
            fichiers_d=st.file_uploader("Pièces jointes",accept_multiple_files=True,type=["pdf","png","jpg","jpeg","docx","xlsx","xls"],key="devis_files")
            if st.form_submit_button("Ajouter le devis au chiffrage",type="primary"):
                if not zone_d.strip() or not objet_d.strip():
                    st.error("La pièce et l’objet du devis sont obligatoires.")
                else:
                    con=db()
                    cur=con.execute("""INSERT INTO lignes(projet_id,corps_metier,zone,libelle,fournisseur,reference,quantite,unite,prix_unitaire,coefficient,commentaire) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",(pid,selected_corps,zone_d.strip(),f"Devis externe — {objet_d.strip()}",fournisseur_d.strip(),reference_d.strip(),1,"forfait",montant_d,1,commentaire_d.strip()))
                    lid=cur.lastrowid
                    cur=con.execute("""INSERT INTO devis_externes(projet_id,corps_metier,zone,fournisseur,reference,objet,montant_ht,commentaire,ligne_id,date_ajout) VALUES(?,?,?,?,?,?,?,?,?,?)""",(pid,selected_corps,zone_d.strip(),fournisseur_d.strip(),reference_d.strip(),objet_d.strip(),montant_d,commentaire_d.strip(),lid,datetime.now().isoformat()))
                    did=cur.lastrowid
                    con.commit();con.close()
                    for up in fichiers_d or []:
                        chemin,original=save_uploaded_file(up,QUOTE_DIR,f"devis_{did}_")
                        exec_sql("INSERT INTO devis_pieces(devis_id,nom_fichier,chemin,type_mime,date_ajout) VALUES(?,?,?,?,?)",(did,original,chemin,up.type,datetime.now().isoformat()))
                    st.success("Devis externe ajouté au chiffrage.")
                    st.rerun()
        existing=qdf("SELECT * FROM devis_externes WHERE projet_id=? AND corps_metier=? ORDER BY id DESC",(pid,selected_corps))
        if not existing.empty:
            st.markdown("**Devis déjà ajoutés**")
            for d in existing.itertuples():
                with st.expander(f"{d.zone} — {d.objet} — {money(d.montant_ht)}"):
                    st.write(f"Entreprise : {d.fournisseur or '-'} | Référence : {d.reference or '-'}")
                    pieces=qdf("SELECT * FROM devis_pieces WHERE devis_id=?",(d.id,))
                    for pc in pieces.itertuples():
                        st.markdown(f"**{pc.nom_fichier}**")
                        attachment_download_and_preview(pc.chemin, pc.nom_fichier, f"devis_detail_{pc.id}")
                    if st.button("Supprimer ce devis et sa ligne de chiffrage",key=f"del_devis_{d.id}"):
                        for pc in pieces.itertuples(): delete_stored_file(pc.chemin)
                        exec_sql("DELETE FROM lignes WHERE id=?",(d.ligne_id,))
                        exec_sql("DELETE FROM devis_externes WHERE id=?",(d.id,))
                        st.rerun()

    with tab_actions:
        if trade_lines.empty:
            st.info("Ajoutez d’abord une ligne ou un ouvrage.")
        else:
            st.subheader("Modifier / dupliquer / supprimer la sélection")
            action_type = st.radio("Élément à gérer", ["Ligne d’article / composant", "Ouvrage complet"], horizontal=True,key="manage_type")
            if action_type == "Ligne d’article / composant":
                labels = {int(r.id):f"#{r.id} | {r.zone} | {r.libelle} | {money(r.total_ht)}" for r in trade_lines.itertuples()}
                lid = nav.choose("Ligne",labels,"manage_line",formatter=labels.get)
                row = trade_lines[trade_lines["id"] == lid].iloc[0]
                with st.form(f"line_edit_{pid}_{lid}"):
                    c1, c2, c3, c4 = st.columns(4)
                    zone = c1.text_input("Pièce / zone", value=norm(row["zone"]))
                    libelle = c2.text_input("Libellé", value=norm(row["libelle"]))
                    fournisseur = c3.text_input("Fournisseur", value=norm(row["fournisseur"]))
                    reference = c4.text_input("Référence", value=norm(row["reference"]))
                    qte = c1.number_input("Quantité", min_value=0.0, value=float(row["quantite"] or 0), step=0.1)
                    unite = c2.text_input("Unité", value=row["unite"] or "")
                    pu = c3.number_input("Prix unitaire HT", min_value=0.0, value=float(row["prix_unitaire"] or 0), step=0.01)
                    coeff = c4.number_input("Coefficient", min_value=0.0, value=float(row["coefficient"] or 0), step=0.05)
                    commentaire = st.text_input("Commentaire", value=norm(row["commentaire"]))
                    if st.form_submit_button("Enregistrer les modifications", type="primary"):
                        if not zone.strip() or not libelle.strip():
                            st.error("La pièce et le libellé sont obligatoires.")
                        else:
                            exec_sql(
                                """UPDATE lignes SET zone=?,libelle=?,fournisseur=?,reference=?,quantite=?,unite=?,prix_unitaire=?,coefficient=?,commentaire=? WHERE id=?""",
                                (zone.strip(), libelle.strip(), fournisseur.strip(), reference.strip(), qte, unite.strip(), pu, coeff, commentaire.strip(), lid),
                            )
                            st.success("Ligne modifiée.")
                            st.rerun()
                c1, c2 = st.columns(2)
                if c1.button("Dupliquer cette ligne", use_container_width=True):
                    exec_sql(
                        """INSERT INTO lignes(projet_id,corps_metier,zone,article_id,libelle,fournisseur,reference,quantite,unite,prix_unitaire,coefficient,commentaire,ouvrage_id,groupe_ouvrage,ouvrage_quantite,ouvrage_coeff_global)
                        SELECT projet_id,corps_metier,zone,article_id,libelle,fournisseur,reference,quantite,unite,prix_unitaire,coefficient,commentaire,NULL,NULL,NULL,NULL FROM lignes WHERE id=?""",
                        (lid,),
                    )
                    st.success("Ligne dupliquée.")
                    st.rerun()
                if c2.button("Supprimer cette ligne", use_container_width=True):
                    exec_sql("DELETE FROM lignes WHERE id=?", (lid,))
                    st.success("Ligne supprimée.")
                    st.rerun()
            else:
                groups = trade_lines[trade_lines["groupe_ouvrage"].notna() & (trade_lines["groupe_ouvrage"].astype(str).str.strip() != "")]
                if groups.empty:
                    st.info("Aucun ouvrage inséré dans ce corps de métier.")
                else:
                    group_summary = groups.groupby("groupe_ouvrage", as_index=False).agg(
                        zone=("zone", "first"),
                        libelle=("libelle", "first"),
                        ouvrage_id=("ouvrage_id", "first"),
                        ouvrage_quantite=("ouvrage_quantite", "first"),
                        ouvrage_coeff_global=("ouvrage_coeff_global", "first"),
                        total_ht=("total_ht", "sum"),
                    )
                    group_labels = {r.groupe_ouvrage:f"{r.zone} | {str(r.libelle).split(' — ')[0]} | {money(r.total_ht)}" for r in group_summary.itertuples()}
                    group_id = nav.choose("Ouvrage",group_labels,"manage_ouvrage",formatter=group_labels.get)
                    grow = group_summary[group_summary["groupe_ouvrage"] == group_id].iloc[0]
                    old_qty = float(grow["ouvrage_quantite"] or 1)
                    old_coef = float(grow["ouvrage_coeff_global"] or 1)
                    with st.form(f"ouvrage_group_edit_{pid}_{group_id}"):
                        c1, c2, c3 = st.columns(3)
                        new_zone = c1.text_input("Pièce / zone", value=grow["zone"] or "")
                        new_qty = c2.number_input("Quantité globale", min_value=0.0, value=old_qty, step=0.1)
                        new_coef = c3.number_input("Coefficient global", min_value=0.0, value=old_coef, step=0.05)
                        if st.form_submit_button("Modifier l’ouvrage", type="primary"):
                            qty_ratio = new_qty / old_qty if old_qty else 1
                            coef_ratio = new_coef / old_coef if old_coef else 1
                            con = db()
                            con.execute(
                                """UPDATE lignes SET zone=?,quantite=quantite*?,coefficient=coefficient*?,ouvrage_quantite=?,ouvrage_coeff_global=? WHERE groupe_ouvrage=?""",
                                (new_zone.strip(), qty_ratio, coef_ratio, new_qty, new_coef, group_id),
                            )
                            con.commit(); con.close()
                            st.success("Ouvrage modifié.")
                            st.rerun()
                    c1, c2 = st.columns(2)
                    if c1.button("Dupliquer l’ouvrage complet", use_container_width=True):
                        new_group = f"{group_id}-COPY-{datetime.now().strftime('%H%M%S%f')}"
                        con = db()
                        con.execute(
                            """INSERT INTO lignes(projet_id,corps_metier,zone,article_id,libelle,fournisseur,reference,quantite,unite,prix_unitaire,coefficient,commentaire,ouvrage_id,groupe_ouvrage,ouvrage_quantite,ouvrage_coeff_global)
                            SELECT projet_id,corps_metier,zone,article_id,libelle,fournisseur,reference,quantite,unite,prix_unitaire,coefficient,commentaire,ouvrage_id,?,ouvrage_quantite,ouvrage_coeff_global
                            FROM lignes WHERE groupe_ouvrage=?""",
                            (new_group, group_id),
                        )
                        con.commit(); con.close()
                        st.success("Ouvrage complet dupliqué.")
                        st.rerun()
                    if c2.button("Supprimer l’ouvrage complet", use_container_width=True):
                        exec_sql("DELETE FROM lignes WHERE groupe_ouvrage=?", (group_id,))
                        st.success("Ouvrage complet supprimé.")
                        st.rerun()

elif page == "Stock":
    st.header("Stock matériaux et inventaire de l’outillage")
    st.caption("Suivi des quantités, mouvements, affectations chantier, seuils d’alerte et inventaires physiques.")

    stock_section=st.radio("Section stock",["Tableau de bord", "Matériaux", "Outillage", "Mouvements", "Inventaires", "Import / paramètres"],horizontal=True,key="stock_section",label_visibility="collapsed")

    materials = get_stock_items("MATERIAU")
    tools = get_stock_items("OUTILLAGE")
    all_items = pd.concat([materials, tools], ignore_index=True) if not materials.empty or not tools.empty else pd.DataFrame()

    if stock_section=="Tableau de bord":
        mat_value = float(materials["valeur_stock"].sum()) if not materials.empty else 0.0
        tool_value = float(tools["valeur_stock"].sum()) if not tools.empty else 0.0
        alerts = materials[materials["stock_actuel"] <= materials["stock_minimal"]] if not materials.empty else pd.DataFrame()
        loaned = qdf("""SELECT COUNT(DISTINCT article_stock_id) n FROM stock_mouvements
            WHERE type_mouvement IN ('Prêt','Affectation chantier')""").iloc[0,0]
        c1,c2,c3,c4 = st.columns(4)
        c1.metric("Références matériaux", len(materials))
        c2.metric("Outillage inventorié", len(tools))
        c3.metric("Valeur totale", money(mat_value + tool_value))
        c4.metric("Alertes de réapprovisionnement", len(alerts))
        if not alerts.empty:
            st.subheader("Alertes stock matériaux")
            nav.selectable(alerts[["categorie","designation","emplacement","stock_actuel","stock_minimal","unite"]],key="stock_alerts",ids=alerts.id.tolist(),on_pick=lambda item: nav.open_stock_item(item,"MATERIAU"))
        recent = qdf("""SELECT sm.id,sm.article_stock_id,sm.date_mouvement,sa.type_stock,sa.designation,sm.type_mouvement,
            sm.quantite,sm.responsable,sm.reference_piece FROM stock_mouvements sm
            JOIN stock_articles sa ON sa.id=sm.article_stock_id ORDER BY sm.id DESC LIMIT 20""")
        st.subheader("Derniers mouvements")
        if recent.empty: st.info("Aucun mouvement enregistré.")
        else:
            recent_map={r.id:(r.article_stock_id,r.type_stock) for r in recent.itertuples()}
            nav.selectable(recent.drop(columns=["article_stock_id"]),key="stock_recent",on_pick=lambda mid: nav.open_stock_item(*recent_map[mid]))

    def stock_management_tab(stock_type, data, key_prefix):
        label = "matériau" if stock_type == "MATERIAU" else "outil"
        left, right = st.columns([1.35, 1])
        with left:
            search = st.text_input("Rechercher", key=f"{key_prefix}_search")
            filtered = data.copy()
            if search and not filtered.empty:
                mask = filtered.astype(str).apply(lambda col: col.str.contains(search, case=False, na=False)).any(axis=1)
                filtered = filtered[mask]
            if filtered.empty:
                st.info(f"Aucun {label} enregistré.")
            else:
                cols = ["id","article_id","categorie","reference","designation","emplacement","unite","stock_actuel","stock_minimal","prix_unitaire","valeur_stock"]
                if stock_type == "OUTILLAGE":
                    cols += ["marque","modele","numero_serie","etat_outillage","responsable","fin_garantie"]
                shown=filtered[cols].copy()
                thumbs=[photos_stock.vignette(FILESTORE,p) for p in filtered.photo_chemin]
                if any(thumbs): shown.insert(0,"photo",thumbs)
                nav.selectable(shown, key=f"stock_{key_prefix}",ids=filtered.id.tolist(),target=f"{key_prefix}_edit_select",on_pick=lambda item: nav.set_selection(item,"movement_item14"),
                    column_config={"photo": st.column_config.ImageColumn("Photo",width="small"),"prix_unitaire": st.column_config.NumberColumn("PU",format="%.2f €"),
                    "valeur_stock": st.column_config.NumberColumn("Valeur",format="%.2f €")})
        with right:
            edit_panel=st.container()
            st.subheader(f"Ajouter un {label}")
            with st.form(f"{key_prefix}_add", clear_on_submit=True):
                c1,c2=st.columns(2)
                designation=c1.text_input("Désignation *")
                category=c2.selectbox("Catégorie",["Autres"]+cv11.tools_paths(),key=f"toolcat_{key_prefix}") if stock_type=="OUTILLAGE" else c2.selectbox("Catégorie",["Non classé"]+sorted(category_paths().values()))
                reference=c1.text_input("Référence")
                location=location_widget("Emplacement",f"location_add_{key_prefix}",container=c2)
                unit=c1.selectbox("Unité", UNITES, index=0)
                minimum=c2.number_input("Stock minimal",min_value=0.0,value=0.0)
                price=c1.number_input("Prix unitaire HT",min_value=0.0,value=0.0)
                initial=c2.number_input("Quantité initiale",min_value=0.0,value=0.0)
                supplier=c1.text_input("Fournisseur")
                linked_article_id=None
                if stock_type == "MATERIAU":
                    catalog=article_catalog(None,True)
                    art_labels=["— Aucun lien —"]+[f"#{r.id} | {r.article}" for r in catalog.itertuples()]
                    art_choice=st.selectbox("Référence article associée (facultatif)",art_labels,key=f"{key_prefix}_linked_article")
                    if art_choice!="— Aucun lien —": linked_article_id=int(art_choice.split("#",1)[1].split(" ",1)[0])
                brand=model=serial=condition=responsible=""
                purchase_date=warranty=None
                if stock_type == "OUTILLAGE":
                    brand=c2.text_input("Marque")
                    model=c1.text_input("Modèle")
                    serial=c2.text_input("N° de série")
                    condition=c1.selectbox("État",["Neuf","Très bon","Bon","À contrôler","À réparer","Hors service"])
                    responsible=c2.text_input("Responsable / détenteur")
                    purchase_date=c1.date_input("Date d’achat",value=None)
                    warranty=c2.date_input("Fin de garantie",value=None)
                notes=st.text_area("Notes")
                photo=st.file_uploader("Photo / document",type=photos_stock.FORMATS+["pdf"],key=f"{key_prefix}_file")
                if st.form_submit_button(f"Ajouter le {label}",type="primary"):
                    if not designation.strip():
                        st.error("La désignation est obligatoire.")
                    elif linked_article_id is not None and not qdf("SELECT id FROM stock_articles WHERE type_stock='MATERIAU' AND article_id IN (SELECT id FROM v15_produits_lies WHERE produit_id=(SELECT produit_id FROM v15_produits_lies WHERE id=?)) AND lower(trim(coalesce(emplacement,'')))=lower(trim(?))",(linked_article_id,location)).empty:
                        st.error("Une fiche existe déjà pour cet article et cet emplacement. Enregistrez une entrée de stock.")
                    else:
                        rel=None
                        if photo and photos_stock.est_image(photo.name):
                            try: rel=photos_stock.deposer(FILESTORE,photo.getvalue())
                            except ValueError as exc: st.error(str(exc)); st.stop()
                        elif photo: rel,_=save_uploaded_file(photo,STOCK_DIR,prefix=f"{stock_type.lower()}_")
                        item_id=exec_sql("""INSERT INTO stock_articles(type_stock,categorie,emplacement,reference,designation,unite,
                            stock_minimal,prix_unitaire,fournisseur,marque,modele,numero_serie,date_achat,fin_garantie,
                            etat_outillage,responsable,notes,photo_chemin,actif,date_creation,article_id)
                            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)""",
                            (stock_type,category,location,reference,designation,unit,minimum,price,supplier,brand,model,serial,
                             purchase_date.isoformat() if purchase_date else None,warranty.isoformat() if warranty else None,
                             condition or None,responsible or None,notes,rel,date.today().isoformat(),linked_article_id))
                        if initial:
                            exec_sql("""INSERT INTO stock_mouvements(article_stock_id,type_mouvement,quantite,prix_unitaire,
                                emplacement_destination,date_mouvement,reference_piece,commentaire)
                                VALUES(?,?,?,?,?,?,?,?)""",(item_id,"Stock initial",initial,price,location,date.today().isoformat(),"INITIAL","Création article"))
                        st.success(f"{label.capitalize()} ajouté.")
                        st.rerun()
        with edit_panel:
            if not filtered.empty:
                st.subheader("Modifier / supprimer")
                choices={int(r.id):f"#{r.id} | {r.designation}" for r in filtered.itertuples()}
                item_id=nav.choose(f"Choisir un {label}",choices,f"{key_prefix}_edit_select",formatter=choices.get)
                row=filtered[filtered.id==item_id].iloc[0]
                st.button("Enregistrer un mouvement pour cette fiche",key=f"stock_goto_move_{item_id}",on_click=nav.open_movement,args=(item_id,))
                photos_stock.panneau_fiche(db,FILESTORE,row,lambda: attachment_download_and_preview(row.photo_chemin,Path(row.photo_chemin).name,f"stock_detail_{item_id}"))
                with st.form(f"{key_prefix}_edit_{item_id}"):
                    ed_desc=st.text_input("Désignation",value=norm(row.designation))
                    c1,c2=st.columns(2)
                    ed_cat=c1.selectbox("Catégorie",list(dict.fromkeys([norm(row.categorie)]+cv11.tools_paths())),key=f"toolcat_edit_{item_id}") if stock_type=="OUTILLAGE" else c1.selectbox("Catégorie",list(dict.fromkeys([norm(row.categorie)]+sorted(category_paths().values()))),key=f"matcat_edit_{item_id}")
                    ed_ref=c2.text_input("Référence",value=norm(row.reference))
                    ed_loc=location_widget("Emplacement",f"location_edit_{item_id}",norm(row.emplacement),c1)
                    ed_min=c2.number_input("Stock minimal",min_value=0.0,value=float(row.stock_minimal or 0))
                    ed_price=c1.number_input("Prix unitaire HT",min_value=0.0,value=float(row.prix_unitaire or 0))
                    ed_article_id = row.article_id if "article_id" in row.index else None
                    if stock_type=="MATERIAU":
                        catalog=article_catalog(None,False)
                        edit_labels=["— Aucun lien —"]+[f"#{r.id} | {r.article}" for r in catalog.itertuples()]
                        current_label="— Aucun lien —"
                        if pd.notna(ed_article_id):
                            match=[x for x in edit_labels if x.startswith(f"#{int(ed_article_id)} ")]
                            if match: current_label=match[0]
                        edit_choice=st.selectbox("Référence article associée (facultatif)",edit_labels,index=edit_labels.index(current_label),key=f"{key_prefix}_edit_article_{item_id}")
                        ed_article_id=None if edit_choice=="— Aucun lien —" else int(edit_choice.split("#",1)[1].split(" ",1)[0])
                    ed_state=norm(row.etat_outillage)
                    if stock_type=="OUTILLAGE":
                        ed_state=c2.selectbox("État",["Neuf","Très bon","Bon","À contrôler","À réparer","Hors service"],
                            index=["Neuf","Très bon","Bon","À contrôler","À réparer","Hors service"].index(ed_state) if ed_state in ["Neuf","Très bon","Bon","À contrôler","À réparer","Hors service"] else 2)
                    submitted=st.form_submit_button("Enregistrer")
                    if submitted:
                        if ed_loc!=norm(row.emplacement) and abs(float(row.stock_actuel))>1e-9:
                            st.error("Utilisez Mouvements > Transfert pour déplacer un stock non nul.")
                        elif ed_article_id is not None and not qdf("SELECT id FROM stock_articles WHERE type_stock='MATERIAU' AND article_id IN (SELECT id FROM v15_produits_lies WHERE produit_id=(SELECT produit_id FROM v15_produits_lies WHERE id=?)) AND lower(trim(coalesce(emplacement,'')))=lower(trim(?)) AND id<>?",(ed_article_id,ed_loc,item_id)).empty:
                            st.error("Une fiche existe déjà pour cet article et cet emplacement.")
                        else:
                            exec_sql("""UPDATE stock_articles SET designation=?,categorie=?,reference=?,emplacement=?,stock_minimal=?,
                            prix_unitaire=?,etat_outillage=?,article_id=? WHERE id=?""",(ed_desc,ed_cat,ed_ref,ed_loc,ed_min,ed_price,ed_state or None,ed_article_id,item_id))
                            st.success("Modification enregistrée."); st.rerun()
                confirm=st.checkbox("Confirmer la suppression",key=f"{key_prefix}_delete_confirm_{item_id}")
                if st.button("Supprimer",disabled=not confirm,key=f"{key_prefix}_delete_{item_id}"):
                    delete_stored_file(row.photo_chemin)
                    exec_sql("DELETE FROM stock_articles WHERE id=?",(item_id,)); st.rerun()

    if stock_section=="Matériaux":
        with st.container(border=True):
            st.subheader("Créer depuis le catalogue / entrée ou sortie rapide")
            catalog=filter_categories(article_catalog(None,True),"stock_quick_category")
            if not catalog.empty:
                labels={int(r.id):f"#{r.id} — {r.article}" for r in catalog.itertuples()}
                with st.expander("Choisir un article dans le tableau"):
                    nav.product_table(catalog,"stock_quick_products","stock_quick_article")
                aid=filters.select_value("Article du catalogue",labels,"stock_quick_article",formatter=labels.get)
                stock_article_panel(aid,f"stock_module_{aid}")
            else: st.info("Aucun article dans cette catégorie.")
        linked=materials.dropna(subset=['article_id']).copy()
        if not linked.empty: linked['article_id']=linked.article_id.map(qdf('SELECT id,produit_id FROM v15_produits_lies').set_index('id').produit_id).fillna(linked.article_id)
        if not linked.empty:
            with st.expander("Vue consolidée par article"):
                totals=linked.groupby(['article_id','unite'],as_index=False,dropna=False).agg(quantite=('stock_actuel','sum'),valeur=('valeur_stock','sum'),emplacements=('emplacement','nunique'))
                totals['article']=totals.article_id.map(article_catalog(None,False).set_index('id').article)
                st.dataframe(totals[['article','unite','quantite','valeur','emplacements']],hide_index=True,use_container_width=True)
        photos_stock.panneau_lot(db,FILESTORE,all_items,"materials")
        stock_management_tab("MATERIAU", materials, "materials")
    if stock_section=="Outillage":
        photos_stock.panneau_lot(db,FILESTORE,all_items,"tools")
        stock_management_tab("OUTILLAGE", tools, "tools")

    if stock_section=="Mouvements":
        if all_items.empty:
            st.warning("Ajoutez d’abord un article de stock.")
        else:
            transfert_groupe.panneau(db,all_items,location_values())
            st.subheader("Enregistrer un mouvement")
            choices={int(r.id):f"[{r.type_stock}] #{r.id} | {r.designation} | {r.emplacement or 'Sans emplacement'} — {r.stock_actuel:g} {r.unite}" for r in all_items.itertuples()}
            item_id=nav.choose("Article / outil",choices,"movement_item14",formatter=choices.get)
            item=all_items.loc[all_items.id==item_id].iloc[0]
            mov_type=st.selectbox("Type",["Entrée","Sortie","Retour","Affectation chantier","Prêt","Mise au rebut","Ajustement +","Ajustement -","Transfert"],key="movement_type14")
            with st.form(f"stock_movement_{item_id}_{mov_type}",clear_on_submit=True):
                c1,c2,c3=st.columns(3)
                qty=c2.number_input("Quantité",min_value=0.001,value=1.0)
                mov_date=c3.date_input("Date",value=date.today())
                projects=project_options()
                project_label=c1.selectbox("Projet associé",["Aucun"]+list(projects))
                source=norm(item.emplacement)
                st.caption("Emplacement de la fiche : "+(source or "Non renseigné"))
                destination=location_widget("Destination",f"movement_dest_{item_id}") if mov_type=="Transfert" else source
                supplier=c1.text_input("Fournisseur / tiers")
                ref=c2.text_input("Référence pièce")
                responsible=c3.text_input("Responsable")
                comment=st.text_area("Commentaire")
                proof=st.file_uploader("Bon de livraison, facture ou justificatif",type=["pdf","png","jpg","jpeg","docx","xlsx"])
                if st.form_submit_button("Enregistrer le mouvement",type="primary"):
                    rel=orig=None
                    try:
                        with db() as con:
                            con.execute("BEGIN IMMEDIATE")
                            pid=projects.get(project_label)
                            current=float(con.execute(f"SELECT {stock_balance_expr('sa')} FROM stock_articles sa WHERE id=?",(item_id,)).fetchone()[0])
                            if mov_type in ["Sortie","Affectation chantier","Prêt","Mise au rebut","Ajustement -","Transfert"] and qty>current+1e-9:
                                raise ValueError(f"Stock insuffisant : disponible {current:g}.")
                            if proof: rel,orig=save_uploaded_file(proof,STOCK_DIR,prefix="mouvement_")
                            if mov_type=="Transfert":
                                refs.transfer_stock(con,item_id,destination,qty,mov_date.isoformat(),pid,supplier,ref,responsible,comment,rel,orig)
                            else:
                                negative=mov_type in ["Sortie","Affectation chantier","Prêt","Mise au rebut","Ajustement -"]
                                con.execute("""INSERT INTO stock_mouvements(article_stock_id,projet_id,type_mouvement,quantite,prix_unitaire,emplacement_source,emplacement_destination,date_mouvement,fournisseur_tiers,reference_piece,responsable,commentaire,justificatif_chemin,justificatif_nom) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(item_id,pid,mov_type,qty,float(item.prix_unitaire or 0),source if negative else None,destination if not negative else None,mov_date.isoformat(),supplier,ref,responsible,comment,rel,orig))
                        st.session_state["stock_notice"]="Mouvement enregistré."
                        st.rerun()
                    except (ValueError,sqlite3.Error,OSError) as exc:
                        if rel: delete_stored_file(rel)
                        st.error(str(exc))
            st.subheader("Historique")
            hist=qdf("""SELECT sm.id,sm.date_mouvement,sa.type_stock,sa.designation,sm.type_mouvement,sm.quantite,
                sm.emplacement_source,sm.emplacement_destination,sm.transfert_id,p.nom projet,sm.reference_piece,sm.responsable,sm.commentaire
                FROM stock_mouvements sm JOIN stock_articles sa ON sa.id=sm.article_stock_id
                LEFT JOIN projets p ON p.id=sm.projet_id ORDER BY sm.id DESC LIMIT 500""")
            nav.selectable(hist,key="stock_movement_history",target="stock_history_pick")
            if not hist.empty:
                labels={int(r.id):f"#{r.id} — {r.date_mouvement} — {r.designation} — {r.type_mouvement}" for r in hist.itertuples()}
                mid=nav.choose("Mouvement à consulter",labels,"stock_history_pick",formatter=labels.get)
                proof=qdf("SELECT justificatif_chemin,justificatif_nom FROM stock_mouvements WHERE id=?",(mid,)).iloc[0]
                st.caption(labels[mid])
                if proof.justificatif_chemin:
                    attachment_download_and_preview(proof.justificatif_chemin,proof.justificatif_nom or "Justificatif",f"stock_movement_doc_{mid}")

    if stock_section=="Inventaires":
        st.subheader("Créer et réaliser un inventaire")
        invs=qdf("SELECT * FROM stock_inventaires ORDER BY id DESC")
        with st.form("inventory_create",clear_on_submit=True):
            c1,c2,c3=st.columns(3)
            inv_type=c1.selectbox("Type d’inventaire",["MATERIAU","OUTILLAGE"],format_func=lambda x:"Matériaux" if x=="MATERIAU" else "Outillage")
            inv_date=c2.date_input("Date",value=date.today())
            inv_location=location_widget("Emplacement (vide = tous)", "inventory_location14",container=c3)
            inv_resp=c1.text_input("Responsable")
            inv_comment=st.text_input("Commentaire")
            if st.form_submit_button("Créer l’inventaire"):
                inv_id=exec_sql("INSERT INTO stock_inventaires(type_stock,date_inventaire,statut,emplacement,responsable,commentaire) VALUES(?,?,'Brouillon',?,?,?)",
                    (inv_type,inv_date.isoformat(),inv_location,inv_resp,inv_comment))
                items=get_stock_items(inv_type)
                if inv_location: items=items[items.emplacement.fillna('').map(lambda x: refs.folded(x)==refs.folded(inv_location) or refs.folded(x).startswith(refs.folded(inv_location)+' / '))]
                for r in items.itertuples():
                    exec_sql("INSERT OR IGNORE INTO stock_inventaire_lignes(inventaire_id,article_stock_id,quantite_theorique,quantite_comptee,etat_constate) VALUES(?,?,?,?,?)",
                        (inv_id,int(r.id),float(r.stock_actuel),float(r.stock_actuel),norm(r.etat_outillage)))
                st.success("Inventaire créé."); st.rerun()
        if not invs.empty:
            nav.selectable(invs,key="inventories",target="inventory_pick")
            labels={int(r.id):f"#{r.id} | {r.type_stock} | {r.date_inventaire} | {r.emplacement or 'Tous'} | {r.statut}" for r in invs.itertuples()}
            inv_id=nav.choose("Inventaire",labels,"inventory_pick",formatter=labels.get)
            inv=invs[invs.id==inv_id].iloc[0]
            lines=qdf("""SELECT sil.id,sil.article_stock_id,sa.reference,sa.designation,sa.unite,
                sil.quantite_theorique,sil.quantite_comptee,sil.etat_constate,sil.observation
                FROM stock_inventaire_lignes sil JOIN stock_articles sa ON sa.id=sil.article_stock_id
                WHERE sil.inventaire_id=? ORDER BY sa.categorie,sa.designation""",(inv_id,))
            if lines.empty: st.info("Aucune ligne dans cet inventaire.")
            else:
                edited=st.data_editor(lines,hide_index=True,use_container_width=True,disabled=["id","article_stock_id","reference","designation","unite","quantite_theorique"],
                    column_config={"quantite_comptee":st.column_config.NumberColumn("Quantité comptée",min_value=0.0),
                    "etat_constate":st.column_config.SelectboxColumn("État constaté",options=["Neuf","Très bon","Bon","À contrôler","À réparer","Hors service",""])},key=f"inventory_editor_{inv_id}")
                if st.button("Enregistrer le comptage",key=f"save_inv_{inv_id}"):
                    for r in edited.itertuples():
                        exec_sql("UPDATE stock_inventaire_lignes SET quantite_comptee=?,etat_constate=?,observation=? WHERE id=?",
                            (float(r.quantite_comptee or 0),norm(r.etat_constate),norm(r.observation),int(r.id)))
                    st.success("Comptage enregistré."); st.rerun()
                differences=edited[abs(edited.quantite_comptee-edited.quantite_theorique)>0.000001]
                st.metric("Écarts constatés",len(differences))
                if not differences.empty: st.dataframe(differences[["designation","quantite_theorique","quantite_comptee","unite"]],hide_index=True,use_container_width=True)
                if inv.statut!="Clôturé" and st.button("Clôturer et comptabiliser les écarts",type="primary",key=f"close_inv_{inv_id}"):
                    for r in edited.itertuples():
                        diff=float(r.quantite_comptee or 0)-float(r.quantite_theorique or 0)
                        if abs(diff)>0.000001:
                            exec_sql("""INSERT INTO stock_mouvements(article_stock_id,type_mouvement,quantite,date_mouvement,
                                reference_piece,commentaire) VALUES(?,?,?,?,?,?)""",(int(r.article_stock_id),"Ajustement +" if diff>0 else "Ajustement -",abs(diff),date.today().isoformat(),f"INVENTAIRE #{inv_id}","Écart d’inventaire"))
                        if inv.type_stock=="OUTILLAGE" and norm(r.etat_constate):
                            exec_sql("UPDATE stock_articles SET etat_outillage=? WHERE id=?",(norm(r.etat_constate),int(r.article_stock_id)))
                    exec_sql("UPDATE stock_inventaires SET statut='Clôturé',date_cloture=? WHERE id=?",(date.today().isoformat(),inv_id))
                    st.success("Inventaire clôturé et stock ajusté."); st.rerun()

    if stock_section=="Import / paramètres":
        st.write("Le fichier **Stock-bdd.csv** fourni est importé automatiquement lors du premier démarrage d’une base vide.")
        uploaded=st.file_uploader("Importer ou compléter depuis un CSV Stock-Pratique",type=["csv"],key="stock_csv_import")
        if uploaded and st.button("Importer le CSV"):
            temp=io.BytesIO(uploaded.getvalue())
            con=db()
            try: n=import_stock_csv(con,temp)
            finally: con.close()
            st.success(f"Import terminé : {n} référence(s) ajoutée(s)."); st.rerun()
        locations=qdf("SELECT DISTINCT emplacement FROM stock_articles WHERE COALESCE(emplacement,'')<>'' ORDER BY emplacement")
        categories=qdf("SELECT type_stock,categorie,COUNT(*) nombre FROM stock_articles GROUP BY type_stock,categorie ORDER BY type_stock,categorie")
        st.subheader("Emplacements")
        st.dataframe(locations,use_container_width=True,hide_index=True)
        st.subheader("Catégories")
        st.dataframe(categories,use_container_width=True,hide_index=True)

elif page == "GED":
    st.header("GED du projet immobilier")
    st.caption("Centralisation, classement, recherche, versions, échéances et archivage des documents du projet.")

    opts = project_options()
    if not opts:
        st.warning("Créez d’abord un projet.")
    else:
        selected_project = active_project_label(opts)
        pid = opts[selected_project]
        section = st.radio("Section GED",["Tableau de bord", "Documents", "Ajouter", "Échéances", "Catégories"],horizontal=True,key="ged_section",label_visibility="collapsed")

        if section=="Tableau de bord":
            today_iso = date.today().isoformat()
            in_30 = (date.today() + timedelta(days=30)).isoformat()
            metrics = qdf(
                """SELECT
                   COUNT(*) total,
                   SUM(CASE WHEN favori=1 AND archive=0 THEN 1 ELSE 0 END) favoris,
                   SUM(CASE WHEN archive=1 THEN 1 ELSE 0 END) archives,
                   SUM(CASE WHEN archive=0 AND date_echeance IS NOT NULL AND date_echeance<>''
                            AND date_echeance>=? AND date_echeance<=? THEN 1 ELSE 0 END) echeances
                   FROM ged_documents WHERE projet_id=?""",
                (today_iso, in_30, pid),
            ).iloc[0]
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Documents", int(metrics["total"] or 0))
            c2.metric("Favoris", int(metrics.fillna(0)["favoris"]))
            c3.metric("Échéances à 30 jours", int(metrics.fillna(0)["echeances"]))
            c4.metric("Archivés", int(metrics.fillna(0)["archives"]))

            by_cat = qdf(
                """SELECT COALESCE(c.nom,'Sans catégorie') categorie, COUNT(*) nombre
                   FROM ged_documents d LEFT JOIN ged_categories c ON c.id=d.categorie_id
                   WHERE d.projet_id=? AND d.archive=0
                   GROUP BY COALESCE(c.nom,'Sans catégorie') ORDER BY nombre DESC""",
                (pid,),
            )
            if not by_cat.empty:
                st.subheader("Répartition documentaire")
                st.bar_chart(by_cat.set_index("categorie"))
            recent = qdf(
                """SELECT d.id,d.titre, COALESCE(c.nom,'Sans catégorie') categorie,
                   d.statut, d.version_courante, d.date_modification
                   FROM ged_documents d LEFT JOIN ged_categories c ON c.id=d.categorie_id
                   WHERE d.projet_id=? ORDER BY d.date_modification DESC LIMIT 10""",
                (pid,),
            )
            if not recent.empty:
                st.subheader("Dernières modifications")
                nav.selectable(recent,key=f"ged_recent_{pid}",on_pick=nav.open_ged_document)

        elif section=="Documents":
            cats = qdf("SELECT id, nom FROM ged_categories WHERE actif=1 ORDER BY ordre, nom")
            cat_map = {r.nom: int(r.id) for r in cats.itertuples()}
            corps = get_corps_metiers()["nom"].tolist()
            f1, f2, f3, f4 = st.columns([2, 1, 1, 1])
            search = f1.text_input("Rechercher", placeholder="Titre, référence, émetteur, tags…", key="ged_search")
            cat_filter = f2.selectbox("Catégorie", ["Toutes"] + list(cat_map.keys()), key="ged_cat_filter")
            status_filter = f3.selectbox("Statut", ["Tous", "Brouillon", "À valider", "Valide", "Expiré", "Remplacé"], key="ged_status_filter")
            show_archived = f4.checkbox("Afficher les archives", value=False, key="ged_archived_filter")
            corps_filter = st.selectbox("Corps de métier", ["Tous"] + corps, key="ged_corps_filter")

            where = ["d.projet_id=?"]
            params = [pid]
            if not show_archived:
                where.append("d.archive=0")
            if cat_filter != "Toutes":
                where.append("d.categorie_id=?")
                params.append(cat_map[cat_filter])
            if status_filter != "Tous":
                where.append("d.statut=?")
                params.append(status_filter)
            if corps_filter != "Tous":
                where.append("d.corps_metier=?")
                params.append(corps_filter)
            if search.strip():
                where.append("(lower(d.titre) LIKE lower(?) OR lower(d.reference) LIKE lower(?) OR lower(d.emetteur) LIKE lower(?) OR lower(d.tags) LIKE lower(?) OR lower(d.description) LIKE lower(?))")
                token = f"%{search.strip()}%"
                params.extend([token] * 5)
            docs = qdf(
                f"""SELECT d.*, COALESCE(c.nom,'Sans catégorie') categorie
                    FROM ged_documents d LEFT JOIN ged_categories c ON c.id=d.categorie_id
                    WHERE {' AND '.join(where)} ORDER BY d.favori DESC, d.date_modification DESC""",
                tuple(params),
            )
            if docs.empty:
                st.info("Aucun document ne correspond aux critères.")
            else:
                nav.selectable(docs[["id","titre","categorie","reference","statut","version_courante","date_echeance"]],key=f"ged_docs_{pid}",target="ged_pick")
                labels={int(d.id):f"{d.titre} (#{d.id})" for d in docs.itertuples()}
                chosen=nav.choose("Document à consulter",labels,"ged_pick",formatter=labels.get)
                docs=docs.loc[docs.id==chosen]
            for d in docs.itertuples():
                icon = "⭐ " if d.favori else ""
                archive_badge = " — ARCHIVÉ" if d.archive else ""
                with st.expander(f"{icon}{d.titre} — v{d.version_courante}{archive_badge}",expanded=True):
                    m1, m2, m3, m4 = st.columns(4)
                    m1.write(f"**Catégorie :** {d.categorie}")
                    m2.write(f"**Statut :** {d.statut}")
                    m3.write(f"**Référence :** {d.reference or '—'}")
                    m4.write(f"**Échéance :** {d.date_echeance or '—'}")
                    st.write(f"**Émetteur :** {d.emetteur or '—'}  |  **Corps de métier :** {d.corps_metier or '—'}  |  **Pièce/zone :** {d.zone or '—'}")
                    if d.tags:
                        st.caption(f"Tags : {d.tags}")
                    if d.description:
                        st.write(d.description)

                    versions = qdf(
                        "SELECT * FROM ged_versions WHERE document_id=? ORDER BY numero_version DESC",
                        (int(d.id),),
                    )
                    if not versions.empty:
                        st.markdown("**Versions**")
                        for v in versions.itertuples():
                            with st.container(border=True):
                                st.write(f"Version {v.numero_version} — {v.nom_fichier} — ajoutée le {v.date_ajout}")
                                if v.commentaire_version:
                                    st.caption(v.commentaire_version)
                                attachment_download_and_preview(v.chemin, v.nom_fichier, f"ged_{d.id}_{v.id}")

                    a1, a2, a3, a4 = st.columns(4)
                    if a1.button("Retirer des favoris" if d.favori else "Ajouter aux favoris", key=f"ged_fav_{d.id}"):
                        exec_sql("UPDATE ged_documents SET favori=?, date_modification=? WHERE id=?", (0 if d.favori else 1, datetime.now().isoformat(timespec="seconds"), int(d.id)))
                        st.rerun()
                    if a2.button("Désarchiver" if d.archive else "Archiver", key=f"ged_archive_{d.id}"):
                        exec_sql("UPDATE ged_documents SET archive=?, date_modification=? WHERE id=?", (0 if d.archive else 1, datetime.now().isoformat(timespec="seconds"), int(d.id)))
                        st.rerun()
                    with a3.popover("Nouvelle version"):
                        new_file = st.file_uploader("Fichier", key=f"ged_newver_file_{d.id}")
                        new_comment = st.text_area("Commentaire de version", key=f"ged_newver_comment_{d.id}")
                        if st.button("Enregistrer la version", key=f"ged_newver_save_{d.id}"):
                            if not new_file:
                                st.error("Sélectionnez un fichier.")
                            else:
                                next_ver = int(d.version_courante or 1) + 1
                                rel, original = save_uploaded_file(new_file, GED_DIR, prefix=f"p{pid}_d{d.id}_v{next_ver}_")
                                exec_sql(
                                    """INSERT INTO ged_versions(document_id,numero_version,nom_fichier,chemin,type_mime,commentaire_version,date_ajout)
                                       VALUES(?,?,?,?,?,?,?)""",
                                    (int(d.id), next_ver, original, rel, new_file.type, new_comment, datetime.now().isoformat(timespec="seconds")),
                                )
                                exec_sql("UPDATE ged_documents SET version_courante=?, statut='Valide', date_modification=? WHERE id=?", (next_ver, datetime.now().isoformat(timespec="seconds"), int(d.id)))
                                st.success("Nouvelle version enregistrée.")
                                st.rerun()
                    with a4.popover("Modifier"):
                        cat_names = list(cat_map.keys())
                        cur_cat_idx = cat_names.index(d.categorie) if d.categorie in cat_names else 0
                        edit_title = st.text_input("Titre", d.titre, key=f"ged_edit_title_{d.id}")
                        edit_cat = st.selectbox("Catégorie", cat_names, index=cur_cat_idx, key=f"ged_edit_cat_{d.id}") if cat_names else None
                        edit_status = st.selectbox("Statut", ["Brouillon", "À valider", "Valide", "Expiré", "Remplacé"], index=["Brouillon", "À valider", "Valide", "Expiré", "Remplacé"].index(d.statut) if d.statut in ["Brouillon", "À valider", "Valide", "Expiré", "Remplacé"] else 2, key=f"ged_edit_status_{d.id}")
                        edit_ref = st.text_input("Référence", d.reference or "", key=f"ged_edit_ref_{d.id}")
                        edit_tags = st.text_input("Tags", d.tags or "", key=f"ged_edit_tags_{d.id}")
                        edit_desc = st.text_area("Description", d.description or "", key=f"ged_edit_desc_{d.id}")
                        if st.button("Enregistrer les modifications", key=f"ged_edit_save_{d.id}"):
                            exec_sql(
                                """UPDATE ged_documents SET titre=?, categorie_id=?, statut=?, reference=?, tags=?, description=?, date_modification=? WHERE id=?""",
                                (edit_title, cat_map.get(edit_cat), edit_status, edit_ref, edit_tags, edit_desc, datetime.now().isoformat(timespec="seconds"), int(d.id)),
                            )
                            st.success("Document modifié.")
                            st.rerun()
                    if st.checkbox("Autoriser la suppression définitive", key=f"ged_delete_confirm_{d.id}"):
                        if st.button("Supprimer définitivement", type="primary", key=f"ged_delete_{d.id}"):
                            for v in versions.itertuples():
                                delete_stored_file(v.chemin)
                            exec_sql("DELETE FROM ged_documents WHERE id=?", (int(d.id),))
                            st.success("Document supprimé.")
                            st.rerun()

        elif section=="Ajouter":
            cats = qdf("SELECT id, nom FROM ged_categories WHERE actif=1 ORDER BY ordre, nom")
            cat_map = {r.nom: int(r.id) for r in cats.itertuples()}
            corps = get_corps_metiers()["nom"].tolist()
            with st.form("ged_add_document", clear_on_submit=True):
                c1, c2 = st.columns(2)
                title = c1.text_input("Titre du document *")
                category = c2.selectbox("Catégorie *", list(cat_map.keys())) if cat_map else None
                c3, c4, c5 = st.columns(3)
                doc_type = c3.text_input("Type de document", placeholder="Plan, facture, contrat, attestation…")
                reference = c4.text_input("Référence")
                issuer = c5.text_input("Émetteur / organisme")
                c6, c7 = st.columns(2)
                trade = c6.selectbox("Corps de métier", [""] + corps)
                zone = c7.text_input("Pièce / zone")
                c8, c9, c10 = st.columns(3)
                doc_date = c8.date_input("Date du document", value=date.today())
                has_expiry = c9.checkbox("Document avec échéance")
                expiry = c10.date_input("Date d’échéance", value=date.today()) if has_expiry else None
                c11, c12 = st.columns(2)
                status = c11.selectbox("Statut", ["Brouillon", "À valider", "Valide"] , index=2)
                confidentiality = c12.selectbox("Confidentialité", ["Interne", "Partageable", "Confidentiel"])
                tags = st.text_input("Tags", placeholder="permis, mairie, fondations…")
                description = st.text_area("Description / observations")
                uploaded = st.file_uploader("Fichier *", type=None)
                submit = st.form_submit_button("Ajouter à la GED", type="primary")
                if submit:
                    if not title.strip() or not category or uploaded is None:
                        st.error("Le titre, la catégorie et le fichier sont obligatoires.")
                    else:
                        now = datetime.now().isoformat(timespec="seconds")
                        doc_id = exec_sql(
                            """INSERT INTO ged_documents
                               (projet_id,categorie_id,titre,type_document,reference,emetteur,corps_metier,zone,
                                date_document,date_echeance,statut,tags,confidentialite,favori,archive,version_courante,
                                description,date_creation,date_modification)
                               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,0,0,1,?,?,?)""",
                            (pid, cat_map[category], title.strip(), doc_type, reference, issuer, trade, zone,
                             doc_date.isoformat(), expiry.isoformat() if expiry else None, status, tags, confidentiality,
                             description, now, now),
                        )
                        rel, original = save_uploaded_file(uploaded, GED_DIR, prefix=f"p{pid}_d{doc_id}_v1_")
                        exec_sql(
                            """INSERT INTO ged_versions(document_id,numero_version,nom_fichier,chemin,type_mime,commentaire_version,date_ajout)
                               VALUES(?,?,?,?,?,?,?)""",
                            (doc_id, 1, original, rel, uploaded.type, "Version initiale", now),
                        )
                        st.success("Document ajouté à la GED.")
                        st.rerun()

        elif section=="Échéances":
            deadlines = qdf(
                """SELECT d.id, d.titre, COALESCE(c.nom,'Sans catégorie') categorie,
                   d.date_echeance, d.statut, d.reference
                   FROM ged_documents d LEFT JOIN ged_categories c ON c.id=d.categorie_id
                   WHERE d.projet_id=? AND d.archive=0 AND d.date_echeance IS NOT NULL AND d.date_echeance<>''
                   ORDER BY d.date_echeance""",
                (pid,),
            )
            if deadlines.empty:
                st.info("Aucune échéance documentaire enregistrée.")
            else:
                deadlines["jours_restants"] = (pd.to_datetime(deadlines["date_echeance"]) - pd.Timestamp(date.today())).dt.days
                deadlines["alerte"] = deadlines["jours_restants"].apply(lambda x: "Échue" if x < 0 else ("Urgent" if x <= 30 else "À surveiller"))
                nav.selectable(deadlines,key=f"ged_deadlines_{pid}",on_pick=nav.open_ged_document)

        elif section=="Catégories":
            st.subheader("Catégories documentaires")
            cats_all = qdf("SELECT * FROM ged_categories ORDER BY ordre, nom")
            nav.selectable(cats_all,key="ged_categories",target="ged_cat_edit_select")
            c1, c2, c3 = st.columns([2, 2, 1])
            new_name = c1.text_input("Nouvelle catégorie")
            new_desc = c2.text_input("Description")
            new_order = c3.number_input("Ordre", min_value=0, value=int(cats_all["ordre"].max() + 1) if not cats_all.empty else 1)
            if st.button("Ajouter la catégorie"):
                if not new_name.strip():
                    st.error("Le nom est obligatoire.")
                else:
                    try:
                        exec_sql("INSERT INTO ged_categories(nom,description,ordre,actif) VALUES(?,?,?,1)", (new_name.strip(), new_desc, int(new_order)))
                        st.success("Catégorie ajoutée.")
                        st.rerun()
                    except sqlite3.IntegrityError:
                        st.error("Cette catégorie existe déjà.")
            if not cats_all.empty:
                labels={int(r.id):r.nom for r in cats_all.itertuples()}
                selected_cat = nav.choose("Catégorie à modifier",labels,"ged_cat_edit_select",formatter=labels.get)
                row = cats_all[cats_all["id"] == selected_cat].iloc[0]
                e1, e2, e3 = st.columns([2, 2, 1])
                edit_name = e1.text_input("Nom", row["nom"], key=f"ged_cat_edit_name_{selected_cat}")
                edit_desc = e2.text_input("Description", row["description"] or "", key=f"ged_cat_edit_desc_{selected_cat}")
                edit_order = e3.number_input("Ordre", min_value=0, value=int(row["ordre"] or 0), key=f"ged_cat_edit_order_{selected_cat}")
                col_a, col_b = st.columns(2)
                if col_a.button("Enregistrer la catégorie"):
                    try:
                        exec_sql("UPDATE ged_categories SET nom=?, description=?, ordre=? WHERE id=?", (edit_name.strip(), edit_desc, int(edit_order), int(row["id"])))
                        st.success("Catégorie modifiée.")
                        st.rerun()
                    except sqlite3.IntegrityError:
                        st.error("Ce nom de catégorie existe déjà.")
                if col_b.button("Activer / désactiver"):
                    exec_sql("UPDATE ged_categories SET actif=? WHERE id=?", (0 if int(row["actif"]) else 1, int(row["id"])))
                    st.rerun()

elif page == "Comptabilité":
    st.header("Comptabilité du projet")
    st.caption("Suivi des achats, dépenses, TVA, règlements et comparaison entre budget et réalisé.")
    options = project_options()
    if not options:
        st.warning("Créez d’abord un projet.")
        st.stop()

    project_label = active_project_label(options)
    pid = options[project_label]
    budget = qdf(
        """SELECT corps_metier, SUM(quantite*prix_unitaire*coefficient) budget_ht
        FROM lignes WHERE projet_id=? GROUP BY corps_metier""", (pid,)
    )
    actual = qdf(
        """SELECT corps_metier, SUM(montant_ht) realise_ht, SUM(montant_tva) tva,
        SUM(montant_ttc) realise_ttc,
        SUM(CASE WHEN statut='Payé' THEN montant_ttc ELSE 0 END) paye_ttc,
        SUM(CASE WHEN statut<>'Payé' THEN montant_ttc ELSE 0 END) reste_ttc
        FROM depenses_reelles WHERE projet_id=? GROUP BY corps_metier""", (pid,)
    )
    comparison = pd.merge(budget, actual, on="corps_metier", how="outer").fillna(0)
    if not comparison.empty:
        comparison["ecart_ht"] = comparison["budget_ht"] - comparison["realise_ht"]
        comparison["taux_consommation"] = comparison.apply(
            lambda r: (r["realise_ht"] / r["budget_ht"] * 100) if r["budget_ht"] else 0, axis=1
        )

    total_budget = float(comparison["budget_ht"].sum()) if not comparison.empty else 0.0
    total_realise = float(comparison["realise_ht"].sum()) if not comparison.empty else 0.0
    total_ttc = float(comparison["realise_ttc"].sum()) if not comparison.empty else 0.0
    total_reste = float(comparison["reste_ttc"].sum()) if not comparison.empty else 0.0
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Budget HT", money(total_budget))
    c2.metric("Réalisé HT", money(total_realise), delta=money(total_realise-total_budget))
    c3.metric("Dépenses TTC", money(total_ttc))
    c4.metric("Reste à payer", money(total_reste))

    tab_dashboard, tab_payments, tab_compare, tab_suppliers = st.tabs([
        "🧾 Achats / dépenses", "💳 Règlements",
        "⚖️ Budget vs réalisé", "🏢 Fournisseurs"
    ])
    tab_expenses=tab_dashboard

    with tab_dashboard:
        expenses = qdf(
            """SELECT id,date_piece,date_echeance,corps_metier,zone,fournisseur,reference,libelle,
            montant_ht,taux_tva,montant_tva,montant_ttc,statut,date_reglement,mode_reglement
            FROM depenses_reelles WHERE projet_id=? ORDER BY date_piece DESC,id DESC""", (pid,)
        )
        if expenses.empty:
            st.info("Aucune dépense réelle enregistrée.")
        else:
            overdue = expenses[(expenses["statut"] != "Payé") & expenses["date_echeance"].notna() & (expenses["date_echeance"] < date.today().isoformat())]
            if not overdue.empty:
                st.warning(f"{len(overdue)} échéance(s) dépassée(s), pour {money(overdue['montant_ttc'].sum())} TTC.")
            nav.selectable(expenses,key=f"expenses_{pid}",target="expense_edit_select",extra={"expense_action":"Modifier / supprimer"},column_config={
                "montant_ht": st.column_config.NumberColumn("HT", format="%.2f €"),
                "montant_tva": st.column_config.NumberColumn("TVA", format="%.2f €"),
                "montant_ttc": st.column_config.NumberColumn("TTC", format="%.2f €"),
            })

    with tab_expenses:
        mode = st.radio("Action", ["Modifier / supprimer", "Ajouter une dépense"], horizontal=True, key="expense_action",index=0 if not expenses.empty else 1)
        corps_names = get_corps_metiers()["nom"].tolist()
        supplier_df = qdf("SELECT nom FROM fournisseurs WHERE actif=1 ORDER BY nom")
        suppliers = supplier_df["nom"].tolist() if not supplier_df.empty else []
        if mode == "Ajouter une dépense":
            with st.form("expense_add", clear_on_submit=True):
                c1, c2, c3 = st.columns(3)
                date_piece_v = c1.date_input("Date de la pièce", value=date.today())
                date_due = c2.date_input("Date d’échéance", value=date.today())
                corps = c3.selectbox("Corps de métier", corps_names)
                zone = c1.text_input("Pièce / zone")
                fournisseur = c2.selectbox("Fournisseur", ["— Saisie libre —"] + suppliers)
                fournisseur_libre = c3.text_input("Fournisseur libre")
                reference = c1.text_input("N° facture / référence")
                libelle = c2.text_input("Libellé *")
                montant_ht = c3.number_input("Montant HT", min_value=0.0, step=10.0)
                taux_tva = c1.selectbox("Taux de TVA (%)", [0.0, 5.5, 10.0, 20.0], index=3)
                statut = c2.selectbox("Statut", ["À payer", "Partiellement payé", "Payé"])
                mode_reglement = c3.selectbox("Mode de règlement", ["", "Virement", "Carte bancaire", "Chèque", "Prélèvement", "Espèces", "Autre"])
                date_payment = c1.date_input("Date de règlement", value=date.today())
                commentaire = st.text_area("Commentaire")
                justificatif = st.file_uploader("Facture ou justificatif", type=["pdf","png","jpg","jpeg","docx","xlsx","xls"], key="expense_file")
                if st.form_submit_button("Enregistrer la dépense", type="primary"):
                    if not libelle.strip():
                        st.error("Le libellé est obligatoire.")
                    else:
                        supplier_name = fournisseur_libre.strip() if fournisseur == "— Saisie libre —" else fournisseur
                        montant_tva = montant_ht * float(taux_tva) / 100
                        montant_ttc = montant_ht + montant_tva
                        chemin = nom_fichier = None
                        if justificatif:
                            chemin, nom_fichier = save_uploaded_file(justificatif, ACCOUNTING_DIR, "compta_")
                        exec_sql(
                            """INSERT INTO depenses_reelles(projet_id,date_piece,date_echeance,corps_metier,zone,fournisseur,reference,libelle,montant_ht,taux_tva,montant_tva,montant_ttc,statut,date_reglement,mode_reglement,commentaire,chemin_justificatif,nom_justificatif,date_creation)
                            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (pid,date_piece_v.isoformat(),date_due.isoformat(),corps,zone.strip(),supplier_name,reference.strip(),libelle.strip(),montant_ht,taux_tva,montant_tva,montant_ttc,statut,date_payment.isoformat() if statut=="Payé" else None,mode_reglement,commentaire.strip(),chemin,nom_fichier,datetime.now().isoformat())
                        )
                        st.success("Dépense enregistrée.")
                        st.rerun()
        else:
            expenses = qdf("SELECT * FROM depenses_reelles WHERE projet_id=? ORDER BY date_piece DESC,id DESC", (pid,))
            if expenses.empty:
                st.info("Aucune dépense à modifier.")
            else:
                labels = {int(r.id):f"#{r.id} | {r.date_piece} | {r.fournisseur or '-'} | {r.libelle} | {money(r.montant_ttc)}" for r in expenses.itertuples()}
                eid = nav.choose("Dépense",labels,"expense_edit_select",formatter=labels.get)
                row = expenses[expenses.id == eid].iloc[0]
                with st.form(f"expense_edit_{pid}_{eid}"):
                    c1, c2, c3 = st.columns(3)
                    date_piece_v = c1.date_input("Date de la pièce", value=optional_date(row["date_piece"]))
                    due_value = optional_date(row["date_echeance"])
                    date_due = c2.date_input("Date d’échéance", value=due_value)
                    corps = c3.selectbox("Corps de métier", corps_names, index=corps_names.index(row["corps_metier"]) if row["corps_metier"] in corps_names else 0)
                    zone = c1.text_input("Pièce / zone", value=norm(row["zone"]))
                    fournisseur = c2.text_input("Fournisseur", value=norm(row["fournisseur"]))
                    reference = c3.text_input("Référence", value=norm(row["reference"]))
                    libelle = c1.text_input("Libellé", value=norm(row["libelle"]))
                    montant_ht = c2.number_input("Montant HT", min_value=0.0, value=float(row["montant_ht"] or 0), step=10.0)
                    taux_options = [0.0, 5.5, 10.0, 20.0]
                    current_tva = float(row["taux_tva"] or 0)
                    taux_tva = c3.selectbox("TVA (%)", taux_options, index=taux_options.index(current_tva) if current_tva in taux_options else 0)
                    status_options = ["À payer", "Partiellement payé", "Payé"]
                    statut = c1.selectbox("Statut", status_options, index=status_options.index(row["statut"]) if row["statut"] in status_options else 0)
                    mode_reglement = c2.text_input("Mode de règlement", value=norm(row["mode_reglement"]))
                    payment_value = optional_date(row["date_reglement"])
                    date_payment = c3.date_input("Date de règlement", value=payment_value)
                    commentaire = st.text_area("Commentaire", value=norm(row["commentaire"]))
                    if st.form_submit_button("Enregistrer les modifications", type="primary"):
                        tva = montant_ht * float(taux_tva) / 100
                        ttc = montant_ht + tva
                        exec_sql("""UPDATE depenses_reelles SET date_piece=?,date_echeance=?,corps_metier=?,zone=?,fournisseur=?,reference=?,libelle=?,montant_ht=?,taux_tva=?,montant_tva=?,montant_ttc=?,statut=?,date_reglement=?,mode_reglement=?,commentaire=? WHERE id=?""",
                            (date_piece_v.isoformat(),date_due.isoformat(),corps,zone.strip(),fournisseur.strip(),reference.strip(),libelle.strip(),montant_ht,taux_tva,tva,ttc,statut,date_payment.isoformat() if statut=="Payé" else None,mode_reglement.strip(),commentaire.strip(),eid))
                        st.success("Dépense modifiée.")
                        st.rerun()
                if norm(row["chemin_justificatif"]):
                    st.markdown("**Justificatif associé**")
                    attachment_download_and_preview(norm(row["chemin_justificatif"]), norm(row["nom_justificatif"]) or "justificatif", f"accounting_{eid}")
                confirm = st.checkbox("Confirmer la suppression", key=f"expense_delete_confirm_{eid}")
                if st.button("Supprimer cette dépense", disabled=not confirm):
                    delete_stored_file(norm(row["chemin_justificatif"]))
                    exec_sql("DELETE FROM depenses_reelles WHERE id=?", (eid,))
                    st.success("Dépense supprimée.")
                    st.rerun()

    with tab_payments:
        unpaid = qdf("SELECT * FROM depenses_reelles WHERE projet_id=? AND statut<>'Payé' ORDER BY date_echeance,date_piece", (pid,))
        if unpaid.empty:
            st.success("Toutes les dépenses sont réglées.")
        else:
            nav.selectable(unpaid[["id","date_echeance","fournisseur","reference","libelle","montant_ttc","statut"]],key=f"unpaid_{pid}",target="payment_select", column_config={"montant_ttc": st.column_config.NumberColumn("TTC", format="%.2f €")})
            labels = {int(r.id):f"#{r.id} | {r.fournisseur or '-'} | {r.libelle} | {money(r.montant_ttc)}" for r in unpaid.itertuples()}
            eid = nav.choose("Dépense à régler",labels,"payment_select",formatter=labels.get)
            c1, c2 = st.columns(2)
            payment_date = c1.date_input("Date du règlement", value=date.today(), key=f"payment_date_{eid}")
            payment_mode = c2.selectbox("Mode", ["Virement","Carte bancaire","Chèque","Prélèvement","Espèces","Autre"], key=f"payment_mode_{eid}")
            if st.button("Marquer comme payée", type="primary"):
                exec_sql("UPDATE depenses_reelles SET statut='Payé',date_reglement=?,mode_reglement=? WHERE id=?", (payment_date.isoformat(), payment_mode, eid))
                st.success("Règlement enregistré.")
                st.rerun()

    with tab_compare:
        if comparison.empty:
            st.info("Aucune donnée budgétaire ou réalisée.")
        else:
            display = comparison[["corps_metier","budget_ht","realise_ht","ecart_ht","taux_consommation","realise_ttc","paye_ttc","reste_ttc"]].copy()
            max_progress = max(100.0, float(display["taux_consommation"].max()))
            st.dataframe(display, use_container_width=True, hide_index=True, column_config={
                "budget_ht": st.column_config.NumberColumn("Budget HT", format="%.2f €"),
                "realise_ht": st.column_config.NumberColumn("Réalisé HT", format="%.2f €"),
                "ecart_ht": st.column_config.NumberColumn("Solde budget HT", format="%.2f €"),
                "taux_consommation": st.column_config.ProgressColumn("Budget consommé", format="%.1f %%", min_value=0, max_value=max_progress),
                "realise_ttc": st.column_config.NumberColumn("Réalisé TTC", format="%.2f €"),
                "paye_ttc": st.column_config.NumberColumn("Payé TTC", format="%.2f €"),
                "reste_ttc": st.column_config.NumberColumn("Reste TTC", format="%.2f €"),
            })
            st.bar_chart(display.set_index("corps_metier")[["budget_ht","realise_ht"]])
            csv = display.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig")
            st.download_button("Exporter la comparaison CSV", csv, file_name=f"budget_realise_{pid}.csv", mime="text/csv")

    with tab_suppliers:
        with st.form("supplier_add", clear_on_submit=True):
            c1, c2 = st.columns(2)
            name = c1.text_input("Nom du fournisseur *")
            email = c2.text_input("E-mail")
            phone = c1.text_input("Téléphone")
            address = c2.text_input("Adresse")
            comment = st.text_area("Commentaire")
            if st.form_submit_button("Ajouter le fournisseur"):
                if not name.strip():
                    st.error("Le nom est obligatoire.")
                else:
                    try:
                        exec_sql("INSERT INTO fournisseurs(nom,email,telephone,adresse,commentaire,actif) VALUES(?,?,?,?,?,1)", (name.strip(),email.strip(),phone.strip(),address.strip(),comment.strip()))
                        st.success("Fournisseur ajouté.")
                        st.rerun()
                    except sqlite3.IntegrityError:
                        st.error("Ce fournisseur existe déjà.")
        suppliers_df = qdf("SELECT * FROM fournisseurs ORDER BY actif DESC,nom")
        if not suppliers_df.empty:
            nav.selectable(suppliers_df,key="accounting_suppliers",target="supplier_edit_pick",extra={"beram_page":"Référentiels","referential_section":"Fournisseurs"})

elif page == "Rapports":
    st.header("Synthèse, rapport PDF et envoi par e-mail")
    options = project_options()
    if not options:
        st.warning("Aucun projet disponible.")
        st.stop()
    choice = active_project_label(options)
    pid = options[choice]
    project, synthese, detail, base, imp, total = project_summary(pid)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Sous-total HT", money(base))
    c2.metric("Imprévus", money(imp))
    c3.metric("Total projet HT", money(total))
    c4.metric("Coût HT / m²", money(total / float(project["surface"])) if float(project["surface"] or 0) else "—")
    if not synthese.empty:
        st.subheader("Synthèse par corps de métier")
        st.dataframe(synthese, use_container_width=True, hide_index=True, column_config={"total_ht": st.column_config.NumberColumn("Montant HT", format="%.2f €")})
        st.bar_chart(synthese.set_index("corps_metier"))
    st.subheader("Détail")
    st.dataframe(detail, use_container_width=True, hide_index=True, column_config={"prix_unitaire": st.column_config.NumberColumn("PU HT", format="%.2f €"), "total_ht": st.column_config.NumberColumn("Total HT", format="%.2f €")})

    st.subheader("Options du rapport")
    copt1,copt2=st.columns(2)
    include_tech=copt1.checkbox("Inclure les fiches techniques des articles utilisés",value=False)
    include_quotes=copt2.checkbox("Inclure la liste et les pièces PDF des devis externes",value=True)
    pdf_bytes = generate_pdf(pid, include_tech_sheets=include_tech, include_quote_attachments=include_quotes)
    filename = f"rapport_chiffrage_{pid}_{date.today().isoformat()}.pdf"
    csv = detail.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig")
    excel_bytes = generate_excel_report(pid)
    docx_bytes = generate_docx_report(pid)
    c1, c2, c3, c4 = st.columns(4)
    c1.download_button("Rapport PDF", pdf_bytes, file_name=filename, mime="application/pdf", type="primary")
    c2.download_button("Rapport Word", docx_bytes, file_name=f"rapport_chiffrage_{pid}.docx", mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    c3.download_button("Rapport Excel", excel_bytes, file_name=f"rapport_chiffrage_{pid}.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    c4.download_button("Détail CSV", csv, file_name=f"chiffrage_projet_{pid}.csv", mime="text/csv")

    with st.expander("Envoyer le rapport par e-mail"):
        st.caption("L’envoi utilise les paramètres SMTP définis dans Administration > Paramètres e-mail.")
        with st.form("email_report"):
            recipient = st.text_input("Destinataire *")
            subject = st.text_input("Objet", value=f"Rapport de chiffrage - {project['nom']}")
            body = st.text_area("Message", value=f"Bonjour,\n\nVeuillez trouver ci-joint le rapport de chiffrage du projet {project['nom']}.\n\nCordialement")
            if st.form_submit_button("Envoyer le PDF par e-mail", type="primary"):
                if "@" not in recipient:
                    st.error("Veuillez saisir une adresse e-mail valide.")
                else:
                    try:
                        send_report_email(recipient.strip(), subject.strip(), body, pdf_bytes, filename)
                        st.success("Rapport envoyé par e-mail.")
                    except Exception as exc:
                        st.error(f"Échec de l’envoi : {exc}")

elif page == "Import Excel":
    st.header("Import Excel de la base d’articles")
    st.write("Format attendu : feuille **BDDArticles**, en-têtes sur la ligne 2, comme dans le fichier d’origine.")
    up = st.file_uploader("Sélectionner un fichier Excel", type=["xlsx"])
    if up and st.button("Importer dans la base", type="primary"):
        temp = io.BytesIO(up.getvalue())
        con = db()
        try:
            n = importer_excel(con, temp)
            if not CLOUD: init_catalogue()
            with con: refs.init(con); v15.init(con)
        finally:
            con.close()
        st.success(f"Import terminé : {n} nouvel(le)(s) article(s) ajouté(e)(s). Les doublons exacts ont été ignorés.")

elif page == "Paramètres e-mail":
    st.header("Paramètres d’envoi par e-mail")
    st.warning("En mode hébergé, configurez le mot de passe SMTP uniquement dans les Secrets Streamlit [smtp]. En mode local, utilisez un mot de passe d’application dédié.")
    security_options = ["STARTTLS", "SSL/TLS"] if CLOUD else ["STARTTLS", "SSL/TLS", "Aucune"]
    current_security = get_setting("smtp_security", "STARTTLS")
    current_index = security_options.index(current_security) if current_security in security_options else 0
    with st.form("smtp_settings"):
        c1, c2 = st.columns(2)
        host = c1.text_input("Serveur SMTP", value=get_setting("smtp_host"), placeholder="smtp.office365.com")
        port = c2.number_input("Port", min_value=1, max_value=65535, value=int(get_setting("smtp_port", "587") or 587), step=1)
        username = c1.text_input("Identifiant SMTP", value=get_setting("smtp_username"))
        password = c2.text_input("Mot de passe / mot de passe d’application", value="" if CLOUD else get_setting("smtp_password"), type="password",disabled=CLOUD)
        sender = c1.text_input("Adresse expéditeur", value=get_setting("smtp_sender"))
        security = c2.selectbox("Sécurité", security_options, index=current_index)
        if st.form_submit_button("Enregistrer les paramètres", type="primary"):
            set_setting("smtp_host", host.strip())
            set_setting("smtp_port", int(port))
            set_setting("smtp_username", username.strip())
            set_setting("smtp_password", password)
            set_setting("smtp_sender", sender.strip())
            set_setting("smtp_security", security)
            st.success("Paramètres enregistrés.")


elif page == "Tests V16" and not PRODUCTION:
    st.header("Recette V16 — environnement de test")
    st.info("La recette utilise exclusivement beram_v16_qa et des pièces fictives. Les données de beram_v16_test ne sont pas modifiées. L’envoi SMTP réel n’est pas déclenché.")
    if not CLOUD: st.warning("Connectez Supabase pour lancer la recette PostgreSQL.")
    else:
        full_qa=st.button("Lancer la recette complète", key="run_v16_qa",type="primary")
        accounting_qa=st.button("Vérifier la correction Comptabilité", key="run_v16_accounting")
    if CLOUD and (full_qa or accounting_qa):
        import qa_v16
        live_progress=st.empty()
        def update_qa(results):
            st.session_state["v16_qa_results"]=results
            live_progress.info(f"{len(results)} contrôles enregistrés — dernier : {results[-1][0]} ({results[-1][1]})")
        with st.spinner("Tests métier et interfaces en cours — plusieurs minutes possibles…"):
            try: st.session_state["v16_qa_results"]=(qa_v16.run_accounting_ui if accounting_qa else qa_v16.run_business)(globals(),PG_CONFIG,section_secrets('storage'),update_qa)
            except Exception as exc: st.error("Recette interrompue : "+str(exc)[:250])
    if st.session_state.get("v16_qa_results"):
        data=pd.DataFrame(st.session_state["v16_qa_results"],columns=["Contrôle","Résultat","Observation"])
        st.metric("Contrôles réussis",f"{sum(data.Résultat=='OK')}/{len(data)}")
        st.dataframe(data,use_container_width=True,hide_index=True)
        for label,status,observation in st.session_state["v16_qa_results"]:
            if status!="OK":st.error(label+" : "+observation)
        st.download_button("Rapport de recette CSV",data.to_csv(index=False,sep=';').encode('utf-8-sig'),file_name="recette_beram_v16.csv")
