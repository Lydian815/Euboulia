"""Read-only projections over immutable v3 batches. No data migration required.

Missing, obsolete, incompatible or damaged caches always select the SQLite
reader. Only the local managed build job is allowed to create these files.
"""
from __future__ import annotations
import ctypes as C, hashlib, json, mmap, os, shutil, sqlite3, struct, sys, threading, time, uuid
from pathlib import Path
from contextlib import closing,ExitStack,contextmanager
from concurrent.futures import ThreadPoolExecutor,ProcessPoolExecutor
from collections import deque
from functools import lru_cache
from datetime import datetime
import import_pool,frames,allin,scope_filters,scratch_guard

ROOT=Path(__file__).resolve().parent
P=C.c_void_p;U=C.c_uint32;I=C.c_int;L=C.c_uint64;UP=C.POINTER(U)
VERSION=5
U32=struct.Struct('<I')
class Unsupported(ValueError):pass
class BadCache(ValueError):pass

def api(lib,name,args,ret):
    fn=getattr(lib,name);fn.argtypes=args;fn.restype=ret

@lru_cache(maxsize=1)
def engine():
    lib=C.CDLL(str(ROOT/'euquery_shares.dll'))
    api(lib,'eq_error',[],C.c_char_p)
    api(lib,'eq_make',[P,U,P,U,UP],P)
    api(lib,'eq_free',[P],None)
    api(lib,'eq_roll',[U,U],P)
    api(lib,'eq_roll_add',[P,P,U],I)
    api(lib,'eq_roll_end',[P,UP],P)
    api(lib,'eq_roll_close',[P],None)
    if hasattr(lib,'eq_open'):install(lib)
    return lib
def checked(result):
    if not result:raise BadCache(engine().eq_error().decode('utf8','replace') or '查询索引与实现版本不符。')
    return result

def filename(db):
    path=db.execute('PRAGMA main.database_list').fetchone()[2]
    if not path:raise Unsupported('内存库不生成磁盘索引。')
    return Path(path).resolve()
def directory(db):
    p=filename(db)
    if getattr(db,'projection_folder',None):return Path(db.projection_folder).resolve()
    return (p.parent.parent/'index-cache' if p.parent.name=='libraries' else p.parent/'fast-cache')
def paths(folder,key,bid):
    return (folder/f'{key}.{bid}.eq4',folder/f'{key}.{bid}.eq4.json')
def stamp(db):
    value=db.execute("SELECT value FROM main.sand_meta WHERE key='identity'").fetchone()
    if not value or not value[0]:raise Unsupported('未设置牌库标识。')
    rows=db.execute("SELECT id,started,finished,added,filename FROM main.batches WHERE status='done' AND added>0 ORDER BY id")
    return [(r[0],r[3],hashlib.sha256(json.dumps((VERSION,allin.TAG.hex(),value[0],tuple(r))).encode()).hexdigest()) for r in rows]
def header(folder,key,spec):
    bid,hands,sig=spec
    path,meta=paths(folder,key,bid)
    if meta.is_symlink() or path.is_symlink() or not meta.is_file() or not path.is_file():return
    try:
        if meta.stat().st_size>1<<20:return
        h=json.loads(meta.read_bytes())
        st=path.stat()
        if (h['signature']==sig and h['count']==hands and h['version']==VERSION and
            st.st_size==h['bytes'] and h['mtime']==st.st_mtime_ns and 0<h['footer']<st.st_size):
            return h
    except (ValueError,TypeError,KeyError,OSError):pass

def check(stop):
    if stop and stop():raise InterruptedError('已停止生成查询索引。')

def spans(db):
    # Packs are appended under one transaction per batch. Find the edges
    # with primary-key seeks. _create verifies all rows before publication.
    rows=list(db.execute("SELECT id,added FROM main.batches WHERE status='done' AND added>0 ORDER BY id"))
    if not rows:return {}
    low,high=db.execute("SELECT (SELECT min(id) FROM main.packs),(SELECT max(id) FROM main.packs)").fetchone()
    result={}
    for i,(bid,n) in enumerate(rows):
        first=db.execute('SELECT id,batch_id FROM main.packs WHERE id>=? ORDER BY id LIMIT 1',(low,)).fetchone()
        if not first or first[1]!=bid:break
        a=low=first[0];b=high
        if i+1<len(rows):
            while a<b:
                mid=(a+b+1)//2
                row=db.execute('SELECT batch_id FROM main.packs WHERE id>=? ORDER BY id LIMIT 1',(mid,)).fetchone()
                if row and row[0]==bid:a=mid
                else:b=mid-1
        else:a=high
        result[bid]=(low,a,n)
        low=a+1
    if len(result)==len(rows):return result
    return {k:(a,b,n) for k,a,b,n in db.execute(
        'SELECT batch_id,min(id),max(id),sum(n) FROM main.packs GROUP BY batch_id')}

def _patch_batch(task):
    # One independent read transaction per range in the app process pool.
    from contextlib import closing
    import store
    path,lo,hi=task
    with closing(store.connect(Path(path).as_uri()+'?mode=ro',uri=True)) as db:
        out=[]
        for k,f,t in db.execute("SELECT id,fact,tape FROM main.packs WHERE id BETWEEN ? AND ? ORDER BY id",(lo,hi)):
            def restore(j):return db.execute("SELECT eu_raw(?,'EV')",(k*512+j,)).fetchone()[0]
            out.append((allin.key(f,t),allin.pack_patch(allin.sparse(f,t,restore))))
        return out

def plan():
    cpu=max(1,(getattr(os,'process_cpu_count',os.cpu_count)() or 1)-1)
    free=import_pool.memory_available() or (768<<20)
    return cpu,free

def _equity_pool(workers):
    # Check IPC before consuming a range. A restricted desktop can deny
    # Windows named pipes even when the database is fully writable.
    pool=None
    try:
        pool=ProcessPoolExecutor(workers)
        pool.submit(int,0).result()
        return pool
    except (OSError,RuntimeError,ImportError):
        if pool is not None:pool.shutdown(wait=True,cancel_futures=True)
        return ThreadPoolExecutor(min(4,workers),thread_name_prefix='equity')

def warm_ev(db,limits,selected,stop,notify):
    # Use processes only for the CPU-heavy new packs, never rewrite source EV.
    path=filename(db);cpu,free=plan()
    workers=max(1,min(16,cpu,free//(320<<20)))
    steps=[(str(path),i,min(i+255,limits[k][1])) for k in selected for i in range(limits[k][0],limits[k][1]+1,256)]
    if not steps:return
    t=time.perf_counter()
    with ExitStack() as ctx:
        cache=ctx.enter_context(closing(allin.open_cache(path.parent/'ev-v1.cache')))
        pool=ctx.enter_context(_equity_pool(workers)) if workers>1 and len(steps)>3 else None
        if pool:ctx.callback(pool.shutdown,wait=True,cancel_futures=True)
        pending=deque()
        try:
            for i,task in enumerate(steps):
                check(stop)
                if pool:
                    while len(pending)<min(workers*2,len(steps)-i):
                        pending.append(pool.submit(_patch_batch,steps[i+len(pending)]))
                    pairs=pending.popleft().result()
                else:pairs=_patch_batch(task)
                cache.executemany('INSERT OR REPLACE INTO ev VALUES(?,?)',pairs)
                if i%20==0:
                    cache.commit()
                    notify(dict(read=i+1,total=len(steps),seconds=round(time.perf_counter()-t,1),message='正在核算 All-in EV…'))
            cache.commit()
        finally:
            for task in pending:task.cancel()
    return round(time.perf_counter()-t,4)

class OverlapEV:
    """Keep a bounded read-ahead of solved packs in front of the ordered reader.

    Separate read transactions see the already published library. Validate
    every pair of compressed columns before applying a result. Old batches
    still use their persisted cache and never enter the process pool.
    """
    def __init__(self,stack,db,limits,selected,workers,stop):
        path=filename(db)
        self.stop=stop
        self.db=stack.enter_context(closing(allin.open_cache(path.parent/'ev-v1.cache')))
        self.db.execute('PRAGMA cache_size=-32768')
        self.steps=iter((str(path),lo,min(lo+127,limits[k][1])) for k in selected
                        for lo in range(limits[k][0],limits[k][1]+1,128))
        self.limit=workers*2
        self.pool=_equity_pool(workers)
        stack.callback(self.pool.shutdown,wait=True,cancel_futures=True)
        self.queue=deque()
        self.items=deque()
        self.done=0
        self.fill()
    def fill(self):
        while len(self.queue)<self.limit:
            step=next(self.steps,None)
            if not step:break
            self.queue.append(self.pool.submit(_patch_batch,step))
    def take(self,f,t):
        while not self.items:
            check(self.stop)
            if not self.queue:raise BadCache('全下 EV 记录不足。')
            self.items.extend(self.queue.popleft().result())
            self.fill()
            if not self.items:continue
            # Batch writes are independent of the subsequent chart. Release
            # the cache writer between small groups of ranges.
            self.db.executemany('INSERT OR REPLACE INTO ev VALUES(?,?)',self.items)
            self.done+=1
            if self.done%12==0:self.db.commit()
        key,value=self.items.popleft()
        if allin.key(f,t)!=key:raise BadCache('全下 EV 与手牌原文不一致。')
        patch=allin.unpack_patch(value)
        if patch is None:raise BadCache('全下 EV 校验错误。')
        return patch
    def finish(self):
        while self.queue:
            check(self.stop)
            if self.queue.popleft().result():raise BadCache('全下 EV 记录过多。')
            self.fill()
        if self.items:raise BadCache('全下 EV 尾部不匹配。')
        self.db.commit()

def encode(task):
    data,keys=task
    size=U()
    ptr=checked(engine().eq_make(data,len(data),keys,len(keys),C.byref(size)))
    try:return C.string_at(ptr,size.value)
    finally:engine().eq_free(ptr)

def batches(db,bid,lo,hi,cache,stop,observe=None):
    fmt=struct.Struct('<8I')
    data=bytearray();nrows=low=high=0
    def emit():
        keys=db.execute("""SELECT eu_keyset(id,site_key,prefix,digits) FROM (
         SELECT d.id,d.site_key,r.prefix,coalesce(d.site_digits,r.width) digits
         FROM main.deals d CROSS JOIN main.rooms r ON d.room=r.id
         WHERE d.id BETWEEN ? AND ? AND d.batch_id=? ORDER BY d.id)""",(low,high,bid)).fetchone()[0]
        if len(keys)!=nrows*36:raise Unsupported('旧库的手牌顺序不连续，请使用常规查询。')
        return bytes(data),keys
    sql="""SELECT p.id,p.n,p.fact,p.tape,p.actions,s.base,s.ids,s.marks FROM main.packs p
        JOIN main.scans s ON s.pack=p.id WHERE p.id BETWEEN ? AND ? AND p.batch_id=? ORDER BY p.id"""
    for k,n,f,t,a,base,ids,m in db.execute(sql,(lo,hi,bid)):
        check(stop)
        if nrows>=16384 or len(data)>12<<20:
            yield emit()
            data.clear();nrows=low=high=0
        if not 1<=n<=512 or len(m)!=8*n or (ids is not None and len(ids)!=8*n):raise Unsupported('统计结构不匹配。')
        if observe:observe((k,bid,n,f,t,a,base,ids,m))
        ids=ids or b'';a=a or b''
        start=int.from_bytes(ids[:8],'little') if ids else base
        end=int.from_bytes(ids[-8:],'little') if ids else base+n-1
        if start<=high or end<start:raise Unsupported('旧库需要使用按手号查询。')
        if not low:low=start
        high=end
        patch=None
        if isinstance(cache,OverlapEV):patch=cache.take(f,t)
        elif cache is not None:
            row=cache.execute('SELECT v FROM ev WHERE k=?',(allin.key(f,t),)).fetchone()
            if row:patch=allin.unpack_patch(row[0])
        if patch is None:
            def restore(j):return db.execute("SELECT eu_raw(?,'EV')",(k*512+j,)).fetchone()[0]
            patch=allin.sparse(f,t,restore)
        data.extend(fmt.pack(n,k,base,len(f),len(ids),len(patch),len(a),len(t)))
        for col in (f,ids,patch,a,m,t):data.extend(col)
        nrows+=n
    if data:yield emit()

def _create(db,folder,key,spec,limits,cache,stop,notify,budget=None,observe=None):
    start=time.perf_counter()
    bid,count,sig=spec
    if bid not in limits or count!=limits[bid][2]:raise Unsupported('索引手数不匹配。')
    lo,hi,_=limits[bid]
    fpath,jpath=paths(folder,key,bid)
    if fpath.is_symlink() or jpath.is_symlink():raise Unsupported('查询缓存目录无效。')
    tmp=folder/('view-'+uuid.uuid4().hex+'.part')
    desc=tmp.with_suffix('.json.part')
    lib=engine()
    cpu,free=plan()
    workers=max(1,min(cpu,12,free//(232<<20),1+count//100000))
    cap=min(6000000,free//1200,max(200000,count//2))
    pcap=min(3000000,free//1100)
    done=seats=blocks=0
    def consume(f,fut):
        nonlocal done,seats,blocks
        check(stop)
        data=fut.result()
        checked(lib.eq_roll_add(roll,data,len(data)))
        n,m=struct.unpack_from('<II',data,8)
        done+=n;seats+=m;blocks+=1
        f.write(data)
        if budget is not None and f.tell()+4096>budget:raise OSError('已达到可选索引空间预算。')
        if not blocks%32:
            if shutil.disk_usage(folder).free<(256<<20):raise OSError('临时磁盘空间不足。')
            notify(dict(read=done,total=count,batch=bid,seconds=round(time.perf_counter()-start,1),message='正在生成位置与曲线索引…'))
    lease=desc_lease=None
    roll=checked(lib.eq_roll(cap,pcap))
    try:
        pool=ThreadPoolExecutor(workers,thread_name_prefix='projection')
        try:
            with tmp.open('xb',buffering=1<<20) as f:
                lease=scratch_guard.start(tmp)
                q=deque()
                for task in batches(db,bid,lo,hi,cache,stop,observe):
                    q.append(pool.submit(encode,task))
                    if len(q)>=workers+1:consume(f,q.popleft())
                while q:consume(f,q.popleft())
                if done!=count:raise BadCache('查询索引计数未通过，原牌库保持可用。')
                footer=f.tell()
                size=U();ptr=checked(lib.eq_roll_end(roll,C.byref(size)))
                raw=(C.c_char*size.value).from_address(ptr)
                levels,players=struct.unpack_from('<II',raw,4)
                if budget is not None and f.tell()+size.value+4096>budget:raise OSError('已达到可选索引空间预算。')
                f.write(raw)
                f.flush();os.fsync(f.fileno())
        finally:pool.shutdown(wait=True,cancel_futures=True)
        check(stop)
        st=tmp.stat()
        head=dict(lineEvents=True,version=VERSION,signature=sig,count=count,batch=bid,bytes=st.st_size,mtime=st.st_mtime_ns,
                  footer=footer,blocks=blocks,seats=seats,levels=levels,players=players,seconds=round(time.perf_counter()-start,4))
        with desc.open('x',encoding='utf8') as f:
            desc_lease=scratch_guard.start(desc)
            json.dump(head,f,separators=(',',':'));f.flush();os.fsync(f.fileno())
        os.replace(tmp,fpath);os.replace(desc,jpath)
        return head
    finally:
        lib.eq_roll_close(roll)
        try:
            for part in (tmp,desc):
                if part.is_file() and not part.is_symlink():part.unlink()
        finally:
            scratch_guard.finish(desc_lease)
            scratch_guard.finish(lease)

def build(db,stop=lambda:False,notify=lambda _:None,*,force=False,warm_ids=(),byte_budget=None,observe=None):
    if not (getattr(db,'native_rows',False) and db.scans and db.speed and sys.byteorder=='little'):
        raise Unsupported('旧库继续使用原有读取器。')
    key=filename(db).stem
    folder=directory(db)
    if folder.absolute()!=folder.resolve():raise Unsupported('缓存目录无效。')
    folder.mkdir(parents=True,exist_ok=True)
    specs=stamp(db)
    found={s[0]:(None if force else header(folder,key,s)) for s in specs}
    missing=[s for s in specs if not (found[s[0]] or {}).get("lineEvents")]
    if not missing:
        if os.environ.get('EUBOULIA_FAST_VIEW','1')=='0' or view(db) is not None:return found
        missing=list(specs)
    # Drop dormant read-only Windows mappings before replacing a damaged
    # file. Existing readers own their view until their query ends.
    if any(paths(folder,key,bid)[0].is_file() for bid,_,_ in missing):release()
    start=time.perf_counter()
    limits=spans(db)
    selected=[s[0] for s in missing if s[0] in warm_ids]
    cpu,free=plan()
    workers=min(12,(cpu+1)//2,free//(512<<20),sum(limits[k][2] for k in selected)//100000)
    stream=bool(selected) and workers>=2 and os.environ.get('EUBOULIA_STREAM_EV','1')!='0'
    if selected and not stream:warm_ev(db,limits,selected,stop,notify)
    with ExitStack() as ctx:
        cache=None;ev=filename(db).parent/'ev-v1.cache'
        pipeline=None
        if ev.is_file() and (not stream or len(selected)!=len(missing)):
            cache=ctx.enter_context(closing(sqlite3.connect(ev.as_uri()+'?mode=ro',uri=True,timeout=3)))
            cache.execute('PRAGMA cache_size=-98304')
        for spec in missing:
            bid,count,_=spec
            check(stop)
            if shutil.disk_usage(folder).free<max(384<<20,count*320+(256<<20)):
                raise OSError('磁盘余量不足以生成可选索引。')
            if byte_budget is not None:
                prev=paths(folder,key,bid)[0]
                if prev.is_file():byte_budget+=prev.stat().st_size
                if byte_budget<count*128:raise OSError('查询缓存空间预算不足。')
            active=cache
            if stream and bid in selected:
                if pipeline is None:pipeline=OverlapEV(ctx,db,limits,selected,workers,stop)
                active=pipeline
            found[bid]=_create(db,folder,key,spec,limits,active,stop,notify,byte_budget,observe)
            if byte_budget is not None:byte_budget-=found[bid]['bytes']+4096
            notify(dict(read=count,total=count,batch=bid,seconds=round(time.perf_counter()-start,1),message='本批查询索引已核对。'))
        if pipeline:pipeline.finish()
    return found


def install(lib):
    api(lib,'eq_open',[],P)
    api(lib,'eq_close',[P],None)
    api(lib,'eq_attach',[P,P,L,L,U,U,U],I)
    api(lib,'eq_seal',[P],I)
    api(lib,'eq_has_positions',[P],I)
    api(lib,'eq_bounds',[P,UP],I)
    api(lib,'eq_sparse',[P,P,U,U,U,P],P)
    api(lib,'eq_drop_sparse',[P],None)
    api(lib,'eq_positions',[P,P,P],I)
    install_lines(lib)
    api(lib,'eq_profiles',[P,P,P,U],I)
    if hasattr(lib,'eq_chart'):install_chart(lib)
    if hasattr(lib,'eq_page'):install_list(lib)

class _Buffer(C.Structure):
    _fields_=[('buf',P),('owner',P),('len',C.c_ssize_t),('stride',C.c_ssize_t),('readonly',I),('ndim',I),
              ('format',P),('shape',P),('strides',P),('suboffsets',P),('internal',P)]
def pointer(mm):
    # mmap.ACCESS_COPY commits the entire mapped size on Windows. Retain a
    # read-only mapping and a matching exported buffer for the same lifetime.
    v=_Buffer()
    get=C.pythonapi.PyObject_GetBuffer;get.argtypes=[C.py_object,P,I];get.restype=I
    release=C.pythonapi.PyBuffer_Release;release.argtypes=[P];release.restype=None
    if get(mm,C.byref(v),0):raise BadCache('无法映射只读缓存。')
    return v,release

class View:
    def __init__(self,records):
        lib=engine();self.resources=ExitStack();self.rosters={}
        self.handle=checked(lib.eq_open())
        try:
            self.n=self.seats=self.maxbatch=0
            for rec in records:
                name,bid,sz,mtime,footer,n,seats,sig=rec
                f=self.resources.enter_context(open(name,'rb'))
                st=os.fstat(f.fileno())
                if (st.st_size,st.st_mtime_ns)!=(sz,mtime):raise BadCache('缓存已更换。')
                mm=self.resources.enter_context(mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ))
                v,release=pointer(mm)
                self.resources.callback(release,C.byref(v))
                checked(lib.eq_attach(self.handle,v.buf,v.len,footer,bid,n,seats))
                self.n+=n;self.seats+=seats;self.maxbatch=max(self.maxbatch,bid)
            checked(lib.eq_seal(self.handle))
            self.resources.callback(lib.eq_close,self.handle)
        except BaseException:
            lib.eq_close(self.handle);self.resources.close()
            raise
    def __del__(self):
        if hasattr(self,'resources'):self.resources.close()

@lru_cache(maxsize=2)
def _open(records):return View(records)
def release():
    _open.cache_clear()
def discard(folder,key):
    release()
    folder=Path(folder)
    if not folder.is_dir() or folder.resolve()!=folder.absolute() or not key or not all(c.isalnum() or c in '-_' for c in key):return
    for file in folder.glob(key+'.*.eq4*'):
        parts=file.name.split('.')
        if parts[0]!=key or not parts[1].isdecimal() or parts[2:] not in (['eq4'],['eq4','json']):continue
        if file.is_file() and not file.is_symlink() and file.resolve().parent==folder:
            try:file.unlink()
            except OSError:pass
def view(db):
    if (os.environ.get('EUBOULIA_FAST_VIEW','1')=='0' or not getattr(db,'scans',False) or
            not getattr(db,'native_rows',False) or db.in_transaction and getattr(db,'in_import',False)):return
    try:
        p=filename(db)
        folder=directory(db)
        if not folder.is_dir() or folder.resolve()!=folder.absolute():return
        records=[]
        for spec in stamp(db):
            h=header(folder,p.stem,spec)
            if not h or h['seats']>0xffffffff or spec[1]>0xffffffff:return
            records.append((str(paths(folder,p.stem,spec[0])[0]),spec[0],h['bytes'],h['mtime'],h['footer'],spec[1],h['seats'],h['signature']))
        if not records or sum(x[6] for x in records)>0xffffffff:return
        return _open(tuple(records))
    except (OSError,ValueError,sqlite3.Error,KeyError,AttributeError,BufferError,OverflowError):
        if os.environ.get('EUBOULIA_STRICT_VIEW')=='1':raise
        return None

class Plan(C.Structure):
    _fields_=[(x,U) for x in 'start end bb low high pot mask sd'.split()]+[('minStack',C.c_double),('maxStack',C.c_double)]+[
        (x,U) for x in 'players rivals vpip usd nthreads lo hi nmask batches nbatch'.split()]+[('flags',P),('source',P),('cancel',P),('sparse',P)]

def pn_list(db,wanted):
    if wanted is None:return
    if not wanted:return []
    wanted=json.dumps(list(wanted),separators=(',',':'))
    if getattr(db,'aliases_active',False):
        sql="""WITH wanted(id) AS (SELECT value FROM json_each(?))
        SELECT pn FROM main.players WHERE id IN (SELECT id FROM wanted UNION ALL
          SELECT pid FROM main.alias_links WHERE alias IN (SELECT id FROM wanted))"""
    else:sql="SELECT pn FROM main.players WHERE id IN (SELECT value FROM json_each(?))"
    return [row[0] for row in db.execute(sql,(wanted,))]

def as_day(s):
    if not s:return 0
    if len(s)!=10 or s[4]!='-' or s[7]!='-':raise Unsupported('日期格式')
    return int(s.replace('-',''))
class _Sparse:
    def __init__(self,handle):
        self.handle=handle
        self.close=engine().eq_drop_sparse
    def __del__(self):
        if self.handle:self.close(self.handle)
_SEGMENT=struct.Struct('<3I')
def sparse_index(db,v,people,plan):
    if (people is None or len(people)>512 or not hasattr(engine(),'eq_sparse')
            or os.environ.get('EUBOULIA_SPARSE','1')=='0'):return
    key=tuple(sorted(people))
    try:return v.rosters[key]
    except KeyError:pass
    cap=min(1250000,max(128,v.n//32))
    # The posting index is clustered by player. Abort the scan early when
    # a long roster is cheaper to read in chronological blocks instead.
    data=bytearray();count=0
    sql='SELECT start,n,ids FROM main.postings WHERE pn IN (SELECT value FROM json_each(?))'
    for first,n,blob in db.execute(sql,(json.dumps(key),)):
        if plan._cancel.value:raise InterruptedError()
        count+=n
        if count>cap or len(data)>32<<20:return
        if not 0<first<=0xffffffff or not 0<n<=cap:return
        data.extend(_SEGMENT.pack(first,n,len(blob)));data.extend(blob)
    ptr=engine().eq_sparse(v.handle,bytes(data),len(data),count,plan.nthreads,plan.cancel)
    if plan._cancel.value:
        if ptr:engine().eq_drop_sparse(ptr)
        raise InterruptedError()
    if not ptr:return
    found=_Sparse(ptr)
    if len(v.rosters)>=12:v.rosters.pop(next(iter(v.rosters),None),None)
    v.rosters[key]=found
    return found

def makeplan(db,scope,v,positions_only=False):
    if not scope.get('_packed') or scope.get('relation','table') not in ('vpip','table'):raise Unsupported('scope')
    p=Plan()
    p.start=as_day(scope.get('fromTs'));p.end=as_day(scope.get('toTs'))
    bb=scope.get('bb')
    if bb is not None:
        if bb<=0 or bb>21474836 or round(bb*100)/100.!=bb:raise Unsupported('blind')
        p.bb=round(bb*100)
    p.low=scope.get('dealtMin') or 2;p.high=scope.get('dealtMax') or 9
    if scope.get('potType'):p.pot=scope_filters.POTS.index(scope['potType'])+1
    pos=scope.get('positions') or frames.POSITIONS
    p.mask=sum(1<<i for i,x in enumerate(frames.POSITIONS) if x in pos)
    p.sd=2 if scope.get('showdown') is None else int(scope['showdown'])
    p.minStack=-1 if scope.get('minStack') is None else float(scope['minStack'])
    p.maxStack=-1 if scope.get('maxStack') is None else float(scope['maxStack'])
    p.usd=scope.get('unit')=='USD';p.vpip=scope.get('relation')=='vpip'
    for k in ('lo','hi'):
        x=scope.get(k) or 0
        if not 0<=x<=0xffffffff:raise Unsupported('hand range')
        setattr(p,k,x)
    x=pn_list(db,scope.get('subjectIds'))
    if x is None and scope.get('heroOnly'):
        x=[r[0] for r in db.execute("SELECT pn FROM main.players WHERE kind='hero' OR (kind='account' AND name='Hero' COLLATE NOCASE)")]
    y=pn_list(db,scope.get('opponentIds'))
    p.players=x is not None;p.rivals=y is not None
    if p.players or p.rivals:
        cap=max(max(x or [0]),max(y or [0]))+1
        if cap>32<<20:raise Unsupported('player mask')
        flags=bytearray(cap)
        for i in x or ():flags[i]|=1
        for i in y or ():flags[i]|=2
        p.nmask=cap;p._flags=(C.c_ubyte*cap).from_buffer(flags);p.flags=C.addressof(p._flags)
    if scope.get('source'):
        if v.maxbatch>1000000:raise Unsupported('source mask')
        p.nbatch=v.maxbatch+1
        p._source=(C.c_ubyte*p.nbatch)()
        for bid,src in db.execute('SELECT d.batch_id,min(r.source) FROM main.deals d JOIN main.rooms r ON r.id=d.room GROUP BY d.batch_id'):
            if bid<=v.maxbatch and src==scope['source']:p._source[bid]=1
        p.batches=1;p.source=C.addressof(p._source)
    cpu,free=plan()
    p.nthreads=max(1,min(cpu,28,free//(32<<20),v.n//20000+1))
    p._cancel=getattr(db,'fast_cancel',None) or I(0)
    p.cancel=C.addressof(p._cancel)
    opts=[a for a in (x,y) if a is not None]
    by_position=(positions_only and p.players and not p.rivals and not (p.start or p.end or p.bb or p.pot or p.lo or p.hi)
                 and p.low==2 and p.high==9 and p.sd==2 and p.minStack<0 and p.maxStack<0
                 and engine().eq_has_positions(v.handle))
    if opts and not by_position:
        p._roster=sparse_index(db,v,min(opts,key=len),p)
        if p._roster:p.sparse=p._roster.handle
    return p

def ensure(value,p):
    if p._cancel.value:raise InterruptedError('已取消查询。')
    return checked(value)
def fallback(exc):
    if os.environ.get('EUBOULIA_STRICT_VIEW')=='1':raise exc
    return None
READ_ERRORS=(BadCache,Unsupported,AttributeError,OSError,OverflowError,BufferError)

def positions(db,scope):
    v=view(db)
    if not v:return
    try:
        p=makeplan(db,scope,v,True)
        buf=C.create_string_buffer(9*64)
        fn=engine().eq_interval if p.lo or p.hi else engine().eq_positions
        mode=ensure(fn(v.handle,C.byref(p),buf),p)
        db.last_reader='position-roster' if mode==3 else 'rollup' if mode==2 else ('roster' if p.sparse else 'day')
        result=[]
        for pos,(n,k,vp,vn,pr,pn,bb,usd) in zip(frames.POSITIONS,struct.iter_unpack('<6Q2d',buf.raw)):
            if n:result.append((pos,n,k,(usd if p.usd else bb) if k else None,bb if k else None,k,vp,vn,pr,pn))
        return sorted(result)
    except READ_ERRORS as exc:return fallback(exc)


def pace_stats(seconds,hands,sessions):
    return dict(activeSeconds=seconds,timedHands=hands,sessionCount=sessions,
                handsPerHour=hands*3600/seconds if seconds else None)

class PlayTime:
    """Reference accumulator for the SQL reader. Ignore sessions with no measurable duration."""
    def __init__(self):
        self.last=self.first=None
        self.seconds=self.hands=self.sessions=self.pending=0

    def finish(self):
        if self.pending and self.last>self.first:
            self.seconds+=int((self.last-self.first).total_seconds())
            self.hands+=self.pending
            self.sessions+=1
        self.pending=0
        return pace_stats(self.seconds,self.hands,self.sessions)

    def add(self,timestamp):
        stamp=datetime.fromisoformat(timestamp)
        if self.pending and (stamp-self.last).total_seconds()>900:self.finish()
        if not self.pending:self.first=stamp
        self.last=stamp
        self.pending+=1

_GRAPH=struct.Struct('<10Q7d')
_POINT=struct.Struct('<4I4d')
def install_chart(lib):
    api(lib,'eq_chart',[P,P,U,U,P,P,P,U],I)
    if hasattr(lib,'eq_chart_timed'):api(lib,'eq_chart_timed',[P,P,U,U,P,P,P,U,P],I)

def date_string(day,tick):
    return f'{day//10000:04d}-{day//100%100:02d}-{day%100:02d} {tick//10000:02d}:{tick//100%100:02d}:{tick%100:02d}'
def decoded_graph(head,buf,offset):
    import math
    count,allcount,players,known,evknown,sdhands,nshands,num,peak,to,net,netbb,sd,ns,evsum,evnet,drop=head
    points=[];start=end=None
    def amount(x):
        return round(x,10) if math.isfinite(x) else None
    for i,hid,day,tick,a,b,c,d in _POINT.iter_unpack(memoryview(buf)[:num*_POINT.size]):
        end=date_string(day,tick)
        if not points:
            start=end
            zero=0 if known else None
            points.append(dict(i=0,date=start,id=None,net=zero,showdown=zero,nonshowdown=zero,ev=0 if evknown else None))
        points.append(dict(i=i,id=hid,date=end,net=amount(a),showdown=amount(b),nonshowdown=amount(c),ev=amount(d)))
    if count and (not points or points[-1]['i']!=count):raise BadCache('曲线末点缺失。')
    return dict(hands=count,totalHands=allcount,offset=offset,player_hands=players,known=known,
        net=round(net,10) if known else None,bb100=netbb*100/known if known else None,
        showdown=round(sd,10) if known else None,nonshowdown=round(ns,10) if known else None,
        unclassified=0. if known else None,ev=round(evsum,10) if evknown else None,evKnown=evknown,evMissing=players-evknown,
        evMethod='locked-pot-v1',evPartial=evknown<players,evMatchedNet=round(evnet,10) if evknown else None,
        evDiff=round(evnet-evsum,6) if evknown else None,start=start,end=end,sdHands=sdhands,nsHands=nshands,
        points=points,drawdown={'amount':round(drop,10) if known else None,'from':peak,'to':to})

def overview(db,scope,width,both=False):
    v=view(db)
    if not v:return
    try:
        p=makeplan(db,scope,v);lib=engine()
        width=max(1,min(int(width),4096))
        totals=C.create_string_buffer(2*_GRAPH.size)
        data=C.create_string_buffer(width*10*_POINT.size)
        second=C.create_string_buffer(len(data)) if both else None
        free=import_pool.memory_available() or 1<<30
        window=max(65536,min(2000000,free//(768*(1+int(both)))))
        timing=(L*3)()
        code=lib.eq_chart_timed(v.handle,C.byref(p),width,both,totals,data,second,window,timing)
        if code==-1:raise ValueError('手序超出当前范围，请清除选区。')
        ensure(code,p)
        off=(p.lo or 1)-1
        primary=decoded_graph(_GRAPH.unpack_from(totals),data,off)
        db.last_reader='chronological'
        primary.update(pace_stats(*timing))
        if not both:return primary
        other=decoded_graph(_GRAPH.unpack_from(totals,_GRAPH.size),second,off)
        other.update(pace_stats(*timing))
        return primary,other
    except READ_ERRORS as exc:return fallback(exc)


def install_list(lib):
    api(lib,'eq_page',[P,P,U,U,U,P,P],I)
    api(lib,'eq_interval',[P,P,P],I)
def page(db,scope,body,page_size,page_no):
    if (body.get('starred') or body.get('ids') is not None or (body.get('q') or '').strip()
            or page_size*page_no>10000 or body.get('sort','date') not in ('date','pot','net')):return
    mode=('date','pot','net').index(body.get('sort','date'))
    ordinal=body.get('index')
    if mode and (ordinal is not None or scope.get('lo') or scope.get('hi')):return
    v=view(db)
    if not v:return
    try:
        p=makeplan(db,scope,v)
        ranked=bool(p.lo or p.hi or ordinal is not None)
        if ordinal is not None:
            idx=(p.lo or 1)-1+int(ordinal)
            if idx<(p.lo or 1) or (p.hi and idx>p.hi) or idx>0xffffffff:return 0,0,{},ranked
            p.lo=idx;p.hi=idx
        limit=page_size*page_no;totals=(L*3)();keys=(U*(2*limit))()
        ensure(engine().eq_page(v.handle,C.byref(p),mode,bool(body.get('desc',True)),limit,totals,keys),p)
        db.last_reader='page'
        return int(totals[0]),int(totals[1]),dict(zip(keys[:totals[2]*2:2],keys[1:totals[2]*2:2])),ranked
    except READ_ERRORS as exc:return fallback(exc)


def install_lines(lib):
    api(lib,'eq_candidates',[P,P,P,P],P)
    api(lib,'eq_fetch_report',[P,P,UP],P)
    api(lib,'eq_fetch_close',[P],None)
    if hasattr(lib,'eq_reduce_report'):api(lib,'eq_reduce_report',[P,P,P,P,UP],P)
_LINES=struct.Struct('<7I32s16s')
_SEAT=struct.Struct('<IIiHHd')
_CARDS=['']+[rank+suit for rank in '23456789TJQKA' for suit in 'cdhs']
def _route(db,v,p,stream,total,stop):
    lib=engine()
    size=U();players={}
    if getattr(db,'aliases_active',False):
        sql="""SELECT p.pn,coalesce(a.alias,p.id),p.kind='hero' OR (p.kind='account' AND p.name='Hero' COLLATE NOCASE)
        FROM main.players p LEFT JOIN main.alias_links a ON a.pid=p.id"""
    else:
        sql="""SELECT p.pn,p.id,p.kind='hero' OR (p.kind='account' AND p.name='Hero' COLLATE NOCASE) FROM main.players p"""
    try:
        while total:
            check(stop)
            ptr=checked(lib.eq_fetch_report(v.handle,stream,C.byref(size)))
            if not size.value:raise BadCache('线路索引缺失。')
            data=C.string_at(ptr,size.value);pos=0
            pack=[];required=set()
            while pos<len(data):
                hid,day,tick,bb,ref,n,width,site,board=_LINES.unpack_from(data,pos);pos+=_LINES.size
                seats=[]
                for j in range(n):
                    pn,stack,net,bits,hole,ev=_SEAT.unpack_from(data,pos);pos+=_SEAT.size
                    if pn not in players:required.add(pn)
                    a,b=hole&255,hole>>8
                    cards=(_CARDS[a]+' '+_CARDS[b]) if a and b else None
                    seats.append((pn,bits>>9,frames.POSITIONS[bits&15],net/100 if net!=-2147483648 else None,
                        (bits>>4)&1,cards,stack/100 if stack!=0xffffffff else None,ev if ev==ev else None))
                events=data[pos:pos+width];pos+=width
                if not events and not ((ref>>9)>0):raise BadCache('缺少压缩块号。')
                if not events:
                    events=db.execute('SELECT eu_actions(?)',(ref,)).fetchone()[0]
                pack.append((hid,date_string(day,tick),site.rstrip(b'\0').decode('utf8'),bb/100,
                    board.rstrip(b'\0').decode('ascii'),events,seats))
            if required:
                args=(json.dumps(list(required),separators=(',',':')),)
                for pn,pid,hero in db.execute(sql+' WHERE p.pn IN (SELECT value FROM json_each(?))',args):
                    players[pn]=pid,hero
            for hid,ts,site,bb,board,events,group in pack:
                seats={}
                for pn,seat,posname,net,sd,cards,stack,ev in group:
                    pid,hero=players[pn]
                    seats[seat]=dict(hid=hid,seat=seat,pid=pid,position=posname,net=net,showdown=sd,cards=cards,stack=stack,hero=hero,ev=ev)
                yield hid,ts,site,bb,board,events,seats
                total-=1
    finally:lib.eq_fetch_close(stream)
def candidates(db,scope,q,wanted,stop,collect=None):
    # Pair + prefix pruning only: never condition on a target or future action.
    if (not scope.get('_packed') or not q.get('openers') or q['steps'][0]['street']!='flop'
            or q['targetStep']<2):return
    v=view(db)
    if not v:return
    try:
        import store,lines
        narrow=wanted is not None and len(wanted)<=4096
        p=makeplan(db,dict(scope,subjectIds=wanted if narrow else None,heroOnly=False,opponentIds=None,relation='table'),v)
        target=q['targetStep']-1
        node=q['steps'][target]
        opens=sum(1<<frames.POSITION[x] for x in q['openers'])
        calls=sum(1<<frames.POSITION[x] for x in q['callers'])
        k=min(6,target)
        prior=q['steps'][:target]
        pattern=sum(store.DECISION[x['action']]<<(3*j) for j,x in enumerate(prior[:k]))
        bet=next((x for x in prior if x['action']=='bet'),{})
        lower,upper=(1+min(16382,x) for x in bet.get('potPct',[0,16382]))
        low=1+min(254,int(scope.get('minStack') or 0))
        high=1+min(254,int(scope['maxStack'])) if scope.get('maxStack') is not None else 255
        mask=(U*10)(opens,calls,lines.STREETS.index(node['street']),(1<<(3*k))-1,pattern,lower,upper,
               47 if node['actor']=='opener' else 55,low,high)
        lib=engine();totals=(L*3)()
        stream=ensure(lib.eq_candidates(v.handle,C.byref(p),mask,totals),p)
        try:
            left=int(totals[2])
            summary=None
            if (left>=int(os.environ.get('EUBOULIA_LINES_REDUCE_AT','500')) and
                    os.environ.get('EUBOULIA_LINES_REDUCE')!='0' and hasattr(lib,'eq_reduce_report') and
                    (collect is None or hasattr(collect,'invalidate')) and
                    scope.get('opponentIds') is None and scope.get('relation')!='direct' and
                    (not q.get('bucket') or len(q.get('groupBy',[]))==1) and q.get('page',1)<=10000):
                left,summary=reduce_line(db,v,scope,q,stream)
                if collect is not None:collect.invalidate()
                db.last_reader='line-reduce'
            else:db.last_reader='line'
            rows=_route(db,v,p,stream,left,stop)
            db.last_candidates=totals[2];db.last_replay=left
            return int(totals[0]) if narrow else None,int(totals[1]),rows,summary
        except BaseException:
            lib.eq_fetch_close(stream)
            raise
    except READ_ERRORS as exc:return fallback(exc)

_LABELS=(
    'unknown paired double_paired trips_board monotone two_tone rainbow disconnected semi_connected connected straight_heavy flush_heavy'.split(),
    'unknown high_card one_pair two_pair three_of_a_kind straight flush full_house four_of_a_kind straight_flush'.split(),
    'unknown none flush_draw open_ended double_gutshot gutshot one_ended combo_draw backdoor_straight_draw backdoor_flush_draw'.split(),
    ('unknown',)+frames.POSITIONS,(),(),('unknown',)+scope_filters.POTS,('unknown','ip','oop'))
def _dim(i,x):
    if not x:return 'unknown'
    if i==8:return f'{(x-1)//12:04}-{(x-1)%12+1:02}'
    if i==9:
        if x==1:return 'end'
        st,verb=divmod(x-2,5)
        return ('preflop','flop','turn','river')[st]+'.'+('fold','check','call','bet','raise')[verb]
    if i==4:
        n,kind=divmod(x-1,3);a,b=divmod(n,13)
        ranks='23456789TJQKA'
        return ranks[a]+ranks[b]+('','s','o')[kind]
    if i==5:return _CARDS[x>>8]+_CARDS[x&255]
    return _LABELS[i][x]
def _line_code(i,value):
    if value=='unknown':return 0
    if i==4:
        ranks='23456789TJQKA'
        if len(value) in (2,3) and value[0] in ranks and value[1] in ranks and value[2:] in ('','s','o'):
            code=1+(13*ranks.index(value[0])+ranks.index(value[1]))*3+('','s','o').index(value[2:])
            if _dim(i,code)==value:return code
    elif i==5:
        if len(value)==4 and value[:2] in _CARDS and value[2:] in _CARDS:
            return 256*_CARDS.index(value[:2])+_CARDS.index(value[2:])
    elif i==8:
        if len(value)==7 and value[:4].isdecimal() and value[4]=='-' and value[5:].isdecimal():
            code=int(value[:4])*12+int(value[5:])
            if 0<code<65536 and _dim(i,code)==value:return code
    elif i==9:
        for code in range(1,22):
            if _dim(i,code)==value:return code
    elif value in _LABELS[i]:return _LABELS[i].index(value)
    return 65536 # a stale label cannot match any 16-bit category

_REDUCED=struct.Struct('<4Qq4d5Q2d')
def reduce_line(db,v,s,q,stream):
    import lines,block_import
    lib=engine()
    p=makeplan(db,s,v)
    groups=[lines.GROUPS.index(x) for x in q.get('groupBy',[])]
    roles=0
    if any(x is not None for x in s.get('roleIds',{}).values()):
        names=[pn_list(db,s.get('roleIds',{}).get(k)) for k in lines.ROLES]
        cap=max([p.nmask]+[max(x or [0])+1 for x in names])
        if cap>32<<20:raise Unsupported('role mask')
        flags=bytearray(cap)
        if p.nmask:flags[:p.nmask]=C.string_at(p.flags,p.nmask)
        for i,players in enumerate(names):
            if players is None:continue
            roles|=1<<i
            for pn in players:flags[pn]|=4<<i
        p.nmask=cap;p._flags=(C.c_ubyte*cap).from_buffer(flags);p.flags=C.addressof(p._flags)
    req=[len(q['steps']),q['targetStep']-1,q.get('requireEnd',False),q.get('observationBasis')==lines.BASIS[1],
         sum(1<<g for g in groups),roles,int(q.get('branch')=='fullLine'),
         ('all','hit','miss','unknown').index(q.get('status','all')),q.get('page',1)*40]
    req.extend((groups[0]+1,_line_code(groups[0],next(iter(q['bucket'].values())))) if q.get('bucket') else (0,0))
    for x in q['steps']:
        req.extend((lines.STREETS.index(x['street']),lines.ROLES.index(x['actor']),block_import.VERB[x['action']],
                    int('potPct' in x),*x.get('potPct',[0,0])))
    spec=(U*(11+6*64))(*req)
    n=U()
    ptr=ensure(lib.eq_reduce_report(v.handle,C.byref(p),stream,spec,C.byref(n)),p)
    data=C.string_at(ptr,n.value)
    selected,left=struct.unpack_from('<QQ',data)
    at=16;result=[];key=()
    while at<len(data):
        if result:
            codes=struct.unpack_from('<10H',data,at);at+=20
            key=tuple(_dim(i,codes[i]) for i in groups)
        sums=[]
        for branch in range(2):
            opp,hits,known,visible,money,profit,net,pot,squares,shown,won,shownKnown,shownWon,evKnown,ev,matchedNet=_REDUCED.unpack_from(data,at);at+=_REDUCED.size
            sums.append(dict(hit=hits,miss=opp-hits,known=known,visible=visible,pot=pot,squares=squares,shown=shown,won=won,shownKnown=shownKnown,shownWon=shownWon,ev=ev,evKnown=evKnown,matchedNet=matchedNet,money=money,profit=profit if known else 0,net=net if known else 0))
        result.append((key,sums))
    return left,(selected,result)

def add_reduced(tables,summary):
    n,groups=summary
    for key,pair in groups:
        for row,c in zip(tables,pair):
            if c['hit']+c['miss']:row[key].update(c)
    overall=groups[0][1][0]
    return n,overall['hit']+overall['miss']



from array import array
_PROFILE=struct.Struct('<6Id2Q')
def profiles(db,directory,args,query,start,end):
    if getattr(db,'aliases_active',False):return
    v=view(db)
    if not v:return
    maxpn=db.execute('SELECT coalesce(max(pn),0) FROM main.players').fetchone()[0]
    if maxpn<=0 or maxpn>=3000000:return
    try:
        p=makeplan(db,{'_packed':True},v)
        total=maxpn+1
        if start or end:
            p.start=as_day(start)
            p.end=as_day(end)+1 if end else 0
            p.nthreads=min(p.nthreads,max(1,plan()[1]//(total*360)))
        buf=_profile_data(v,p,total)
        sql='SELECT p.id,p.name,p.source,p.kind,p.pn FROM main.players p WHERE '+' AND '.join(directory)
        params=list(args)
        if query:
            db.create_function('eu_casefold',1,lambda s:(s or '').casefold(),deterministic=True)
            sql+=' AND (instr(eu_casefold(p.name),?) OR instr(p.id,?))'
            params.extend((query,query))
        if not query:sql+=' ORDER BY p.id'
        def result():
            def rows():
                for pid,name,source,kind,pn in db.execute(sql,params):
                    if pn<1 or pn>=total:raise BadCache('玩家编号超出索引范围。')
                    n,k,vp,vn,pr,nn,bb,a,b=_PROFILE.unpack_from(buf,pn*_PROFILE.size)
                    if not n:continue
                    yield dict(id=pid,name=name,source=source,kind=kind,hands=n,known=k,vhits=vp,vopp=vn,phits=pr,popp=nn,
                                net=bb if k else None,first=date_string(*divmod(a,1000000)),last=date_string(*divmod(b,1000000)))
            if query:yield from sorted(rows(),key=lambda r:r['id'])
            else:yield from rows()
        db.last_reader='profiles'
        return result()
    except READ_ERRORS as exc:return fallback(exc)


def _profile_data(v,p,total):
    if not p.start and not p.end:
        buf=getattr(v,'profile_data',None)
        if buf is not None and C.sizeof(buf)==_PROFILE.size*total:return buf
    buf=C.create_string_buffer(_PROFILE.size*total)
    ensure(engine().eq_profiles(v.handle,C.byref(p),buf,total),p)
    if not p.start and not p.end and C.sizeof(buf)<=96<<20:v.profile_data=buf
    return buf

def player_page(db,body,order,bucket):
    # Normal directory paging needs a sorted roster, not a fully expanded
    # dictionary with dates and rates for every player in the database.
    if (getattr(db,'aliases_active',False) or order!='hands' or body.get('ids') is not None or
            any(body.get(k) for k in ('q','group','start','end'))):return
    v=view(db)
    if not v:return
    import stats
    mode=body.get('mode','label');source=body.get('source') or ''
    directory,params=stats._eligibility(mode,source)
    desc=bool(body.get('desc',True))
    try:
        limits=db.execute('SELECT (SELECT min(pn) FROM main.players),(SELECT max(pn) FROM main.players)').fetchone()
        if not limits[0] or limits[0]<1 or not limits[1] or limits[1]>=1500000:return
        p=makeplan(db,{'_packed':True},v)
        key=(mode,source,limits[1],desc)
        saved=getattr(v,'directory_order',None)
        if saved is not None and saved[0]==key:roster,seats=saved[1:]
        else:
            buf=_profile_data(v,p,limits[1]+1)
            counts=memoryview(buf).cast('B').cast('I')[::12]
            sql='SELECT p.pn FROM main.players p WHERE '+' AND '.join(directory)+' ORDER BY p.id'
            roster=[pn for pn, in db.execute(sql,params) if counts[pn]]
            ensure(1,p)
            seats=sum(counts[pn] for pn in roster)
            roster.sort(key=counts.__getitem__,reverse=desc)
            roster=array('I',roster)
            v.directory_order=key,roster,seats
        matched=len(roster)
        counts=dict(matched=matched,failed=0,insufficient=0,unknown=0,all=matched,player_hands=seats,all_player_hands=seats)
        size=max(1,min(1000,int(body.get('size',50))))
        first=(max(1,int(body.get('page',1)))-1)*size
        total=matched if bucket in ('all','matched') else 0
        selected=roster[first:first+size] if total else []
        rows=[]
        if selected:
            seq=json.dumps(list(selected))
            order_map=dict(db.execute('SELECT pn,id FROM main.players WHERE pn IN (SELECT value FROM json_each(?))',(seq,)))
            data={x['id']:x for x in stats._list(db,dict(body,ids=list(order_map.values())))}
            rows=[data[order_map[pn]] for pn in selected]
        db.last_reader='roster-page'
        return dict(counts=counts,total=total,rows=rows)
    except READ_ERRORS as exc:return fallback(exc)

def bounds(db):
    v=view(db)
    if not v:return
    out=(U*2)()
    try:
        checked(engine().eq_bounds(v.handle,out))
        return v.n,date_string(out[0],0),date_string(out[1],0)
    except READ_ERRORS as exc:return fallback(exc)
