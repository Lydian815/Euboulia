"""Euboulia workspace v2. Portable, little-endian, independently checked frames.

SQLite holds the searchable keys. Eight hand columns and eight seat columns
are compressed together in small, bounded groups. No field depends on the
CPU, SQLite page address, Python object layout or the current player alias.
"""
from array import array
from compression import zstd
from functools import lru_cache
import hashlib, itertools, math, os, sqlite3, struct, sys
from pathlib import Path

LIMIT = 512
FACT_LIMIT = 16 << 20
TAPE_LIMIT = 16 << 20
MAGIC = b'EUF1'
POSITIONS = ('UTG','UTG+1','UTG+2','LJ','HJ','CO','BTN','SB','BB')
POSITION = {x:i for i,x in enumerate(POSITIONS)}
MISSING = -(1 << 63)
RAW_TAGS = tuple(bytes([i]) for i in range(245,254)) # never occur in valid UTF-8
MARK_NAME = b'\xfe'
CHECK = {zstd.CompressionParameter.checksum_flag:1,zstd.CompressionParameter.content_size_flag:1}

def compress(b,level=8):
    return zstd.compress(b,options={**CHECK,zstd.CompressionParameter.compression_level:level})

def decompress(b,limit):
    # Bound allocation even if somebody supplies a damaged or foreign database.
    dec=zstd.ZstdDecompressor(options={zstd.DecompressionParameter.window_log_max:24})
    out=dec.decompress(b,max_length=limit+1)
    if len(out)>limit or not dec.eof or dec.unused_data:
        raise ValueError('压缩块过大、截断或含尾随数据')
    return out

def numbers(fmt,items):
    out=array(fmt,items)
    if sys.byteorder!='little':out.byteswap()
    return out.tobytes()

def offsets(seq):
    return numbers('I',itertools.accumulate(map(len,seq),initial=0))+b''.join(seq)

def amount(values):
    # Preserve the reference values directly. Both readers support legacy cents.
    return b'F'+numbers('d',values if None not in values else (math.nan if v is None else v for v in values))

def shape(n,pot,last,pair,prefix):
    # Low 15 bits describe only hand structure. The high bits are postflop
    # decision types, with the earliest action in the lowest three bits.
    return ((n-2)*2268+pot*324+last*81+pair) | (prefix<<15)

def encode_facts(hands,groups,level=1):
    # Inputs are successful, ordered imports. Player numbers are permanent,
    # and independent of alias/group visibility. A seat number is not an ordinal.
    h=list(zip(*hands))
    seats=[row for group in groups for row in group]
    s=list(zip(*seats))
    starts=numbers('I',itertools.accumulate(map(len,groups),initial=0))
    flags=numbers('H',(POSITION[p]|(int(sd)<<4)|((2 if v is None else v)<<5)|((2 if f is None else f)<<7)
                      for p,sd,v,f in zip(s[2],s[5],s[7],s[8])))
    cols=[b''.join(t.encode('ascii') for t in h[1]),amount(h[2]),
          offsets([v.encode('utf8') for v in h[3]]),offsets([v.encode('utf8') for v in h[6]]),
          amount(h[7]),amount(h[8]),amount(h[10]),bytes(h[11]),
          starts,numbers('I',s[0]),numbers('q',s[1]),flags,
          b''.join(v.encode('ascii') if v is not None else bytes(5) for v in s[3]),
          amount(s[4]),amount(s[6]),amount(s[9])]
    header=struct.pack('<4sII',MAGIC,len(hands),len(seats))
    raw=header+offsets(cols)
    if len(raw)>FACT_LIMIT:raise ValueError('单块统计列超过容量')
    return compress(raw,level) if level is not None else raw

def raw_template(raw,people,seats,hand):
    # Replace only losslessly identifiable labels. Real account names can change
    # between hands, so keep those verbatim. Never substitute UTF-8 fragments.
    for i,(p,s) in enumerate(zip(people,seats)):
        if p[3]!='label':continue
        label=p[1].encode('utf8')
        if not label:continue
        tag=RAW_TAGS[i]
        raw=raw.replace(label,tag)
        prefix=b'Seat %d: '%s[1]+tag+b' ($'+format(s[9],'.2f').encode('ascii')+b' in chips)'
        raw=raw.replace(prefix,MARK_NAME+tag,1)
    # Only canonical copies of the three strings are substituted. In unusual
    # inputs (numeric nicknames, custom header whitespace), bytes stay literal.
    raw=raw.replace(b'Poker Hand #'+hand[0].encode()+b':',b'\xffK',1)
    raw=raw.replace(hand[1].replace('-','/').encode('ascii'),b'\xffD',1)
    raw=raw.replace(b"Table '"+hand[6].encode()+b"'",b'\xffT',1)
    return raw

def encode_tape(templates,level):
    raw=struct.pack('<4sI',b'EUT1',len(templates))+offsets(templates)
    if len(raw)>TAPE_LIMIT:raise ValueError('单块原文超过容量')
    return compress(raw,level)

def template_hand(hand,people,seats):
    # Done in parse workers where available, before any inter-process transfer.
    return hand[:4]+(raw_template(hand[4],people,seats,hand),)+hand[5:]

def parts(data,start,n):
    if n<0 or n>8192 or start+4*(n+1)>len(data):raise ValueError('列目录错误')
    at=struct.unpack_from('<'+str(n+1)+'I',data,start)
    base=start+4*(n+1)
    if at[0] or base+at[-1]!=len(data) or any(a>b for a,b in zip(at,at[1:])):
        raise ValueError('列偏移错误')
    return [data[base+a:base+b] for a,b in zip(at,at[1:])]

def units(data,n):
    if len(data)!=8*n+1 or data[:1] not in (b'I',b'F'):raise ValueError('数值列错误')
    if data[0]==73:
        return tuple(None if v==MISSING else v/100.0 for v, in struct.iter_unpack('<q',data[1:]))
    return tuple(None if math.isnan(v) else v for v, in struct.iter_unpack('<d',data[1:]))

class FactBlock:
    def __init__(self,compressed):
        data=decompress(compressed,FACT_LIMIT)
        magic,n,m=struct.unpack_from('<4sII',data)
        if magic!=MAGIC or not 1<=n<=LIMIT or not n*2<=m<=n*9:raise ValueError('统计块损坏')
        c=parts(data,12,16)
        self.starts=struct.unpack('<'+str(n+1)+'I',c[8])
        if self.starts[0]!=0 or self.starts[-1]!=m or any(not 2<=b-a<=9 for a,b in zip(self.starts,self.starts[1:])):
            raise ValueError('座位列损坏')
        self.h=[tuple(v.decode('ascii') for v, in struct.iter_unpack('<19s',c[0])),units(c[1],n),
                tuple(x.decode('utf8') for x in parts(c[2],0,n)),tuple(x.decode('utf8') for x in parts(c[3],0,n)),
                units(c[4],n),units(c[5],n),units(c[6],n),c[7]]
        flags=struct.unpack('<'+str(m)+'H',c[11])
        self.s=[struct.unpack('<'+str(m)+'I',c[9]),struct.unpack('<'+str(m)+'q',c[10]),
                tuple(POSITIONS[v&15] for v in flags),
                tuple(b.decode('ascii') if b[0] else None for b, in struct.iter_unpack('<5s',c[12])),
                units(c[13],m),tuple((v>>4)&1 for v in flags),units(c[14],m),
                tuple(None if v&64 else (v>>5)&1 for v in flags),
                tuple(None if v&256 else (v>>7)&1 for v in flags),units(c[15],m)]
        if any(len(a)!=n for a in self.h) or any(len(a)!=m for a in self.s):raise ValueError('列长度错误')
    def seat(self,at,i,col):
        k=self.starts[at]+i
        if i<0 or k>=self.starts[at+1]:raise ValueError('座位越界')
        return self.s[col][k]

def fingerprint(raw):
    return hashlib.sha256(' '.join(raw.split('\n',1)[1].split()).encode('utf8')).digest()

def varints(seq):
    buf=bytearray()
    last=0
    for v in seq:
        delta=v-last;last=v
        if delta<=0:raise ValueError('无序玩家索引')
        while delta>=128:
            buf.append((delta&127)|128);delta>>=7
        buf.append(delta)
    return bytes(buf)

def expand_ids(blob):
    out=[];n=x=shift=0
    for b in blob:
        x|=(b&127)<<shift
        if b&128:
            shift+=7
            if shift>63:raise ValueError('玩家索引损坏')
        else:
            if x==0 or n+x>=1<<63:raise ValueError('玩家索引损坏')
            n+=x;out.append(str(n));x=shift=0
    if shift:raise ValueError('玩家索引截断')
    return '['+','.join(out)+']'

@lru_cache(maxsize=1)
def _keep_loaded(module):
    # Keep the module mapped, never a SQLite connection or a player directory.
    import ctypes
    return ctypes.CDLL(module)

def native(db):
    if os.environ.get('EUBOULIA_PORTABLE_READER')=='1':return False
    module=Path(__file__).resolve().with_name('euframe'+('.dll' if os.name=='nt' else '.dylib' if sys.platform=='darwin' else '.so'))
    if not module.is_file() or not hasattr(db,'enable_load_extension'):return False
    try:
        _keep_loaded(str(module))
        db.enable_load_extension(True)
        try:db.load_extension(str(module),entrypoint='sqlite3_euframe_init')
        finally:db.enable_load_extension(False)
    except (sqlite3.Error,OSError,AttributeError,ImportError):
        return False
    return True

def bind(db):
    """No process-wide data cache. Blocks are append-only; IDs are never recycled."""
    import weakref
    ref=weakref.ref(db)
    @lru_cache(maxsize=3)
    def facts(k):
        rec=ref().execute('SELECT fact FROM main.packs WHERE id=?',(k,)).fetchone()
        if rec is None:raise ValueError('缺失统计数据块')
        return FactBlock(rec[0])
    @lru_cache(maxsize=8192)
    def name(pn):
        import store
        row=ref().execute('SELECT name,id,source,kind FROM main.players WHERE pn=?',(pn,)).fetchone()
        if not row or row[3]!='label' or store.identity(row[0],None,row[2],'',0)[0]!=row[1]:
            raise ValueError('原始玩家目录与牌谱不符')
        return row[0].encode('utf8')
    @lru_cache(maxsize=2)
    def tape(k):
        row=ref().execute('SELECT tape FROM main.packs WHERE id=?',(k,)).fetchone()
        if not row:raise ValueError('缺失原文数据块')
        data=decompress(row[0],TAPE_LIMIT)
        magic,n=struct.unpack_from('<4sI',data)
        if magic!=b'EUT1' or not 1<=n<=LIMIT:raise ValueError('原文块损坏')
        return parts(data,8,n)
    @lru_cache(maxsize=8)
    def raw(pointer,site):
        block,at=divmod(pointer,LIMIT)
        encoded=tape(block)[at]
        # All R2 tapes are UTF-8. The R1 escape markers can never be valid
        # UTF-8, including when a nickname is non-ASCII.
        try:return encoded.decode('utf8')
        except UnicodeDecodeError:pass
        if ref().reader=='native':
            # Reuse an already hot native block for sparse drilldowns. Decoding
            # every column for all 512 hands in Python would dominate point reads.
            ts,table=ref().execute('SELECT eu_hand(?1,0),eu_hand(?1,3)',(pointer,)).fetchone()
            rows=ref().execute("""SELECT eu_seat(?1,i,0),eu_seat(?1,i,1),eu_seat(?1,i,9)
                       FROM main.ordinals WHERE i<eu_hand(?1,8) ORDER BY i""",(pointer,))
        else:
            f=facts(block)
            ts,table=f.h[0][at],f.h[3][at]
            a,b=f.starts[at:at+2]
            rows=((f.s[0][i],f.s[1][i],f.s[9][i]) for i in range(a,b))
        for i,(pn,seat,stack) in enumerate(rows):
            tag=RAW_TAGS[i]
            if tag not in encoded:continue
            label=name(pn)
            pattern=MARK_NAME+tag
            if pattern in encoded:
                encoded=encoded.replace(pattern,b'Seat %d: '%seat+label+b' ($'+format(stack,'.2f').encode('ascii')+b' in chips)')
            encoded=encoded.replace(tag,label)
        encoded=encoded.replace(b'\xffK',b'Poker Hand #'+site.encode()+b':')
        encoded=encoded.replace(b'\xffD',ts.replace('-','/').encode('ascii'))
        encoded=encoded.replace(b'\xffT',b"Table '"+table.encode()+b"'")
        return encoded.decode('utf8')
    db.create_function('eu_raw',2,raw)
    db.create_function('eu_digest',2,lambda ptr,site:fingerprint(raw(ptr,site)))
    db.create_function('eu_ids',1,expand_ids,deterministic=True)
    if not native(db):
        def hand(p,c):
            f=facts(p>>9)
            at=p&511
            if c==8:return f.starts[at+1]-f.starts[at]
            return f.h[c][at]
        db.create_function('eu_hand',2,hand)
        db.create_function('eu_seat',3,lambda p,i,c:facts(p>>9).seat(p&511,i,c))
        db.reader='portable'
    else:
        db.reader='native'
        db.native_rows=bool(db.execute("""SELECT 1 FROM pragma_module_list WHERE name='eu_input'
            AND EXISTS(SELECT 1 FROM pragma_function_list WHERE name='eu_summary' AND narg=6)""").fetchone())
    db.v2=True
    db.speed=({'origin','digest','site_digits'}<={r[1] for r in db.execute('PRAGMA main.table_info(deals)')}
              and any(r[1]=='actions' for r in db.execute('PRAGMA main.table_info(packs)'))
              and any(r[1]=='by_body' and r[2] for r in db.execute('PRAGMA main.index_list(deals)'))
              and [r[2] for r in db.execute('PRAGMA main.index_info(by_body)')]==['probe','origin','digest'])
    db.scans=bool(db.speed and db.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name='scans'").fetchone())
    @lru_cache(maxsize=3)
    def actions(block):
        row=ref().execute('SELECT actions FROM main.packs WHERE id=?',(block,)).fetchone()
        if row is None:raise ValueError('行动块不存在')
        if row[0] is None:return None
        data=decompress(row[0],TAPE_LIMIT)
        magic,n=struct.unpack_from('<4sI',data)
        if magic!=b'EUA1' or not 1<=n<=LIMIT:raise ValueError('行动块损坏')
        return parts(data,8,n)
    def activity(pointer):
        rows=actions(pointer>>9)
        return rows[pointer&511] if rows else b''
    if db.speed:db.create_function('eu_actions',1,activity)
    import allin
    allin.bind(db,raw,facts)
    def clear():
        for f in (facts,name,tape,raw,actions):f.cache_clear()
        conn=ref()
        if conn is not None and hasattr(conn,'ev_reset'):conn.ev_reset()
        if conn is not None and conn.reader=='native':
            conn.execute('SELECT eu_reset()').fetchone()
    db.clear_frames=clear
