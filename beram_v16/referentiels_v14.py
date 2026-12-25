"""Migrations et opérations de catalogue V14. Les identifiants historiques sont conservés."""
from datetime import date
import math
import unicodedata
import sqlite3

DEFAULT_UNITS = ["U", "PC", "m", "ml", "m²", "m³", "kg", "t", "h", "forfait", "lot"]
def clean(value):
    return "" if value is None else str(value).strip()

def folded(value):
    return unicodedata.normalize("NFC",clean(value)).casefold()

def init(con):
    if not getattr(con,"is_postgres",False):
        con.executescript("""
        CREATE TABLE IF NOT EXISTS ref_unites(nom TEXT PRIMARY KEY COLLATE NOCASE);
        CREATE TABLE IF NOT EXISTS ref_marques(nom TEXT PRIMARY KEY COLLATE NOCASE);
        CREATE TABLE IF NOT EXISTS ref_emplacements(id INTEGER PRIMARY KEY, nom TEXT NOT NULL, parent_id INTEGER REFERENCES ref_emplacements(id), code TEXT, description TEXT);
        CREATE TABLE IF NOT EXISTS ref_modeles_techniques(categorie_id INTEGER REFERENCES article_categories(id) ON DELETE CASCADE, nom TEXT NOT NULL, PRIMARY KEY(categorie_id,nom));
        """)
        for table,column,definition in [('articles','marque','TEXT'),('stock_articles','origine_stock_id','INTEGER'),('stock_mouvements','transfert_id','TEXT')]:
            if column not in [r[1] for r in con.execute(f'PRAGMA table_info({table})')]:
                con.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')
    if not con.execute("SELECT 1 FROM catalogue_meta WHERE cle='migration14'").fetchone():
        con.executemany("INSERT OR IGNORE INTO ref_unites VALUES(?)",[(v,) for v in DEFAULT_UNITS])
        # Only unclassified articles are eligible for a conservative recovery of the original family.
        for aid,family in con.execute("SELECT id,famille FROM articles WHERE categorie_id IS NULL AND trim(coalesce(famille,''))<>''").fetchall():
            matching=con.execute("SELECT id FROM article_categories WHERE parent_id IS NULL AND trim(nom)=trim(?) COLLATE NOCASE",(family,)).fetchall()
            if len(matching)==1: con.execute("UPDATE articles SET categorie_id=? WHERE id=?",(matching[0][0],aid))
        con.execute("INSERT INTO catalogue_meta VALUES('migration14')")
    # Recover actual values (including new imports), never overwrite current catalog data.
    for table in ('articles','stock_articles','ouvrages','lignes','ouvrage_composants'):
        con.execute(f"INSERT OR IGNORE INTO ref_unites SELECT DISTINCT trim(unite) FROM {table} WHERE trim(coalesce(unite,''))<>''")
    for table in ('articles','stock_articles'):
        con.execute(f"INSERT OR IGNORE INTO ref_marques SELECT DISTINCT trim(marque) FROM {table} WHERE trim(coalesce(marque,''))<>''")
    for table in ('articles','article_fournisseurs','stock_articles','depenses_reelles','devis_externes'):
        for (name,) in con.execute(f"SELECT DISTINCT trim(fournisseur) FROM {table} WHERE trim(coalesce(fournisseur,''))<>''").fetchall():
            register_supplier(con,name)
    # Legacy locations are imported as literal roots: do not infer hierarchy from arbitrary historical strings.
    paths=location_paths(con)
    known={folded(v) for v in paths.values()}
    for (name,) in con.execute("SELECT DISTINCT trim(emplacement) FROM stock_articles WHERE trim(coalesce(emplacement,''))<>''").fetchall():
        if folded(name) not in known:
            con.execute("INSERT INTO ref_emplacements(nom) VALUES(?)",(name,))
            known.add(folded(name))

def register_supplier(con, name):
    name=clean(name)
    if name and not con.execute("SELECT 1 FROM fournisseurs WHERE trim(nom)=? COLLATE NOCASE",(name,)).fetchone():
        con.execute("INSERT INTO fournisseurs(nom,actif) VALUES(?,1)",(name,))

def paths_for(con, table):
    if table not in ('article_categories','ref_emplacements'): raise ValueError('Table invalide')
    nodes={r[0]:(r[1],r[2]) for r in con.execute(f'SELECT id,nom,parent_id FROM {table}')}
    paths={}
    for i in nodes:
        parts=[]; seen=set(); k=i
        while k in nodes and k not in seen:
            seen.add(k); name,k=nodes[k]; parts.insert(0,name)
        paths[i]=' / '.join(parts)
    return paths

def location_paths(con):
    return paths_for(con,'ref_emplacements')

def location_descendants(con,cid):
    nodes=con.execute('SELECT id,parent_id FROM ref_emplacements').fetchall(); result={cid}
    while True:
        new=result|{r[0] for r in nodes if r[1] in result}
        if new==result: return result
        result=new

def save_location(con, name, parent, code='', description='', cid=None):
    name=clean(name); code=clean(code)
    if not name or ' / ' in name: raise ValueError('Nom obligatoire, sans séparateur « / » entouré d’espaces.')
    prior=location_paths(con)
    if parent is not None and parent not in prior: raise ValueError('Parent introuvable.')
    if cid is not None and parent in location_descendants(con,cid): raise ValueError('Impossible de déplacer une branche dans elle-même.')
    if any(folded(r[1])==folded(name) and r[2]==parent and r[0]!=cid for r in con.execute('SELECT id,nom,parent_id FROM ref_emplacements')):
        raise ValueError('Cet emplacement existe déjà sous ce parent.')
    if code and con.execute("SELECT 1 FROM ref_emplacements WHERE trim(code)=? COLLATE NOCASE AND id<>?",(code,cid or -1)).fetchone(): raise ValueError('Code déjà utilisé.')
    if cid is None: cid=con.execute('INSERT INTO ref_emplacements(nom,parent_id,code,description) VALUES(?,?,?,?)',(name,parent,code,description)).lastrowid
    else: con.execute('UPDATE ref_emplacements SET nom=?,parent_id=?,code=?,description=? WHERE id=?',(name,parent,code,description,cid))
    after=location_paths(con)
    if len({folded(p) for p in after.values()})!=len(after): raise ValueError('Deux emplacements auraient le même chemin.')
    # Current locations follow moves/renames. Historical stock movement labels remain unchanged.
    for i,old in prior.items():
        new=after[i]
        if new!=old:
            con.execute("UPDATE stock_articles SET emplacement=? WHERE trim(emplacement)=? COLLATE NOCASE",(new,old))
            con.execute("UPDATE stock_inventaires SET emplacement=? WHERE trim(emplacement)=? COLLATE NOCASE AND statut<>'Clôturé'",(new,old))
    return cid

def duplicate_articles(con, data, aid=None):
    # A name alone is not enough: variants with distinct dimensions or brands are legitimate.
    fields=('article','corps_metier','unite','dimensions','marque','designation')
    return [dict(r) for r in con.execute('SELECT id,article,reference,corps_metier,unite,dimensions,marque,designation FROM articles WHERE id<>?',(aid or -1,)) if all(folded(r[k])==folded(data.get(k)) for k in fields)]

def save_article(con,data,features,aid=None,offer=None,allow_duplicate=False):
    data=dict(data)
    for k in ('article','reference','corps_metier','unite','designation','dimensions','marque'):
        data[k]=clean(data.get(k))
    if not data['article'] or not data['corps_metier'] or not data['unite']: raise ValueError('Désignation, corps de métier et unité obligatoires.')
    cid=data.get('categorie_id')
    if cid is None: raise ValueError('Sélectionnez une catégorie.')
    cat=con.execute('SELECT nom FROM article_categories WHERE id=?',(cid,)).fetchone()
    if not cat: raise ValueError('Catégorie introuvable.')
    data['famille']=cat[0]
    if duplicate_articles(con,data,aid) and not allow_duplicate: raise ValueError('Article similaire détecté. Vérifiez le catalogue ou confirmez la création d’une variante.')
    if data['reference'] and con.execute("SELECT 1 FROM articles WHERE trim(reference)=? COLLATE NOCASE AND id<>?",(data['reference'],aid or -1)).fetchone():
        # Existing duplicate legacy references are preserved if not edited.
        old=con.execute("SELECT reference FROM articles WHERE id=?",(aid,)).fetchone() if aid else None
        if not old or folded(old[0])!=folded(data['reference']): raise ValueError('Cette référence interne est déjà utilisée.')
    if data['marque']: con.execute("INSERT OR IGNORE INTO ref_marques VALUES(?)",(data['marque'],))
    keys=('reference','corps_metier','famille','article','designation','dimensions','unite','actif','categorie_id','marque')
    if aid is None:
        # Use a unique provisional internal reference, then set the final one after insert.
        auto=not data['reference']
        if auto:
            import uuid
            data['reference']='TMP-'+uuid.uuid4().hex
        aid=con.execute('INSERT INTO articles('+','.join(keys)+') VALUES('+','.join('?'*len(keys))+')',tuple(data[k] for k in keys)).lastrowid
        if auto:
            ref=f'ART-{aid:06d}'
            suffix=1
            while con.execute('SELECT 1 FROM articles WHERE reference=? COLLATE NOCASE AND id<>?',(ref,aid)).fetchone():
                ref=f'ART-{aid:06d}-{suffix}'; suffix+=1
            con.execute('UPDATE articles SET reference=? WHERE id=?',(ref,aid))
    else:
        con.execute('UPDATE articles SET '+','.join(k+'=?' for k in keys)+' WHERE id=?',tuple(data[k] for k in keys)+(aid,))
    for name,value in features.items():
        con.execute('INSERT OR REPLACE INTO article_caracteristiques(article_id,nom,valeur) VALUES(?,?,?)',(aid,name,clean(value)))
    if offer and clean(offer.get('fournisseur')):
        name=clean(offer['fournisseur']); register_supplier(con,name)
        price=float(offer['prix'])
        if not math.isfinite(price) or price<0: raise ValueError('Prix invalide.')
        con.execute('INSERT INTO article_fournisseurs(article_id,fournisseur,reference_fournisseur,designation_fournisseur,prix_unitaire,date_prix,actif) VALUES(?,?,?,?,?,?,1)',(aid,name,clean(offer.get('reference')),clean(offer.get('designation')),price,date.today().isoformat()))
    return aid

def transfer_stock(con, item, destination, qty, movement_date, project_id=None, supplier='', reference='', responsible='', comment='', proof=None, proof_name=None):
    import uuid
    qty=float(qty)
    if not math.isfinite(qty) or qty<=0: raise ValueError('Quantité positive obligatoire.')
    source=con.execute("SELECT * FROM stock_articles WHERE id=? AND actif=1",(item,)).fetchone()
    if not source: raise ValueError('Fiche inactive ou inexistante.')
    loc=clean(source['emplacement']); destination=clean(destination)
    if not destination or folded(loc)==folded(destination): raise ValueError('Choisissez un emplacement de destination différent.')
    if destination not in location_paths(con).values(): raise ValueError('Emplacement de destination inconnu.')
    def balance(i):
        return float(con.execute("""SELECT COALESCE(SUM(CASE WHEN type_mouvement IN ('Entrée','Retour','Stock initial','Ajustement +') THEN quantite WHEN type_mouvement IN ('Sortie','Affectation chantier','Mise au rebut','Prêt','Ajustement -') THEN -quantite ELSE 0 END),0) FROM stock_mouvements WHERE article_stock_id=?""",(i,)).fetchone()[0])
    available=balance(item)
    if qty>available+1e-9: raise ValueError(f'Stock insuffisant : {available:g}.')
    price=float(source['prix_unitaire'] or 0)
    transfer_id=uuid.uuid4().hex
    def move(i,typ):
        con.execute("""INSERT INTO stock_mouvements(article_stock_id,projet_id,type_mouvement,quantite,prix_unitaire,emplacement_source,emplacement_destination,date_mouvement,fournisseur_tiers,reference_piece,responsable,commentaire,justificatif_chemin,justificatif_nom,transfert_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(i,project_id,typ,qty,price,loc,destination,movement_date,supplier,reference,responsible,comment,proof,proof_name,transfer_id))
    # A serialized asset keeps its identity and cannot be split.
    if source['type_stock']=='OUTILLAGE' and clean(source['numero_serie']):
        if abs(qty-available)>1e-9: raise ValueError('Un outil identifié par numéro de série doit être transféré intégralement.')
        move(item,'Transfert')
        con.execute('UPDATE stock_articles SET emplacement=? WHERE id=?',(destination,item))
        return item
    if source['article_id'] is not None and source['type_stock']=='MATERIAU':
        candidates=con.execute("SELECT * FROM stock_articles WHERE article_id IN (SELECT id FROM v15_produits_lies WHERE produit_id=(SELECT produit_id FROM v15_produits_lies WHERE id=?)) AND type_stock='MATERIAU' AND lower(trim(emplacement))=lower(trim(?)) AND id<>?",(source['article_id'],destination,item)).fetchall()
    else:
        origin=source['origine_stock_id'] or item
        con.execute('UPDATE stock_articles SET origine_stock_id=? WHERE id=?',(origin,item))
        candidates=con.execute("SELECT * FROM stock_articles WHERE origine_stock_id=? AND lower(trim(emplacement))=lower(trim(?)) AND id<>?",(origin,destination,item)).fetchall()
    if len(candidates)>1: raise ValueError('Plusieurs fiches de destination existent. Résolvez le doublon avant transfert.')
    if candidates:
        target=candidates[0]; target_id=target['id']
        if not target['actif'] or folded(target['unite'])!=folded(source['unite']): raise ValueError('La fiche de destination est inactive ou possède une unité différente.')
        dest_qty=balance(target_id)
        if dest_qty<0: raise ValueError('Le stock de destination est négatif.')
        # Weighted valuation on destination alone: preserve global carrying value.
        dest_price=(dest_qty*float(target['prix_unitaire'] or 0)+qty*price)/(dest_qty+qty)
        con.execute('UPDATE stock_articles SET prix_unitaire=? WHERE id=?',(dest_price,target_id))
    else:
        cols=['type_stock','categorie','reference','designation','unite','stock_minimal','prix_unitaire','fournisseur','marque','modele','numero_serie','date_achat','fin_garantie','etat_outillage','responsable','notes','actif','article_id','origine_stock_id']
        data=dict(source)
        data['origine_stock_id']=source['origine_stock_id'] or item
        # The photo is copied by the caller if desired; no shared file paths that can be deleted by another ficha.
        target_id=con.execute('INSERT INTO stock_articles('+','.join(cols)+',emplacement,date_creation) VALUES('+','.join('?'*(len(cols)+2))+')',tuple(data[k] for k in cols)+(destination,date.today().isoformat())).lastrowid
    move(item,'Sortie'); move(target_id,'Entrée')
    return target_id
