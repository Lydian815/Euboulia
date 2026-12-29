"""Local, independent import and replay for WPK exports and PokerStars cash.

No cash totals, seat identities or GG indexes are shared across sources.
One writer, snapshot readers and one atomic commit per import.
"""
from contextlib import closing
import hashlib
import json
import re
import shutil
import sqlite3
import threading
import time
import zlib

import stars_parser
import store
import wpk_archive
import wpk_parser

START = re.compile(r'(?m)^[ \t\ufeff]*(PokerStars(?: Zoom)? (?:Hand|Game)|Poker Hand) #')
TABLE = re.compile(r"(?m)^Table '([^'\r\n]*)'")
SITE = re.compile(r'#([0-9]+)\s*:')
PLATFORMS = {'PKNG':'wpk', 'PMS':'pms', 'PokerStars':'stars'}
PAGE = 25
SCHEMA = """
CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY, path TEXT NOT NULL, member TEXT NOT NULL,
    UNIQUE(path,member));
CREATE TABLE IF NOT EXISTS entries(
    id INTEGER PRIMARY KEY, platform TEXT NOT NULL, site TEXT NOT NULL,
    ts TEXT, zone TEXT, currency TEXT, bb INTEGER, pot INTEGER,
    reason TEXT, digest BLOB NOT NULL, signature BLOB, cards TEXT, raw BLOB NOT NULL,
    UNIQUE(platform,site,digest));
CREATE INDEX IF NOT EXISTS by_site ON entries(site,platform);
CREATE INDEX IF NOT EXISTS by_source ON entries(platform,id) WHERE reason='';
CREATE INDEX IF NOT EXISTS by_errors ON entries(platform,id) WHERE reason<>'';
CREATE INDEX IF NOT EXISTS ready ON entries(id) WHERE reason='';
CREATE INDEX IF NOT EXISTS issues ON entries(id) WHERE reason<>'';
CREATE TABLE IF NOT EXISTS origins(entry INTEGER, file INTEGER, ordinal INTEGER,
    PRIMARY KEY(entry,file,ordinal)) WITHOUT ROWID;
"""
# reason='' is the primary replay, NULL is an additional compatible view.
# Every distinct conflicting history is retained and excluded from the replay list.


def split(text):
    start = None
    for m in START.finditer(text):
        if start is not None:
            yield text[start:m.start()].rstrip('\r\n')
        elif text[:m.start()].strip('\ufeff \t\r\n'):
            yield text[:m.start()]
        start = m.start(1)
    if start is not None:
        yield text[start:].rstrip('\r\n')
    elif text.strip():
        yield text


def classify(raw):
    if raw.startswith('Poker Hand #'):
        return 'gg'
    if not START.match(raw):
        return 'unknown'
    table = TABLE.search(raw, 0, 2048)
    if table and table[1].startswith('PKNG'):
        return 'PKNG'
    if table and table[1].startswith('PMS'):
        return 'PMS'
    first = raw.partition('\n')[0]
    if '¥' in first or ' CNY)' in first or ' RMB)' in first:
        return 'unknown'
    if not table or not stars_parser.HEADER.fullmatch(first.strip()):
        return 'unknown'
    return 'PokerStars'


def parse(raw, platform, *, repairs=None):
    if len(raw) > 2_000_000:
        raise ValueError('oversize_hand')
    if platform == 'PKNG':
        return wpk_parser.parse(raw,repairs=repairs), 'CNY', 'UTC'
    _, currency, zone = stars_parser.metadata(raw.partition('\n')[0].strip(), platform)
    return stars_parser.parse(raw, platform, repairs=repairs), currency, zone


def _fingerprint(parsed, currency, zone):
    hand, people, seats, _ = parsed
    text = store.unpack(hand[4])
    players = {p[0]:p[1] for p in people}
    names = {s[1]:players[s[0]] for s in seats}
    # Compare button-relative roles, not physical seats. Exports can rotate
    # physical seat numbers or expose different hole cards.
    ring = sorted((s[2], names[s[1]], round(100*s[9]), round(100*s[4])) for s in seats)
    moves = [(street, names[i], a, d, total, allin) for street,i,a,d,total,allin
             in store._moves(text, {n:i for i,n in names.items()})]
    fees = sorted((k,store.money(v)) for k,v in store.FEE.findall(text.partition('*** SUMMARY ***')[2]))
    shape = [currency,zone,hand[1],hand[2],hand[3],hand[6],ring,moves,fees]
    if '*** SECOND ' in text:
        shape.append(re.findall(r'^(?:FIRST|SECOND|THIRD) Board \[([^\]]+)\]$',text.partition('*** SUMMARY ***')[2],re.M))
    visible = {names[s[1]]:sorted(s[3].split()) for s in seats if s[3]}
    return hashlib.sha256(json.dumps(shape).encode()).digest(), visible


def _compatible(existing, fresh):
    for name, cards in fresh.items():
        if name in existing and cards != existing[name]:
            return False
    merged = existing | fresh
    return len({card for pair in merged.values() for card in pair}) == 2*len(merged)


def _save(db, file_id, ordinal, raw, platform, parsed, currency, zone, reason):
    match = SITE.search(raw,0,150)
    site = match[1] if match else ''
    data = raw.encode('utf8')
    digest = hashlib.sha256(data).digest()
    previous = db.execute('SELECT id,signature IS NOT NULL,reason FROM entries WHERE platform=? AND site=? AND digest=?',
                          (platform,site,digest)).fetchone()
    if previous and bool(parsed) == bool(previous[1]):
        entry = previous[0]
        category = 'errors' if reason else 'duplicates'
        if reason and previous[2] != reason:
            db.execute('UPDATE entries SET reason=? WHERE id=?',(reason,entry))
    else:
        # The same text may be recoverable after a parser update. Preserve
        # its row id and origins, and compare it to every other valid view.
        if previous:
            db.execute('DELETE FROM entries WHERE id=?',(previous[0],))
        signature = cards = ts = bb = pot = None
        category = 'errors'
        if parsed:
            hand = parsed[0]
            ts, bb, pot = hand[1], round(hand[2]*100), round(hand[7]*100)
            signature, facts = _fingerprint(parsed,currency,zone)
            category = 'added'
            cards = json.dumps(facts)
            for prior in db.execute("""SELECT signature,cards,reason FROM entries
                    WHERE platform=? AND site=? AND signature IS NOT NULL""", (platform,site)):
                if (prior[2] == 'conflict' or prior[0] != signature
                        or not _compatible(json.loads(prior[1]), facts)):
                    category, reason = 'conflicts', 'conflict'
                    db.execute("""UPDATE entries SET reason='conflict'
                        WHERE platform=? AND site=? AND signature IS NOT NULL""", (platform,site))
                    break
                category, reason = 'duplicates', None
        entry = db.execute("""INSERT INTO entries(id,platform,site,ts,zone,currency,bb,pot,
            reason,digest,signature,cards,raw) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (previous[0] if previous else None,platform,site,ts,zone,currency,bb,pot,
             reason,digest,signature,cards,zlib.compress(data,1))).lastrowid
    db.execute('INSERT OR IGNORE INTO origins VALUES (?,?,?)',(entry,file_id,ordinal))
    return category


def scan(path, mode, limit, cancel, progress, db=None):
    preview = db is None
    if mode not in ('all', *PLATFORMS):
        raise ValueError('Unknown hand history format')
    if limit is not None and (type(limit) is not int or limit < 1):
        raise ValueError('手数上限需为正整数。')
    state = dict(files=0,archives=0,rar=0,skipped=0,bytes=0,wpk=0,pms=0,stars=0,gg=0,unknown=0,
                 selected=0,truncated=False,valid=0,added=0,duplicates=0,errors=0,conflicts=0,reasons={})
    started = tick = time.monotonic()
    def check():
        nonlocal tick
        if cancel():
            raise InterruptedError()
        now = time.monotonic()
        if now-tick >= .35:
            tick = now
            state['elapsed'] = round(now-started,2)
            progress(dict(state,reasons=state['reasons'].copy()))
        return False
    previous = None
    examined = 0
    with closing(wpk_archive.iter_texts(path,check,state,preview=preview)) as stream:
        for member,text in stream:
            if previous != member:
                previous, ordinal, file_id = member, 0, None
            for raw in split(text):
                check()
                ordinal += 1
                examined += 1
                platform = classify(raw)
                state[PLATFORMS.get(platform,platform)] += 1
                if platform in PLATFORMS and mode in ('all',platform):
                    state['selected'] += 1
                    reason = currency = zone = ''
                    parsed = None
                    try:
                        parsed, currency, zone = parse(raw,platform)
                    except ValueError as exc:
                        reason = str(exc) or 'invalid_record'
                        reasons = state['reasons']
                        reasons[reason] = reasons.get(reason,0)+1
                    else:
                        state['valid'] += 1
                    if db is not None:
                        if file_id is None:
                            pair = (str(path),member)
                            db.execute('INSERT OR IGNORE INTO files(path,member) VALUES (?,?)',pair)
                            file_id = db.execute('SELECT id FROM files WHERE path=? AND member=?',pair).fetchone()[0]
                        state[_save(db,file_id,ordinal,raw,platform,parsed,currency,zone,reason)] += 1
                    elif reason:
                        state['errors'] += 1
                if ((limit and state['selected'] >= limit) or
                    (preview and (examined >= 4096 or state['selected'] >= 250))):
                    state['truncated'] = True
                    break
            else:
                continue
            break
    check()
    state['elapsed'] = round(time.monotonic()-started,2)
    return state


def _replay(parsed):
    hand, people, seats, _ = parsed
    canonical = store.unpack(hand[4])
    dealt = {}
    for line in canonical.splitlines():
        m = store.KNOWN_CARDS.match(line)
        if m and m[1]:
            dealt[m[1]] = m[3]
    labels = {p[0]:p[1] for p in people}
    names = {s[1]:labels[s[0]] for s in seats}
    pot = 0
    actions = store.actions(canonical)
    straddles = set()
    for x in actions:
        if x['action']=='straddle':
            straddles.add(x['seat'])
        x['name'] = names[x['seat']]
        x['potBefore'] = pot/100
        x['potPct'] = 10000*x['amount']/pot if pot and x['action']=='bet' else None
        pot += round(x['amount']*100)*(-1 if x['action']=='return' else 1)
    from line_cards import strength
    board = hand[3].split()
    players = [dict(player=names[s[1]],seat=s[1],position=s[2],
                    stack=s[9],net=s[4]/hand[2],showdown=bool(s[5]),cards=s[3],
                    made=strength(s[3].split(),board)[0] if s[3] and len(board)==5 and s[5] else None,
                    dealt=dealt.get(names[s[1]])) for s in sorted(seats,key=lambda x:x[1])]
    # The live straddle occupies a seat. Number unforced positions from
    # the first player after it, keeping the button and blind labels.
    if straddles:
        button = next(i for i,p in enumerate(players) if p['position']=='BTN')
        ring = players[button:] + players[:button]
        if len(ring)==3:
            ring[0]['position']='BTN/ST'
        else:
            ring[3]['position']='ST'
            labels = ((),('CO',),('HJ','CO'),('UTG','HJ','CO'),
                      ('UTG','LJ','HJ','CO'),('UTG','UTG+1','LJ','HJ','CO'))
            missing=int(len(ring)==7 and bool(re.search(r'^Seat .+: .+ is sitting out$',canonical,re.M)) and hand[5]=='WPK')
            for player,pos in zip(ring[4:],labels[len(ring)-4+missing][:len(ring)-4],strict=True):
                player['position']=pos
    focus = next((p['seat'] for p in players if p['dealt']),players[0]['seat'])
    return dict(board=hand[3].replace(' ',''), table=hand[6], rake=hand[8], fees=hand[10],
                actions=actions,participants=players,seat=focus,balanced=True)


class TrialLibrary:
    def __init__(self, home):
        self.path = home.resolve()/'wpk-trial.sqlite3'
        self.gate = threading.Lock()
        self.active = self.progress = None

    def stop(self):
        with self.gate:
            if self.active:
                self.active.set()

    def _read(self, op, body):
        with self.gate:
            status = dict(running=self.active is not None,progress=self.progress,ready=0,issues=0)
        if not self.path.exists():
            if op=='wpk-status':
                return status
            if op=='wpk-list':
                return dict(rows=[],total=0)
            raise ValueError('No such hand')
        with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True)) as db:
            db.row_factory = sqlite3.Row
            if op=='wpk-status':
                status['ready'] = db.execute("SELECT count(*) FROM entries WHERE reason=''").fetchone()[0]
                status['issues'] = db.execute("SELECT count(*) FROM entries WHERE reason<>''").fetchone()[0]
                return status
            where = "reason<>''" if body.get('issues') is True else "reason=''"
            fields = """id,site,platform,ts,zone,currency,bb/100.0 AS bb,pot/100.0 AS pot,reason,
                (SELECT member FROM origins o JOIN files f ON o.file=f.id WHERE o.entry=e.id LIMIT 1) AS member"""
            if op=='wpk-list':
                offset = body.get('offset',0)
                if type(offset) is not int or not 0 <= offset < 2**63:
                    raise ValueError('Invalid offset')
                args = []
                mode = body.get('format','all')
                site = str(body.get('site') or '').strip().lstrip('#')
                if mode != 'all':
                    if mode not in PLATFORMS:
                        raise ValueError('Unknown hand history format')
                    where += ' AND platform=?'
                    args.append(mode)
                if site:
                    if not re.fullmatch(r'[0-9]{1,64}',site):
                        raise ValueError('Invalid hand number')
                    where += ' AND site=?'
                    args.append(site)
                db.execute('BEGIN')
                total = db.execute('SELECT count(*) FROM entries WHERE '+where,args).fetchone()[0]
                rows = db.execute('SELECT '+fields+' FROM entries e WHERE '+where+
                                  ' ORDER BY id DESC LIMIT ? OFFSET ?', (*args,PAGE,offset))
                return dict(rows=[dict(r) for r in rows],total=total)
            row = db.execute('SELECT '+fields+',raw FROM entries e WHERE '+where+' AND id=?',(int(body['id']),)).fetchone()
            if not row:
                raise ValueError('No such hand')
            result = dict(row)
            result['raw'] = store.unpack(row['raw'])
            if not result['reason']:
                parsed, _, _ = parse(result['raw'],result['platform'])
                result.update(_replay(parsed))
            return result

    def handle(self, op, body, event, local_path):
        if op in ('wpk-list','wpk-hand','wpk-status'):
            return self._read(op,body)
        if op not in ('wpk-import','wpk-preview'):
            raise ValueError('Unknown operation')
        path = local_path(body.get('path'))
        if not path.is_dir() and path.suffix.casefold() not in ('.txt','.zip'):
            raise ValueError('WPK / PokerStars · TXT / ZIP')
        mode = body.get('format','all')
        limit = body.get('limit')
        if op=='wpk-preview':
            return scan(path,mode,None,event.is_set,lambda _:None)
        with self.gate:
            if self.active:
                raise ValueError('WPK / PokerStars · import in progress')
            with closing(sqlite3.connect(self.path)) as db:
                db.execute('PRAGMA journal_mode=WAL')
                db.executescript(SCHEMA)
            self.active = event
            self.progress = None
        def progress(state):
            if shutil.disk_usage(self.path.parent).free < 128<<20:
                raise ValueError('WPK / PokerStars · insufficient disk space')
            with self.gate:
                self.progress = state
        try:
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                before = db.execute("SELECT count(*) FROM entries WHERE reason=''").fetchone()[0]
                result = scan(path,mode,limit,event.is_set,progress,db)
                result['readyDelta'] = db.execute("SELECT count(*) FROM entries WHERE reason=''").fetchone()[0]-before
                if event.is_set():
                    raise InterruptedError()
            with self.gate:
                self.progress = result
            return result
        except Exception:
            with self.gate:
                self.progress = None
            raise
        finally:
            with self.gate:
                self.active = None
