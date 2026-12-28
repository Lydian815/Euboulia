"""Small locked receipts for disposable files. Published data is never a cleanup target."""
import json, os, re, stat
from pathlib import Path

BASE=r'[A-Za-z0-9_-]{1,64}'
UID=r'[a-f0-9]{32}'
STAGING=re.compile(r'\.eub-import-'+UID+r'\.part')
CACHE=re.compile('(?:'+BASE+r'\.'+UID+'|view-'+UID+r'(?:\.json)?|summary-'+UID+r')\.part')
TAG='Euboulia/scratch/1'

def _id(path):
    s=path.lstat()
    if (s.st_nlink!=1 or not s.st_ino or not stat.S_ISREG(s.st_mode)
            or getattr(s,'st_file_attributes',0)&0x400 or path.resolve()!=path):
        raise ValueError('Not an ordinary private file')
    return [s.st_dev,s.st_ino,getattr(s,'st_birthtime_ns',0)]

def _lock(f):
    f.seek(0)
    if os.name=='nt':
        import msvcrt
        msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
    else:
        import fcntl
        fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)

def _exists(path):
    try:path.lstat()
    except FileNotFoundError:return False
    return True

def _parts(path,sql):
    if sql:
        for tail in ('-journal','-shm','-wal'):yield path.with_name(path.name+tail)
    yield path

def _receipt(path):return path.with_name(path.name+'.owner')

def _remove_marker(path,sig):
    try:
        if _id(path)==sig:path.unlink()
    except (OSError,ValueError):pass

def start(path,source=None):
    """Called after exclusive creation, before any expensive writes."""
    isdb=source is not None
    if not (STAGING if isdb else CACHE).fullmatch(path.name):return
    if isdb and (source.parent!=path.parent or not re.fullmatch(BASE+r'\.db',source.name)):return
    if path.parent.resolve()!=path.parent:return
    mark=_receipt(path)
    h=None;sig=None
    try:
        record=dict(tag=TAG,temp=path.name,file=_id(path))
        if isdb:
            record.update(db=source.name,original=_id(source),length=source.stat().st_size)
        h=mark.open('x+b',buffering=0)
        _lock(h)
        sig=record['owner']=_id(mark)
        b=json.dumps(record,separators=(',',':')).encode('ascii')
        if h.write(b)!=len(b):raise OSError('Short receipt write')
        os.fsync(h.fileno())
        return h,sig,path,isdb
    except (OSError,ValueError):
        # A restricted filesystem cannot enable automatic recovery. The normal
        # try/finally cleanup still covers cancellations and ordinary failures.
        if h is not None:
            h.close()
            if sig is not None:_remove_marker(mark,sig)
        return

def finish(lease):
    if lease is None:return
    h,sig,path,isdb=lease
    try:
        done=not any(_exists(p) for p in _parts(path,isdb))
    except OSError:done=False
    finally:h.close()
    if done:_remove_marker(_receipt(path),sig)

def _recover(mark,pattern,sql):
    path=mark.with_suffix('')
    if not pattern.fullmatch(path.name) or mark!=_receipt(path):return 0
    sig=_id(mark)
    if mark.stat().st_size>2048:return 0
    released=0
    with mark.open('r+b',buffering=0) as h:
        _lock(h)  # A live writer keeps this byte locked through publication.
        data=json.loads(h.read(2049))
        if (not isinstance(data,dict) or data.get('tag')!=TAG or data.get('temp')!=path.name or
            data.get('owner')!=sig or _id(mark)!=sig):return 0
        if _exists(path):
            if data.get('file')!=_id(path):return 0
            if sql:
                name=data.get('db')
                if not isinstance(name,str) or not re.fullmatch(BASE+r'\.db',name):return 0
                db=mark.parent/name
                if data.get('original')!=_id(db) or db.stat().st_size!=data.get('length'):return 0
                with db.open('rb') as original:
                    if original.read(16)!=b'SQLite format 3\0':return 0
                if path.stat().st_size:
                    with path.open('rb') as tmp:
                        if tmp.read(16)!=b'SQLite format 3\0':return 0
            # The names of sidecars are derived from the verified temp file
            # only, never from paths or suffixes supplied in the receipt.
            targets=[(p,_id(p)) for p in _parts(path,sql) if _exists(p)]
            for p,expected in targets:
                if _id(p)!=expected:return released
                size=p.stat().st_size
                p.unlink()
                released+=size
        if any(_exists(p) for p in _parts(path,sql)):return released
    _remove_marker(mark,sig)
    return released

def recover(folder):
    """Only inspect app-owned staging namespaces, never old unmarked files."""
    if folder.name not in ('libraries','index-cache'):return 0
    sql=folder.name=='libraries'
    total=0
    try:
        if not folder.is_dir() or folder.resolve()!=folder:return 0
        for mark in folder.glob('*.part.owner'):
            try:total+=_recover(mark,STAGING if sql else CACHE,sql)
            except (OSError,ValueError,RuntimeError,RecursionError):
                # Locked, incomplete, stale or irregular: leave for the owner.
                pass
    except (OSError,RuntimeError):pass
    return total
