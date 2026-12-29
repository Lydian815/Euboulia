"""Local observer hands. Monetary checks use cents. Raw histories never leave SQLite."""
from pathlib import Path
from functools import lru_cache
import csv,datetime,hashlib,io,itertools,json,re,sqlite3,zipfile,zlib

SCHEMA="""
CREATE TABLE IF NOT EXISTS batches(
 id INTEGER PRIMARY KEY, filename TEXT, started TEXT, finished TEXT, status TEXT,
 seen INTEGER DEFAULT 0, added INTEGER DEFAULT 0, duplicates INTEGER DEFAULT 0,
 errors INTEGER DEFAULT 0, conflicts INTEGER DEFAULT 0, unbalanced INTEGER DEFAULT 0, message TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS hands(
 id INTEGER PRIMARY KEY AUTOINCREMENT,site_id TEXT NOT NULL,ts TEXT NOT NULL,bb REAL NOT NULL,
 board TEXT,raw BLOB NOT NULL,source TEXT NOT NULL,table_name TEXT,pot REAL,rake REAL,
 batch_id INTEGER REFERENCES batches(id),body_hash BLOB NOT NULL,fees REAL,balanced INTEGER,
 UNIQUE(source,site_id), UNIQUE(source,body_hash));
CREATE TABLE IF NOT EXISTS players(id TEXT PRIMARY KEY,name TEXT,source TEXT,kind TEXT);
CREATE TABLE IF NOT EXISTS seats(
 hid INTEGER REFERENCES hands(id) ON DELETE CASCADE,pid TEXT REFERENCES players(id),
 seat INTEGER,position TEXT,cards TEXT,net REAL,showdown INTEGER,ev REAL,vpip INTEGER,pfr INTEGER,stack REAL,
 PRIMARY KEY(hid,seat), UNIQUE(hid,pid));
CREATE INDEX IF NOT EXISTS seat_player ON seats(pid,hid);
CREATE INDEX IF NOT EXISTS hand_time ON hands(ts,id);
CREATE INDEX IF NOT EXISTS hand_batch ON hands(batch_id);
CREATE INDEX IF NOT EXISTS player_name ON players(name);
"""
class Connection(sqlite3.Connection):
    def close(self):
        cache=getattr(self,'ev_cache',None)
        if cache is not None:cache.close()
        super().close()
    scans=native_rows=multi=mtt=False
    v2=False
    speed=False
    reader='legacy'

def connect(path,*,uri=False):
    db=sqlite3.connect(path,timeout=30,uri=uri,factory=Connection)
    db.row_factory=sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA busy_timeout=30000')
    if db.execute('PRAGMA user_version').fetchone()[0] in (2,3):
        import frames
        frames.bind(db)
    elif db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='hand_facts'").fetchone():
        db.multi=True
        db.mtt=bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='mtt_hands'").fetchone())
    return db

def init(db):
    if getattr(db,'v2',False):return db
    db.execute('PRAGMA journal_mode=WAL')
    db.executescript(SCHEMA)
    return db

def now():
    return datetime.datetime.now().isoformat(timespec='seconds')

def recover(db):
    with db:
        return db.execute("UPDATE batches SET status='interrupted',finished=?,message='导入中断，未发布。可重新导入。' WHERE status='running'",(now(),)).rowcount

def undo(db,batch_id):
    if getattr(db,'v2',False):
        import packed_store
        return packed_store.undo(db,batch_id)
    with db:
        n=db.execute('DELETE FROM hands WHERE batch_id=?',(batch_id,)).rowcount
        linked=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='alias_links'").fetchone()
        db.execute('DELETE FROM players WHERE NOT EXISTS (SELECT 1 FROM seats WHERE pid=players.id)'+
                   (' AND NOT EXISTS (SELECT 1 FROM alias_links WHERE pid=players.id)' if linked else ''))
        db.execute("UPDATE batches SET status='undone' WHERE id=?",(batch_id,))
    return n

SEAT=re.compile(r"^Seat (\d+): (.+?) \(\$([\d.,]+) in chips\)(.*)$",re.M)
HEADER=re.compile(r"^Poker Hand #([^:\s]+): Hold'em No Limit \(\$[\d.,]+/\$([\d.,]+)\) - (\d{4}/\d\d/\d\d \d\d:\d\d:\d\d)\s*$")
TABLE=re.compile(r"^Table '(.*)' \d+-max Seat #(\d+) is the button",re.M)
VERBS={'posts small blind':'sb','posts big blind':'bb','posts the ante':'ante','posts ante':'ante','posts straddle':'straddle','folds':'fold','checks':'check','calls':'call','bets':'bet','Bet & Muck':'bet','raises':'raise'}
MOVE=re.compile(r"^(.+): ("+'|'.join(VERBS)+r")(?: \$([\d.,]+))?(?: to \$([\d.,]+))?( and is all-in)?\s*$")
RETURN=re.compile(r'^Uncalled bet \(\$([\d.,]+)\) returned to (.+)$')
AWARD=re.compile(r'^(.+) collected \$([\d.,]+) from (?:.*pot.*)$',re.M)
MASK=re.compile(r'(?i)(?:anonymous|anon|villain|player|seat|unknown|opponent|玩家|对手|匿名)[ _#-]*\d*')
CARD=r'[2-9TJQKA][cdhs]'
PAIR=re.compile(r'\[('+CARD+' '+CARD+r')\]')
FEE=re.compile(r'(Total pot|Rake|Jackpot|Bingo|Fortune|Tax) \$([\d.,]+)')
DROP=re.compile(r'^Cash Drop to Pot : total \$([\d.,]+)',re.M)
SUMMARY_SEAT=re.compile(r'^Seat (\d+): ')
KNOWN_CARDS=re.compile(r'^(?:Dealt to (.+)|(.+): shows) \[('+CARD+' '+CARD+r')\]')
BOARD=re.compile(CARD)
@lru_cache(maxsize=4096)
def money(s):
    a,_,b=s.replace(',','').partition('.')
    if len(b)>2 or not a.isdigit() or (b and not b.isdigit()):raise ValueError('金额格式')
    return int(a)*100+int(b.ljust(2,'0'))

def unpack(raw):
    return zlib.decompress(raw).decode('utf8') if isinstance(raw,(bytes,memoryview)) else raw

def _moves(text,names):
    street='preflop'
    paid={}
    for l in text.splitlines():
        if l.startswith('***'):
            if 'SUMMARY' in l:break
            for s in ('FLOP','TURN','RIVER'):
                if s in l:
                    street=s.lower()
                    paid={}
            continue
        if ': ' not in l and not l.startswith('Uncalled bet ('):continue
        m=MOVE.match(l)
        if m:
            seat=names[m[1]]
            # GG can hide the aggressor's cards after a call. The subsequent
            # "Bet & Muck folds" is a muck, not another betting decision.
            act='raise' if m[2]=='Bet & Muck' and m[4] else VERBS[m[2]]
            old=paid.get(seat,0)
            if act=='raise':delta=money(m[4])-old
            elif act in ('fold','check'):delta=0
            else:delta=money(m[3])
            if delta<0:raise ValueError('负投入')
            allin=bool(m[5])
        else:
            m=RETURN.match(l)
            if not m:continue
            seat=names[m[2]]
            old=paid.get(seat,0)
            act='return';delta=-money(m[1]);allin=False
        total=old+(0 if act=='ante' else delta)
        if total<0:raise ValueError('退回金额')
        paid[seat]=total
        yield street,seat,act,delta,total,allin

def dealt_names(text):
    return {m[2]:int(m[1]) for m in SEAT.finditer(text.partition('*** SUMMARY ***')[0])
            if 'sitting out' not in m[4]}

def actions(raw):
    text=unpack(raw)
    names=dealt_names(text)
    return [dict(street=s,seat=i,action=a,amount=abs(d)/100,total=t/100,allin=b)
            for s,i,a,d,t,b in _moves(text,names)]

# A Hero seat can have a different internal ID on every hand. Keep this
# predicate in SQLite instead of sending a list of all seat IDs to the UI.
HERO_IDS="SELECT id FROM main.players WHERE kind='hero' OR (kind='account' AND name='Hero' COLLATE NOCASE)"

def identity(name,account,source,key,seat):
    kind=('account' if account else 'hero' if name.casefold()=='hero' else
          'masked' if MASK.fullmatch(name) or re.search(r'\*\*|•••',name) else 'label')
    token=account if account else name if kind=='label' else (key,seat)
    digest=hashlib.sha256(json.dumps([source,kind,token],ensure_ascii=False).encode()).hexdigest()[:32]
    return (digest,name,source,kind)

DECISION={'fold':1,'check':2,'bet':3,'raise':4,'call':5}
STREET={'preflop':0,'flop':1,'turn':2,'river':3}
def parse(text,source='GG',accounts=None,cache=None,*,compact=False,record=None):
    accounts=accounts or {}
    text=text.replace('\r','').strip()
    header,body=text.split('\n',1)
    h=HEADER.match(header);tb=TABLE.search(body)
    if not h or not tb or '*** HOLE CARDS ***' not in body:raise ValueError('手牌格式')
    key=h[1];bb=money(h[2])/100
    if not bb:raise ValueError('盲注')
    ts=h[3].replace('/','-')
    datetime.datetime.fromisoformat(ts)
    play,summary=body.split('*** SUMMARY ***',1)
    stacks={int(m[1]):(m[2],money(m[3])) for m in SEAT.finditer(play) if 'sitting out' not in m[4]}
    names={n:i for i,(n,_) in stacks.items()}
    if len(names)!=len(stacks) or not 2<=len(stacks)<=9:raise ValueError('座位不唯一')
    if accounts and (not isinstance(accounts,dict) or not set(accounts)<=set(map(str,stacks)) or any(
        not isinstance(v,str) or not v.strip() for v in accounts.values()) or len(set(accounts.values()))!=len(accounts)):
        raise ValueError('账号映射')
    sequence=sorted(stacks,key=lambda i:(i<int(tb[2]),i))
    # A recorded but inactive PKNG button still anchors the physical
    # table. Never insert that player into stacks or fabricate a hand.
    if source=='WPK' and tb[1].startswith('PKNG') and ' 8-max ' in tb[0] and len(stacks)<8:
        physical=[int(m[1]) for m in SEAT.finditer(play) if 'sitting out' in m[4]]
        if len(stacks)+len(physical)==8 and len(set(physical+sequence))==8:
            sequence=sorted(physical+sequence,key=lambda i:(i<int(tb[2]),i))
    if sequence[0]!=int(tb[2]):
        # Some HD All-in or Fold histories name an empty button seat.
        # Resolve only an unambiguous heads-up deal from the actual posts.
        # Other seated names may be observing, never count them as dealt in.
        if not (key.startswith('HD') and tb[1].startswith('AFH') and not accounts):
            raise ValueError('按钮')
        moves=list(_moves(play,names))
        sb=[move[1] for move in moves if move[2]=='sb']
        blind=[move[1] for move in moves if move[2]=='bb']
        players=set(sb+blind)
        if (len(sb)!=1 or len(blind)!=1 or len(players)!=2 or
            any(move[1] not in players for move in moves) or
            any(names[n] not in players for n,_ in AWARD.findall(play))):
            raise ValueError('按钮')
        for line in play.splitlines():
            card=KNOWN_CARDS.match(line)
            if card and names.get(card[1] or card[2]) not in players:raise ValueError('按钮')
        sequence=sb+blind
        stacks={seat:x for seat,x in stacks.items() if seat in players}
        names={n:i for i,(n,_) in stacks.items()}
    positions=['BTN','BB'] if len(sequence)==2 else ['BTN','SB','BB']+['UTG','UTG+1','UTG+2','LJ','HJ','CO'][9-len(sequence):]
    if len(sequence)>=6:positions=['BTN','SB','BB','UTG']+['UTG+1','UTG+2','LJ','HJ','CO'][9-len(sequence):]
    if len(sequence)==8:positions[4]='UTG+1'
    pos=dict(zip(sequence,positions))
    contributed={i:0 for i in stacks};won=contributed.copy()
    folds=set();vol=set();raises=set();decision=set()
    if compact:
        bb_cents=required=round(bb*100)
        highest=full=last=prefix=shift=0
        betpot=0
        betpaid=None
        uncertain=False
        straddled=called=acted=False
        opener=caller=None
        possible=True
    for street,i,a,d,total,allin in _moves(play,names):
        if record is not None:record.append((street,i,a,d,total,allin))
        contributed[i]+=d
        if a=='fold':folds.add(i)
        if compact:
            if a=='bet':
                before=sum(contributed.values())-d
                if d<=0 or before<=0 or max(before,d)>=10**12:uncertain=True
                if street!='preflop' and betpaid is None:
                    betpaid=d
                    betpot=before
            if a=='straddle':possible=False
            if a in DECISION:
                last=max(last,STREET[street])
                if street!='preflop' and shift<18:
                    prefix|=DECISION[a]<<shift
                    shift+=3
            if street=='preflop':
                if a=='straddle':straddled=True
                if a in DECISION:
                    acted=True
                    if a=='call':called=True
                    if possible:
                        if a=='fold' and i!=opener and i!=caller:pass
                        elif a=='raise' and opener is None and total>=2*bb_cents:opener=i
                        elif a=='call' and opener is not None and caller is None and i!=opener:caller=i
                        else:possible=False
                if total>highest:
                    size=total-highest
                    if size>=required:
                        required=size
                        if a=='raise':full+=1
                    highest=total
        if street=='preflop':
            if a in ('fold','check','call','bet','raise'):decision.add(i)
            if a in ('call','bet','raise'):vol.add(i)
            if a=='raise':raises.add(i)
    for n,m in AWARD.findall(play):won[names[n]]+=money(m)
    fees={k:money(v) for k,v in FEE.findall(summary)}
    pot=fees.pop('Total pot',None)
    charge=sum(fees.values())
    drop=sum(money(v) for v in DROP.findall(play)) if 'Cash Drop' in play else 0
    if record is not None:record.append(drop)
    ok=bool(pot and pot in (sum(contributed.values()),sum(contributed.values())+drop) and sum(contributed.values())+drop==sum(won.values())+charge and 'Rake' in fees)
    showdown=len(stacks)-len(folds)>1
    cards={}
    for l in summary.splitlines():
        if 'showed [' not in l:continue
        m=SUMMARY_SEAT.match(l)
        if m:
            pair=PAIR.search(l[l.rfind('showed ['):])
            if pair:cards[int(m[1])]=pair[1]
    for l in play.splitlines():
        if ' [' not in l:continue
        m=KNOWN_CARDS.match(l)
        if m and (m[1] or m[2]) in names:cards[names[m[1] or m[2]]]=m[3]
    board=''
    for l in play.splitlines():
        if l.startswith('*** SECOND '):break
        if l.startswith('*** ') and '[' in l:board=' '.join(BOARD.findall(l))
    people=[]; seats=[]
    for i,(n,stack) in stacks.items():
        # Scope this cache to the import and never reuse a hand-scoped seat.
        account=accounts.get(str(i))
        person=cache.get(n) if cache is not None and not account else None
        if person is None or person[2]!=source or person[3]!='label':
            person=identity(n,account,source,key,i)
            if cache is not None and person[3]=='label':
                if len(cache)>=16384:cache.clear()
                cache[n]=person
        people.append(person)
        seats.append((person[0],i,pos[i],cards.get(i),(won[i]-contributed[i])/100 if ok else None,
            int(showdown and i not in folds),None,int(i in vol) if i in decision else None,
            int(i in raises) if i in decision else None,stack/100))
    fingerprint=hashlib.sha256(' '.join(body.split()).encode()).digest()
    raw=text.encode()
    hand=(key,ts,bb,board,raw if compact else zlib.compress(raw,1),source,tb[1],pot/100 if pot!=None else None,
          fees['Rake']/100 if 'Rake' in fees else None,fingerprint,charge/100 if 'Rake' in fees else None,int(ok))
    if compact:
        import frames
        kind=6 if straddled else 0 if not acted else 2+min(full,3) if full else 2 if called else 1
        pair=0
        if possible and opener is not None and caller is not None:
            x,y=frames.POSITION[pos[opener]],frames.POSITION[pos[caller]]
            pair=1+x*8+y-int(y>x)
        layout=frames.shape(len(seats),kind,last,pair,prefix)
        if uncertain:
            # Early invalid ratios can return 'unknown' before stack or
            # street membership is evaluated. Keep those rows eligible.
            layout=frames.shape(len(seats),kind,3,pair,0)
        elif pair and bb_cents>0:
            # The cached floors may reject impossible ranges only. Exact
            # values, including endpoint comparisons, stay in the evaluator.
            if max(bb_cents,stacks[opener][1],stacks[caller][1])<10**12:
                layout|=(1+min(254,stacks[opener][1]//bb_cents))<<47
                layout|=(1+min(254,stacks[caller][1]//bb_cents))<<55
            if betpaid and betpot+drop>0 and max(betpot+drop,betpaid)<10**12:
                layout|=(1+min(16382,100*betpaid//(betpot+drop)))<<33
        hand+=(layout,)
    return hand,people,seats

def _records(stream,kind):
    with io.TextIOWrapper(stream,encoding='utf-8-sig',errors='strict',newline='') as src:
        if kind=='.csv':
            rows=csv.DictReader(src)
            if 'raw' not in (rows.fieldnames or []):raise ValueError('CSV 缺少 raw 列')
            for row in rows:
                yield row['raw'],row.get('account_ids') or '{}'
            return
        buf=[];size=0
        for line in src:
            if line.startswith('Poker Hand #') and buf:
                yield ''.join(buf),'{}'
                buf=[];size=0
            if buf or line.strip():
                buf.append(line);size+=len(line)
                if size>2_000_000:raise ValueError('单手过大或格式不支持')
        if buf:yield ''.join(buf),'{}'

def records(path,cancel=None):
    import archive_tree
    if isinstance(path,archive_tree.Folder):
        for item in path.inputs(cancel):yield from records(item,cancel)
        return
    path=Path(path)
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            for owner,_,item,ext in archive_tree.entries(z,cancel):
                with owner.open(item) as stream:yield from _records(stream,ext)
    elif path.suffix.lower()=='.zip':
        raise zipfile.BadZipFile('无法读取 ZIP 文件')
    else:
        with path.open('rb') as stream:yield from _records(stream,path.suffix.lower())

class Cancelled(Exception):pass
class SpaceLow(Exception):pass

def import_file(db,path,limit=None,progress=None,cancel=None,source='GG',filename=None):
    from contextlib import closing
    from import_pool import parsed_records
    from block_import import Page,add,META
    source=source.strip()
    if not source:raise ValueError('必须指定来源')
    filename=filename or Path(path).name
    with db:
        bid=db.execute("INSERT INTO batches(filename,started,status) VALUES(?,?,'running')",(filename,now())).lastrowid
    state=dict(db.execute("SELECT * FROM batches WHERE id=?",(bid,)).fetchone())
    def save():
        state['finished']=now()
        db.execute('''UPDATE batches SET finished=:finished,status=:status,seen=:seen,added=:added,
            duplicates=:duplicates,errors=:errors,conflicts=:conflicts,unbalanced=:unbalanced,
            message=:message WHERE id=:id''',state)
    old_cache=db.execute('PRAGMA cache_size').fetchone()[0]
    old_threads=(db.execute('PRAGMA threads').fetchone() or [0])[0]
    writer=None
    try:
        db.execute('PRAGMA cache_size=-65536')
        db.execute('BEGIN IMMEDIATE')
        if getattr(db,'v2',False):
            import packed_store
            writer=packed_store.Writer(db,bid,source)
        batch=None
        if writer and writer.indexed and not writer.alias and (limit is None or limit>=4096):
            import os,import_pool
            if os.environ.get('EUBOULIA_BATCH','1')!='0':
                batch=(writer.level,writer.capacity)
                import native_import
                writer.gate=native_import.IndexBuild.start(writer,path,limit)
                if writer.gate:
                    state['sortedIndex']=True
                    cpu=getattr(os,'process_cpu_count',os.cpu_count)() or 1
                    db.execute('PRAGMA threads='+str(min(4,cpu//3)))
            free=import_pool.memory_available()
            if free:
                # SQLite allocates on demand. Leave at least three quarters
                # of currently available RAM for parsers, sorters and other apps.
                # Large append jobs also need to retain the existing unique
                # indexes as inserts touch widely scattered pages.
                fraction=4 if writer.gate or (batch and (path.expanded if hasattr(path,'expanded') else Path(path).stat().st_size)>=256<<20) else 8
                budget=max(8192,min(8<<20,free//(fraction*1024)))
                cap=int(os.environ.get('EUBOULIA_CACHE_MIB','0'))
                # The staged append avoids random body-index writes. Preserve
                # memory for streaming read-ahead and SQLite's external sort.
                if cap>0:budget=min(budget,cap*1024)
                elif getattr(writer.gate,'slots',0):budget=min(budget,1<<20)
                state['pageBudgetKiB']=budget
                db.execute(f'PRAGMA cache_size=-{budget}')
        known_players=set()
        seat_sql='INSERT INTO seats(hid,pid,seat,position,cards,net,showdown,ev,vpip,pfr,stack) VALUES'
        insert_seats={n:seat_sql+','.join(['(?,?,?,?,?,?,?,?,?,?,?)']*n) for n in range(2,10)}
        next_report=0
        with closing(parsed_records(path,limit,source,cancel,state,compact=bool(writer),batch=batch)) as rows:
            for item in rows:
                if cancel and cancel():raise Cancelled()
                if progress and state['seen']>=next_report:
                    progress(state.copy())
                    next_report=state['seen']+250
                if isinstance(item,Page):
                    state['seen']+=len(item.meta)//META.size
                    add(writer,item,state)
                    continue
                state['seen']+=1
                if item is None:
                    state['errors']+=1
                    continue
                if writer:
                    writer.add(item,state,templated=True)
                    continue
                hand,people,seats,accounts=item
                cursor=db.execute('''INSERT OR IGNORE INTO hands
                    (site_id,ts,bb,board,raw,source,table_name,pot,rake,body_hash,fees,balanced,batch_id)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',hand+(bid,))
                if not cursor.rowcount:
                    state['duplicates']+=1
                    orig=db.execute('SELECT id,body_hash FROM hands WHERE source=? AND site_id=?',(source,hand[0])).fetchone()
                    if orig and (orig[1]!=hand[9] or (accounts and {tuple(r) for r in db.execute('SELECT seat,pid FROM seats WHERE hid=?',(orig[0],))}!={(s[1],s[0]) for s in seats})):
                        state['conflicts']+=1
                    continue
                hid=cursor.lastrowid
                missing=[person for person in people if person[0] not in known_players]
                if missing:
                    db.executemany('INSERT OR IGNORE INTO players(id,name,source,kind) VALUES(?,?,?,?)',missing)
                    if len(known_players)>65536:known_players.clear()
                    known_players.update(person[0] for person in missing)
                params=tuple(x for row in seats for x in (hid,)+row)
                db.execute(insert_seats[len(seats)],params)
                state['added']+=1
                state['unbalanced']+=int(not hand[-1])
        if cancel and cancel():raise Cancelled()
        if not state['seen'] or state['errors']==state['seen']:raise ValueError('无可识别手牌')
        import time
        finalize=time.perf_counter()
        if writer:
            # The CREATE UNIQUE INDEX sorter can last minutes. Cancellation
            # must roll back both the data and the uncommitted DDL.
            if progress:progress(dict(state,message='校验唯一索引和玩家索引…'))
            if cancel:db.set_progress_handler(lambda:int(cancel()),100000)
            try:writer.finish()
            except sqlite3.OperationalError as exc:
                if cancel and cancel():raise Cancelled() from exc
                raise
            finally:
                if cancel:db.set_progress_handler(None,0)
        state['finalizeSeconds']=time.perf_counter()-finalize
        if writer and getattr(writer.gate,'slots',0):
            state.update(stageSlots=writer.gate.slots,stageEarly=writer.gate.early,stageExamined=writer.gate.examined,
                         prepareIndexSeconds=writer.gate.prepare_seconds,rebuildIndexSeconds=writer.gate.rebuild_seconds)
        if progress:progress(dict(state,message='正在提交，完成后生成统计…'))
        if cancel and cancel():raise Cancelled()
        state['status']='done'
        state['message']=f"同号异文或身份冲突 {state['conflicts']}，沿用首条。未核平 {state['unbalanced']} 手，净额留空。"
        save()
        committing=time.perf_counter()
        db.commit()
        state['commitSeconds']=time.perf_counter()-committing
    except Exception as exc:
        db.rollback()
        state.update(status='cancelled' if isinstance(exc,Cancelled) else 'failed',added=0,unbalanced=0,
            message='未发布，已回滚。'+('用户取消' if isinstance(exc,Cancelled) else type(exc).__name__+'，请检查文件、编码和格式'))
        import archive_tree
        if isinstance(exc,(archive_tree.ArchiveError,zipfile.BadZipFile)) or str(exc) in ('CSV 缺少 raw 列','无可识别手牌'):
            state['message']='未发布，已回滚。'+str(exc)[:260]
        if isinstance(exc,sqlite3.IntegrityError) and 'same-hand-alias-conflict' in str(exc):
            state['message']='导入已回滚。已关联的两个名称出现在同一手的不同座位，请在玩家与分组中撤销该关联，再重新导入。'
        if isinstance(exc,SpaceLow) or getattr(exc,'sqlite_errorcode',None)==sqlite3.SQLITE_FULL:
            state['message']='可用磁盘空间过低，已回滚本次导入。请先释放空间。'
        with db:save()
    finally:
        if writer:
            writer.close()
            db.clear_frames()
        db.execute(f'PRAGMA threads={int(old_threads)}')
        db.execute(f'PRAGMA cache_size={int(old_cache)}')
    if progress:progress(state.copy())
    return state
