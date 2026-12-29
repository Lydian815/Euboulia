"""Reconcile independently recorded views of a single PKNG cash hand.

A recording is evidence, not another hand. Never guess a wager, combine two
partial seat lists, or treat a retrospective reveal as a decision-time deal.
The caller owns the import/repair transaction and historical batch accounting.
"""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime
import hashlib
import sqlite3

import multi_keys
import store
import wpk_import
import wpk_parser


class _View:
    """Compare seats clockwise from the button, independent of seat numbers."""
    def __init__(self, original, parsed, repairs):
        hand, _, seats, _ = parsed
        if hand[5] != 'WPK' or not hand[-1]:
            raise ValueError('unsettled_view')
        self.original = original
        self.text = store.unpack(hand[4])
        self.repairs = tuple(repairs)
        self.signature, self.cards = multi_keys.signature(parsed, 'CNY', 'UTC')
        self.ts = datetime.fromisoformat(hand[1])
        table, self.ring = multi_keys._ring(self.text)
        if not multi_keys._wide(table, self.ring):
            raise ValueError('unsupported_roster')
        self.names = [r[1] for r in self.ring]
        self.root = table[:10]
        self.board = hand[3]
        self.absent = {i for i, r in enumerate(self.ring) if r[3]}
        self.players = {s[0] for s in seats}
        self.moves = list(store._moves(self.text, {n:i for i,n in enumerate(self.names)}))
        net = {s[1]:round(s[4]*100) for s in seats}
        self.ledger = (hand[0], self.root, hand[2], self.board, hand[7], hand[8], hand[10],
                       [(name, stack, net.get(i, 0)) for i,name,stack,_ in self.ring])

    @classmethod
    def incoming(cls, blob):
        flags = []
        parsed = wpk_parser.parse(store.unpack(blob), repairs=flags)
        return cls(blob, parsed, flags)

    @classmethod
    def stored(cls, db, row):
        if row['active'] or not row['balanced'] or row['currency'] != 'CNY' or row['zone'] != 'UTC':
            raise ValueError('unavailable_view')
        parsed = (*store.parse(store.unpack(row['raw']), 'WPK'), False)
        view = cls(row['original'], parsed, filter(None, (row['repairs'] or '').split(',')))
        hand = parsed[0]
        if (view.signature != row['signature'] or any(row[key] != hand[i] for i,key in
                ((0,'site_id'), (1,'ts'), (2,'bb'), (3,'board'), (6,'table_name'),
                 (7,'pot'), (8,'rake'), (10,'fees')))):
            raise ValueError('stored_view_mismatch')
        # Other viewpoints can supply cards without a "Dealt to" line.
        names = {i:n for n,i in store.dealt_names(view.text).items()}
        amounts = {s[1]:(s[0],s[4]) for s in parsed[2]}
        rows = db.execute('SELECT seat,pid,net,cards FROM seats WHERE hid=?',(row['id'],)).fetchall()
        if amounts != {i:(pid,net) for i,pid,net,_ in rows}:
            raise ValueError('stored_seats_mismatch')
        extra = {names[i]:sorted(cards.split()) for i,_,_,cards in rows if cards}
        if not wpk_import._compatible(view.cards, extra):
            raise ValueError('stored_card_conflict')
        view.cards.update(extra)
        return view


def _free_folds(partial, full):
    if not full.absent < partial.absent:
        return False
    extra = partial.absent - full.absent
    return (all([m for m in full.moves if m[1] == i] == [('preflop',i,'fold',0,0,False)]
                for i in extra) and
            [m for m in full.moves if m[1] not in extra] == partial.moves)


def _explicit_lead(partial, full):
    # A recorder that omitted the initial bet can print a raise-to as a bet.
    # Only replace the parser's inferred check, never an actual printed check.
    if full.repairs or partial.absent or len(partial.moves) != len(full.moves):
        return False
    diff = [j for j,(x,y) in enumerate(zip(partial.moves,full.moves)) if x != y]
    if len(diff) != 3 or diff[2] != diff[0] + 2:
        return False
    j = diff[0]
    x, bet, end = partial.moves[j:j+3]
    lead, raised, reply = full.moves[j:j+3]
    if partial.repairs != (f'{x[0]}_check:{partial.ring[x[1]][0]}',):
        return False
    if x[0] == 'preflop' or x[1] == bet[1] or x[1] != end[1]:
        return False
    if (x[2],bet[2],lead[2],raised[2]) != ('check','bet','bet','raise'):
        return False
    if not (end[2] == 'raise' or end[2] == 'call' and end[5]):
        return False
    return (x[:2] == lead[:2] and bet[:2] == raised[:2] and end[:3] == reply[:3]
            and bet[3:] == raised[3:] and end[4:] == reply[4:] and lead[3] > 0
            and end[3] == reply[3] + lead[3])


def _prove(views):
    if any(v.ledger != views[0].ledger for v in views[1:]):
        return
    times = [v.ts for v in views]
    if (max(times) - min(times)).total_seconds() > multi_keys.MAX_SKEW_SECONDS:
        return
    cards = {}
    for v in views:
        if not wpk_import._compatible(cards, v.cards):
            return
        cards.update(v.cards)
    if set(views[0].board.split()).intersection(c for pair in cards.values() for c in pair):
        return
    for best in sorted(views, key=lambda v:(len(v.absent), bool(v.repairs))):
        if not all(best.absent <= v.absent for v in views):
            continue
        different = [v for v in views if v.signature != best.signature]
        if (different and not all(_free_folds(v,best) for v in different)
                and not all(_explicit_lead(v,best) for v in different)):
            continue
        # Even a missing CO normalised by the signature needs a printed fold.
        extra = set.union(*(v.absent for v in views)) - best.absent
        if extra:
            pre = store.unpack(best.original).partition('*** HOLE CARDS ***')[2].split('***',1)[0]
            written = {line.strip() for line in pre.splitlines()}
            if any(best.names[i]+': folds' not in written for i in extra):
                continue
        if cards.keys() <= store.dealt_names(best.text).keys():
            return best, cards


def _plan(db, site, reports, linked, check):
    incoming = []
    seen = set()
    for rid,_ in reports:
        if check():
            raise InterruptedError()
        blob = db.execute('SELECT raw FROM hand_issues WHERE rowid=?',(rid,)).fetchone()[0]
        if blob not in seen:
            incoming.append(_View.incoming(blob))
            seen.add(blob)
    # A disjoint eight-seat roster at a different table root can legitimately
    # use the same number. Leave that table untouched, even if it is active.
    matches = []
    for row in db.execute("SELECT * FROM hands WHERE source='WPK' AND site_id=?", (site,)):
        table, ring = multi_keys._ring(store.unpack(row['raw']))
        if multi_keys._wide(table,ring) and all(
                table[:10] != v.root and set(v.names).isdisjoint(r[1] for r in ring)
                for v in incoming):
            continue
        matches.append(row)
    if len(matches) != 1:
        return
    row = matches[0]
    views = [_View.stored(db, row), *incoming]
    proof = _prove(views)
    if not proof:
        return
    best, cards = proof
    if linked:
        aliases = [r[0] for pid in best.players for r in db.execute(
            'SELECT alias FROM alias_links WHERE pid=?',(pid,))]
        if len(aliases) != len(set(aliases)):
            return
    return row['id'], views, best, cards


def _rebuild(db, scratch, hid, views, best, cards):
    import multi_store
    text = best.text
    for v in views:
        text = multi_store.merge_deals(text, v.text)
    hand, players, seats = store.parse(text, 'WPK')
    names = {i:n for n,i in store.dealt_names(text).items()}
    seats = [(*s[:3], s[3] or ' '.join(cards.get(names[s[1]], ())) or None, *s[4:]) for s in seats]
    if not hand[-1] or {names[s[1]]:sorted(s[3].split()) for s in seats if s[3]} != cards:
        raise ValueError('reconstructed_view_mismatch')
    # Build from the production writer, then transfer only the verified hand
    # and its derived rows. The published id, batch, bookmarks and stars stay.
    scratch.execute('SAVEPOINT stage_view')
    try:
        result = multi_store.save(scratch, 1, store.unpack(best.original),
                                  (hand,players,seats,False), 'CNY','UTC', best.repairs)
        row = scratch.execute('SELECT * FROM hands').fetchone()
        if result != 'added' or not row['balanced'] or row['signature'] != best.signature:
            raise ValueError('reconstructed_view_mismatch')
        db.execute('''UPDATE hands SET active=1, raw=?, original=?, repairs=?, table_name=?,
                      ts=?, signature=?, body_hash=?, hud=? WHERE id=?''',
                   (row['raw'], best.original, row['repairs'], row['table_name'], row['ts'],
                    row['signature'], row['body_hash'], row['hud'], hid))
        db.executemany('INSERT OR IGNORE INTO players VALUES(?,?,?,?)', players)
        for table in ('seats','hand_facts','multi_quick','card_index'):
            rows = scratch.execute('SELECT * FROM '+table).fetchall()
            if not rows or rows[0].keys()[0] != 'hid':
                raise ValueError('empty_view_index')
            db.execute('DELETE FROM '+table+' WHERE hid=?',(hid,))
            sql = 'INSERT INTO '+table+' VALUES('+','.join('?' for _ in rows[0])+')'
            db.executemany(sql, ((hid,*r[1:]) for r in rows))
    finally:
        scratch.execute('ROLLBACK TO stage_view')
        scratch.execute('RELEASE stage_view')
    for v in views:
        if v.original != best.original and not multi_keys.archived(db,hid,store.unpack(v.original)):
            db.execute('INSERT INTO perspectives VALUES(?,?,?)',
                       (hid,hashlib.sha256(v.original).digest(),v.original))
    return best is not views[0] or text != views[0].text or cards != views[0].cards


def fix_conflicts(db, batch, linked, counts, reasons, check):
    """Run on the caller's unbound writer inside its transaction.

    Update current-batch counters in place. Return resolved issue counts keyed
    by original batch id for the caller to reconcile historical batch totals.
    A standalone repair passes batch=None. Uncorroborated hands stay inactive.
    """
    import multi_store
    fixed = Counter()
    groups = defaultdict(list)
    for rid, old, site in db.execute("""SELECT i.rowid,i.batch_id,i.site FROM hand_issues i
            JOIN batches b ON b.id=i.batch_id WHERE i.source='PKNG' AND i.reason='conflict'
            AND (b.status='done' OR (b.id=? AND b.status='running')) ORDER BY i.rowid""",(batch,)):
        groups[site].append((rid,old))
        if rid%256 == 0 and check():
            raise InterruptedError()
    if not groups:
        return fixed
    if not db.in_transaction:
        raise RuntimeError('PKNG reconciliation requires a writer transaction')
    with closing(store.connect(':memory:')) as scratch:
        multi_store.initialize(scratch)
        scratch.execute("INSERT INTO batches(id,filename,status) VALUES(1,'verified','done')")
        for site, reports in groups.items():
            if check():
                raise InterruptedError()
            try:
                plan = _plan(db, site, reports, linked, check)
            except (ValueError, KeyError, IndexError):
                continue
            if not plan:
                continue
            db.execute('SAVEPOINT resolve_pkng')
            try:
                enriched = _rebuild(db, scratch, *plan)
                if check():
                    raise InterruptedError()
                db.executemany("DELETE FROM hand_issues WHERE rowid=? AND batch_id=? AND reason='conflict'",
                               reports)
            except BaseException as exc:
                db.execute('ROLLBACK TO resolve_pkng')
                if isinstance(exc, ValueError) or (isinstance(exc, sqlite3.IntegrityError)
                        and 'same-hand-alias-conflict' in str(exc)):
                    continue
                raise
            finally:
                db.execute('RELEASE resolve_pkng')
            fixed.update(old for _,old in reports)
            counts['resolvedHands'] += 1
            counts['matched'] += len(reports)
            counts['enriched'] += int(enriched)
    n = fixed[batch]
    if n:
        counts['conflicts'] -= n
        counts['duplicates'] += n
        reasons['conflict'] -= n
        if not reasons['conflict']:
            del reasons['conflict']
    return fixed
