"""Independent BERAM V16 acceptance deployment. Never falls back to local SQLite."""
import os,runpy,sys
from pathlib import Path
os.environ['BERAM_REQUIRE_SUPABASE']='1'
root=Path(__file__).resolve().parents[1]/'beram_v16'
sys.path.insert(0,str(root))
runpy.run_path(str(root/'app.py'),run_name='__main__')
