"""Restaure une sauvegarde BERAM (ZIP) dans une base PostgreSQL ou Supabase.

La base doit déjà avoir la structure BERAM (beram_v16/schema_v16.sql, adapté au schéma visé).
La connexion est lue dans la variable d'environnement BERAM_DSN, avec un compte propriétaire des tables.

    python restaurer_sauvegarde.py sauvegarde.zip --schema beram_v16_reprise            # contrôle seul
    python restaurer_sauvegarde.py sauvegarde.zip --schema beram_v16_reprise --remplacer # efface puis restaure

Tout se fait dans une transaction : en cas d'erreur, la base reste comme avant.
"""
import argparse
import json
import os
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'beram_v16'))


def restaurer(con, archive, schema, remplacer=False):
    from psycopg import sql
    import sauvegarde
    m = sauvegarde.verifier(archive)
    ident = lambda t: sql.Identifier(schema, t)
    with con.transaction(), zipfile.ZipFile(archive) as z, con.cursor() as cur:
        cur.execute("SELECT set_config('search_path',%s,true)", (schema + ',pg_catalog',))
        presentes = {r[0] for r in cur.execute('SELECT tablename FROM pg_tables WHERE schemaname=%s', (schema,))}
        if presentes != set(m['tables']): raise ValueError(f"Structure différente : {sorted(presentes ^ set(m['tables']))}")
        if not remplacer: return m, False
        cur.execute(sql.SQL('TRUNCATE {} RESTART IDENTITY').format(sql.SQL(',').join(map(ident, sorted(presentes)))))
        cur.execute('SET CONSTRAINTS ALL DEFERRED')
        for t in sorted(presentes):
            d = json.loads(z.read(f'donnees/{t}.json'))
            colonnes, lignes = d['colonnes'], d['lignes']
            if t == 'documents_binaires':
                i = colonnes.index('chemin')
                colonnes, lignes = colonnes + ['contenu'], (x + [z.read('documents/' + x[i])] for x in lignes)
            cur.executemany(sql.SQL('INSERT INTO {} ({}) VALUES ({})').format(ident(t), sql.SQL(',').join(map(sql.Identifier, colonnes)), sql.SQL(',').join([sql.Placeholder()] * len(colonnes))), lignes)
            n = cur.execute(sql.SQL('SELECT COUNT(*) FROM {}').format(ident(t))).fetchone()[0]
            if n != m['tables'][t]: raise ValueError(f'{t} : {n} lignes au lieu de {m["tables"][t]}.')
        for t, c in cur.execute("SELECT table_name,column_name FROM information_schema.columns WHERE table_schema=%s AND is_identity='YES'", (schema,)).fetchall():
            cur.execute(sql.SQL('SELECT setval(pg_get_serial_sequence(%s,%s),COALESCE(MAX({c}),1),MAX({c}) IS NOT NULL) FROM {t}').format(c=sql.Identifier(c), t=ident(t)), (f'"{schema}"."{t}"', c))
    return m, True


if __name__ == '__main__':
    p = argparse.ArgumentParser(description='Restaure une sauvegarde BERAM.')
    p.add_argument('archive'); p.add_argument('--schema', required=True); p.add_argument('--remplacer', action='store_true')
    a = p.parse_args()
    if not os.environ.get('BERAM_DSN'): sys.exit('Définissez la variable BERAM_DSN.')
    import psycopg
    try:
        with psycopg.connect(os.environ['BERAM_DSN']) as con: m, fait = restaurer(con, a.archive, a.schema, a.remplacer)
    except (ValueError, psycopg.Error) as exc: sys.exit(f'Restauration annulée, la base n’a pas changé : {exc}')
    print(('Restauration terminée' if fait else 'Sauvegarde valide et compatible, rien n’a été modifié') + f" : {sum(m['tables'].values())} lignes, sauvegarde du {m['date']}.")
