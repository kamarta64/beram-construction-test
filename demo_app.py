"""Démonstration de BERAM avec des données fictives. Ne se connecte jamais à Supabase."""
import runpy
import shutil
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
APP = ROOT / 'beram_v16'
BASE = APP / 'chiffrage.db'


def has_postgres():
    try: return 'postgres' in st.secrets
    except Exception: return False


@st.cache_resource(show_spinner=False)
def prepare():
    """Installe la base fictive une seule fois par démarrage, sans écraser une base déjà remplie."""
    if BASE.exists():
        with sqlite3.connect(BASE) as con:
            try:
                if con.execute('SELECT COUNT(*) FROM projets').fetchone()[0]: return True
            except sqlite3.Error: pass
        for suffix in ('', '-wal', '-shm'): Path(str(BASE) + suffix).unlink(missing_ok=True)
    shutil.copy2(ROOT / 'demo' / 'donnees_fictives.db', BASE)
    today = date.today()
    with sqlite3.connect(BASE) as con:
        for ref, days in (('FAC-001', -12), ('FAC-002', -20), ('FAC-003', 15)):
            con.execute('UPDATE depenses_reelles SET date_echeance=? WHERE reference=?', ((today + timedelta(days=days)).isoformat(), ref))
        con.execute("UPDATE ged_documents SET date_echeance=? WHERE reference='ASS-001'", ((today + timedelta(days=20)).isoformat(),))
    folder = APP / 'pieces_jointes' / 'ged'
    folder.mkdir(parents=True, exist_ok=True)
    from reportlab.pdfgen import canvas
    pdf = canvas.Canvas(str(folder / 'attestation_fictive.pdf'))
    pdf.drawString(72, 760, 'Document fictif, pour la démonstration uniquement.')
    pdf.save()
    return True


if has_postgres():
    st.error('Démonstration : laissez les Secrets vides. Cette version ne doit pas être reliée à Supabase.')
    st.stop()
prepare()
sys.path.insert(0, str(APP))
runpy.run_path(str(APP / 'app.py'), run_name='__main__')
