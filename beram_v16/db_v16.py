"""SQLite-compatible interface for the legacy BERAM business code, on real PostgreSQL.
Only fixed repository SQL is translated; values are always bound as parameters.
"""
from pathlib import Path
import math
import re
import sqlite3
import threading
import logging
from functools import lru_cache

_POOLS={}
_POOL_LOCK=threading.Lock()

# Tables with automatically generated integer IDs (all other inserts lack RETURNING).
IDENTITY = frozenset('articles article_fournisseurs projets lignes ouvrages ouvrage_composants corps_metiers article_fiches devis_externes devis_pieces depenses_reelles fournisseurs ged_categories ged_documents ged_versions stock_articles stock_mouvements stock_inventaires stock_inventaire_lignes article_categories article_photos article_liens tarifs_historique ref_emplacements article_generiques rapprochements_produits'.split())

def translate(query):
    q=query.strip().rstrip(';')
    # The migration chain is only run on SQLite; PostgreSQL is provisioned by reviewed DDL.
    if re.match(r'^(CREATE|ALTER|DROP|PRAGMA)\b',q,re.I):
        raise sqlite3.OperationalError('Le schéma PostgreSQL doit être migré séparément.')
    if q.upper()=='BEGIN IMMEDIATE': return None,None
    q=re.sub(r'\bIS\s+\?', 'IS NOT DISTINCT FROM ?',q,flags=re.I)
    # All runtime NOCASE comparisons in the audited code have one of these forms.
    q=re.sub(r'(trim\(\w+\)|[\w.]+)\s*=\s*(trim\(\?\)|\?)\s+COLLATE NOCASE',r'lower(\1)=lower(\2)',q,flags=re.I)
    q=q.replace("date('now')","to_char(CURRENT_DATE,'YYYY-MM-DD')")
    q=re.sub(r'principal=\(id=\?\)', 'principal=CASE WHEN id=? THEN 1 ELSE 0 END',q,flags=re.I)
    # Preserve the three existing SQLite REPLACE cases as a true composite-key upsert.
    if re.match(r'INSERT OR REPLACE INTO article_caracteristiques\b',q,re.I):
        q=re.sub(r'^INSERT OR REPLACE','INSERT',q,flags=re.I)+' ON CONFLICT (article_id,nom) DO UPDATE SET valeur=excluded.valeur'
    elif re.match(r'INSERT OR IGNORE\b',q,re.I):
        q=re.sub(r'^INSERT OR IGNORE','INSERT',q,flags=re.I)+' ON CONFLICT DO NOTHING'
    if 'COLLATE NOCASE' in q.upper() or re.match(r'INSERT OR ',q,re.I):
        raise sqlite3.OperationalError('Requête SQLite non portable : '+q[:140])
    m=re.match(r'INSERT INTO\s+([a-z_][a-z_0-9]*)',q,re.I)
    identity = bool(m and m[1].lower() in IDENTITY and not re.search(r'\bRETURNING\b',q,re.I))
    if identity: q+=' RETURNING id'
    # Replace placeholders only outside SQL single/double quoted strings; escape literal % for Psycopg.
    ans=[]; quote=None; i=0
    while i<len(q):
        ch=q[i]
        if quote:
            if ch==quote:
                if i+1<len(q) and q[i+1]==quote: ans.extend([ch,ch]);i+=2;continue
                quote=None
            ans.append('%%' if ch=='%' else ch)
        elif ch in "'\"": quote=ch;ans.append(ch)
        elif ch=='?':ans.append('%s')
        elif ch=='%':ans.append('%%')
        else:ans.append(ch)
        i+=1
    return ''.join(ans),identity

class Row(tuple):
    def __new__(cls, values, names):
        obj=super().__new__(cls,values); obj._names=tuple(names); obj._mapping={n:i for i,n in enumerate(names)};return obj
    def __getitem__(self,key): return super().__getitem__(self._mapping[key] if isinstance(key,str) else key)
    def keys(self): return list(self._names)

def row_factory(cursor):
    names=[c.name for c in cursor.description] if cursor.description else []
    return lambda v:Row(v,names)

def value(v):
    if hasattr(v,'item') and callable(v.item):
        try:v=v.item()
        except (ValueError,TypeError):pass
    if isinstance(v,float) and math.isnan(v):return None
    if type(v).__name__ in ('NAType','NaTType'):return None
    return v

class Cursor:
    def __init__(self, owner):
        self.owner=owner; self.lastrowid=None; self.rowcount=-1; self.description=None; self._rows=[]; self._pos=0
    def execute(self, query, params=()):
        q,identity=translate(query);self.lastrowid=None;self._pos=0;self._rows=[]
        if q is None:
            self.owner.lock();self.rowcount=0;return self
        import psycopg
        write=bool(re.match(r'^(INSERT|UPDATE|DELETE)\b',q,re.I))
        try:
            if write and not re.search(r'\bdocuments_binaires\b',q,re.I): self.owner.lock()
            # Nested transaction = savepoint. A rejected row does not poison subsequent imports.
            with self.owner.raw.transaction():
                with self.owner.raw.cursor(row_factory=row_factory) as cur:
                    cur.execute(q,tuple(value(v) for v in params))
                    self.rowcount=cur.rowcount; self.description=cur.description
                    if cur.description:
                        self._rows=cur.fetchall()
                        if identity:
                            self.lastrowid=self._rows[-1][0] if self._rows else None
                            self._rows=[]; self.description=None
                    if write: self.owner.total_changes+=max(0,self.rowcount)
        except psycopg.IntegrityError as e:
            raise sqlite3.IntegrityError(str(e.diag.message_primary or 'Contrainte de données non respectée.')) from None
        except psycopg.Error as e:
            raise sqlite3.OperationalError(str(e.diag.message_primary or 'Erreur PostgreSQL.')) from None
        return self
    def executemany(self,q,parameters):
        for p in parameters:self.execute(q,p)
        return self
    def fetchone(self):
        if self._pos>=len(self._rows):return None
        r=self._rows[self._pos];self._pos+=1;return r
    def fetchall(self):
        r=self._rows[self._pos:];self._pos=len(self._rows);return r
    def __iter__(self):return iter(self.fetchall())

class PGConnection:
    is_postgres=True
    def __init__(self, raw,schema,pool=None):self.raw=raw;self.schema=schema;self.total_changes=0;self._locked=False;self._pool=pool;self._closed=False
    def lock(self):
        if not self._locked:
            self.raw.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",(self.schema+"_write",))
            self._locked=True
    def cursor(self):return Cursor(self)
    def execute(self,q,params=()):return self.cursor().execute(q,params)
    def executemany(self,q,params):return self.cursor().executemany(q,params)
    def commit(self):self.raw.commit();self._locked=False
    def rollback(self):self.raw.rollback();self._locked=False
    def close(self):
        if self._closed:return
        self._closed=True
        if self._pool:
            try:self.raw.rollback()
            finally:self._pool.putconn(self.raw)
        else:self.raw.close()
    def __del__(self):
        try:self.close()
        except Exception:pass
    def __enter__(self):return self
    def __exit__(self, typ, val, tb):
        try:
            if typ:self.rollback()
            else:self.commit()
        finally:self.close()

# Supabase uses a private CA for PostgreSQL, including the shared session pooler.
# Official CA URL published in the Supabase documentation. HTTPS is itself
# verified using the public CA bundle; PostgreSQL retains verify-full.
_SUPABASE_CA_URL = "https://supabase-downloads.s3-ap-southeast-1.amazonaws.com/prod/ssl/prod-ca-2021.crt"
@lru_cache(maxsize=1)
def supabase_rootcert():
    import atexit
    import ssl
    import tempfile
    from urllib.request import urlopen
    import certifi
    try:
        with urlopen(_SUPABASE_CA_URL, timeout=15, context=ssl.create_default_context(cafile=certifi.where())) as response:
            if response.geturl() != _SUPABASE_CA_URL:
                raise ValueError("Redirection inattendue")
            ca = response.read(65537)
        if len(ca) > 65536 or not ca.lstrip().startswith(b"-----BEGIN CERTIFICATE-----"):
            raise ValueError("Certificat PEM invalide")
        root = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        root.load_verify_locations(cadata=ca.decode("ascii"))
        with tempfile.NamedTemporaryFile(prefix="beram-supabase-ca-", suffix=".crt", delete=False) as file:
            file.write(ca)
            path = file.name
        atexit.register(lambda: Path(path).unlink(missing_ok=True))
        return path
    except Exception as exc:
        # Never log connection credentials.
        logging.getLogger(__name__).error("Certificat officiel Supabase indisponible : %s", type(exc).__name__)
        raise RuntimeError("Impossible de charger le certificat officiel Supabase.") from exc


def pg_connect(config):
    from psycopg_pool import ConnectionPool
    # Fixed private schema, and an explicitly restricted server role. No implicit SQLite fallback.
    schema=config.get('schema','beram_v16_test')
    expected={'beram_v16_test':'beram_test_app','beram_v16_qa':'beram_test_app','beram_v16_reprise':'beram_prod_app'}.get(schema)
    if expected is None:raise ValueError('Schéma BERAM inconnu.')
    user=config['user']
    if user.split('.')[0]!=expected:raise ValueError('Compte serveur dédié requis.')
    if schema=='beram_v16_reprise' and config.get('sslmode')!='verify-full':raise ValueError('TLS verify-full requis en production.')
    kwargs=dict(host=config['host'],port=int(config.get('port',5432)),dbname='postgres',user=user,password=config['password'],sslmode=config.get('sslmode','require'),connect_timeout=10)
    if config.get('sslrootcert') and config['sslrootcert'] != 'system':kwargs['sslrootcert']=config['sslrootcert']
    elif schema=='beram_v16_reprise':kwargs['sslrootcert']=supabase_rootcert()
    elif config.get('sslrootcert'):kwargs['sslrootcert']=config['sslrootcert']
    def configure(raw):
        raw.execute("SET search_path TO "+schema+", pg_catalog")
        raw.execute("SET statement_timeout TO 30000")
        raw.execute("SET idle_in_transaction_session_timeout TO 30000")
        ident=raw.execute("SELECT current_user, current_schema()").fetchone()
        if ident!=(expected,schema):raise ValueError('Connexion ou schéma inattendu.')
        raw.commit()
    # A small session pool avoids repeated TLS handshakes; separate pools by schema and credentials.
    key=(schema,tuple(sorted(kwargs.items())))
    with _POOL_LOCK:
        pool=_POOLS.get(key)
        if pool is None:
            pool=ConnectionPool(kwargs=kwargs,configure=configure,check=ConnectionPool.check_connection,min_size=0,max_size=5,timeout=25,max_idle=90,max_lifetime=900,open=True,name='beram-'+schema)
            _POOLS[key]=pool
    return PGConnection(pool.getconn(),schema,pool)

def sqlite_connect(path):
    con=sqlite3.connect(path,check_same_thread=False);con.row_factory=sqlite3.Row;con.execute('PRAGMA foreign_keys=ON');return con

def query_df(query,params,con):
    import pandas as pd
    if not getattr(con,'is_postgres',False):return pd.read_sql_query(query,con,params=params)
    cur=con.execute(query,params)
    return pd.DataFrame.from_records(cur.fetchall(),columns=[c.name for c in cur.description])
