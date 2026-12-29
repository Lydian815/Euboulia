"""GG NLHE tournaments. Use integer chips and keep the unmodified exported hand.
The replay tape uses the shared parser's delimiters and hundredths of chips.
"""
from collections import Counter
from contextlib import closing
import re
import shutil
import time
import zlib

import multi_store
import store
import wpk_archive
import wpk_import
from wpk_parser import _Ledger, BOARD


SOURCE = 'GG MTT'
HEADER = re.compile(
    r"Poker Hand #(TM[0-9]+): Tournament #([0-9]+), (.+?) Hold'em No Limit"
    r" - Level *([0-9]+) *\(([\d,]+)/([\d,]+)(?:\(([\d,]+)\))?\)"
    r" - (\d{4}/\d\d/\d\d \d\d:\d\d:\d\d)", re.ASCII)
TABLE = re.compile(r"Table '(.+)' ([2-9])-max Seat #([1-9]) is the button")
SEAT = re.compile(r'Seat ([1-9]): (.+?) \(([\d,]+) in chips\)(?: (?:is )?sitting out)?')
MOVE = re.compile(r'(.+?): (posts the ante|posts ante|posts small blind|posts big blind|raises|bets|calls|checks|folds)'
                  r'(?: ([\d,]+))?(?: to ([\d,]+))?( and is all-in)?')
RETURN = re.compile(r'Uncalled bet \(([\d,]+)\) returned to (.+)')
AWARD = re.compile(r'(.+) collected ([\d,]+) from (?:(?:main|side) )?pot(?:[- ][0-9]+)?')
TOTAL = re.compile(r'Total pot ([\d,]+) \| Rake 0(?: \| (?:Jackpot|Bingo|Fortune|Tax) 0)*')
AMOUNT = re.compile(r'(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)')
SCHEMA = """
CREATE TABLE mtt_hands(
    hid INTEGER PRIMARY KEY REFERENCES hands(id) ON DELETE CASCADE,
    tournament TEXT NOT NULL, title TEXT NOT NULL, level INTEGER NOT NULL,
    sb INTEGER NOT NULL, bb INTEGER NOT NULL, ante INTEGER NOT NULL);
CREATE INDEX mtt_tournament ON mtt_hands(tournament,level);
INSERT INTO sand_meta VALUES('mtt','1');
"""


def initialize(db):
    import mtt_stats
    multi_store.initialize(db)
    db.executescript(SCHEMA)
    mtt_stats.init(db)
    db.mtt = True


def _chips(value):
    if not value or not AMOUNT.fullmatch(value) or len(value) > 19:
        raise ValueError('invalid_amount')
    amount = int(value.replace(',', ''))
    if amount >= 10**12:
        raise ValueError('invalid_amount')
    return amount


def _summary(rows, names, ledger, awards, board, reveal):
    total = TOTAL.fullmatch(rows[0]) if rows else None
    if not total:
        raise ValueError('invalid_summary')
    if board and (len(rows) < 2 or rows[1] != 'Board [' + ' '.join(board) + ']'):
        raise ValueError('board_mismatch')
    seen = set()
    for row in rows[2 if board else 1:]:
        m = re.fullmatch(r'Seat ([1-9]): (.+)', row)
        if not m:
            raise ValueError('invalid_summary')
        seat = int(m[1])
        if seat in seen or seat not in ledger.stacks:
            raise ValueError('summary_seat')
        name = names[seat]
        if not m[2].startswith(name + ' '):
            raise ValueError('summary_seat')
        result = re.sub(r'^(?:\((?:button|small blind|big blind)\) )+', '', m[2][len(name)+1:])
        seen.add(seat)
        if seat in ledger.folded:
            street = ledger.folded[seat]
            expected = 'folded on the ' + ('', 'Flop', 'Turn', 'River')[street] if street else 'folded before Flop'
            if result != expected and result != expected + " (didn't bet)":
                raise ValueError('summary_fold')
            continue
        shown = re.fullmatch(r'showed \[([^]]+)\] and (.+)', result)
        if shown:
            reveal(name, shown[1])
            result = shown[2]
        outcome = result.partition(' with ')[0]
        won = re.fullmatch(r'(?:collected|won) \(([\d,]+)\)', outcome)
        if not won and outcome not in ('lost', 'mucked'):
            raise ValueError('invalid_summary')
        if (_chips(won[1]) * 100 if won else 0) != awards[seat]:
            raise ValueError('summary_award')
    if seen != ledger.stacks.keys():
        raise ValueError('summary_seat')
    return _chips(total[1])


def parse(raw):
    """Validate one hand before any database writes."""
    if len(raw) > 2_000_000:
        raise ValueError('oversize_hand')
    rows = [line.rstrip() for line in raw.splitlines() if line.strip()]
    h = HEADER.fullmatch(rows[0]) if rows else None
    table = TABLE.fullmatch(rows[1]) if len(rows) >= 2 else None
    if not h or not table or '*** HOLE CARDS ***' not in rows or '*** SUMMARY ***' not in rows:
        raise ValueError('invalid_tournament')
    sb, bb, ante = (_chips(v or '0') for v in h.group(5, 6, 7))
    if not 0 < sb <= bb or len(h[4]) > 8:
        raise ValueError('invalid_blinds')
    meta = (h[2], h[3], int(h[4]), sb, bb, ante)
    cap, button = map(int, table.group(2, 3))
    hole, summary = rows.index('*** HOLE CARDS ***'), rows.index('*** SUMMARY ***')
    stacks, names, ids = {}, {}, {}
    index = 2
    while index < hole:
        seat = SEAT.fullmatch(rows[index])
        if not seat:
            break
        i, name, stack = int(seat[1]), seat[2], _chips(seat[3])
        if i in names or name in ids or i > cap:
            raise ValueError('invalid_seat')
        names[i], ids[name] = name, i
        if not rows[index].endswith('sitting out'):
            if not stack:
                raise ValueError('invalid_stack')
            stacks[i] = stack * 100
        index += 1
    if len(stacks) < 2 or button > cap:
        raise ValueError('invalid_table')
    # For a dead button use its preceding live seat solely to anchor the ring.
    anchor = button if button in stacks else max((i for i in stacks if i < button), default=max(stacks))
    ledger = _Ledger(stacks, anchor, sb*100, bb*100)
    lines = [f"Poker Hand #{h[1]}: Hold'em No Limit (${sb}/${bb}) - {h[8]}",
             f"Table '{table[1]}' {cap}-max Seat #{anchor} is the button"]
    lines.extend(f"Seat {i}: {names[i]} (${stacks[i]//100} in chips)" for i in stacks)
    board, refunds, awards, cards = [], [], Counter(), {}

    def seat_of(name):
        i = ids.get(name)
        if i not in stacks:
            raise ValueError('unknown_player')
        return i

    def reveal(name, pair):
        i = seat_of(name)
        known = pair.split()
        if not 1 <= len(known) <= 2 or any(not store.BOARD.fullmatch(c) for c in known):
            raise ValueError('invalid_cards')
        new, old = set(known), cards.get(i, set())
        if len(new) != len(known) or (old and not (new <= old or old <= new)):
            raise ValueError('card_conflict')
        cards[i] = old | new

    def action(m, post):
        name, verb, value, to, flag = m.groups()
        i = seat_of(name)
        kind = store.VERBS[verb]
        if post != (kind in ('sb', 'bb', 'ante')):
            raise ValueError('invalid_post')
        amount = _chips(value) if value else 0
        target = _chips(to) if to else 0
        if post:
            if to or value is None:
                raise ValueError('invalid_post')
            nominal = {'sb': sb, 'bb': bb, 'ante': ante}[kind] * 100
            if not nominal or amount*100 != min(nominal, stacks[i]-ledger.spent[i]):
                raise ValueError('invalid_post')
            if kind == 'ante':
                if i in ledger.antes or ledger.posts:
                    raise ValueError('invalid_ante')
                ledger.antes[i] = amount*100
            else:
                # The call price stays a full blind even if the blind's
                # entire stack was exhausted posting the ante.
                ledger.posts.append((kind, i, nominal))
            forced_allin = ledger.spent[i]+amount*100 == stacks[i]
            if flag and not forced_allin:
                raise ValueError('allin_mismatch')
            flag = ' and is all-in' if forced_allin else ''
            ledger._pay(i, amount*100, forced_allin, kind == 'ante')
        elif kind == 'fold' and i in ledger.allin and i in ledger.live and not ledger.street:
            # GG can explicitly fold a disconnected player after a forced
            # short ante or blind. Their chips still belong to the pot.
            if value or to or flag or i in ledger.acted_at:
                raise ValueError('unexpected_action')
            ledger.live.remove(i)
            ledger.folded[i] = 0
            ledger._close_if_done()
        else:
            if kind in ('call', 'raise', 'bet') and not value or kind == 'raise' and not to:
                raise ValueError('invalid_action')
            ledger.act(i, kind, value, to, flag)
        return (f'{name}: {verb}' + (f' ${amount}' if value else '') +
                (f' to ${target}' if to else '') + (flag or ''))

    for row in rows[index:hole]:
        m = MOVE.fullmatch(row)
        if not m:
            raise ValueError('invalid_post')
        lines.append(action(m, True))
    if ante and set(ledger.antes) != set(stacks):
        raise ValueError('invalid_ante')
    ledger.start(0)
    lines.append(rows[hole])
    ended = False
    refunded = False
    for row in rows[hole+1:summary]:
        if row == '*** SHOWDOWN ***' and not ended:
            if not refunded:
                ledger.close(len(lines))
            ended = True
        elif ended:
            award = AWARD.fullmatch(row)
            if not award or not _chips(award[2]):
                raise ValueError('invalid_award')
            awards[seat_of(award[1])] += _chips(award[2])*100
            row = f'{award[1]} collected ${_chips(award[2])} from pot'
        elif row.startswith('***'):
            stage = ledger.street+1
            m = BOARD[stage].fullmatch(row) if stage <= 3 else None
            if not m or (stage > 1 and m[1].split() != board):
                raise ValueError('invalid_street')
            board.extend(m[1].split() if stage == 1 else [m[2]])
            if len(board) != 2+stage or any(not store.BOARD.fullmatch(c) for c in board):
                raise ValueError('invalid_board')
            if not refunded:
                ledger.close(len(lines))
            ledger.start(stage)
            refunded = False
        elif (m := MOVE.fullmatch(row)):
            row = action(m, False)
        elif (m := RETURN.fullmatch(row)):
            if refunded:
                raise ValueError('refund_mismatch')
            ledger.close(len(lines))
            refunded = True
            refunds.append((seat_of(m[2]), _chips(m[1])*100, len(lines),
                            f'Uncalled bet (${_chips(m[1])}) returned to {m[2]}'))
            continue
        elif row.startswith('Dealt to '):
            name, _, pair = row[9:].partition(' [')
            seat_of(name)
            if pair:
                if not pair.endswith(']') or not store.PAIR.fullmatch('['+pair):
                    raise ValueError('invalid_cards')
                reveal(name, pair[:-1])
        elif (m := re.fullmatch(r'(.+?): shows \[([^]]+)\](?: \(.+\))?', row)):
            reveal(m[1], m[2])
        else:
            raise ValueError('invalid_action')
        lines.append(row)
    if not ended or (len(ledger.live) > 1 and len(board) != 5):
        raise ValueError('invalid_showdown')
    results = [row for row in rows[summary+1:] if not any(
        row.startswith(f'Seat {i}: {name} ') for i,name in names.items() if i not in stacks)]
    pot = _summary(results, names, ledger, awards, board, reveal)
    deck = board + [c for pair in cards.values() for c in pair]
    if len(set(deck)) != len(deck):
        raise ValueError('card_conflict')
    ledger.reconcile(refunds, awards, pot*100, 0, lines)
    lines.extend(['*** SUMMARY ***', f'Total pot ${pot} | Rake $0', *results[1:]])
    canonical = '\n'.join(lines)
    hand, people, seats = store.parse(canonical, SOURCE)
    if not hand[-1] or any(s[4] is None for s in seats) or sum(s[4] for s in seats) != 0:
        raise ValueError('pot_mismatch')
    # An automatic fold after posting the last chip is not a VPIP/PFR
    # opportunity. Preserve the fold on the tape for pot eligibility.
    forced_folds = ledger.allin.intersection(ledger.folded)
    if forced_folds:
        seats = [(*s[:7], None, None, s[9]) if s[1] in forced_folds else s for s in seats]
    moves = list(store._moves(canonical, {names[i]: i for i in stacks}))
    return (hand, people, seats, False), meta, moves


def _records(path, state, cancel, limit, *, preview=False):
    if limit is not None and (type(limit) is not int or limit <= 0):
        raise ValueError('手数上限需为正整数。')
    if path.is_file() and path.suffix.lower() not in ('.txt', '.zip'):
        raise ValueError('GG MTT · TXT / ZIP')
    state.update(selected=0, ignored=0)
    ordinal = examined = 0
    previous = None
    with closing(wpk_archive.iter_texts(path, cancel, state, preview=preview)) as stream:
        for member, text in stream:
            if previous != member:
                previous, ordinal = member, 0
            for raw in wpk_import.split(text):
                if cancel():
                    raise InterruptedError()
                ordinal += 1
                examined += 1
                if raw.startswith('Poker Hand #TM'):
                    state['selected'] += 1
                    yield member, ordinal, raw
                else:
                    state['ignored'] += 1
                if ((limit and state['selected'] >= limit) or
                        (preview and (examined >= 4096 or state['selected'] >= 250))):
                    state['truncated'] = True
                    return


def preview(path, limit, home):
    sample = dict(valid=0, errors=0)
    for _, _, raw in _records(path, sample, lambda: False, limit, preview=True):
        try:
            parse(raw)
        except ValueError:
            sample['errors'] += 1
        else:
            sample['valid'] += 1
    sample['mtt'] = sample['selected']
    size = path.stat().st_size if path.is_file() else sample['bytes']
    estimate = max(size*5, sample['bytes']*3)
    if limit:
        estimate = min(estimate, limit*10000)
    estimate += 128 << 20
    free = shutil.disk_usage(home).free
    return dict(sample=sample, sizeBytes=size, expandedBytes=sample['bytes'], estimatedBytes=estimate,
                freeBytes=free, enough=free >= estimate)


def _save(db, linked, batch, raw, parsed, meta, moves):
    import mtt_stats
    hand, _, seats, _ = parsed
    site = hand[0]
    previous = db.execute("""SELECT h.id, m.tournament, m.title, m.level, m.sb, m.bb, m.ante
        FROM main.hands h JOIN mtt_hands m ON m.hid=h.id
        WHERE h.source=? AND h.site_id=?""", (SOURCE, site)).fetchone()
    # The shared signature intentionally excludes tournament metadata.
    if previous and tuple(previous[1:]) != meta:
        db.execute('UPDATE main.hands SET active=0 WHERE id=?', (previous[0],))
        return 'conflicts'
    result = multi_store._guarded_save(db, linked, batch, raw, parsed, 'CHIPS', '', [])
    if result == 'added':
        hid = db.execute('SELECT id FROM main.hands WHERE source=? AND site_id=?',
                         (SOURCE, site)).fetchone()[0]
        db.execute('INSERT INTO mtt_hands VALUES(?,?,?,?,?,?,?)', (hid, *meta))
        mtt_stats.write(db, hid, hand, seats, moves)
    return result


def write(db, path, limit, progress, cancel):
    if not db.multi or not db.mtt:
        raise ValueError('Select a GG MTT library.')
    counts = Counter(dict(seen=0, added=0, duplicates=0, errors=0, conflicts=0, enriched=0))
    state = {}
    reasons = Counter()
    tick = 0

    def check():
        nonlocal tick
        if cancel():
            raise InterruptedError()
        if time.monotonic() >= tick:
            tick = time.monotonic() + .35
            progress(dict(counts, status='running', message=f"GG MTT · {state.get('files', 0)} TXT"))
        return False

    with db:
        batch = db.execute("INSERT INTO batches(filename,started,status) VALUES(?,?,'running')",
                           (path.name, store.now())).lastrowid
        linked = db.execute('SELECT 1 FROM alias_links LIMIT 1').fetchone() is not None
        for member, ordinal, raw in _records(path, state, check, limit):
            counts['seen'] += 1
            try:
                parsed, meta, moves = parse(raw)
            except ValueError as exc:
                category, reason = 'errors', str(exc)[:90]
            else:
                category = _save(db, linked, batch, raw, parsed, meta, moves)
                reason = 'conflict'
                if category == 'alias_conflict':
                    category, reason = 'errors', 'same_hand_alias_conflict'
            counts[category] += 1
            if category == 'enriched':
                counts['duplicates'] += 1
            if category in ('errors', 'conflicts'):
                reasons[reason] += 1
                site = re.match(r'Poker Hand #(TM[0-9]+):', raw)
                db.execute('INSERT INTO hand_issues VALUES(?,?,?,?,?,?,?)',
                           (batch, member, ordinal, SOURCE, site[1] if site else '', reason,
                            zlib.compress(raw.encode(), 1)))
        check()
        if not counts['seen']:
            raise ValueError('No GG MTT hands found. Extract RAR archives first.' if state['rar']
                             else 'No GG MTT hands found.')
        counts['ignored'] = state['ignored']
        msg = ' · '.join([f"Added {counts['added']}", f"Conflicts {counts['conflicts']}",
                          f"Skipped {counts['ignored']}", f"RAR {state['rar']}",
                          f"Unreadable {state['undecodable']}",
                          *(f'{k} {v}' for k,v in reasons.most_common(8))])
        db.execute("""UPDATE batches SET finished=?,status='done',seen=?,added=?,duplicates=?,
                      errors=?,conflicts=?,message=? WHERE id=?""",
                   (store.now(), counts['seen'], counts['added'], counts['duplicates'],
                    counts['errors'], counts['conflicts'], msg, batch))
        if counts['added'] or counts['enriched'] or counts['conflicts']:
            db.execute("INSERT OR REPLACE INTO sand_meta VALUES('multi_revision',?)", (str(batch),))
        check()
    result = dict(counts, status='done', message=msg, id=batch, buildReady=True)
    progress(result)
    return result
