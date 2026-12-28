"""Bounded columnar handoff between parsers and the one SQLite publisher.

Only all-label numeric-key hands take the speculative insert path. A rejected
page is replayed in input order through the ordinary duplicate/alias logic.
No partial page, player or index is visible outside the batch transaction.
"""
from array import array
from collections import namedtuple
from functools import lru_cache
import os,sys,struct,sqlite3
import frames,store

Page=namedtuple('Page','prefix width meta labels facts tape unbalanced actions')
META=struct.Struct('<QQ32s')
EVENT=struct.Struct('<BBII')
VERBS=('sb','bb','ante','straddle','fold','check','call','bet','raise','return')
VERB={k:i for i,k in enumerate(VERBS)}
STREETS=('preflop','flop','turn','river')

def events(moves,drop):
    try:
        return struct.pack('<I',drop)+b''.join(EVENT.pack(store.STREET[s]<<4|VERB[a]|(64 if allin else 0),i,abs(d),t)
                                               for s,i,a,d,t,allin in moves)
    except (OverflowError,struct.error):
        return b''

def read_events(data):
    if len(data)<4 or (len(data)-4)%EVENT.size:raise ValueError('行动块长度错误')
    drop=struct.unpack_from('<I',data)[0]
    acts=[dict(street=STREETS[(tag>>4)&3],seat=i,action=VERBS[tag&15],amount=d/100,total=t/100,allin=bool(tag&64))
          for tag,i,d,t in EVENT.iter_unpack(memoryview(data)[4:])]
    return acts,drop

def pages(items,level,capacity):
    """Reference path. No worker needs the player table or database connection."""
    import packed_store
    hands=[];groups=[];labels={};meta=bytearray();raws=[];moves=[]
    fmt=None;size=0
    def page():
        facts=frames.encode_facts(hands,groups,None)
        tape=frames.encode_tape(raws,level)
        actions=frames.compress(b'EUA1'+struct.pack('<I',len(moves))+frames.offsets(moves),1) if any(moves) else None
        return Page(*fmt,bytes(meta),tuple(labels),facts,tape,sum(1-h[11] for h in hands),actions)
    for item,action in items:
        nextfmt=None
        if item and not item[3] and all(p[3]=='label' for p in item[1]):
            f,site=packed_store.site_parts(item[0][0])
            if f[1]:nextfmt=f
        if hands and (nextfmt!=fmt or len(hands)==capacity or size+len(item[0][4])>2<<20):
            yield page()
            hands.clear();groups.clear();labels.clear();meta.clear();raws.clear();moves.clear();size=0
        if nextfmt is None:
            yield item
            continue
        fmt=nextfmt
        h,people,seats,_=item
        if len(people)!=len(seats) or len(set(p[0] for p in people))!=len(people):raise ValueError('座位映射冲突')
        group=[]
        for p,s in zip(people,seats):
            if p[0]!=s[0]:raise ValueError('座位与玩家不一致')
            group.append((labels.setdefault(p[1],len(labels)),)+s[1:])
        hands.append(h);groups.append(group);raws.append(h[4]);moves.append(action)
        meta.extend(META.pack(site,h[12],h[9]))
        size+=len(h[4])
    if hands:yield page()

@lru_cache(maxsize=40)
def insert_sql(n):
    # Bind the room, batch and source once for all rows in a statement.
    return ('INSERT INTO deals(site_key,room,ref,mark,batch_id,probe,origin,digest,site_digits) VALUES '+
            '(?5,?1,?,?,?2,?,?3,?,?4)'+',(?,?1,?,?,?2,?,?3,?,?4)'*(n-1)+' ON CONFLICT DO NOTHING')

def _reserve(writer,room,k,meta,state,width):
    # One sequence value per input. Both UNIQUE constraints operate in input
    # order, including same-page duplicates with a different site ID.
    import packed_store
    db=writer.db
    n=len(meta)//META.size
    if getattr(db,'native_rows',False) and packed_store.locator is packed_store.native_locator:
        cur=db.execute("""INSERT INTO deals(site_key,room,ref,mark,batch_id,probe,origin,digest,site_digits)
            SELECT site_key,?1,?2+rowid,mark,?3,probe,?4,digest,?6 FROM eu_input(?5)
            WHERE 1 ON CONFLICT DO NOTHING""",(room,k<<9,writer.bid,writer.source,meta,width))
    else:
        params=[room,writer.bid,writer.source,width]
        for i,(site,layout,digest) in enumerate(META.iter_unpack(meta)):
            params.extend((site,(k<<9)+i,layout,packed_store.locator(digest),digest))
        cur=db.execute(insert_sql(n),params)
    if cur.rowcount==n:return cur.lastrowid+1-n,None
    if not cur.rowcount and getattr(db,'native_rows',False) and packed_store.locator is packed_store.native_locator:
        # Affinity of the eponymous table is INTEGER. Unary + on its RHS
        # preserves the two-column (room,site_key) lookup on the typeless key.
        state['duplicates']+=n
        state['conflicts']+=db.execute('''SELECT coalesce(sum(d.digest<>i.digest),0)
          FROM eu_input(?) i CROSS JOIN deals d ON d.room=? AND d.site_key=+i.site_key''',(meta,room)).fetchone()[0]
        return 0,[]
    end=db.execute("SELECT seq FROM sqlite_sequence WHERE name='deals'").fetchone()[0]
    first=end+1-n
    keep=[row[0]-first for row in db.execute('SELECT id FROM deals WHERE id BETWEEN ? AND ? ORDER BY id',(first,end))]
    if len(keep)!=cur.rowcount:raise sqlite3.IntegrityError('不完整的批次索引')
    accepted=set(keep)
    lost=[(site,digest,first+i) for i,(site,_,digest) in enumerate(META.iter_unpack(meta)) if i not in accepted]
    prior={key:(hid,digest) for key,hid,digest in db.execute(
        'SELECT site_key,id,digest FROM deals WHERE room=? AND site_key IN ('+','.join('?'*len(lost))+')',
        [room,*(item[0] for item in lost)])}
    state['duplicates']+=len(lost)
    state['conflicts']+=sum(key in prior and prior[key][0]<hid and prior[key][1]!=digest for key,digest,hid in lost)
    if keep:
        db.executemany('UPDATE deals SET ref=? WHERE id=?',
                       (((k<<9)+j,first+i) for j,i in enumerate(keep) if i!=j))
    return first,keep

def _slice(page,keep):
    """Discard duplicate rows without re-parsing the retained text."""
    n=len(page.meta)//META.size
    cols=frames.parts(page.facts,12,16)
    starts=struct.unpack('<%dI'%(n+1),cols[8])
    seat_ranges=[(starts[i],starts[i+1]) for i in keep]
    counts=[hi-lo for lo,hi in seat_ranges]
    def fixed(data,ranges,size,head=0):
        return data[:head]+b''.join(data[head+size*lo:head+size*hi] for lo,hi in ranges)
    def select(data,start):
        rows=frames.parts(data,start,n)
        return frames.offsets([rows[i] for i in keep])
    import itertools
    rows=[(i,i+1) for i in keep]
    for c in (2,3):cols[c]=select(cols[c],0)
    for c,size,head in ((0,19,0),(1,8,1),(4,8,1),(5,8,1),(6,8,1),(7,1,0)):
        cols[c]=fixed(cols[c],rows,size,head)
    cols[8]=frames.numbers('I',itertools.accumulate(counts,initial=0))
    for c,size,head in ((9,4,0),(10,8,0),(11,2,0),(12,5,0),(13,8,1),(14,8,1),(15,8,1)):
        cols[c]=fixed(cols[c],seat_ranges,size,head)
    facts=struct.pack('<4sII',b'EUF1',len(keep),sum(counts))+frames.offsets(cols)
    def take(blob):
        if not blob:return None
        raw=frames.decompress(blob,frames.TAPE_LIMIT)
        return frames.compress(raw[:4]+struct.pack('<I',len(keep))+select(raw,8),1)
    return Page(page.prefix,page.width,fixed(page.meta,rows,META.size),page.labels,facts,
                take(page.tape),cols[7].count(0),take(page.actions))

def _replay(writer,page,state):
    marks=frames.decompress(page.tape,frames.TAPE_LIMIT)
    if marks[:4]!=b'EUT1':raise ValueError('无效的手牌块')
    for raw in frames.parts(marks,8,len(page.meta)//META.size):
        h,p,s=store.parse(raw.decode('utf8'),writer.source,cache=writer.people,compact=True)
        writer.add((h,p,s,False),state)

def _remap(writer,page,players,first,keep=None):
    z=page.facts
    n=len(page.meta)//META.size
    magic,count,seats=struct.unpack_from('<4sII',z)
    if magic!=b'EUF1' or n!=count or not 2*n<=seats<=9*n:raise ValueError('批次列数量错误')
    if writer.native_index and 0 not in players:
        if writer.pos_count:writer.flush_index()
        if writer.native_index.count+seats>writer.native_index.capacity:writer.native_index.flush(writer)
        return writer.native_index.remap(z,players,first,keep,seats)
    if writer.native_index and writer.native_index.count:writer.native_index.flush(writer)
    b,left,right=struct.unpack_from('<III',z,44)
    if right-left!=4*seats or left-b!=4*(n+1):raise ValueError('批次目录错误')
    starts=struct.unpack_from('<%dI'%(n+1),z,80+b)
    local=struct.unpack_from('<%dI'%seats,z,80+left)
    actual=list(map(players.__getitem__,local))
    if 0 in actual:
        # Hero and masked identities are deliberately scoped to a hand and a
        # seat. Never reuse a label dictionary entry across these records.
        for j,(lo,hi) in enumerate(zip(starts,starts[1:])):
            key=None
            for i in range(lo,hi):
                if actual[i]:continue
                if key is None:
                    num=struct.unpack_from('<Q',page.meta,j*META.size)[0]
                    key=page.prefix+str(num).zfill(page.width)
                seat=struct.unpack_from('<q',z,80+right+8*i)[0]
                actual[i]=writer.player(store.identity(page.labels[local[i]],None,writer.source,key,seat))
    if writer.pos_count+seats>400000:writer.flush_index()
    postings=writer.postings
    for j,(lo,hi) in enumerate(zip(starts,starts[1:])):
        hid=first+(keep[j] if keep is not None else j)
        for pn in actual[lo:hi]:postings[pn].append(hid)
    writer.pos_count+=seats
    return frames.compress(z[:80+left]+frames.numbers('I',actual)+z[80+right:],writer.level)

class LabelNumbers(dict):
    # Keep a direct name -> local player number mapping for this writer.
    # A zero means hero/masked. Its real identity is still computed per seat.
    def __init__(self,writer):
        import weakref
        self.owner=weakref.ref(writer)
    def __missing__(self,name):
        writer=self.owner()
        person=writer.people.get(name)
        if person is None:
            person=store.identity(name,None,writer.source,'',0)
            writer.people[name]=person
        number=writer.player(person) if person[3]=='label' else 0
        self[name]=number
        return number

def add(writer,page,state):
    db=writer.db
    n=len(page.meta)//META.size
    if not 0<n<=writer.capacity or len(page.meta)!=n*META.size:raise ValueError('批次长度错误')
    if writer.hands:writer.seal()
    if writer.block is not None:
        db.execute('DELETE FROM packs WHERE id=? AND n=0',(writer.block,))
        writer.block=None
    # The columnar fast path uses the ordinary digest prefix. For HD All-in
    # or Fold pages use the timestamp-aware reference writer instead.
    if (writer.alias or not writer.indexed or n*5+4>db.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER)
            or (page.prefix.startswith('HD') and b'AFH' in page.facts)):
        _replay(writer,page,state)
        return
    room=writer.room((page.prefix,page.width))
    if writer.gate:writer.gate.check(writer,page.meta,room)
    k=db.execute("INSERT INTO packs(batch_id,n,fact,tape) VALUES(?,?,x'',x'')",(writer.bid,n)).lastrowid
    first,keep=_reserve(writer,room,k,page.meta,state,page.width)
    used=None
    if keep is not None:
        if not keep:
            db.execute('DELETE FROM packs WHERE id=?',(k,))
            return
        page=_slice(page,keep)
        n=len(keep)
        left,right=struct.unpack_from('<II',page.facts,48)
        used=set(struct.unpack_from('<%dI'%((right-left)//4),page.facts,80+left))
    numbers=getattr(writer,'label_numbers',None)
    if numbers is None:writer.label_numbers=numbers=LabelNumbers(writer)
    if used is None:
        players=list(map(numbers.__getitem__,page.labels))
    else:
        players=[numbers[name] if j in used else 0 for j,name in enumerate(page.labels)]
    if len(set(players)-{0})!=len(players)-players.count(0):raise sqlite3.IntegrityError('重复的玩家身份')
    if used is not None and len(used)<len(players):
        for i in range(len(players)):
            if i not in used:players[i]=1
    if state.get('engine')=='native' and not writer.native_index:
        import native_import
        writer.native_index=native_import.PlayerIndex(writer.level,writer.executor)
    fact=_remap(writer,page,players,first,keep)
    if writer.native_index and writer.native_index.parallel and 0 not in players:
        writer.collect_pages(writer.depth*2-1)
        encoded=writer.executor.submit(frames.compress,fact,writer.level)
        writer.pages.append((k,n,encoded,page.tape,page.actions))
    else:
        db.execute('UPDATE packs SET n=?,fact=?,tape=?,actions=? WHERE id=?',(n,fact,page.tape,page.actions,k))
    if db.scans:
        ids=None if keep is None else frames.numbers('q',(first+j for j in keep))
        if getattr(db,'native_rows',False):
            db.execute('INSERT INTO scans VALUES(?,?,?,eu_layouts(?))',(k,first,ids,page.meta))
        else:
            marks=frames.numbers('Q',(m[1] for m in META.iter_unpack(page.meta)))
            db.execute('INSERT INTO scans VALUES(?,?,?,?)',(k,first,ids,marks))
    state['added']+=n;state['unbalanced']+=page.unbalanced
    state['pages']=state.get('pages',0)+1
    if len(writer.people)>writer.name_capacity:writer.people.clear()
    if len(numbers)>writer.name_capacity:numbers.clear()
