"""Catalogue V15 : génériques / produits / offres, sans réécriture des identifiants historiques."""
import re
import math
import sqlite3
from datetime import date
import referentiels_v14 as refs
import catalogue_v11 as cv11

def clean(v):
    return refs.clean(v)

def norm(v):
    return cv11.normalized(v or '')

def blank_supplier(v):
    return norm(v) in ('','nc','n c','xx','non renseigne','inconnu','fournisseur historique')

def unit_key(v):
    k=norm(v)
    return {'u':'u','pc':'u','piece':'u','pieces':'u','unite':'u','unites':'u','m':'m','ml':'m','metre':'m','metres':'m','m2':'m2','m3':'m3'}.get(k,k)

def next_reference(con, aid, preferred=''):
    # Do not replace historical supplier/descriptive references.
    preferred=clean(preferred)
    candidate=preferred or f'ART-{aid:06d}'
    n=1
    while con.execute('SELECT 1 FROM articles WHERE reference_interne=? COLLATE NOCASE AND id<>?',(candidate,aid)).fetchone():
        if preferred: raise ValueError('Référence interne déjà utilisée.')
        candidate=f'ART-{aid:06d}-{n}'; n+=1
    return candidate

def create_generic(con, name, category, trade, description='', require_category=True):
    name=clean(name); trade=clean(trade)
    if not name or not trade: raise ValueError('Nom du générique et corps de métier obligatoires.')
    if require_category and category is None: raise ValueError('Sélectionnez une catégorie.')
    if category is not None and not con.execute('SELECT 1 FROM article_categories WHERE id=?',(category,)).fetchone(): raise ValueError('Catégorie introuvable.')
    if require_category and not con.execute('SELECT 1 FROM corps_metiers WHERE nom=?',(trade,)).fetchone(): raise ValueError('Corps de métier introuvable.')
    for r in con.execute('SELECT id,nom FROM article_generiques WHERE categorie_id IS ? AND corps_metier=?',(category,trade)):
        if refs.folded(r['nom'])==refs.folded(name): return r['id']
    gid=con.execute('INSERT INTO article_generiques(nom,categorie_id,corps_metier,description) VALUES(?,?,?,?)',(name,category,trade,clean(description))).lastrowid
    con.execute('UPDATE article_generiques SET code=? WHERE id=?',(f'GEN-{gid:06d}',gid)); return gid

def sync_generic(con,gid):
    g=con.execute('SELECT * FROM article_generiques WHERE id=?',(gid,)).fetchone()
    if not g: raise ValueError('Générique introuvable.')
    family=con.execute('SELECT nom FROM article_categories WHERE id=?',(g['categorie_id'],)).fetchone()
    con.execute('UPDATE articles SET categorie_id=?,famille=?,corps_metier=? WHERE generique_id=?',(g['categorie_id'],family[0] if family else '',g['corps_metier'],gid))

def update_generic(con,gid,name,category,trade,description=''):
    name=clean(name); trade=clean(trade)
    if not name or category is None or not trade: raise ValueError('Nom, catégorie et corps de métier obligatoires.')
    if not con.execute('SELECT 1 FROM article_categories WHERE id=?',(category,)).fetchone(): raise ValueError('Catégorie inconnue.')
    if any(refs.folded(r['nom'])==refs.folded(name) for r in con.execute('SELECT nom FROM article_generiques WHERE id<>? AND categorie_id IS ? AND corps_metier=?',(gid,category,trade))):
        raise ValueError('Un générique identique existe déjà. Rattachez les produits plutôt que de créer un doublon.')
    con.execute('UPDATE article_generiques SET nom=?,categorie_id=?,corps_metier=?,description=? WHERE id=?',(name,category,trade,description,gid)); sync_generic(con,gid)

def supplier_id(con,name):
    name=clean(name)
    if not name: return None
    existing=next((r for r in con.execute('SELECT id,nom FROM fournisseurs ORDER BY id') if refs.folded(r['nom'])==refs.folded(name)),None)
    if existing: return existing['id']
    return con.execute('INSERT INTO fournisseurs(nom,actif) VALUES(?,1)',(name,)).lastrowid

def save_offer(con,aid,name,reference,designation,price,when,active=True,comment='',url='',oid=None):
    if not clean(name): raise ValueError('Choisissez un fournisseur.')
    if price is None: price=0
    price=float(price)
    if not math.isfinite(price) or price<0: raise ValueError('Prix invalide.')
    if url and not url.startswith(('http://','https://')): raise ValueError('Lien web HTTP ou HTTPS attendu.')
    sid=supplier_id(con,name)
    official=con.execute('SELECT nom FROM fournisseurs WHERE id=?',(sid,)).fetchone()[0]
    values=(official,clean(reference),clean(designation),price,when,int(active),clean(comment),clean(url),sid)
    if oid is None:
        return con.execute('INSERT INTO article_fournisseurs(article_id,fournisseur,reference_fournisseur,designation_fournisseur,prix_unitaire,date_prix,actif,commentaire,url,fournisseur_id) VALUES(?,?,?,?,?,?,?,?,?,?)',(aid,)+values).lastrowid
    con.execute('UPDATE article_fournisseurs SET fournisseur=?,reference_fournisseur=?,designation_fournisseur=?,prix_unitaire=?,date_prix=?,actif=?,commentaire=?,url=?,fournisseur_id=? WHERE id=?',values+(oid,))
    return oid

def init(con):
    if not getattr(con,"is_postgres",False):
        con.execute('''CREATE TABLE IF NOT EXISTS article_generiques(
            id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE, nom TEXT NOT NULL,
            categorie_id INTEGER REFERENCES article_categories(id), corps_metier TEXT NOT NULL,
            description TEXT DEFAULT '')''')
        con.execute('''CREATE TABLE IF NOT EXISTS rapprochements_produits(
            id INTEGER PRIMARY KEY AUTOINCREMENT, source_id INTEGER NOT NULL REFERENCES articles(id), cible_id INTEGER NOT NULL REFERENCES articles(id),
            action TEXT NOT NULL, date_action TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, commentaire TEXT)''')
        for table,field,kind in [
            ('articles','generique_id','INTEGER REFERENCES article_generiques(id)'),
            ('articles','reference_interne','TEXT'),
            ('articles','reference_fabricant','TEXT'),
            ('articles','modele','TEXT'),
            ('articles','produit_canonique_id','INTEGER REFERENCES articles(id)'),
            ('article_fournisseurs','fournisseur_id','INTEGER REFERENCES fournisseurs(id)'),
            ('article_fournisseurs','reference_source','TEXT'),
            ('article_fournisseurs','designation_source','TEXT'),
        ]:
            if field not in {r[1] for r in con.execute(f'PRAGMA table_info({table})')}: con.execute(f'ALTER TABLE {table} ADD COLUMN {field} {kind}')
        con.execute('CREATE UNIQUE INDEX IF NOT EXISTS idx_ref_interne15 ON articles(reference_interne COLLATE NOCASE)')
        con.execute('CREATE INDEX IF NOT EXISTS idx_produit_gen15 ON articles(generique_id)')
        con.execute('CREATE INDEX IF NOT EXISTS idx_produit_alias15 ON articles(produit_canonique_id)')
        con.execute('CREATE INDEX IF NOT EXISTS idx_offre_fournisseur15 ON article_fournisseurs(fournisseur_id)')
    # Existing products remain distinct. Exact same name/category/trade only groups a generic family.
    for r in con.execute('SELECT * FROM articles WHERE generique_id IS NULL ORDER BY id').fetchall():
        aid=r['id']; cat=r['categorie_id']
        if cat is None and clean(r['famille']):
            matches=con.execute('SELECT id FROM article_categories WHERE parent_id IS NULL AND trim(nom)=? COLLATE NOCASE',(clean(r['famille']),)).fetchall()
            if len(matches)==1: cat=matches[0][0]
        gid=create_generic(con,r['article'],cat,r['corps_metier'],require_category=False)
        # Reuse already generated reference if safe; keep any original reference in the old column.
        old=clean(r['reference'])
        preferred=old if re.fullmatch(r'ART-[0-9]+(?:-[0-9]+)?',old,re.I) and not con.execute('SELECT 1 FROM articles WHERE reference_interne=? COLLATE NOCASE',(old,)).fetchone() else ''
        con.execute('UPDATE articles SET generique_id=?,reference_interne=?,categorie_id=? WHERE id=?',(gid,next_reference(con,aid,preferred),cat,aid))
        # Also handles newly imported Excel rows after the first migration.
        if not con.execute('SELECT 1 FROM article_fournisseurs WHERE article_id=?',(aid,)).fetchone() and (clean(r['fournisseur']) or float(r['prix_unitaire'] or 0)>0):
            save_offer(con,aid,clean(r['fournisseur']) or 'Fournisseur historique',r['reference'],r['designation'],max(0,float(r['prix_unitaire'] or 0)),date.today().isoformat())
    for r in con.execute('SELECT id,fournisseur FROM article_fournisseurs WHERE fournisseur_id IS NULL').fetchall():
        con.execute('UPDATE article_fournisseurs SET fournisseur_id=? WHERE id=?',(supplier_id(con,r['fournisseur']),r['id']))
    # Keep the original text/SKU in dedicated columns when the user confirms a correction.
    if not getattr(con,"is_postgres",False):
        con.execute('''CREATE VIEW IF NOT EXISTS v15_produits_lies AS
            SELECT id,COALESCE(produit_canonique_id,id) produit_id FROM articles''')
        con.execute('''CREATE VIEW IF NOT EXISTS v15_offres AS
            SELECT af.*,COALESCE(a.produit_canonique_id,a.id) produit_id,
            CASE WHEN af.actif=1 AND COALESCE(af.prix_unitaire,0)>0 AND f.actif=1 AND p.actif=1
            AND lower(trim(f.nom)) NOT IN ('','nc','n c','xx','non renseigné','inconnu','fournisseur historique')
            THEN 1 ELSE 0 END eligible
            FROM article_fournisseurs af JOIN articles a ON a.id=af.article_id
            JOIN articles p ON p.id=COALESCE(a.produit_canonique_id,a.id)
            LEFT JOIN fournisseurs f ON f.id=af.fournisseur_id''')
    con.execute('INSERT OR IGNORE INTO catalogue_meta(cle) VALUES(\'migration15\')')

def save_product(con,data,features,aid=None,offer=None,allow_duplicate=False):
    data=dict(data)
    if aid is not None:
        old=con.execute('SELECT * FROM articles WHERE id=?',(aid,)).fetchone()
        if not old or old['produit_canonique_id'] is not None: raise ValueError('Fiche rapprochée : annulez le rapprochement avant modification.')
    else: old=None
    gid=data.get('generique_id')
    if gid is None: gid=create_generic(con,data.get('generique_nom'),data.get('categorie_id'),data.get('corps_metier'))
    g=con.execute('SELECT * FROM article_generiques WHERE id=?',(gid,)).fetchone()
    if not g or g['categorie_id'] is None: raise ValueError('Classez d’abord le générique.')
    data.update(categorie_id=g['categorie_id'],corps_metier=g['corps_metier'])
    wanted=clean(data.get('reference_interne'))
    if wanted and con.execute('SELECT 1 FROM articles WHERE reference_interne=? COLLATE NOCASE AND id<>?',(wanted,aid or -1)).fetchone(): raise ValueError('Référence interne déjà utilisée.')
    # Legacy reference stays untouched for older products; new products use the newly generated reference.
    data['reference']=old['reference'] if old is not None else ''
    result=refs.save_article(con,data,features,aid,None,allow_duplicate)
    internal=next_reference(con,result,wanted or (old['reference_interne'] if old is not None else ''))
    con.execute('UPDATE articles SET generique_id=?,reference_interne=?,reference_fabricant=?,modele=? WHERE id=?',(gid,internal,clean(data.get('reference_fabricant')),clean(data.get('modele')),result))
    # Preserve references on historical aliases, but keep their parent family/classification consistent.
    con.execute('UPDATE articles SET generique_id=? WHERE produit_canonique_id=?',(gid,result)); sync_generic(con,gid)
    if offer and clean(offer.get('fournisseur')):
        save_offer(con,result,offer['fournisseur'],offer.get('reference'),offer.get('designation'),offer.get('prix'),date.today().isoformat())
    return result

def duplicate_product(con,aid):
    r=con.execute('SELECT * FROM articles WHERE id=? AND produit_canonique_id IS NULL',(aid,)).fetchone()
    if not r: raise ValueError('Produit indisponible.')
    data=dict(r); data['article']=r['article']+' (copie)'; data['reference_interne']=''; data['reference_fabricant']=''; data['actif']=0
    features=dict(con.execute('SELECT nom,valeur FROM article_caracteristiques WHERE article_id=?',(aid,)))
    return save_product(con,data,features,allow_duplicate=True)

def merge_products(con,source,target,comment=''):
    if source==target: raise ValueError('Choisissez deux produits distincts.')
    s=con.execute('SELECT * FROM articles WHERE id=?',(source,)).fetchone(); t=con.execute('SELECT * FROM articles WHERE id=?',(target,)).fetchone()
    if not s or not t or not s['actif'] or not t['actif'] or s['produit_canonique_id'] is not None or t['produit_canonique_id'] is not None: raise ValueError('Deux produits actifs et non rapprochés sont requis.')
    if s['generique_id']!=t['generique_id']: raise ValueError('Rattachez les deux produits au même générique avant le rapprochement.')
    if con.execute('SELECT 1 FROM articles WHERE produit_canonique_id=?',(source,)).fetchone(): raise ValueError('Ce produit est déjà une cible ; annulez d’abord ses rapprochements.')
    if unit_key(s['unite'])!=unit_key(t['unite']): raise ValueError('Unités incompatibles : le rapprochement est bloqué.')
    for field,label in [('dimensions','dimensions/conditionnements'),('marque','marques'),('modele','modèles'),('reference_fabricant','références fabricant')]:
        x,y=norm(s[field]),norm(t[field])
        if x and y and x!=y: raise ValueError(f'Les {label} diffèrent : vérifiez et corrigez les fiches avant tout rapprochement.')
    sf={norm(r[0]):norm(r[1]) for r in con.execute('SELECT nom,valeur FROM article_caracteristiques WHERE article_id=?',(source,))}
    tf={norm(r[0]):norm(r[1]) for r in con.execute('SELECT nom,valeur FROM article_caracteristiques WHERE article_id=?',(target,))}
    if any(sf[k] and tf[k] and sf[k]!=tf[k] for k in sf.keys() & tf.keys()): raise ValueError('Des caractéristiques techniques renseignées diffèrent : vérifiez les deux produits.')
    con.execute('UPDATE articles SET produit_canonique_id=?,actif=0 WHERE id=?',(target,source))
    con.execute('INSERT INTO rapprochements_produits(source_id,cible_id,action,commentaire) VALUES(?,?,?,?)',(source,target,'Rapprocher',clean(comment)))

def unmerge_product(con,source):
    r=con.execute('SELECT produit_canonique_id FROM articles WHERE id=?',(source,)).fetchone()
    if not r or r[0] is None: raise ValueError('Aucun rapprochement à annuler.')
    con.execute('UPDATE articles SET produit_canonique_id=NULL,actif=1 WHERE id=?',(source,))
    con.execute('INSERT INTO rapprochements_produits(source_id,cible_id,action) VALUES(?,?,?)',(source,r[0],'Annuler'))

def correct_offer_reference(con,oid):
    r=con.execute('SELECT * FROM article_fournisseurs WHERE id=?',(oid,)).fetchone()
    if not r: raise ValueError('Offre introuvable.')
    if r['reference_source'] is not None: raise ValueError('Cette offre a déjà été corrigée.')
    con.execute('UPDATE article_fournisseurs SET reference_source=reference_fournisseur,designation_source=designation_fournisseur,reference_fournisseur=designation_fournisseur,designation_fournisseur=reference_fournisseur WHERE id=?',(oid,))

def probable_reference_inversion(r):
    a=clean(r['reference_fournisseur']); b=clean(r['designation_fournisseur'])
    return r['reference_source'] is None and len(a)>len(b)+5 and ' ' in a and 2<=len(b)<=28 and bool(re.search(r'\d',b)) and len(b.split())<=2

def price_label(price,available):
    return f'{float(price):.2f} €' if available else 'Tarif à renseigner'
