"""Sauvegarde complète de BERAM dans un fichier ZIP, contrôle d'une sauvegarde et export Excel.

Le ZIP contient toutes les tables (donnees/*.json, sans perte), les documents et photos (documents/),
un classeur Excel lisible, et manifeste.json avec l'empreinte de chaque fichier.
La lecture se fait dans une seule transaction : la sauvegarde est cohérente même si quelqu'un travaille.
Restauration : restaurer_sauvegarde.py, à la racine du dépôt.
"""
import hashlib
import io
import json
import os
import sqlite3
import tempfile
import zipfile
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import db_v16 as database
import rapports
from file_store_v16 import clean_key

FORMAT = 1
RAPPEL = 7  # jours
CLE = 'derniere_sauvegarde'
EXCEL = 'BERAM_donnees.xlsx'
SECRETS = {('parametres', 'smtp_password')}  # jamais copiés
LISEZMOI = """SAUVEGARDE BERAM CONSTRUCTION

BERAM_donnees.xlsx : vos données principales, à ouvrir avec Excel.
documents/         : vos documents, justificatifs et photos.
donnees/           : la copie exacte de toutes les tables, pour une restauration.
manifeste.json     : la liste des fichiers et leur empreinte de contrôle.

Gardez ce ZIP tel quel, sans le modifier : il sert à restaurer BERAM.
Il contient toutes vos données et n'est pas protégé par un mot de passe : rangez-le dans un endroit privé.
Les mots de passe ne sont pas inclus.
Pour restaurer : restaurer_sauvegarde.py, dans le dépôt GitHub de l'application.
"""


def maintenant(): return datetime.now(ZoneInfo('Europe/Paris'))
def environnement(): return os.environ.get('BERAM_ENVIRONNEMENT') or ('production' if os.environ.get('BERAM_PRODUCTION') == '1' else 'test')
def empreinte(b): return hashlib.sha256(b).hexdigest()


def taille(n):
    return f'{n / 1048576:.1f} Mo'.replace('.', ',') if n >= 1048576 else f'{max(1, round(n / 1024))} Ko'


def ouvrir(db):
    """Connexion en lecture seule, figée à un instant donné."""
    con = db()
    if getattr(con, 'is_postgres', False): con.raw.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
    else: con.execute('BEGIN')
    return con


def tables(con):
    if getattr(con, 'is_postgres', False):
        lignes = con.execute("SELECT tablename FROM pg_catalog.pg_tables WHERE schemaname=? ORDER BY tablename", (con.schema,)).fetchall()
    else:
        lignes = con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
    return [x[0] for x in lignes]


def lire_table(con, nom):
    colonnes = '*' if nom != 'documents_binaires' else 'chemin,sha256,mime,cree_le'
    cur = con.execute(f'SELECT {colonnes} FROM "{nom}"')
    noms = [c[0] for c in cur.description]
    lignes = [list(x) for x in cur.fetchall()]
    if nom == 'parametres': lignes = [x for x in lignes if (nom, x[noms.index('cle')]) not in SECRETS]
    lignes = [[v.isoformat() if isinstance(v, (date, datetime)) else v for v in x] for x in lignes]
    return noms, sorted(lignes, key=lambda x: json.dumps(x[0]) if not isinstance(x[0], (int, float)) else f'{x[0]:020}')


def references(contenu):
    """Fichiers cités par les tables : {chemin: [table, ...]}."""
    cites = {}
    for nom, (colonnes, lignes) in contenu.items():
        if nom == 'documents_binaires': continue
        for i, c in enumerate(colonnes):
            if c == 'chemin' or c.endswith('_chemin') or c.startswith('chemin_'):
                for ligne in lignes:
                    if ligne[i]: cites.setdefault(str(ligne[i]), set()).add(nom)
    return cites


def creer(db, store, suivi=lambda part, texte: None):
    """Retourne (octets du ZIP, manifeste). Le ZIP est relu et contrôlé avant d'être rendu."""
    quand = maintenant()
    con = ouvrir(db)
    sortie = tempfile.TemporaryFile()
    fichiers, manquants = {}, []
    try:
        with zipfile.ZipFile(sortie, 'w', zipfile.ZIP_DEFLATED) as z:
            def ajouter(nom, octets, compresse=True):
                info = zipfile.ZipInfo(nom, quand.timetuple()[:6])
                info.compress_type = zipfile.ZIP_DEFLATED if compresse else zipfile.ZIP_STORED
                z.writestr(info, octets)
                fichiers[nom] = {'sha256': empreinte(octets), 'octets': len(octets)}
            contenu = {}
            noms = tables(con)
            for i, nom in enumerate(noms):
                suivi(i / len(noms) * .3, 'Lecture des données')
                contenu[nom] = lire_table(con, nom)
                ajouter(f'donnees/{nom}.json', json.dumps({'colonnes': contenu[nom][0], 'lignes': contenu[nom][1]}, ensure_ascii=False, allow_nan=False).encode())
            suivi(.3, 'Préparation du classeur Excel')
            ajouter(EXCEL, exporter(con))

            cites, chemins, invalides = references(contenu), {}, []
            for c in list(cites) + [x[0] for x in contenu.get('documents_binaires', ([], []))[1]]:
                try: chemins.setdefault(clean_key(c), set()).update(cites.get(c, ()))
                except ValueError: invalides.append(c)
            en_base = getattr(con, 'is_postgres', False)
            for i, chemin in enumerate(sorted(chemins)):
                suivi(.4 + i / len(chemins) * .4, f'Documents et photos : {i + 1} sur {len(chemins)}')
                ligne = con.execute('SELECT contenu,sha256 FROM documents_binaires WHERE chemin=?', (chemin,)).fetchone() if en_base else None
                if ligne:
                    octets = bytes(ligne[0])
                    if empreinte(octets) != ligne[1]: raise ValueError(f'Le document {chemin} est endommagé dans la base.')
                else:
                    try: octets = store.get(chemin)
                    except FileNotFoundError:
                        manquants.append(chemin)
                        continue
                ajouter('documents/' + chemin, octets, chemin.lower().endswith(('.csv', '.txt', '.xls', '.doc')))
            manquants += invalides
            ajouter('LISEZMOI.txt', LISEZMOI.replace('\n', '\r\n').encode('utf-8-sig'))
            manifeste = {'application': 'BERAM Construction', 'format': FORMAT, 'date': quand.isoformat(timespec='seconds'), 'environnement': environnement(),
                         'tables': {n: len(c[1]) for n, c in contenu.items()}, 'fichiers_manquants': sorted(manquants), 'fichiers': fichiers}
            z.writestr(zipfile.ZipInfo('manifeste.json', quand.timetuple()[:6]), json.dumps(manifeste, ensure_ascii=False, indent=1).encode(), zipfile.ZIP_DEFLATED)
    finally:
        con.close()
    suivi(.85, 'Contrôle de la sauvegarde')
    verifier(sortie)
    sortie.seek(0)
    return sortie.read(), manifeste


def verifier(source):
    """Relit tout le ZIP. Lève ValueError si un fichier manque, est ajouté ou a changé. Retourne le manifeste."""
    try:
        with zipfile.ZipFile(source) as z:
            noms = z.namelist()
            if 'manifeste.json' not in noms: raise ValueError('Ce fichier n’est pas une sauvegarde BERAM.')
            m = json.loads(z.read('manifeste.json'))
            if m.get('application') != 'BERAM Construction': raise ValueError('Ce fichier n’est pas une sauvegarde BERAM.')
            if m.get('format') != FORMAT: raise ValueError('Cette sauvegarde vient d’une autre version de BERAM.')
            if len(noms) != len(set(noms)) or set(noms) - {'manifeste.json'} != set(m['fichiers']): raise ValueError('Sauvegarde incomplète ou modifiée : la liste des fichiers ne correspond pas.')
            for nom, attendu in m['fichiers'].items():
                if z.getinfo(nom).file_size != attendu['octets']: raise ValueError(f'Sauvegarde endommagée : {nom}.')
                octets = z.read(nom)
                if empreinte(octets) != attendu['sha256']: raise ValueError(f'Sauvegarde endommagée : {nom}.')
                if nom.startswith('donnees/') and len(json.loads(octets)['lignes']) != m['tables'].get(nom[8:-5]): raise ValueError(f'Sauvegarde endommagée : {nom}.')
            return m
    except (zipfile.BadZipFile, KeyError, TypeError, AttributeError, json.JSONDecodeError, NotImplementedError, RuntimeError, EOFError, OSError) as exc:
        if isinstance(exc, sqlite3.Error): raise
        raise ValueError('Fichier ZIP illisible ou endommagé.') from exc


# ---------- export Excel ----------
FEUILLES = {
    'Projets': ("SELECT id,nom,client,commune,surface,taux_imprevus,date_creation,commentaire FROM projets ORDER BY id",
        [('N°', 'n', 12), ('Projet', 't', 50), ('Client', 't', 40), ('Commune', 't', 35), ('Surface m²', 'n', 20), ('Imprévus %', 'n', 20), ('Créé le', 'd', 20), ('Commentaire', 't', 70)]),
    'Chiffrage': ("SELECT p.nom,l.corps_metier,l.zone,l.libelle,l.reference,l.fournisseur,l.quantite,l.unite,l.prix_unitaire,l.coefficient,l.quantite*l.prix_unitaire*l.coefficient,l.commentaire FROM lignes l LEFT JOIN projets p ON p.id=l.projet_id ORDER BY l.projet_id,l.corps_metier,l.id",
        [('Projet', 't', 40), ('Corps de métier', 't', 40), ('Pièce', 't', 30), ('Désignation', 't', 80), ('Référence', 't', 40), ('Fournisseur', 't', 40), ('Quantité', 'n', 18), ('Unité', 't', 15), ('PU HT', 'e', 25), ('Coef.', 'n', 15), ('Total HT', 'e', 28), ('Commentaire', 't', 60)]),
    'Dépenses': ("SELECT p.nom,d.date_piece,d.date_echeance,d.corps_metier,d.zone,d.fournisseur,d.reference,d.libelle,d.montant_ht,d.taux_tva,d.montant_tva,d.montant_ttc,d.statut,d.date_reglement,d.mode_reglement,d.nom_justificatif,d.commentaire FROM depenses_reelles d LEFT JOIN projets p ON p.id=d.projet_id ORDER BY d.date_piece,d.id",
        [('Projet', 't', 40), ('Date', 'd', 20), ('Échéance', 'd', 20), ('Corps de métier', 't', 40), ('Pièce', 't', 25), ('Fournisseur', 't', 40), ('Référence', 't', 35), ('Libellé', 't', 60), ('HT', 'e', 25), ('TVA %', 'n', 15), ('TVA', 'e', 25), ('TTC', 'e', 25), ('Statut', 't', 28), ('Réglé le', 'd', 20), ('Mode', 't', 25), ('Justificatif', 't', 45), ('Commentaire', 't', 60)]),
    'Devis externes': ("SELECT p.nom,d.corps_metier,d.zone,d.fournisseur,d.reference,d.objet,d.montant_ht,d.date_ajout,d.commentaire FROM devis_externes d LEFT JOIN projets p ON p.id=d.projet_id ORDER BY d.projet_id,d.id",
        [('Projet', 't', 40), ('Corps de métier', 't', 40), ('Pièce', 't', 25), ('Fournisseur', 't', 40), ('Référence', 't', 35), ('Objet', 't', 70), ('Montant HT', 'e', 28), ('Ajouté le', 'd', 20), ('Commentaire', 't', 60)]),
    'Documents': ("SELECT p.nom,c.nom,g.titre,g.type_document,g.reference,g.emetteur,g.date_document,g.date_echeance,g.statut,g.archive,v.nom_fichier FROM ged_documents g LEFT JOIN projets p ON p.id=g.projet_id LEFT JOIN ged_categories c ON c.id=g.categorie_id LEFT JOIN ged_versions v ON v.document_id=g.id AND v.numero_version=g.version_courante ORDER BY g.id",
        [('Projet', 't', 40), ('Catégorie', 't', 40), ('Titre', 't', 60), ('Type', 't', 30), ('Référence', 't', 35), ('Émetteur', 't', 40), ('Date', 'd', 20), ('Échéance', 'd', 20), ('Statut', 't', 25), ('Archivé', 'b', 15), ('Fichier', 't', 60)]),
    'Articles': ("SELECT a.reference_interne,g.nom,a.article,a.designation,a.reference,a.dimensions,a.marque,c.nom,a.corps_metier,a.fournisseur,a.prix_unitaire,a.unite,a.actif FROM articles a LEFT JOIN article_generiques g ON g.id=a.generique_id LEFT JOIN article_categories c ON c.id=a.categorie_id ORDER BY a.id",
        [('Code', 't', 25), ('Article générique', 't', 55), ('Article', 't', 55), ('Désignation', 't', 50), ('Référence', 't', 70), ('Dimensions', 't', 35), ('Marque', 't', 25), ('Catégorie', 't', 35), ('Corps de métier', 't', 40), ('Fournisseur', 't', 40), ('PU HT', 'e', 25), ('Unité', 't', 15), ('Actif', 'b', 12)]),
    'Articles génériques': ("SELECT g.code,g.nom,c.nom,g.corps_metier,g.description FROM article_generiques g LEFT JOIN article_categories c ON c.id=g.categorie_id ORDER BY g.id",
        [('Code', 't', 25), ('Nom', 't', 80), ('Catégorie', 't', 40), ('Corps de métier', 't', 40), ('Description', 't', 70)]),
    'Tarifs fournisseurs': ("SELECT a.reference_interne,a.article,o.fournisseur,o.reference_fournisseur,o.designation_fournisseur,o.prix_unitaire,o.date_prix,o.actif FROM article_fournisseurs o LEFT JOIN articles a ON a.id=o.article_id ORDER BY o.article_id,o.id",
        [('Code article', 't', 25), ('Article', 't', 55), ('Fournisseur', 't', 40), ('Référence', 't', 70), ('Désignation', 't', 50), ('Prix HT', 'e', 25), ('Date du prix', 'd', 22), ('Actif', 'b', 12)]),
    'Fournisseurs': ("SELECT nom,actif FROM fournisseurs ORDER BY nom", [('Fournisseur', 't', 60), ('Actif', 'b', 12)]),
    'Ouvrages': ("SELECT o.code,o.nom,o.corps_metier,o.unite,o.description,c.libelle,c.quantite_unitaire,c.unite,c.prix_unitaire,c.coefficient FROM ouvrages o LEFT JOIN ouvrage_composants c ON c.ouvrage_id=o.id ORDER BY o.id,c.ordre,c.id",
        [('Code', 't', 25), ('Ouvrage', 't', 60), ('Corps de métier', 't', 40), ('Unité', 't', 15), ('Description', 't', 60), ('Composant', 't', 60), ('Quantité par unité', 'n', 28), ('Unité composant', 't', 25), ('PU HT', 'e', 25), ('Coef.', 'n', 15)]),
    'Stock': (None, None),
    'Mouvements de stock': ("SELECT m.date_mouvement,m.type_mouvement,s.designation,s.reference,m.quantite,m.emplacement_source,m.emplacement_destination,p.nom,m.responsable,m.reference_piece,m.commentaire FROM stock_mouvements m LEFT JOIN stock_articles s ON s.id=m.article_stock_id LEFT JOIN projets p ON p.id=m.projet_id ORDER BY m.date_mouvement,m.id",
        [('Date', 'd', 20), ('Type', 't', 30), ('Article', 't', 60), ('Référence', 't', 40), ('Quantité', 'n', 18), ('Départ', 't', 35), ('Destination', 't', 35), ('Projet', 't', 40), ('Responsable', 't', 30), ('Pièce', 't', 40), ('Commentaire', 't', 60)]),
}
STOCK = [('Type', 't', 22), ('Désignation', 't', 65), ('Référence', 't', 45), ('Catégorie', 't', 35), ('Emplacement', 't', 35), ('Quantité', 'n', 18), ('Unité', 't', 14), ('Minimum', 'n', 18), ('PU', 'e', 22), ('Valeur', 'e', 25), ('État', 't', 20), ('Marque', 't', 25), ('Modèle', 't', 25), ('N° de série', 't', 35), ('Acheté le', 'd', 20), ('Fin de garantie', 'd', 22), ('Actif', 'b', 12), ('Notes', 't', 90)]


def feuille(con, nom):
    from transfert_groupe import SOLDE
    sql, colonnes = FEUILLES[nom]
    if nom == 'Stock':
        colonnes = STOCK
        solde = '(' + SOLDE.replace('article_stock_id=?', 'article_stock_id=s.id') + ')'
        sql = f"""SELECT CASE WHEN type_stock='OUTILLAGE' THEN 'Outillage' ELSE 'Matériau' END,designation,reference,categorie,emplacement,{solde},unite,stock_minimal,prix_unitaire,
            {solde}*COALESCE(prix_unitaire,0),etat_outillage,marque,modele,numero_serie,date_achat,fin_garantie,actif,notes FROM stock_articles s ORDER BY type_stock,emplacement,designation"""
    cur = con.execute(sql)
    lignes = []
    for ligne in cur.fetchall():
        lignes.append([('Oui' if v else 'Non') if t == 'b' else rapports.jour(v) if t == 'd' else (None if v is None else float(v)) if t in 'en' else ('' if v is None else str(v))[:32000] for v, (_, t, _) in zip(tuple(ligne), colonnes)])
    return rapports.Table(nom, [(n, 't' if t == 'b' else t, w) for n, t, w in colonnes], lignes)


def exporter(con, choix=None):
    feuilles = [feuille(con, n) for n in (choix or FEUILLES)]
    infos = [('Environnement', environnement())]
    blocs = [('points', [f"{t.nom} : {rapports.pluriel(len(t.lignes), 'ligne')}" for t in feuilles])] + [('table', t) for t in feuilles]
    return rapports.en_excel(rapports.Rapport('Export BERAM', maintenant().strftime('%d/%m/%Y à %H:%M'), infos, blocs, ''), None)


# ---------- écran ----------
def age(valeur):
    """Nombre de jours depuis la dernière sauvegarde téléchargée, ou None."""
    try: return max(0, (maintenant() - datetime.fromisoformat(valeur)).days)
    except (TypeError, ValueError): return None


def mention(valeur):
    n = age(valeur)
    return '' if n is not None and n < RAPPEL else 'à sauvegarder'


def noter(ecrire, quand):
    ecrire(CLE, quand)
    st.session_state.pop('beram_cache', None)  # la mention du menu disparaît tout de suite


def page(db, store, lire, ecrire):
    st.header('Sauvegarde et export')
    derniere = lire(CLE)
    n = age(derniere)
    if n is None: st.warning('Aucune sauvegarde n’a encore été téléchargée.')
    else:
        texte = f"Dernière sauvegarde téléchargée le {datetime.fromisoformat(derniere):%d/%m/%Y à %H:%M}" + (' (aujourd’hui)' if not n else f" (il y a {rapports.pluriel(n, 'jour')})") + '.'
        (st.success if n < RAPPEL else st.warning)(texte)

    st.subheader('Sauvegarde complète')
    st.write('Un fichier ZIP avec toutes vos données, vos documents et vos photos. Rangez-le hors de BERAM : sur votre PC et, si possible, sur une clé USB ou un disque externe.')
    if st.button('Préparer la sauvegarde', type='primary', icon=':material/inventory:', key='sauvegarde_preparer'):
        st.session_state.pop('sauvegarde_zip', None)
        barre = st.progress(0., 'Préparation')
        try:
            octets, manifeste = creer(db, store, lambda part, texte: barre.progress(min(1., part), texte))
            st.session_state['sauvegarde_zip'] = (octets, manifeste)
        except (ValueError, OSError, sqlite3.Error) as exc: st.error(f'La sauvegarde n’a pas pu être créée. {exc}')
        finally: barre.empty()
    if 'sauvegarde_zip' in st.session_state:
        octets, m = st.session_state['sauvegarde_zip']
        quand = datetime.fromisoformat(m['date'])
        with st.container(border=True):
            st.markdown(f"**Sauvegarde prête et contrôlée**, préparée à {quand:%H:%M} ({taille(len(octets))})")
            st.caption(f"{rapports.pluriel(sum(m['tables'].values()), 'ligne')} dans {len(m['tables'])} tables, {rapports.pluriel(sum(x.startswith('documents/') for x in m['fichiers']), 'document ou photo', 'documents et photos')}.")
            if m['fichiers_manquants']:
                st.warning('Fichiers cités dans BERAM mais introuvables, donc absents de la sauvegarde : ' + ', '.join(x.replace('\\', '/').rsplit('/', 1)[-1] for x in m['fichiers_manquants']))
            st.download_button('Télécharger la sauvegarde', octets, f"sauvegarde_beram_{m['environnement']}_{quand:%Y-%m-%d_%Hh%M}.zip", 'application/zip', type='primary', icon=':material/download:', key='sauvegarde_telecharger',
                               on_click=noter, args=(ecrire, m['date']))
            st.caption('Ce fichier contient toutes vos données et n’a pas de mot de passe : gardez-le dans un endroit privé.')

    st.subheader('Exporter vers Excel')
    st.write('Pour consulter ou retravailler vos données. Cet export ne remplace pas la sauvegarde : il ne contient ni les documents ni les photos.')
    choix = st.multiselect('Données à exporter', list(FEUILLES), default=list(FEUILLES), key='export_choix', placeholder='Choisir')

    def produire():
        con = ouvrir(db)
        try: return exporter(con, choix)
        finally: con.close()
    st.download_button('Télécharger en Excel', produire, f"export_beram_{environnement()}_{maintenant():%Y-%m-%d}.xlsx", 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                       icon=':material/table_view:', disabled=not choix, on_click='ignore', key='export_excel')

    st.subheader('Contrôler une sauvegarde')
    st.write('Vérifie qu’un fichier de sauvegarde est complet et n’est pas endommagé. Rien n’est modifié dans BERAM.')
    recu = st.file_uploader('Fichier de sauvegarde', type=['zip'], key='sauvegarde_controle')
    if recu:
        try: m = verifier(recu)
        except ValueError as exc: st.error(str(exc))
        else:
            st.success(f"Sauvegarde valide : {m['environnement']}, {datetime.fromisoformat(m['date']):%d/%m/%Y à %H:%M}.")
            con = ouvrir(db)
            try: actuel = {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables(con)}
            finally: con.close()
            noms = {'projets': 'Projets', 'lignes': 'Lignes de chiffrage', 'depenses_reelles': 'Dépenses', 'ged_documents': 'Documents', 'articles': 'Articles', 'article_generiques': 'Articles génériques', 'article_fournisseurs': 'Tarifs fournisseurs', 'ouvrages': 'Ouvrages', 'stock_articles': 'Fiches de stock', 'stock_mouvements': 'Mouvements de stock'}
            st.dataframe(pd.DataFrame([{'Données': v, 'Dans la sauvegarde': m['tables'].get(k, 0), 'Dans BERAM maintenant': actuel.get(k, 0)} for k, v in noms.items()]), hide_index=True, height='content')
    st.caption('Pour restaurer une sauvegarde, utilisez l’outil prévu dans le dépôt GitHub (restaurer_sauvegarde.py). Cette opération remplace des données : elle n’est volontairement pas proposée ici.')
