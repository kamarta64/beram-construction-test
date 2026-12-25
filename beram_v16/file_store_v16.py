"""Private document persistence with local, PostgreSQL staging, or Supabase Storage S3.
Object identifiers remain the legacy relative paths, so the existing metadata stays intact.
"""
from pathlib import Path, PurePosixPath
from hashlib import sha256
import mimetypes
import uuid
import os
from io import BytesIO

MAX_BYTES=25*1024*1024

def clean_key(path):
    p=PurePosixPath(str(path).replace('\\','/'))
    if p.is_absolute() or '..' in p.parts or len(p.parts)<2 or p.parts[0]!='pieces_jointes':raise ValueError('Chemin de document invalide.')
    return p.as_posix()

class FileStore:
    def __init__(self, base, db_factory, cloud=False, s3=None):
        self.base=Path(base).resolve(); self.db=db_factory; self.cloud=cloud; self.s3=None; self.bucket=None; self.production=os.environ.get('BERAM_PRODUCTION')=='1'
        if s3:
            import boto3
            from botocore.config import Config
            endpoint=s3['endpoint']
            if not endpoint.startswith('https://'):raise ValueError('Endpoint Storage HTTPS requis.')
            self.bucket=s3['bucket']
            if self.bucket!=('beram-documents' if self.production else 'beram-documents-test'):raise ValueError('Bucket dédié à cet environnement obligatoire.')
            self.s3=boto3.client('s3',endpoint_url=endpoint,region_name=s3['region'],aws_access_key_id=s3['access_key_id'],aws_secret_access_key=s3['secret_access_key'],config=Config(signature_version='s3v4',s3={'addressing_style':'path'},connect_timeout=10,read_timeout=30,retries={'max_attempts':2}))
    @property
    def mode(self):return 'Supabase Storage privé' if self.s3 else (('PostgreSQL privé' if self.production else 'PostgreSQL privé (test)') if self.cloud else 'Dossier local')
    def local(self,key):
        p=(self.base/clean_key(key)).resolve()
        if self.base not in p.parents:raise ValueError('Chemin hors application.')
        return p
    def put(self,key,data,mime=None):
        k=clean_key(key); data=bytes(data)
        if len(data)>MAX_BYTES:raise ValueError('Fichier supérieur à 25 Mo.')
        mime=mime or mimetypes.guess_type(k)[0] or 'application/octet-stream'
        if self.s3:
            self.s3.put_object(Bucket=self.bucket,Key=k,Body=data,ContentType=mime)
        elif self.cloud:
            with self.db() as c:c.execute('INSERT INTO documents_binaires(chemin,contenu,sha256,mime) VALUES(?,?,?,?) ON CONFLICT(chemin) DO UPDATE SET contenu=excluded.contenu,sha256=excluded.sha256,mime=excluded.mime',(k,data,sha256(data).hexdigest(),mime))
        else:
            p=self.local(k);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
        return k
    def get(self,key):
        k=clean_key(key)
        if self.s3:
            from botocore.exceptions import ClientError
            try:return self.s3.get_object(Bucket=self.bucket,Key=k)['Body'].read()
            except ClientError as e:
                if str(e.response.get('Error',{}).get('Code')) not in ('NoSuchKey','404','NotFound'):raise
                # Allow previously staged pilot files to remain readable until explicitly migrated.
        if self.cloud:
            with self.db() as c:r=c.execute('SELECT contenu,sha256 FROM documents_binaires WHERE chemin=?',(k,)).fetchone()
            if not r:raise FileNotFoundError(k)
            b=bytes(r[0]);
            if sha256(b).hexdigest()!=r[1]:raise IOError('Contrôle intégrité document échoué')
            return b
        return self.local(k).read_bytes()
    def exists(self,key):
        if not key:return False
        try:self.get(key);return True
        except FileNotFoundError:return False
    def remove(self,key):
        if not key:return
        k=clean_key(key)
        if self.s3:self.s3.delete_object(Bucket=self.bucket,Key=k)
        if self.cloud:
            with self.db() as c:c.execute('DELETE FROM documents_binaires WHERE chemin=?',(k,))
        elif not self.s3:self.local(k).unlink(missing_ok=True)
    def copy(self,source,directory):
        k=clean_key(str(PurePosixPath(directory)/(uuid.uuid4().hex+PurePosixPath(source).suffix)))
        return self.put(k,self.get(source))
    def upload(self,uploaded,directory,prefix=''):
        name=Path(str(uploaded.name).replace('\\','/')).name.replace('..','_')
        key=clean_key(str(PurePosixPath(directory)/(prefix+uuid.uuid4().hex+'_'+name)))
        return self.put(key,uploaded.getbuffer(),getattr(uploaded,'type',None)),name
