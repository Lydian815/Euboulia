"""Cash libraries for PKNG, PMS and PokerStars. Stored amounts are native
currency. Cross-room reports always sum per-hand big blinds."""
from collections import Counter
from contextlib import closing
import hashlib,json,math,re,shutil,sqlite3,time,zlib

import store,stats,identity_bridge,allin
import wpk_archive,wpk_import,wpk_parser,multi_keys

FORMATS=('all','PKNG','PMS','PokerStars')
POSITIONS=('UTG','UTG+1','UTG+2','LJ','HJ','CO','BTN','SB','BB','ST','BTN/ST')
SCHEMA="""
ALTER TABLE hands ADD COLUMN hud TEXT;
ALTER TABLE hands ADD COLUMN currency TEXT;
ALTER TABLE hands ADD COLUMN zone TEXT;
ALTER TABLE hands ADD COLUMN straddle REAL NOT NULL DEFAULT 0;
ALTER TABLE hands ADD COLUMN original BLOB;
ALTER TABLE hands ADD COLUMN repairs TEXT;
ALTER TABLE hands ADD COLUMN kind TEXT;
ALTER TABLE hands ADD COLUMN signature BLOB;
ALTER TABLE hands ADD COLUMN active INTEGER NOT NULL DEFAULT 1;
CREATE TABLE hand_facts(
 hid INTEGER REFERENCES hands ON DELETE CASCADE,seat INTEGER,paid REAL,
 rake_share REAL,extra_share REAL,saw INTEGER,won INTEGER,three_opp INTEGER,three_hit INTEGER,
 PRIMARY KEY(hid,seat)) WITHOUT ROWID;
CREATE TABLE hand_issues(batch_id INTEGER, member TEXT, ordinal INTEGER, source TEXT, site TEXT, reason TEXT, raw BLOB);
CREATE INDEX issue_batch ON hand_issues(batch_id);
CREATE INDEX cash_active_st ON hands(active,straddle);
CREATE INDEX cash_recovered ON hands(active) WHERE repairs<>'' AND active=1;
CREATE INDEX seat_pos ON seats(position,hid);
CREATE INDEX pot_class ON hands(kind,id);
CREATE TABLE perspectives(hid INTEGER REFERENCES hands ON DELETE CASCADE,digest BLOB,original BLOB,
 PRIMARY KEY(hid,digest)) WITHOUT ROWID;
INSERT INTO sand_meta VALUES('multi','1');
PRAGMA user_version=1;
"""

def initialize(db):
    import multi_quick,multi_card
    db.execute('PRAGMA journal_mode=WAL')
    # A PKNG hand number may collide across independent tables.
    db.executescript(store.SCHEMA.replace('UNIQUE(source,site_id), ',''))
    db.execute('CREATE INDEX cash_site ON hands(source,site_id)')
    stats.init(db)
    db.executescript(identity_bridge.SCHEMA+SCHEMA)
    multi_quick.init(db)
    multi_card.init(db)
    db.multi=True

def upgrade(db):
    if not any(row[1]=='hud' for row in db.execute('PRAGMA main.table_info(hands)')):
        # Only the local preview could have the old eight-handed position.
        # The position index makes this cheap even in a large straddled library.
        db.execute('SAVEPOINT hud_upgrade')
        try:
            db.execute('ALTER TABLE main.hands ADD COLUMN hud TEXT')
            db.execute("""UPDATE main.seats SET position='UTG+1'
                WHERE position='UTG+2' AND EXISTS (
                    SELECT 1 FROM main.card_index i JOIN main.hands h ON h.id=i.hid
                    WHERE i.hid=seats.hid AND i.n=8 AND h.straddle=0
                    AND coalesce(h.repairs,'') NOT LIKE '%missing_%')""")
        except BaseException:
            db.execute('ROLLBACK TO hud_upgrade')
            raise
        finally:
            db.execute('RELEASE hud_upgrade')

def bind(db):
    # Conflicting descriptions stay available for audit, including the original
    # hand id and any user bookmarks. Never count either description.
    db.execute('CREATE TEMP VIEW hands AS SELECT * FROM main.hands WHERE active=1')
    db.execute('CREATE TEMP VIEW seats AS SELECT s.* FROM main.seats s JOIN main.hands h ON h.id=s.hid WHERE h.active=1')

def preview(path,mode,limit,home):
    if mode not in FORMATS:raise ValueError('Unsupported room')
    if path.suffix.lower()=='.csv' and path.is_file():raise ValueError('WPK / PokerStars · TXT / ZIP')
    sample=wpk_import.scan(path,mode,limit,lambda:False,lambda x:None)
    size=path.stat().st_size if path.is_file() else sample['bytes']
    estimate=max(size*5,sample['bytes']*3)
    if limit:estimate=min(estimate,limit*10000)
    estimate+=128<<20
    free=shutil.disk_usage(home).free
    return dict(sample=sample,sizeBytes=size,expandedBytes=sample['bytes'],estimatedBytes=estimate,
                freeBytes=free,enough=free>=estimate)

def assign(seats,moves,repairs=()):
    # The live blind is a separate seat. A verified absent CO must not move
    # every early seat one position closer to the button.
    posts=[(i,t) for _,i,v,_,t,_ in moves if v=='straddle']
    absent={int(x.split(':')[1]) for x in repairs if x.startswith(('missing_co:','missing_seat:'))}
    if not posts and not absent:return seats,0
    ring=sorted([s[1] for s in seats]+list(absent))
    btn=next((s[1] for s in seats if s[2]=='BTN'),None)
    b=ring.index(btn) if btn is not None else (ring.index(next(s[1] for s in seats if s[2]=='SB'))-1)%len(ring)
    ring=ring[b:]+ring[:b]
    n=len(ring)
    forced=['BTN','SB','BB']
    if posts:
        if len(posts)!=1 or posts[0][0]!=ring[3%len(ring)]:raise ValueError('unsupported_post')
        if n==3:forced[0]='BTN/ST'
        else:forced.append('ST')
    early=[[],['CO'],['HJ','CO'],['UTG','HJ','CO'],['UTG','LJ','HJ','CO'],
           ['UTG','UTG+1','LJ','HJ','CO'],['UTG','UTG+1','UTG+2','LJ','HJ','CO']]
    positions=dict(zip(ring,forced+early[n-len(forced)]))
    return [(pid,i,positions[i],*tail) for pid,i,_,*tail in seats],posts[0][1]/100 if posts else 0

def kind(moves,bb):
    high=raises=0
    step=round(bb*100)
    limped=False
    for t,i,v,d,to,ai in moves:
        if t!='preflop':break
        if v=='call':limped=True
        if v=='straddle':step=to
        if to>high:
            if v=='raise' and to-high>=step:
                step=to-high
                raises+=1
            high=to
    return ('limped' if limped else 'unraised','single_raised','three_bet','four_bet_plus')[min(raises,3)]

def adjusted(text,hand,seats):
    players={s[1]:(s[3],s[4]) for s in seats if s[5]}
    ev=allin.evaluate(text,players,hand[3],hand[10],cash_antes=True)[0] if len(players)>1 and 'and is all-in' in text else {}
    for s in seats:
        value=ev.get(s[1],s[4])
        yield (*s[:6],value if value is not None and math.isfinite(value) else None,*s[7:])

def merge_deals(text,other):
    # Only cards actually dealt to the named seat qualify for decision-time
    # study. A showdown-only reveal is stored separately in seats.cards.
    dealt=re.compile(store.KNOWN_CARDS.pattern,re.M)
    known={m[1] for m in dealt.finditer(text) if m[1]}
    fresh=[m[0] for m in dealt.finditer(other) if m[1] and m[1] not in known]
    if fresh:return text.replace('*** HOLE CARDS ***','*** HOLE CARDS ***\n'+'\n'.join(fresh),1)
    return text

def save(db,batch,raw,parsed,currency,zone,repairs):
    import multi_quick,multi_card
    hand,people,seats,_=parsed
    site,ts,bb,board,blob,source,table,pot,rake,digest,fees,ok=hand
    text=store.unpack(blob)
    moves=list(store._moves(text,store.dealt_names(text)))
    seats,st=assign(seats,moves,repairs)
    signature,facts=multi_keys.signature((hand,people,seats,False),currency,zone)
    replace=None
    for hid,sign,active,oldblob,oldts in db.execute(
            'SELECT id,signature,active,raw,ts FROM hands WHERE source=? AND site_id=?',(source,site)):
        match=multi_keys.compare(oldblob,oldts,sign,text,ts,signature) if source=='WPK' else (
            'same' if sign==signature else 'conflict')
        if match=='distinct':continue
        if not active:return 'conflicts'
        if source=='WPK' and match=='conflict' and multi_keys.archived(db,hid,raw):return 'duplicates'
        if match=='same':
            prior=store.unpack(oldblob)
            names={seat:n for n,seat in store.dealt_names(prior).items()}
            known={names[i]:sorted(cards.split()) for i,cards in db.execute(
                'SELECT seat,cards FROM seats WHERE hid=? AND cards IS NOT NULL',(hid,))}
            if wpk_import._compatible(known,facts):
                if source=='WPK' and multi_keys.prefer_complete(oldblob,text):
                    replace=hid
                    old=db.execute('SELECT original FROM hands WHERE id=?',(hid,)).fetchone()[0]
                    db.execute('INSERT OR IGNORE INTO perspectives VALUES(?,?,?)',(hid,hashlib.sha256(old).digest(),old))
                    text=merge_deals(text,prior)
                    blob=zlib.compress(text.encode(),1)
                    hand=(*hand[:4],blob,*hand[5:])
                    names={i:n for n,i in store.dealt_names(text).items()}
                    seats=[(*s[:3],s[3] or ' '.join(known.get(names[s[1]],[])) or None,*s[4:]) for s in seats]
                    for table_name in ('seats','hand_facts','multi_quick','card_index'):
                        db.execute('DELETE FROM '+table_name+' WHERE hid=?',(hid,))
                    break
                merged_text=merge_deals(prior,text)
                if merged_text==prior and not facts.keys()-known.keys():return 'duplicates'
                db.execute('INSERT OR IGNORE INTO perspectives VALUES(?,?,?)',(hid,digest,zlib.compress(raw.encode(),1)))
                if merged_text!=prior:
                    db.execute('UPDATE hands SET raw=? WHERE id=?',(zlib.compress(merged_text.encode(),1),hid))
                if facts.keys()-known.keys():
                    rows=[tuple(s) for s in db.execute('SELECT pid,seat,position,cards,net,showdown,ev,vpip,pfr,stack FROM seats WHERE hid=?',(hid,))]
                    merged=[(*s[:3],s[3] or ' '.join(facts.get(names[s[1]],[])) or None,*s[4:]) for s in rows]
                    for s in adjusted(merged_text,hand,merged):
                        db.execute('UPDATE seats SET cards=?,ev=? WHERE hid=? AND seat=?',(s[3],s[6],hid,s[1]))
                return 'enriched'
        db.execute('UPDATE hands SET active=0 WHERE id=?',(hid,))
        return 'conflicts'
    import hud_tables
    hud=hud_tables.encode(text,moves,[s[2] for s in seats],currency)
    seats=list(adjusted(text,hand,seats))
    if replace is None:
        key=hashlib.sha256(site.encode('ascii')+signature).digest()
        hid=db.execute("""INSERT INTO hands(site_id,ts,bb,board,raw,source,table_name,pot,rake,
             body_hash,fees,balanced,batch_id,currency,zone,straddle,original,repairs,kind,signature,hud)
             VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
             (*hand[:9],key,fees,ok,batch,currency,zone,st,zlib.compress(raw.encode(),1),
              ','.join(repairs),kind(moves,bb),signature,hud)).lastrowid
    else:
        hid=replace
        db.execute('UPDATE hands SET raw=?,original=?,repairs=?,table_name=?,ts=?,hud=? WHERE id=?',
                   (blob,zlib.compress(raw.encode(),1),','.join(repairs),table,ts,hud,hid))
    db.executemany('INSERT OR IGNORE INTO players VALUES(?,?,?,?)',people)
    db.executemany('INSERT INTO seats VALUES(?,?,?,?,?,?,?,?,?,?,?)',((hid,*s) for s in seats))
    three=multi_card.write(db,hid,seats,moves,bb)
    paid=Counter()
    folded=set()
    for street,i,v,d,_,_ in moves:
        paid[i]+=d
        if v=='fold' and street=='preflop':folded.add(i)
    extra=sum(store.money(v) for k,v in store.FEE.findall(text.partition('*** SUMMARY ***')[2]) if k=='Jackpot')/100
    total=sum(paid.values())
    drop=sum(store.money(v) for v in store.DROP.findall(text)) if 'Cash Drop to Pot' in text else 0
    if total<=0 or round(pot*100) not in (total,total+drop):raise ValueError('pot_mismatch')
    db.executemany('INSERT INTO hand_facts VALUES(?,?,?,?,?,?,?,?,?)',
        ((hid,i,paid[i]/100,rake*paid[i]/total,extra*paid[i]/total,
          int(bool(board) and i not in folded),int(s[4]>0),int(i in three),int(three.get(i,False)))
         for s in seats for i in (s[1],)))
    multi_quick.add(db,hid,hand,seats,moves,drop=drop)
    return 'enriched' if replace is not None else 'added'


def _guarded_save(db,linked,*args):
    # A newly imported table can disprove an old user-defined name link.
    # Roll back just that hand. Keep the link and both identities intact.
    if not linked:return save(db,*args)
    db.execute('SAVEPOINT cash_hand')
    try:
        return save(db,*args)
    except sqlite3.IntegrityError as exc:
        if 'same-hand-alias-conflict' not in str(exc):raise
        db.execute('ROLLBACK TO cash_hand')
        return 'alias_conflict'
    finally:
        db.execute('RELEASE cash_hand')


def _revisit(db,batch,linked,counts,reasons,check):
    """Another recorder can supply the missing price, in either import order."""
    import pkng_recovery
    fixed=[]
    for rid,old,site,original in db.execute("""SELECT i.rowid,i.batch_id,i.site,i.raw
        FROM hand_issues i WHERE reason='ambiguous_price' AND source='PKNG' AND EXISTS
        (SELECT 1 FROM hands h WHERE h.active AND h.source='WPK' AND h.site_id=i.site)
        AND EXISTS(SELECT 1 FROM batches b WHERE b.id=i.batch_id AND
        (b.status='done' OR (b.id=? AND b.status='running')))""",(batch,)):
        check()
        raw=store.unpack(original)
        choices=[]
        for blob,ts,sign in db.execute("SELECT raw,ts,signature FROM hands WHERE source='WPK' AND site_id=? AND active",(site,)):
            result=pkng_recovery.from_reference(raw,blob,ts,sign)
            if result:choices.append(result)
        if len(choices)!=1:continue
        db.execute('SAVEPOINT corroborate_price')
        category=_guarded_save(db,linked,old,raw,choices[0],'CNY','UTC',['cross_view_price'])
        if category not in ('duplicates','enriched'):
            db.execute('ROLLBACK TO corroborate_price')
        db.execute('RELEASE corroborate_price')
        if category not in ('duplicates','enriched'):continue
        if category=='enriched':counts['enriched']+=1
        if batch is not None and old==batch:
            counts['errors']-=1
            counts['duplicates']+=1
            reasons['ambiguous_price']-=1
        counts['matched']+=1
        hid=db.execute("SELECT id FROM hands WHERE source='WPK' AND site_id=? AND signature=? AND active",
                 (site,multi_keys.signature(choices[0],'CNY','UTC')[0])).fetchone()[0]
        db.execute('INSERT OR IGNORE INTO perspectives VALUES(?,?,?)',(hid,hashlib.sha256(original).digest(),original))
        fixed.append((rid,))
    db.executemany('DELETE FROM hand_issues WHERE rowid=?',fixed)
    if not reasons['ambiguous_price']:reasons.pop('ambiguous_price',None)


def write(db,path,limit,progress,cancel,mode):
    if not db.multi or mode not in FORMATS:raise ValueError('Invalid room')
    counts=Counter(dict(seen=0,matched=0,errors=0,duplicates=0,added=0,conflicts=0,recovered=0,enriched=0,ignored=0))
    reasons=Counter()
    state={}
    tick=0
    def check():
        nonlocal tick
        if cancel():raise InterruptedError()
        if time.monotonic()>=tick:
            tick=time.monotonic()+.35
            progress(dict(counts,status='running',message='WPK / PokerStars · '+str(state.get('files',0))+' TXT'))
        return False
    with db:
        batch=db.execute("INSERT INTO batches(filename,started,status) VALUES(?,?,'running')",(path.name,store.now())).lastrowid
        linked=db.execute('SELECT 1 FROM alias_links LIMIT 1').fetchone() is not None
        with closing(wpk_archive.iter_texts(path,check,state)) as stream:
            for member,text in stream:
                if text and not text.strip('\x00\ufeff \t\r\n') and '\x00' in text:
                    counts['zeroFilled']+=1
                    counts['ignored']+=1
                    continue
                for ordinal,raw in enumerate(wpk_import.split(text),1):
                    check()
                    platform=wpk_import.classify(raw)
                    if platform not in wpk_import.PLATFORMS or mode not in ('all',platform):
                        counts['ignored']+=1
                        continue
                    counts['seen']+=1
                    repairs=[]
                    try:
                        parsed,currency,zone=wpk_import.parse(raw,platform,repairs=repairs)
                    except ValueError as e:
                        category='errors'
                        reason=str(e)[:90]
                        if platform=='PKNG':
                            import pkng_recovery
                            reason=pkng_recovery.diagnose(raw,reason)
                    else:
                        category=_guarded_save(db,linked,batch,raw,parsed,currency,zone,repairs)
                        reason='conflict'
                        if category=='alias_conflict':
                            category,reason='errors','same_hand_alias_conflict'
                        if category=='added' and repairs:counts['recovered']+=1
                    counts[category]+=1
                    if category=='enriched':counts['duplicates']+=1
                    if category in ('errors','conflicts'):
                        reasons[reason]+=1
                        m=wpk_import.SITE.search(raw,0,150)
                        db.execute('INSERT INTO hand_issues VALUES(?,?,?,?,?,?,?)',
                            (batch,member,ordinal,platform,m[1] if m else '',reason,zlib.compress(raw.encode(),1)))
                    if limit and counts['seen']>=limit:break
                else:continue
                break
        check()
        if mode in ('PKNG','all'):
            import cash_repair
            cash_repair.corroborate(db,batch,linked,counts,reasons,check)
            if counts['matched']:cash_repair.reconcile_batches(db)
        msg=' · '.join([f"Matched {counts['matched']}",f"Recovered {counts['recovered']}",f"Conflicts {counts['conflicts']}",
                     f"Skipped {counts['ignored']}",f"RAR {state.get('rar',0)}",f"Unreadable {state.get('undecodable',0)}",
                     f"ZeroFilled {counts['zeroFilled']}",
                     *(f"{k} {v}" for k,v in reasons.most_common(8))])
        db.execute("""UPDATE batches SET finished=?,status='done',seen=?,added=?,duplicates=?,errors=?,conflicts=?,message=? WHERE id=?""",
            (store.now(),counts['seen'],counts['added'],counts['duplicates'],counts['errors'],counts['conflicts'],msg,batch))
        if counts['added'] or counts['enriched'] or counts['conflicts'] or counts['matched']:
            db.execute("INSERT OR REPLACE INTO sand_meta VALUES('multi_revision',?)",(str(batch),))
        check()
    result=dict(counts,status='done',message=msg,id=batch,buildReady=True)
    progress(result)
    return result
