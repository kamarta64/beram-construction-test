"""Candidat V16. Ne jamais activer avant validation de la reprise privée."""
import os,runpy,sys
from pathlib import Path
os.environ['BERAM_REQUIRE_SUPABASE']='1'
os.environ['BERAM_PRODUCTION']='1'
root=Path(__file__).resolve().parent/'beram_v16'
sys.path.insert(0,str(root))
runpy.run_path(str(root/'app.py'),run_name='__main__')
