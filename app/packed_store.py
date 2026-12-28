"""Indexed, lossless store. One transaction owns keys, frames and postings."""
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
import os, re, sqlite3
import frames

# Prefix + width makes numeric suffixes bijective, including leading zeroes.
# An inexpensive body index locates candidates only. Equality is ALWAYS checked
# on the complete SHA-256 of the normalized body and the original source.
_numeric=re.compile(r'([^0-9]{0,8})([0-9]{6,18})')
def locator(digest):
    return int.from_bytes(digest[:6],'big')-(1<<47)
native_locator=locator

def indexed_probe(site,table,ts,digest):
    # Two separate All-in or Fold deals can have the same names, table,
    # stacks, bets and summary. Their header timestamps distinguish them.
    # Reserve a disjoint positive range outside the signed 48-bit locator.
    # Neither the normalized body digest nor room/hand identity changes.
    if site.startswith('HD') and table.startswith('AFH'):
        stamp=ts.replace('-','').replace(':','').replace(' ','')
        return (1<<48)+int(stamp)
    return locator(digest)

def site_parts(key):
    match=_numeric.fullmatch(key)
    if not match:return ('',0),key
    return (match[1],len(match[2])),int(match[2])

DDL="""
CREATE TABLE IF NOT EXISTS players(
 pn INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT NOT NULL UNIQUE,name TEXT,source TEXT,kind TEXT);
CREATE TRIGGER IF NOT EXISTS immutable_label BEFORE UPDATE OF pn,id,name,source,kind ON players
 WHEN OLD.kind='label' BEGIN SELECT RAISE(ABORT,'immutable raw label'); END;
CREATE TABLE IF NOT EXISTS rooms(id INTEGER PRIMARY KEY,source TEXT NOT NULL,
 prefix TEXT NOT NULL,width INTEGER NOT NULL,UNIQUE(source,prefix,width));
CREATE TABLE IF NOT EXISTS textual_sources(source TEXT PRIMARY KEY) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS packs(
 id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id INTEGER NOT NULL REFERENCES batches(id),
 n INTEGER NOT NULL, fact BLOB NOT NULL, tape BLOB NOT NULL, actions BLOB);
CREATE TABLE IF NOT EXISTS scans(
 pack INTEGER PRIMARY KEY REFERENCES packs(id) ON DELETE CASCADE,
 base INTEGER NOT NULL, ids BLOB, marks BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS deals(
 id INTEGER PRIMARY KEY AUTOINCREMENT,site_key NOT NULL,room INTEGER NOT NULL REFERENCES rooms(id),
 ref INTEGER NOT NULL,mark INTEGER NOT NULL,batch_id INTEGER NOT NULL REFERENCES batches(id),
 probe INTEGER NOT NULL,origin TEXT NOT NULL,digest BLOB NOT NULL,site_digits INTEGER NOT NULL,UNIQUE(room,site_key));
CREATE UNIQUE INDEX IF NOT EXISTS by_body ON deals(probe,origin,digest);
CREATE INDEX IF NOT EXISTS legacy_rows ON deals(id) WHERE origin IS NULL OR digest IS NULL;
CREATE TABLE IF NOT EXISTS postings(
 pn INTEGER NOT NULL REFERENCES players(pn),batch_id INTEGER NOT NULL REFERENCES batches(id),
 start INTEGER NOT NULL, n INTEGER NOT NULL, ids BLOB NOT NULL,
 PRIMARY KEY(pn,batch_id,start)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS ordinals(i INTEGER PRIMARY KEY);
INSERT OR IGNORE INTO ordinals VALUES (0),(1),(2),(3),(4),(5),(6),(7),(8);
CREATE VIEW IF NOT EXISTS headers AS
 SELECT d.id,d.ref,d.mark,d.batch_id,d.room,
        CASE WHEN typeof(d.site_key)='integer' THEN
          (SELECT prefix||printf('%0*d',coalesce(d.site_digits,width),d.site_key) FROM rooms WHERE id=d.room)
          ELSE d.site_key END AS site_id
 FROM deals d;
CREATE VIEW IF NOT EXISTS hands AS
 SELECT d.id,d.site_id,eu_hand(ref,0) AS ts,eu_hand(ref,1) AS bb,eu_hand(ref,2) AS board,
        eu_raw(ref,d.site_id) AS raw,(SELECT source FROM rooms WHERE id=d.room) AS source,
        eu_hand(ref,3) AS table_name,eu_hand(ref,4) AS pot,eu_hand(ref,5) AS rake,
        d.batch_id,eu_digest(ref,d.site_id) AS body_hash,eu_hand(ref,6) AS fees,
        eu_hand(ref,7) AS balanced,d.mark AS layout
 FROM headers d;
CREATE VIEW IF NOT EXISTS seats AS
 SELECT d.id AS hid,(SELECT id FROM main.players WHERE pn=eu_seat(d.ref,o.i,0)) AS pid,
        eu_seat(d.ref,o.i,1) AS seat,eu_seat(d.ref,o.i,2) AS position,eu_seat(d.ref,o.i,3) AS cards,
        eu_seat(d.ref,o.i,4) AS net,eu_seat(d.ref,o.i,5) AS showdown,eu_seat(d.ref,o.i,6) AS ev,
        eu_seat(d.ref,o.i,7) AS vpip,eu_seat(d.ref,o.i,8) AS pfr,eu_seat(d.ref,o.i,9) AS stack
 FROM deals d CROSS JOIN ordinals o WHERE o.i < ((d.mark & 32767)/2268+2);
"""
REQUIRED={'deals':'id site_key room ref mark batch_id probe','packs':'id batch_id n fact tape',
          'postings':'pn batch_id start n ids',
          'rooms':'id source prefix width','ordinals':'i','players':'pn id name source kind'}

def initialize(db):
    import store,identity_bridge,stats
    # All physical data is bound to this version. Never rewrite an existing
    # v0/v1 library. External IDs and the named read columns are unchanged.
    if db.execute('SELECT 1 FROM sqlite_master LIMIT 1').fetchone():
        raise ValueError('只能在空白库中创建压缩格式')
    page_size=int(os.environ.get('EUBOULIA_PAGE_BYTES','8192'))
    if page_size not in (4096,8192,16384,32768,65536):raise ValueError('不支持的数据库页大小')
    db.execute(f'PRAGMA page_size={page_size}')
    db.execute('PRAGMA journal_mode=WAL')
    meta=identity_bridge.SCHEMA.split('CREATE TRIGGER')[0].replace('REFERENCES hands(id)','REFERENCES deals(id)')
    batches=store.SCHEMA.split('CREATE TABLE IF NOT EXISTS hands')[0]
    db.executescript('BEGIN IMMEDIATE;\n'+batches+DDL+meta+stats.SCHEMA+'\nPRAGMA user_version=3;\nCOMMIT;')
    frames.bind(db)

def undo(db,batch):
    with db:
        db.execute('BEGIN IMMEDIATE')
        count=db.execute('DELETE FROM deals WHERE batch_id=?',(batch,)).rowcount
        for table in ('postings','packs'):
            db.execute('DELETE FROM '+table+' WHERE batch_id=?',(batch,))
        db.execute("""DELETE FROM players WHERE NOT EXISTS (SELECT 1 FROM postings WHERE pn=players.pn)
          AND NOT EXISTS (SELECT 1 FROM alias_links WHERE pid=players.id)""")
        db.execute("UPDATE batches SET status='undone' WHERE id=?",(batch,))
    db.clear_frames()
    return count

def _encode(hands,groups,templates,level):
    return frames.encode_facts(hands,groups,level),frames.encode_tape(templates,level)

class Writer:
    """Store one ordered batch. All writes use the caller's open transaction."""
    def __init__(self,db,bid,source):
        self.db=db
        self.bid=bid
        self.source=source
        self.rooms={}
        self.alias=dict(db.execute('SELECT pid,alias FROM alias_links'))
        self.ids={}
        self.people={}
        self.native_index=None
        self.gate=None
        self.postings=defaultdict(list)
        self.pos_count=0
        self.block=None
        self.pending=deque()
        self.pages=deque()
        self.hands=[];self.groups=[];self.templates=[]
        self.staged={};self.recent={}
        self.size=0
        self.level=int(os.environ.get('EUBOULIA_TAPE_LEVEL','1'))
        self.wide=bool(getattr(db,'speed',False))
        # R1 may have appended rows without the auxiliary digest. Older and
        # mixed libraries always use the original full-candidate verification.
        self.indexed=self.wide and not db.execute('SELECT 1 FROM deals WHERE origin IS NULL OR digest IS NULL LIMIT 1').fetchone()
        if self.level not in range(1,20):raise ValueError('原文压缩级别应为 1–19')
        self.capacity=int(os.environ.get('EUBOULIA_FRAME_ROWS','512'))
        if self.capacity not in range(1,frames.LIMIT+1):raise ValueError('压缩块行数应为 1–512')
        # Overlap CPU-bound frame compression with ordered insertion. Small
        # machines use a shallower queue, and the writer always owns SQLite.
        self.executor=None
        from import_pool import memory_available
        free=memory_available()
        cpus=getattr(os,'process_cpu_count',os.cpu_count)() or 1
        self.name_capacity=max(32768,min(750000,(free or (1<<30))//16384))
        self.depth=min(4,max(1,cpus//3),max(1,free//(512<<20)) if free else 1)
        if cpus>1 and os.environ.get('EUBOULIA_INLINE_CODEC')!='1':
            self.executor=ThreadPoolExecutor(max_workers=self.depth,thread_name_prefix='pack')

    def collect_pages(self,keep=0):
        while len(self.pages)>keep:
            k,n,encoded,tape,actions=self.pages.popleft()
            self.db.execute('UPDATE packs SET n=?,fact=?,tape=?,actions=? WHERE id=?',(n,encoded.result(),tape,actions,k))
    def finish_pending(self,keep=0):
        while len(self.pending)>keep:
            k,staged,future=self.pending.popleft()
            fact,tape=future.result()
            self.db.execute('UPDATE packs SET n=?,fact=?,tape=? WHERE id=?',(len(staged),fact,tape,k))
            for hid in staged:del self.recent[hid]

    def seal(self):
        if not self.hands:return
        self.finish_pending(self.depth-1)
        if getattr(self.db,'scans',False):
            ids=list(self.staged)
            numbers=None if ids[-1]-ids[0]+1==len(ids) else frames.numbers('q',ids)
            self.db.execute('INSERT INTO scans VALUES(?,?,?,?)',
                (self.block,ids[0],numbers,frames.numbers('Q',(h[12] for h in self.hands))))
        args=(self.hands,self.groups,self.templates,self.level)
        if self.executor:
            self.pending.append((self.block,self.staged,self.executor.submit(_encode,*args)))
            self.recent.update(self.staged)
        else:
            fact,tape=_encode(*args)
            self.db.execute('UPDATE packs SET n=?,fact=?,tape=? WHERE id=?',(len(self.hands),fact,tape,self.block))
        self.block=None;self.hands=[];self.groups=[];self.templates=[];self.staged={};self.size=0

    def flush_index(self):
        self.db.executemany('INSERT INTO postings VALUES(?,?,?,?,?)',
            ((pn,self.bid,v[0],len(v),frames.varints(v)) for pn,v in sorted(self.postings.items())))
        self.postings.clear();self.pos_count=0

    def player(self,p):
        pn=self.ids.get(p[0])
        if pn is None:
            row=self.db.execute('SELECT pn FROM players WHERE id=?',(p[0],)).fetchone()
            pn=row[0] if row else self.db.execute('INSERT INTO players(id,name,source,kind) VALUES(?,?,?,?)',p).lastrowid
            if len(self.ids)>=self.name_capacity:self.ids.clear()
            self.ids[p[0]]=pn
        return pn

    def room(self,fmt):
        # Preserve the full textual hand number, including leading zeros.
        room=self.rooms.get(fmt)
        if room is None:
            keyparts=(self.source,*fmt)
            self.db.execute('INSERT OR IGNORE INTO rooms(source,prefix,width) VALUES(?,?,?)',keyparts)
            room=self.db.execute('SELECT id FROM rooms WHERE source=? AND prefix=? AND width=?',keyparts).fetchone()[0]
            if len(self.rooms)>4096:self.rooms.clear()
            self.rooms[fmt]=room
        return room

    def add(self,item,state,explicit=None,*,templated=False):
        merge=self.native_index and self.native_index.can_feed
        if not merge and self.native_index and self.native_index.count:self.native_index.flush(self)
        hand,people,seats,accounts=item
        # Only the internal import parser appends layout. The public parse()
        # and legacy writer keep the original twelve fields.
        key,_,_,_,raw,_,_,_,_,digest,_,balanced,mark=hand
        if self.hands and (len(self.hands)>=self.capacity or self.size+len(raw)>2<<20):
            self.seal()
        if self.block is None:
            self.block=self.db.execute("INSERT INTO packs(batch_id,n,fact,tape) VALUES(?,0,x'',x'')",(self.bid,)).lastrowid
        pointer=(self.block<<9)+len(self.hands)
        fmt,site=site_parts(key)
        room=self.room(fmt)
        probe=indexed_probe(key,hand[6],hand[1],digest) if self.indexed and explicit is None else locator(digest)
        if self.gate and self.gate.handle:
            if isinstance(site,int):
                from block_import import META
                self.gate.check(self,META.pack(site,mark,digest),room,probe)
            else:
                self.gate.early=True
                self.gate.build(self)
        args=(explicit,site,room,pointer,mark,self.bid,probe)
        if self.wide:
            cur=self.db.execute('''INSERT INTO deals(id,site_key,room,ref,mark,batch_id,probe,origin,digest,site_digits)
                    VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING''',args+(self.source,digest,fmt[1]))
        else:
            cur=self.db.execute('''INSERT INTO deals(id,site_key,room,ref,mark,batch_id,probe)
                    VALUES(?,?,?,?,?,?,?) ON CONFLICT(room,site_key) DO NOTHING''',args)
        if not cur.rowcount:
            state['duplicates']+=1
            original=self.db.execute('SELECT id FROM deals WHERE room=? AND site_key=?',(room,site)).fetchone()
            if not original:return
            orig=original[0]
            cached=self.staged.get(orig) or self.recent.get(orig)
            if cached:
                different=cached[0]!=digest or (accounts and set(cached[1])!={(s[1],s[0]) for s in seats})
            else:
                previous=self.db.execute('SELECT digest FROM deals WHERE id=?',(orig,)).fetchone()[0] if self.wide else None
                if previous is None:previous=self.db.execute('SELECT body_hash FROM hands WHERE id=?',(orig,)).fetchone()[0]
                different=previous!=digest
                if accounts and not different:
                    different={tuple(r) for r in self.db.execute('SELECT seat,pid FROM seats WHERE hid=?',(orig,))}!={(s[1],s[0]) for s in seats}
            if different:state['conflicts']+=1
            return
        hid=cur.lastrowid
        # Insert and check under the same BEGIN IMMEDIATE lock. No prefix, row
        # order or Bloom filter can suppress a distinct hand. A batch has one source.
        for (prior,) in (() if self.indexed else self.db.execute('SELECT id FROM deals WHERE probe=? AND id<>?',(probe,hid))):
            cached=self.staged.get(prior) or self.recent.get(prior)
            if cached:
                duplicate=cached[0]==digest
            else:
                prev=self.db.execute('SELECT source,body_hash FROM hands WHERE id=?',(prior,)).fetchone()
                duplicate=prev[0]==self.source and prev[1]==digest
            if duplicate:
                # The legacy sequence also advances on ignored rows.
                self.db.execute('DELETE FROM deals WHERE id=?',(hid,))
                state['duplicates']+=1
                return
        ids=tuple(p[0] for p in people)
        if len(set(ids))!=len(ids) or len(set(row[1] for row in seats))!=len(seats):
            raise sqlite3.IntegrityError('duplicate seat or player')
        if self.alias and len({self.alias.get(p,p) for p in ids})!=len(ids):
            raise sqlite3.IntegrityError('same-hand-alias-conflict')
        group=[]
        for person,row in zip(people,seats,strict=True):
            if person[0]!=row[0]:raise sqlite3.IntegrityError('seat directory mismatch')
            pn=self.player(person)
            group.append((pn,)+row[1:])
            if not merge:self.postings[pn].append(hid)
        if merge:
            if self.pos_count:self.flush_index()
            self.native_index.feed(self,group,hid)
        else:
            self.pos_count+=len(seats)
            if self.pos_count>=400000:self.flush_index()
        self.staged[hid]=(digest,tuple((s[1],s[0]) for s in seats))
        self.hands.append(hand)
        self.groups.append(group)
        self.templates.append(raw)
        self.size+=len(raw)
        state['added']+=1
        state['unbalanced']+=int(not balanced)

    def finish(self):
        self.seal()
        self.finish_pending()
        self.collect_pages()
        if self.native_index:self.native_index.flush(self)
        if self.block is not None:
            self.db.execute('DELETE FROM packs WHERE id=? AND n=0',(self.block,))
            self.block=None
        self.flush_index()
        if self.gate:self.gate.build(self)

    def close(self):
        if self.gate:self.gate.close()
        if self.native_index:self.native_index.close()
        if self.executor:self.executor.shutdown(wait=True,cancel_futures=True)
