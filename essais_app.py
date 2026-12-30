"""BERAM, environnement d'essais : copie des données dans un projet Supabase séparé.

Refuse de démarrer si les Secrets désignent un autre projet que BERAM-ESSAIS,
et demande un code d'accès, car l'adresse Streamlit est publique.
"""
import hmac
import importlib
import os
import runpy
import sys
import time
from pathlib import Path

import streamlit as st

PROJET_ESSAIS = 'bmcnwlbodquzbgfymenr'  # référence publique du projet, pas un secret
MAX_ERREURS, BLOCAGE = 5, 600
ROOT = Path(__file__).resolve().parent / 'beram_v16'


def lire(nom):
    try: return st.secrets[nom]
    except Exception: return None


@st.cache_resource(show_spinner=False)
def essais_de_code(): return []


@st.cache_resource(show_spinner=False)
def version_chargee(): return {}


def recharger_modules():
    """Après une mise à jour, Streamlit peut garder d'anciens modules en mémoire et les mélanger aux nouveaux.

    Si un fichier de beram_v16 a changé, tous ses modules sont oubliés, puis relus depuis le disque.
    """
    version = tuple(sorted((f.name, f.stat().st_mtime_ns, f.stat().st_size) for f in ROOT.glob('*.py')))
    etat = version_chargee()
    if etat.get('version') == version: return
    for nom, module in list(sys.modules.items()):
        fichier = getattr(module, '__file__', None)
        if nom != '__main__' and fichier and Path(fichier).resolve().parent == ROOT: del sys.modules[nom]
    importlib.invalidate_caches()
    etat['version'] = version


def arreter(message):
    st.error(message)
    st.stop()


def controler_base():
    pg = lire('postgres')
    if pg is None: arreter('Connexion Supabase absente : complétez les Secrets Streamlit.')
    if str(pg.get('user', '')) != 'beram_prod_app.' + PROJET_ESSAIS:
        arreter('Arrêt de sécurité : cette application ne peut utiliser que la base BERAM-ESSAIS.')


def demander_code():
    code = str(lire('code_acces') or '')
    if len(code) < 12: arreter('Ajoutez dans les Secrets un code_acces d’au moins 12 caractères.')
    if st.session_state.get('essais_acces'): return
    st.title('BERAM, essais')
    with st.form('acces'):
        saisie = st.text_input('Code d’accès', type='password')
        envoi = st.form_submit_button('Entrer', type='primary')
    if envoi:
        erreurs = essais_de_code()
        erreurs[:] = [t for t in erreurs if time.time() - t < BLOCAGE]
        if len(erreurs) >= MAX_ERREURS: arreter('Trop d’essais. Réessayez dans 10 minutes.')
        if hmac.compare_digest(saisie.encode(), code.encode()):
            st.session_state['essais_acces'] = True
            st.rerun()
        erreurs.append(time.time())
        st.error('Code incorrect.')
    st.stop()


controler_base()
demander_code()
os.environ['BERAM_REQUIRE_SUPABASE'] = '1'
os.environ['BERAM_ENVIRONNEMENT'] = 'essais'
os.environ['BERAM_PRODUCTION'] = '1'  # mêmes contrôles de connexion que la production
sys.path.insert(0, str(ROOT))
st.warning('**BASE D’ESSAIS** : rien de ce que vous saisissez ici n’arrive dans BERAM64.')
recharger_modules()
runpy.run_path(str(ROOT / 'app.py'), run_name='__main__')
