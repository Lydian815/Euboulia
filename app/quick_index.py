"""Versioned, disposable index of actions. No modification to the SQLite library."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from functools import lru_cache
import ctypes as C
import mmap, os, shutil, struct, time, uuid
import fast_view as fv
import scratch_guard

HEADER=struct.Struct('<8s32sIIIIQ')
ENTRY=struct.Struct('<QI')
MAGIC=b'EUQF01\0\0'

class Mapping:
    def __init__(self,stack):self.stack=stack
    def __del__(self):self.stack.close()

class Index(C.Structure):
    _fields_=[('data',fv.P),('size',C.c_uint64),('batch',fv.U),('first',fv.U),
              ('last',fv.U),('reserved',fv.U)]

def path_for(db,bid):
    return fv.directory(db)/(fv.filename(db).stem+'.'+str(bid)+'.eq4.qf')

def valid(file,spec):
    bid,hands,sig=spec
    magic,digest,batch,count,first,last,size=HEADER.unpack(file.read(HEADER.size))
    if (magic!=MAGIC or digest!=bytes.fromhex(sig) or batch!=bid or count!=hands
        or not 0<first<=last or size!=os.fstat(file.fileno()).st_size
        or size<64+12*(last-first+2)):raise ValueError('Quick index needs rebuilding')
    return first,last,size

def status(db):
    hands=total=size=0
    for spec in fv.stamp(db):
        total+=spec[1]
        path=path_for(db,spec[0])
        if path.is_symlink():continue
        try:
            with path.open('rb') as f:
                _,_,n=valid(f,spec)
                hands+=spec[1];size+=n
        except (ValueError,OSError,struct.error):pass
    return dict(ready=bool(hands and hands==total),hands=hands,total=total,bytes=size)

@lru_cache(maxsize=2)
def _maps(records):
    stack=ExitStack()
    out=(Index*len(records))()
    try:
        for i,(path,spec,mtime) in enumerate(records):
            f=stack.enter_context(open(path,'rb'))
            lo,hi,size=valid(f,spec)
            if os.fstat(f.fileno()).st_mtime_ns!=mtime:raise ValueError('Quick index replaced')
            mm=stack.enter_context(mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ))
            v,release=fv.pointer(mm)
            stack.callback(release,C.byref(v))
            out[i]=Index(v.buf,v.len,spec[0],lo,hi,0)
        out.resources=Mapping(stack)
        return out
    except BaseException:
        stack.close()
        raise

def indexes(db):
    try:
        records=[]
        for spec in fv.stamp(db):
            path=path_for(db,spec[0])
            if path.is_symlink():return
            records.append((str(path),spec,path.stat().st_mtime_ns))
        if records:return _maps(tuple(records))
    except (ValueError,OSError,struct.error,BufferError):return

@lru_cache(None)
def engine():
    lib=fv.engine()
    p,u=fv.P,fv.U
    fv.api(lib,'quick_encoder',[],p)
    fv.api(lib,'quick_free',[p],None)
    fv.api(lib,'quick_encode',[p,u,p,u,p,u,p,p,u,p],p)
    return lib

def _encode(rows,stop):
    lib=engine()
    encoder=fv.checked(lib.quick_encoder())
    retry=(fv.U*513)()
    size=fv.U()
    result=[]
    try:
        for k,n,t,a,fix in rows:
            fv.check(stop)
            ptr=lib.quick_encode(encoder,n,t,len(t),a,len(a or b''),retry,fix,len(fix),C.byref(size))
            fv.checked(ptr)
            result.append((k,n,C.string_at(ptr,size.value),retry[1:1+retry[0]]))
        return result
    finally:lib.quick_free(encoder)

def _retry(db,k,n,t,a,missing,stop):
    import store,block_import
    fix=bytearray()
    for j in missing:
        fv.check(stop)
        raw=db.execute("SELECT eu_raw(?,'basic')",((k<<9)+j,)).fetchone()[0]
        play=raw.partition('*** SUMMARY ***')[0]
        try:
            drop=sum(store.money(v) for v in store.DROP.findall(play))
            data=block_import.events(store._moves(play,store.dealt_names(play)),drop)
        except (ValueError,TypeError,KeyError):data=b''
        fix+=struct.pack('<I',len(data))+data
    return _encode([(k,n,t,a,bytes(fix))],stop)[0][2]

def build(db,stop=lambda:False,notify=lambda _:None,*,force=False):
    specs=fv.stamp(db)
    if not specs:return status(db)
    limits=fv.spans(db)
    total=sum(s[1] for s in specs)
    cpu,free=fv.plan()
    workers=max(1,min(24,cpu,free//(96<<20),1+total//6000))
    done=0
    start=time.monotonic()
    def report():
        notify(dict(stage='quick',message='正在构建快捷筛选索引…',total=total,read=done,
                    workers=workers,indexSeconds=round(time.monotonic()-start,1)))
    report()
    for spec in specs:
        fv.check(stop)
        bid,count,sig=spec
        path=path_for(db,bid)
        path.parent.mkdir(parents=True,exist_ok=True)
        if path.is_symlink():raise OSError('Invalid index path')
        try:
            if force:raise ValueError('rebuild')
            with path.open('rb') as f:valid(f,spec)
            done+=count
            report()
            continue
        except (OSError,struct.error,ValueError):pass
        lo,hi,_=limits[bid]
        if not 0<lo<=hi or hi-lo>count+1000000:raise ValueError('Invalid pack range')
        directory=bytearray(ENTRY.size*(hi-lo+2))
        tmp=path.parent/('view-'+uuid.uuid4().hex+'.part')
        lease=None
        begin=done
        try:
            with tmp.open('xb') as out:
                lease=scratch_guard.start(tmp)
                out.seek(HEADER.size+len(directory))
                waiting=deque()
                def drain():
                    nonlocal done
                    items,future=waiting.popleft()
                    for row,(k,n,blob,missing) in zip(items,future.result()):
                        if missing:blob=_retry(db,*row[:4],missing,stop)
                        if not blob:raise ValueError('Invalid quick pack')
                        ENTRY.pack_into(directory,(k-lo)*12,out.tell(),n)
                        out.write(blob)
                        done+=n
                    if done//65536!=(done-sum(r[1] for r in items))//65536:
                        if shutil.disk_usage(path.parent).free<256<<20:raise OSError('Not enough space')
                        report()
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    rows=[];volume=0
                    for k,n,t,a in db.execute('SELECT id,n,tape,actions FROM main.packs WHERE id BETWEEN ? AND ? AND batch_id=? ORDER BY id',(lo,hi,bid)):
                        fv.check(stop)
                        if not 1<=n<=512:raise ValueError('Invalid pack')
                        rows.append((k,n,t,a,b''));volume+=len(t)+len(a or b'')
                        if len(rows)>=12 or volume>=3<<20:
                            waiting.append((rows,pool.submit(_encode,rows,stop)))
                            rows=[];volume=0
                            if len(waiting)>=workers*2:drain()
                    if rows:waiting.append((rows,pool.submit(_encode,rows,stop)))
                    while waiting:drain()
                fv.check(stop)
                if done-begin!=count:raise ValueError('Quick hand count mismatch')
                end=out.tell()
                for i in range(hi-lo+1,-1,-1):
                    pos,n=ENTRY.unpack_from(directory,i*12)
                    if not pos:ENTRY.pack_into(directory,i*12,end,0)
                    else:end=pos
                size=out.tell()
                out.seek(0)
                out.write(HEADER.pack(MAGIC,bytes.fromhex(sig),bid,count,lo,hi,size))
                out.write(directory)
                out.flush();os.fsync(out.fileno())
            fv.check(stop)
            _maps.cache_clear()
            try:os.replace(tmp,path)
            except PermissionError:
                raise OSError('请等待查询结束或关闭其他窗口后重试。 / Finish active queries and retry.') from None
            report()
        finally:
            try:tmp.unlink(missing_ok=True)
            finally:scratch_guard.finish(lease)
    return status(db)
