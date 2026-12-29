"""Ordered traversal of hand archives. Entries never become filesystem paths.

The dispatcher owns one root ZIP. Each queued task keeps its child ZipFile alive
until it has read its member. The backing store belongs to that child only.
"""
from __future__ import annotations
import io, os, shutil, struct, tempfile, zipfile, weakref, threading, time
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

MAX_DEPTH=32
MEMBER_RAM=48<<20
CHUNK=1<<20
LEAVES=('.txt','.csv')

class ArchiveError(ValueError):pass

class Inventory(NamedTuple):
    expanded:int
    files:int
    archives:int
    depth:int
    scratch:int

def nested(archive):
    return any(not m.is_dir() and m.filename.lower().endswith('.zip') for m in archive.infolist())

def check(cancel):
    if cancel and cancel():
        import store
        raise store.Cancelled()

def _limit(level):
    return max(2<<20,MEMBER_RAM//level)

class _Window(io.RawIOBase):
    """For metadata only, avoid copying/scanning an entire stored inner ZIP."""
    def __init__(self,parent,member):
        f=self.file=parent.fp
        f.seek(member.header_offset)
        hdr=f.read(30)
        if len(hdr)!=30 or hdr[:4]!=b'PK\x03\x04' or member.file_size!=member.compress_size:
            raise zipfile.BadZipFile('ZIP 子包头部无效')
        a,b=struct.unpack_from('<HH',hdr,26)
        self.start=member.header_offset+30+a+b
        self.length=member.file_size
        if self.start+self.length>parent.start_dir:raise zipfile.BadZipFile('ZIP 子包范围无效')
        self.pos=0
    def tell(self):return self.pos
    def seekable(self):return True
    def readable(self):return True
    def seek(self,offset,whence=0):
        num=(0,self.pos,self.length)[whence]+offset
        if num<0:raise OSError('ZIP 偏移量无效')
        self.pos=num
        return num
    def read(self,size=-1):
        remaining=max(0,self.length-self.pos)
        self.file.seek(self.start+self.pos)
        data=self.file.read(remaining if size<0 else min(size,remaining))
        self.pos+=len(data)
        return data

_cache_lock=threading.Lock()
_recent={}

def _root_stamp(z):
    if not z.filename:return None
    try:
        st=os.fstat(z.fp.fileno())
        return (os.path.normcase(os.path.abspath(z.filename)),st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
    except (OSError,AttributeError):
        return None

def _cached_child(key,metadata,member,parent):
    # Only compressed ZIP containers require full inflation during preflight.
    # Reuse their CRC-checked bytes once, never cache expanded TXT or CSV.
    if key is None or member.compress_type==zipfile.ZIP_STORED:return None
    now=time.monotonic()
    with _cache_lock:
        for k in list(_recent):
            if now-_recent[k][0]>180 or k[0]!=key[0]:del _recent[k]
        if not metadata:
            found=_recent.pop(key,None)
            return found[1] if found else None
        if key in _recent:return _recent[key][1]
        import import_pool
        budget=min(192<<20,(import_pool.memory_available() or (512<<20))//16)
        if (member.file_size>min(budget,96<<20) or member.compress_size>128<<20 or
                len(_recent)>=256 or sum(len(x[1]) for x in _recent.values())+member.file_size>budget):
            return None
        data=parent.read(member)
        _recent[key]=(now,data)
        return data

def _child(parent,m,level,metadata,cancel,scratch,key):
    cached=_cached_child(key,metadata,m,parent)
    if cached is not None:
        buf=io.BytesIO(cached)
    elif metadata and m.compress_type==zipfile.ZIP_STORED:
        buf=_Window(parent,m)
    elif m.file_size<=_limit(level):
        # ZipFile.read checks the CRC of the complete nested archive.
        buf=io.BytesIO(parent.read(m))
    else:
        directory=scratch or tempfile.gettempdir()
        if shutil.disk_usage(directory).free < m.file_size+(128<<20):
            raise ArchiveError('临时空间不足，无法读取 ZIP 子包。')
        buf=tempfile.TemporaryFile(dir=directory)
        try:
            with parent.open(m) as f:
                while True:
                    check(cancel)
                    part=f.read(CHUNK)
                    if not part:break
                    buf.write(part)
            if buf.tell()!=m.file_size:raise zipfile.BadZipFile('子包不完整')
            buf.seek(0)
        except BaseException:
            buf.close()
            raise
    try:
        z=zipfile.ZipFile(buf)
    except BaseException:
        buf.close()
        raise
    # A worker may still be reading the previous pack. Its (zip, info)
    # tuple holds a strong reference until the read completes.
    weakref.finalize(z,buf.close)
    return z

def entries(archive,cancel=None,*,metadata=False,counters=None,scratch=None):
    """Depth first in central-directory order, including duplicate filenames."""
    def visit(parent,level,spilled,route):
        for i,info in enumerate(parent.infolist()):
            if info.is_dir():continue
            ext=Path(info.filename).suffix.lower()
            if ext not in (*LEAVES,'.zip'):continue
            check(cancel)
            if info.flag_bits&1:raise ArchiveError('压缩包包含加密的子包或手牌文件，请先解密。')
            if ext!='.zip':
                yield parent,i,info,ext
                continue
            if level>=MAX_DEPTH:raise ArchiveError(f'ZIP 嵌套超过 {MAX_DEPTH} 层，已停止。')
            need=spilled+(info.file_size if info.file_size>_limit(level) else 0)
            if counters is not None:
                counters[0]+=1
                counters[1]=max(counters[1],level+1)
                counters[2]=max(counters[2],need)
            try:
                key=route+((info.header_offset,info.CRC,info.compress_size,info.file_size),) if route else None
                child=_child(parent,info,level,metadata,cancel,scratch,key)
                yield from visit(child,level+1,need,key)
                del child
            except (zipfile.BadZipFile,NotImplementedError,EOFError) as exc:
                raise ArchiveError(f'第 {level+1} 层 ZIP 无法读取，成员为 {info.filename[:120]}。') from exc
    stamp=_root_stamp(archive)
    yield from visit(archive,1,0,(stamp,) if stamp else None)

@lru_cache(maxsize=12)
def _inventory(path,stamp,length,scratch):
    # A normal ZipFile eagerly allocates every ZipInfo, even for preflight.
    # Check only high-count WPK packages before entering the GG reader.
    import wpk_archive
    if wpk_archive.bulk_wpk(path, length):
        raise ArchiveError('这个大型 ZIP 的前几份牌谱来自 PKNG 或 PMS。请新建 WPK / PokerStars 库导入。')
    total=count=0
    counters=[1,1,0]
    with zipfile.ZipFile(path) as z:
        for _,_,m,_ in entries(z,metadata=True,counters=counters,scratch=scratch):
            total+=m.file_size
            count+=1
    return Inventory(total,count,*counters)

# A preflight may have used a different scratch folder. Only share its
# size estimate for memory planning. CRCs and records are always read again.
_hints={}
def _stamp(p):
    st=p.stat()
    return (p,st.st_mtime_ns,st.st_size,st.st_ctime_ns,st.st_ino)
def last_expansion(path):
    with _cache_lock:return _hints.get(_stamp(Path(path).resolve()))
def inventory(path,scratch=None):
    p=Path(path).resolve()
    k=_stamp(p)
    result=_inventory(p,k[1],k[2],scratch)
    with _cache_lock:
        if len(_hints)>12:_hints.clear()
        _hints[k]=result.expanded
    return result

def workload(z):
    """Scheduling hint only. Never use estimates to filter or deduplicate."""
    return sum(m.file_size*(6 if m.filename.lower().endswith('.zip') else 1)
               for m in z.infolist() if not m.is_dir() and m.filename.lower().endswith(LEAVES+('.zip',)))
