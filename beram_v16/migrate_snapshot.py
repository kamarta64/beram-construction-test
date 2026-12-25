"""Import an authorized V15.2 SQLite snapshot into a fresh private V16 test schema.
Run manually after backup, never from ordinary Streamlit page. No credentials in Git.
Files referenced by legacy rows are verified and staged atomically in PostgreSQL.
A separate Storage copy may be completed and verified before production cutover.
"""
import argparse,sqlite3,os,hashlib,mimetypes
from pathlib import Path
from file_store_v16 import clean_key

TABLES=Path(__file__).with_name('schema_tables.txt').read_text().splitlines()
BASE_SEEDS={'corps_metiers','ged_categories','migration_offres_v10','article_categories','catalogue_meta','ref_unites'}
FILE_COLUMNS={'article_fiches':['chemin'],'article_photos':['chemin'],'devis_pieces':['chemin'],'ged_versions':['chemin'],'depenses_reelles':['chemin_justificatif'],'stock_articles':['photo_chemin'],'stock_mouvements':['justificatif_chemin']}

def read_snapshot(path):
    p=Path(path).resolve()
    if not p.is_file():raise FileNotFoundError(p.name)
    with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True) as src:
        db=sqlite3.connect(':memory:');src.backup(db)
    db.row_factory=sqlite3.Row
    assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok','SQLite corrompu'
    assert not db.execute('PRAGMA foreign_key_check').fetchall(),'Clés étrangères invalides dans la source'
    assert db.execute("SELECT 1 FROM catalogue_meta WHERE cle='migration15'").fetchone(),'Une base V15.2 migrée est requise'
    data={t:db.execute(f'SELECT * FROM {t}').fetchall() for t in TABLES}
    db.close();return data

def prepare_documents(data,root):
    root=Path(root).resolve();docs={}
    for t,cols in FILE_COLUMNS.items():
        for r in data[t]:
            for col in cols:
                if not r[col]:continue
                key=clean_key(r[col]);path=(root/key).resolve()
                if root not in path.parents or not path.is_file():raise FileNotFoundError('Pièce jointe manquante : '+key)
                content=path.read_bytes();docs[key]=(content,hashlib.sha256(content).hexdigest(),mimetypes.guess_type(key)[0])
    return docs

def transfer(snapshot, attachments_root, raw, schema='beram_v16_test', dry_run=True):
    import psycopg
    from psycopg import sql
    if schema not in ('beram_v16_test','beram_v16_qa'):raise ValueError('Schéma de test explicite requis')
    data=read_snapshot(snapshot);docs=prepare_documents(data,attachments_root);counts={t:len(v) for t,v in data.items()}
    if dry_run:return {'rows':counts,'documents':len(docs),'bytes':sum(len(v[0]) for v in docs.values()),'dry_run':True}
    with raw.transaction():
        cur=raw.cursor();cur.execute(sql.SQL('SET LOCAL search_path TO {}, pg_catalog').format(sql.Identifier(schema)))
        assert cur.execute('SELECT current_schema()').fetchone()[0]==schema
        # Guard: do not replace any existing project, article, movement or real metadata.
        for t in TABLES:
            if t not in BASE_SEEDS and cur.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(t))).fetchone()[0]:raise ValueError('Destination non vide : '+t)
        if cur.execute('SELECT count(*) FROM documents_binaires').fetchone()[0]:raise ValueError('Destination contient déjà des fichiers')
        cur.execute(sql.SQL('TRUNCATE {} RESTART IDENTITY').format(sql.SQL(',').join(sql.Identifier(t) for t in TABLES+['documents_binaires'])))
        cur.execute('SET CONSTRAINTS ALL DEFERRED')
        for t,rows in data.items():
            if not rows:continue
            cols=rows[0].keys();values=[tuple(r) for r in rows]
            if t=='parametres':values=[r for r in values if r[0]!='smtp_password']
            if values:cur.executemany(sql.SQL('INSERT INTO {} ({}) VALUES ({})').format(sql.Identifier(t),sql.SQL(',').join(map(sql.Identifier,cols)),sql.SQL(',').join(sql.Placeholder() for _ in cols)),values)
            if 'id' in cols and values:cur.execute('SELECT setval(pg_get_serial_sequence(%s,\'id\'),%s)',(t,max(r[cols.index('id')] for r in values)))
        cur.execute("INSERT INTO catalogue_meta(cle) VALUES('migration16') ON CONFLICT DO NOTHING")
        for k,(b,d,m) in docs.items():cur.execute('INSERT INTO documents_binaires(chemin,contenu,sha256,mime) VALUES(%s,%s,%s,%s)',(k,b,d,m))
        for t,n in counts.items():
            actual=cur.execute(sql.SQL('SELECT COUNT(*) FROM {}').format(sql.Identifier(t))).fetchone()[0]
            expected=n+(1 if t=='catalogue_meta' and not any(r['cle']=='migration16' for r in data[t]) else 0)-(sum(r['cle']=='smtp_password' for r in data[t]) if t=='parametres' else 0)
            assert actual==expected,(t,actual,expected)
        assert cur.execute('SELECT COUNT(*) FROM documents_binaires').fetchone()[0]==len(docs)
    return {'rows':counts,'documents':len(docs),'bytes':sum(len(v[0]) for v in docs.values()),'dry_run':False}

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('sqlite');ap.add_argument('racine_pieces_jointes');ap.add_argument('--apply',action='store_true');args=ap.parse_args()
    if not args.apply:print(transfer(args.sqlite,args.racine_pieces_jointes,None));raise SystemExit(0)
    import psycopg
    dsn=os.environ.get('BERAM_MIGRATION_DSN')
    if not dsn:raise SystemExit('BERAM_MIGRATION_DSN doit être configuré localement, jamais dans Git.')
    with psycopg.connect(dsn) as c: print(transfer(args.sqlite,args.racine_pieces_jointes,c,dry_run=False))
