"""Read-only per-player Rake and Jackpot attribution for the overview."""
import ctypes as C,hashlib,mmap,os,struct,threading,uuid
from concurrent.futures import ThreadPoolExecutor
from collections import deque
from pathlib import Path
from functools import lru_cache
import fast_view as fv
lock=threading.Lock()
FIELDS=('sd','ns','base','extra','baseUSD','extraUSD','covered','total','players','evBB','evKnown','mismatch')

@lru_cache(None)
def lib():
    dll=C.CDLL(str(Path(__file__).with_name(fv.QUERY_LIBRARY)))
    fv.api(dll,'eq_unpack_shares',[fv.P,fv.U,fv.U,fv.P],fv.I)
    fv.api(dll,'eq_shares',[fv.P,fv.P,fv.P,fv.L,fv.P],fv.I)
    return dll

def decode(row):
    key,n,tape=row
    buf=C.create_string_buffer(32768)
    length=lib().eq_unpack_shares(tape,len(tape),n,buf)
    if not length:raise ValueError('出资索引解析失败')
    return key,buf[:length]

def cache(db,*,rebuild=False):
    folder=fv.directory(db)
    name=fv.filename(db).stem
    sig=hashlib.sha256(repr(fv.stamp(db)).encode()).hexdigest()[:24]
    path=folder/f'{name}.{sig}.share2'
    count=db.execute('SELECT max(id) FROM main.packs').fetchone()[0]+1
    with lock:
        if not rebuild and path.is_file() and not path.is_symlink():
            with path.open('rb') as src:
                if src.read(8)==struct.pack('<Q',path.stat().st_size):return path
        temp=path.with_suffix('.'+uuid.uuid4().hex+'.tmp')
        try:
            offsets=bytearray(8*count)
            with temp.open('xb') as out,ThreadPoolExecutor(max_workers=min(10,os.cpu_count() or 2)) as pool:
                out.seek(len(offsets))
                queue=deque()
                def flush():
                    key,data=queue.popleft().result()
                    struct.pack_into('<Q',offsets,key*8,out.tell())
                    out.write(data)
                for row in db.execute('SELECT id,n,tape FROM main.packs ORDER BY id'):
                    queue.append(pool.submit(decode,tuple(row)))
                    if len(queue)>=48:flush()
                while queue:flush()
                struct.pack_into('<Q',offsets,0,out.tell())
                out.seek(0)
                out.write(offsets)
            temp.replace(path)
        finally:temp.unlink(missing_ok=True)
    return path

def metrics(db,scope):
    v=fv.view(db)
    if not v:return
    p=fv.makeplan(db,scope,v)
    a=(C.c_double*len(FIELDS))()
    with cache(db).open('rb') as file,mmap.mmap(file.fileno(),0,access=mmap.ACCESS_READ) as buf:
        ptr,release=fv.pointer(buf)
        try:ok=lib().eq_shares(v.handle,C.byref(p),ptr.buf,ptr.len,a)
        finally:release(C.byref(ptr))
        if not ok:
            if p._cancel.value:raise InterruptedError('查询已取消')
            raise ValueError('分摊统计失败')
    return dict(zip(FIELDS,a))

def fee_share(raw,selected):
    """Compute a fraction of the full pot, even for a position/subject filter."""
    import store
    text=store.unpack(raw)
    if text.count('*** SUMMARY ***')!=1:return
    play,_,summary=text.partition('*** SUMMARY ***')
    lines=[x for x in summary.splitlines() if x.startswith('Total pot ')]
    if len(lines)!=1:return
    cells=[x.strip() for x in lines[0].split('|')]
    def read(key):
        amounts=[v[len(key):] for v in cells if v.startswith(key)]
        if len(amounts)!=1:raise ValueError()
        return store.money(amounts[0])
    try:
        base,extra,pot=read('Rake $'),read('Jackpot $'),read('Total pot $')
        if (base or extra) and '\x00' in play:return
        paid={}
        for _,seat,_,delta,_,_ in store._moves(text,store.dealt_names(text)):
            paid[seat]=paid.get(seat,0)+delta
        all_paid=sum(paid.values())
        drop=sum(store.money(v) for v in store.DROP.findall(play))
        if all_paid<=0 or min(paid.values())<0:
            if not (base or extra):return dict(base=0,extra=0,fraction=None,mismatch=False)
            return
        share=sum(value for seat,value in paid.items() if seat in selected)/all_paid
        return dict(base=base*share,extra=extra*share,fraction=share,
                    mismatch=bool(base or extra) and pot not in (all_paid,all_paid+drop))
    except (KeyError,ValueError,TypeError):return

def sql_metrics(db,scope):
    import results
    sql,args=results.selection(scope)
    sql=results.with_ev(db,sql)
    sql+=""", grouped AS (SELECT hid,sum(CASE WHEN showdown=1 THEN netbb END) sd,
        sum(CASE WHEN showdown=0 THEN netbb END) ns,group_concat(seat),count(*),
        sum(ev/NULLIF(bb,0)),count(ev/NULLIF(bb,0)) FROM chosen GROUP BY hid)
        SELECT g.*,h.bb,h.raw FROM grouped g JOIN hands h ON h.id=g.hid"""
    m=dict.fromkeys(FIELDS,0)
    for _,sd,ns,seats,n,ev,ek,bb,raw in db.execute(sql,args):
        m['total']+=1
        m['players']+=n
        m['sd']+=sd or 0
        m['ns']+=ns or 0
        m['evBB']+=ev or 0
        m['evKnown']+=ek
        fee=fee_share(raw,set(map(int,seats.split(','))))
        if fee is None or not bb:continue
        m['covered']+=n
        m['mismatch']+=fee['mismatch']
        for key in ('base','extra'):
            m[key+'USD']+=fee[key]
            m[key]+=fee[key]/(100*bb)
    return m

def calculate(db,scope):
    if getattr(db,'multi',False):
        import results
        sql,args=results.selection(scope)
        row=db.execute(sql+"""SELECT sum(CASE WHEN showdown=1 THEN netbb END),
                 sum(CASE WHEN showdown=0 THEN netbb END),sum(rake_share/bb),sum(extra_share/bb),
                 NULL,NULL,count(f.hid),count(distinct c.hid),count(*),sum(ev/bb),count(ev),0
                 FROM chosen c LEFT JOIN hand_facts f ON c.hid=f.hid AND c.seat=f.seat""",args).fetchone()
        return dict(zip(FIELDS,[v or 0 for v in row]))
    try:
        result=metrics(db,scope)
        if result is not None:return result
    except fv.READ_ERRORS:
        pass
    return sql_metrics(db,scope)
