"""Optional CPU-neutral, ordered native TXT import. ZIP members never touch disk."""
from __future__ import annotations
import ctypes,io,os,re,struct,sys,zipfile
from concurrent.futures import ThreadPoolExecutor,TimeoutError
from collections import deque
from pathlib import Path
from functools import lru_cache
import store,block_import as blocks,archive_tree

CHUNK=8<<20
PACK=struct.Struct('<8I')
UNUSUAL=re.compile(r'[\x00\x0b\x0c\x1c-\x1f\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]')

@lru_cache(maxsize=1)
def _module():
    try:
        ext='.dll' if os.name=='nt' else '.dylib' if sys.platform=='darwin' else '.so'
        lib=ctypes.CDLL(str(Path(__file__).resolve().with_name('euspeed'+ext)))
        U=ctypes.c_uint32
        lib.eu_parse_buffer.argtypes=[ctypes.c_char_p,U,ctypes.c_int,ctypes.c_int,ctypes.POINTER(U)]
        lib.eu_parse_buffer.restype=ctypes.c_void_p
        lib.eu_free_buffer.argtypes=[ctypes.c_void_p];lib.eu_free_buffer.restype=None
        P=ctypes.c_void_p;B=ctypes.c_char_p
        lib.eu_index_open.argtypes=[ctypes.c_int];lib.eu_index_open.restype=P
        lib.eu_index_close.argtypes=[P];lib.eu_index_close.restype=None
        lib.eu_remap.argtypes=[P,B,U,B,U,ctypes.c_uint64,B,U,ctypes.POINTER(U)]
        lib.eu_remap.restype=P
        if hasattr(lib,'eu_defer'):
            lib.eu_defer.argtypes=[P];lib.eu_defer.restype=None
        lib.eu_index_flush.argtypes=[P,ctypes.POINTER(U)];lib.eu_index_flush.restype=P
        if hasattr(lib,'eu_index_row'):
            lib.eu_index_row.argtypes=[P,B,U,ctypes.c_uint64]
            lib.eu_index_row.restype=ctypes.c_int
        lib.eu_gate_open.argtypes=[U];lib.eu_gate_open.restype=P
        lib.eu_gate_close.argtypes=[P];lib.eu_gate_close.restype=None
        lib.eu_gate_check.argtypes=[P,B,U,U];lib.eu_gate_check.restype=ctypes.c_int
        return lib
    except (OSError,AttributeError):return None

def available(path,limit):
    return (os.environ.get('EUBOULIA_NATIVE_IMPORT','1')!='0' and
            sys.byteorder=='little' and limit is None and (isinstance(path,archive_tree.Folder) or Path(path).suffix.lower() in ('.txt','.zip'))
            and _module() is not None)

class PlayerIndex:
    """Short-lived native accumulator, scoped to a single ordered Writer."""
    entry=struct.Struct('<IQII')
    def __init__(self,level,parallel=False):
        self.lib=_module()
        self.count=0
        self.can_feed=hasattr(self.lib,'eu_index_row') and os.environ.get('EUBOULIA_UNIFY','1')!='0'
        # Keep entries bounded even when one player appears in every hand.
        import import_pool
        free=import_pool.memory_available() or (1<<30)
        self.capacity=min(4000000,max(400000,free//2048)) if self.can_feed else 400000
        self.handle=self.lib.eu_index_open(level)
        self.parallel=bool(parallel and hasattr(self.lib,'eu_defer') and os.environ.get('EUBOULIA_ASYNC_FACT','1')!='0')
        if self.parallel:self.lib.eu_defer(self.handle)
        if not self.handle:raise MemoryError('无法分配玩家索引')
    def close(self):
        if self.handle:
            self.lib.eu_index_close(self.handle)
            self.handle=None
    def remap(self,fact,players,first,keep,seats):
        pn=struct.pack('<%dI'%len(players),*players)
        ids=struct.pack('<%dI'%len(keep),*keep) if keep else b''
        size=ctypes.c_uint32()
        p=self.lib.eu_remap(self.handle,fact,len(fact),pn,len(pn),first,ids,len(ids),ctypes.byref(size))
        if not p or not size.value:raise ValueError('玩家索引重排失败')
        self.count+=seats
        return ctypes.string_at(p,size.value)
    def feed(self,writer,group,hid):
        if self.count+len(group)>self.capacity:self.flush(writer)
        blob=struct.pack('<%dI'%len(group),*(s[0] for s in group))
        if not self.lib.eu_index_row(self.handle,blob,len(blob),hid):raise ValueError('玩家索引行错误')
        self.count+=len(group)
    def flush(self,writer):
        if not self.count:return
        size=ctypes.c_uint32()
        p=self.lib.eu_index_flush(self.handle,ctypes.byref(size))
        if not p:raise ValueError('玩家索引编码失败')
        data=ctypes.string_at(p,size.value)
        def rows():
            pos=total=0
            while pos<len(data):
                pn,first,n,width=self.entry.unpack_from(data,pos);pos+=self.entry.size
                if not n or pos+width>len(data):raise ValueError('玩家索引损坏')
                yield pn,writer.bid,first,n,data[pos:pos+width]
                pos+=width;total+=n
            if total!=self.count:raise ValueError('玩家索引总条数错误')
        writer.db.executemany('INSERT INTO postings VALUES(?,?,?,?,?)',rows())
        self.count=0

def parse(data,source,batch,first=True):
    """The native reader and the portable reader publish exactly the same pages."""
    import import_pool
    if first:data=data.removeprefix(b'\xef\xbb\xbf')
    # Check strict UTF-8 once per bounded buffer. Unicode whitespace needs the
    # Python reference splitter to preserve the exact deduplication contract.
    odd=False if data.isascii() else UNUSUAL.search(data.decode('utf8'))
    lib=_module()
    size=ctypes.c_uint32(0)
    ptr=lib.eu_parse_buffer(data,len(data),*batch,ctypes.byref(size)) if not odd and lib else None
    if not ptr:
        # Keep a BOM occurring at a non-initial chunk boundary as actual text.
        rows=store._records(io.BytesIO(b'\xef\xbb\xbf'+data),'.txt')
        result=list(import_pool._bulk(rows,source,{},batch))
        return result,0,sum(len(x.meta)//blocks.META.size if isinstance(x,blocks.Page) else 1 for x in result)
    try:buf=ctypes.string_at(ptr,size.value)
    finally:lib.eu_free_buffer(ptr)
    if buf[:4]!=b'EUP2':raise ValueError('无效解析模块版本')
    result=[];i=4;native=slow=0;cache={}
    while i<len(buf):
        tag=buf[i];i+=1
        if not tag:
            n=struct.unpack_from('<I',buf,i)[0];i+=4
            if i+n>len(buf):raise ValueError('回退记录不完整')
            result.append(import_pool._parse((buf[i:i+n].decode('utf8'),'{}'),source,cache,True))
            i+=n;slow+=1
            continue
        if tag!=1:raise ValueError('数据块类型错误')
        a,width,b,c,d,e,unbalanced,f=PACK.unpack_from(buf,i);i+=PACK.size
        if (i+a+b+c+d+e+f>len(buf) or b%blocks.META.size or
            not 6<=width<=18 or a>8 or not b or b>batch[1]*blocks.META.size):
            raise ValueError('解析结果长度有误')
        prefix=buf[i:i+a].decode('ascii');i+=a
        meta=buf[i:i+b];i+=b
        names=buf[i:i+c].decode('utf8').split('\0');i+=c
        if names.pop()!='' or not names:raise ValueError('昵称目录不完整')
        facts=buf[i:i+d];i+=d
        tape=buf[i:i+e];i+=e
        actions=buf[i:i+f];i+=f
        result.append(blocks.Page(prefix,width,meta,names,facts,tape,unbalanced,actions))
        native+=b//blocks.META.size
    return result,native,slow

def split(f):
    """Bound memory for large standalone files or one very large ZIP member."""
    carry=b'';first=True
    while True:
        more=f.read(CHUNK)
        if not more:
            if carry:yield carry,first
            return
        buf=carry+more
        end=buf.rfind(b'\nPoker Hand #')
        if end<0:end=buf.rfind(b'\rPoker Hand #')
        if end<0:
            if len(buf)>8_000_000:raise ValueError('单手过大或格式不支持')
            carry=buf
        else:
            # Include the boundary LF so that CRLF stays intact.
            yield buf[:end+1],first
            first=False;carry=buf[end+1:]

def jobs(path,archive,cancel=None):
    if isinstance(path,archive_tree.Folder):
        # Queued TXT tasks hold their owner until the last read completes.
        # A root ZIP is never copied into another ZIP or counted as a child.
        for item in path.inputs(cancel):
            ext=item.suffix.lower()
            if ext=='.csv':
                import import_pool
                with item.open('rb') as f:
                    for items in import_pool._blocks(store._records(f,ext)):yield items,False
            elif ext=='.zip':
                yield from jobs(item,zipfile.ZipFile(item),cancel)
            else:yield from jobs(item,None,cancel)
        return
    if archive is None:
        with open(path,'rb') as f:yield from split(f)
        return
    for owner,_,info,ext in archive_tree.entries(archive,cancel):
        if ext=='.txt' and info.file_size<=CHUNK:
            yield (owner,info),True
            continue
        with owner.open(info) as f:
            if ext=='.txt':yield from split(f)
            else:
                import import_pool
                for items in import_pool._blocks(store._records(f,ext)):yield items,False

def worker_count(expanded,free=None,cpus=None):
    if cpus is None:cpus=getattr(os,'process_cpu_count',os.cpu_count)() or 1
    if cpus<3 or expanded<2_000_000 or os.environ.get('EUBOULIA_INLINE_CODEC')=='1':return 1
    # Each parser may retain one uncompressed member, a result and a page.
    mem=max(1,(free-(512<<20))//(96<<20)) if free else 2
    return max(1,min(cpus-1,16,mem,max(2,expanded//(6<<20))))

class StagedIndex:
    """Filter negative lookups in RAM, retain the exact UNIQUE index on disk."""
    def __init__(self,db,slots):
        self.db=db
        self.slots=slots
        self.handle=True
        self.early=False
        self.examined=0
        self.rebuild_seconds=0.
    @classmethod
    def plan(cls,writer,path,expanded,free):
        import time,shutil
        db=writer.db
        policy=os.environ.get('EUBOULIA_STAGE','auto')
        if (policy=='0' or not db.native_rows or not free or not db.speed or
                not db.execute("SELECT 1 FROM pragma_function_list WHERE name='eu_stage' AND narg=4").fetchone()):return None
        estimate=db.execute("SELECT coalesce(sum(added),0) FROM batches WHERE status='done'").fetchone()[0]
        if policy!='1' and (expanded<128<<20 or (estimate and expanded<estimate*90)):return None
        if not db.execute("SELECT 1 FROM main.sqlite_master WHERE type='index' AND name='by_body'").fetchone():return None
        # Never use file-size estimates for membership. A full table falls back
        # to SQLite before the page, as does a body collision or text key.
        if path.suffix.lower()=='.zip':
            expanded=archive_tree.last_expansion(path) or expanded
        need=estimate+expanded//1000
        if policy!='1' and estimate and expanded//1150<estimate//10:return None
        slots=min(268435456,free//32,max(65536,(need*3)//2))
        if slots<4096 or slots*4//5<estimate+expanded//1600:return None
        location=db.execute('PRAGMA main.database_list').fetchone()[2]
        if location and shutil.disk_usage(Path(location).parent).free<need*256+(512<<20):return None
        start=time.perf_counter()
        if not db.execute('SELECT eu_stage(1,?,?,NULL)',(writer.source,slots)).fetchone()[0]:return None
        gate=cls(db,slots)
        try:
            db.execute('DROP INDEX main.by_body')
        except BaseException:
            gate.close()
            raise
        gate.prepare_seconds=time.perf_counter()-start
        return gate
    def check(self,writer,meta,room,probe=None):
        if self.handle:self.examined+=len(meta)//48
        if self.handle and not self.db.execute('SELECT eu_stage(2,?,?,?)',(meta,room,probe)).fetchone()[0]:
            self.early=True
            self.build(writer)
    def build(self,writer):
        if self.handle:
            import time
            start=time.perf_counter()
            self.close()
            writer.db.execute('CREATE UNIQUE INDEX main.by_body ON deals(probe,origin,digest)')
            self.rebuild_seconds=time.perf_counter()-start
    def close(self):
        if self.handle:
            self.db.execute('SELECT eu_stage(0,NULL,NULL,NULL)').fetchone()
            self.handle=False

class IndexBuild:
    """Delay random B-tree writes on an empty destination only.

    An uncommitted schema change is private to the import transaction. The
    unique constraint is recreated and verified before any publication.
    """
    @classmethod
    def start(cls,writer,path,limit):
        import import_pool,packed_store
        db=writer.db
        if (packed_store.locator is not packed_store.native_locator or not db.in_transaction or not writer.indexed or writer.alias or
            os.environ.get('EUBOULIA_SORT_INDEX','auto')=='0' or
            not available(path,limit)):
            return None
        if isinstance(path,archive_tree.Folder):expanded=path.expanded
        elif zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                expanded=archive_tree.workload(z)
        else:expanded=Path(path).stat().st_size
        free=import_pool.memory_available()
        staged=StagedIndex.plan(writer,Path(path),expanded,free)
        if staged:return staged
        if db.execute('SELECT 1 FROM deals LIMIT 1').fetchone():return None
        if not free or free<(768<<20) or expanded<16<<20:return None
        bits=min(24,max(14,(expanded//720).bit_length()))
        if (1<<bits)*24>free//8:return None
        gate=cls()
        gate.lib=_module()
        gate.handle=gate.lib.eu_gate_open(bits)
        if not gate.handle:return None
        try:db.execute('DROP INDEX main.by_body')
        except BaseException:
            gate.close()
            raise
        return gate
    def check(self,writer,meta,room,probe=None):
        if self.handle and (not 0<room<2**32 or not self.lib.eu_gate_check(self.handle,meta,len(meta),room)):
            self.build(writer)
    def build(self,writer):
        if self.handle:
            self.close()
            writer.db.execute('CREATE UNIQUE INDEX main.by_body ON deals(probe,origin,digest)')
    def close(self):
        if self.handle:
            self.lib.eu_gate_close(self.handle)
            self.handle=None

def parsed(path,source,batch,state,cancel):
    import import_pool
    folder=isinstance(path,archive_tree.Folder)
    archive=zipfile.ZipFile(path) if not folder and zipfile.is_zipfile(path) else None
    if not folder and archive is None and Path(path).suffix.lower()=='.zip':raise ValueError('无法读取 ZIP 文件')
    try:
        expanded=(path.expanded if folder else archive_tree.workload(archive)
                  if archive else Path(path).stat().st_size)
        free=import_pool.memory_available()
        n=worker_count(expanded,free)
        state.update(workers=n if n>1 else 0,nativeHands=0,referenceItems=0,engine='native')
        def work(args):
            payload,first=args
            if isinstance(payload,tuple):payload=payload[0].read(payload[1])
            elif isinstance(payload,list):return list(import_pool._bulk(payload,source,{},batch)),0,len(payload)
            return parse(payload,source,batch,first)
        def emit(result):
            rows,count,other=result
            state['nativeHands']+=count;state['referenceItems']+=other
            yield from rows
        inputs=jobs(path,archive,cancel)
        pool=None
        try:
            if n==1:
                for task in inputs:
                    if cancel and cancel():raise store.Cancelled()
                    yield from emit(work(task))
                return
            pool=ThreadPoolExecutor(max_workers=n,thread_name_prefix='parse')
            pending=deque()
            while True:
                if cancel and cancel():raise store.Cancelled()
                while len(pending)<n+1:
                    task=next(inputs,None)
                    if task is None:break
                    pending.append(pool.submit(work,task))
                if not pending:return
                nxt=pending[0]
                try:result=nxt.result(timeout=.12)
                except TimeoutError:
                    if not nxt.done():continue
                    result=nxt.result()
                pending.popleft()
                yield from emit(result)
                del result,nxt
        finally:
            inputs.close()
            if pool:pool.shutdown(wait=True,cancel_futures=True)
    finally:
        if archive:archive.close()
