"""River sizing, response branches and evidence pages in disposable GG libraries."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import os
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'out' / 'Euboulia'))
import identity_bridge
import lines
import store
import workspace


# The remaining decisions either check back or bet too small and get called.
CASES = {
    'UTG': (11, []),
    'HJ': (21, ['call', 'fold', 'fold', 'raise']),
    'CO': (31, ['call', 'fold', 'fold']),
    'BTN': (52, ['call', 'call', 'fold', 'fold', 'raise']),
}
HERO = dict(subject={'hero': True}, dealtMin=6, dealtMax=6)


def histories(dealt=True):
    """Withhold the Dealt line for tests that need the native packed action stream."""
    number = 0
    for position, (count, replies) in CASES.items():
        seats = ['BTN', 'SB', 'Defender', 'UTG', 'HJ', 'CO']
        seat = seats.index(position)
        seats[seat] = 'Hero'
        preflop = '\n'.join('Hero: raises $1.50 to $2.50' if name == 'Hero' else f'{name}: folds'
                            for name in seats[3:] + seats[:2])
        for i in range(count):
            number += 1
            # The importer also deduplicates the body independently of the hand ID.
            roster = '\n'.join(f'Seat {j}: {name} (${100 + number if j == 2 else 100} in chips)'
                               for j, name in enumerate(seats, 1))
            reply = replies[i] if i < len(replies) else ('small' if i % 3 == 0 else 'check')
            hero_wins = reply == 'fold' or (reply == 'call' and position == 'HJ') or (
                reply in ('small', 'check') and i % 2 == 0)
            winner = 'Hero' if hero_wins else 'Defender'
            hero, bb = ('As Ah', 'Ks Kh') if hero_wins else ('Ks Kh', 'As Ah')
            hole = f'Dealt to Hero [{hero}]\n' if dealt else ''
            river, pot = {
                'check': ('Hero: checks', 9),
                'small': ('Hero: bets $3\nDefender: calls $3', 15),
                'call': ('Hero: bets $6.50\nDefender: calls $6.50', 22),
                'fold': ('Hero: bets $6.50\nDefender: folds\nUncalled bet ($6.50) returned to Hero', 9),
                'raise': ('Hero: bets $6.50\nDefender: raises $13 to $19.50\nHero: folds\n'
                          'Uncalled bet ($13) returned to Defender', 22),
            }[reply]
            award = f'${pot - 0.50:.2f}'
            summary = f'Seat {seat + 1 if hero_wins else 3}: {winner} collected ({award})'
            if reply not in ('fold', 'raise'):
                river += f'\n*** SHOWDOWN ***\nHero: shows [{hero}]\nDefender: shows [{bb}]'
                won = f'won ({award})'
                summary = (f'Seat {seat + 1}: Hero showed [{hero}] and {won if hero_wins else "lost"}\n'
                           f'Seat 3: Defender (big blind) showed [{bb}] and {"lost" if hero_wins else won}')
            yield f"""Poker Hand #QA{81000000 + number}: Hold'em No Limit ($0.50/$1.00) - 2025/01/02 04:{number // 60:02}:{number % 60:02}
Table 'River QA' 6-max Seat #1 is the button
{roster}
SB: posts small blind $0.50
Defender: posts big blind $1
*** HOLE CARDS ***
{hole}{preflop}
Defender: calls $1.50
*** FLOP *** [2d 5c 8s]
Defender: checks
Hero: bets $1.75
Defender: calls $1.75
*** TURN *** [2d 5c 8s] [9c]
Defender: checks
Hero: checks
*** RIVER *** [2d 5c 8s 9c] [Jd]
Defender: checks
{river}
{winner} collected {award} from pot
*** SUMMARY ***
Total pot ${pot} | Rake $0.50 | Jackpot $0 | Bingo $0 | Fortune $0 | Tax $0
Board [2d 5c 8s 9c Jd]
{summary}

"""


def query(response='call', **overrides):
    steps = [
        dict(street='flop', actor='caller', action='check'),
        dict(street='flop', actor='opener', action='bet', potPct=[25, 40]),
        dict(street='flop', actor='caller', action='call'),
        dict(street='turn', actor='caller', action='check'),
        dict(street='turn', actor='opener', action='check'),
        dict(street='river', actor='caller', action='check'),
        dict(street='river', actor='opener', action='bet', potPct=[61, 80]),
    ]
    if response:
        steps.append(dict(street='river', actor='caller', action=response))
    q = dict(openers=list(CASES), callers=['BB'], steps=steps, targetStep=7,
             groupBy=['position'], requireEnd=False)
    return dict(q, **overrides)


def long_table():
    # Reuse three distinct histories, inserting three seats between UTG and HJ.
    from itertools import islice
    for i, text in enumerate(islice(histories(), 11, 14)):
        before, after = text.replace('6-max', '9-max').split('Seat 5: Hero ', 1)
        _, play = after.split('*** FLOP ***')
        rest = ['One', 'Two', 'Three', 'HJ', 'CO']
        rest[i] = 'Hero'
        seats = ''.join(f'Seat {5+j}: {name} ($100 in chips)\n' for j, name in enumerate(rest))
        actions = ''.join(f'{name}: folds\n' if name != 'Hero' else 'Hero: raises $1.50 to $2.50\n' for name in rest)
        yield (before + seats + 'SB: posts small blind $0.50\nDefender: posts big blind $1\n'
               '*** HOLE CARDS ***\nDealt to Hero [As Ah]\nUTG: folds\n' + actions +
               'BTN: folds\nSB: folds\nDefender: calls $1.50\n*** FLOP ***' +
               play.replace('Seat 5: Hero', f'Seat {5+i}: Hero'))


def import_fixture(w, folder, dealt=True, nine=False):
    path = folder / 'river.txt'
    with path.open('w', encoding='utf8') as f:
        f.writelines(long_table() if nine else histories(dealt))
    w.call('import', dict(source='GG', path=str(path)))
    end = time.monotonic() + 120
    while w.job()['state'] == 'running':
        assert time.monotonic() < end, w.job()
        time.sleep(.05)
    job = w.job()
    assert job['state'] == 'done' and job['added'] == (3 if nine else 115) and job['buildReady'], job
    assert not job['errors'] and not job['unbalanced'], job


# Expected hand numbers and action profits, in BB. A called winner receives
# 21.50 less the 6.50 bet, a fold returns the bet, a losing bet costs 6.50.
PROFITS = {
    'call': {12: 15, 33: -6.5, 64: -6.5, 65: -6.5},
    'fold': dict.fromkeys([13, 14, 34, 35, 66, 67], 8.5),
    'raise': {15: -6.5, 68: -6.5},
}
TARGET = {n: ap for rows in PROFITS.values() for n, ap in rows.items()}


def check_evidence(result, expected):
    assert result['total'] == len(result['evidence']) == len(expected), result
    assert all(r['status'] == 'hit' and r['paid'] == 6.50 for r in result['evidence'])
    got = {r['site_id']: r['profit'] for r in result['evidence']}
    assert got == {f'QA{81000000 + n}': ap for n, ap in expected.items()}, got


def check_hits(result, branch, expected, opps=115):
    overall = result[branch]['overall']
    count, profit = len(expected), sum(expected.values())
    assert (overall['hits'], overall['opps'], overall['known']) == (count, opps, count), overall
    assert overall['stat'] == count / opps, overall
    # 2.50 preflop + 1.75 flop were invested before the target.
    assert overall['profit'] == profit and overall['net'] == profit - 4.25 * count, overall
    check_evidence(result, expected)


def check_branches(run, hero):
    base = run(query(branch='target', status='hit'))
    check_hits(base, 'target', TARGET)
    target = base['target']
    assert target['overall']['visible'] == (115 if hero else 0)
    positions = {
        'target': {'UTG': (0, 11), 'HJ': (4, 21), 'CO': (3, 31), 'BTN': (5, 52)},
        'fullLine': {'UTG': (0, 11), 'HJ': (1, 21), 'CO': (1, 31), 'BTN': (2, 52)},
    }
    for branch, expected in positions.items():
        by_pos = {b['key']['position']: (b['data']['hits'], b['data']['opps'])
                  for b in base[branch]['buckets']}
        assert by_pos == expected, by_pos

    for response in ('call', 'fold', 'raise', None):
        for end in (False, True):
            result = run(query(response, requireEnd=end, branch='fullLine', status='hit'))
            assert result['target'] == target, (response, end, result['target'])
            # Every sized bet has a response. Every raise is followed by a fold.
            expected = {} if end and response in (None, 'raise') else PROFITS.get(response, TARGET)
            check_hits(result, 'fullLine', expected)

    btn = run(query(openers=['BTN'], branch='fullLine', status='hit'))
    assert btn['target']['overall']['hits'] == 5
    check_hits(btn, 'fullLine', {64: -6.5, 65: -6.5}, 52)
    # Changing the target to BB changes the eligible actor and denominator.
    bb = run(query(targetStep=8, status='hit'))
    assert bb['target'] == bb['fullLine']
    assert (bb['total'], bb['target']['overall']['opps']) == ((0, 0) if hero else (4, 12))
    if not hero:
        assert all(r['position'] == 'BB' and r['action'] == 'call' for r in bb['evidence'])
        assert bb['target']['overall']['profit'] == 38.5


def check_hero(w):
    def run(request, scope=HERO):
        return w.call('lines', dict(scope=scope, request=request))

    check_branches(run, True)
    assert run(query(), dict(HERO, dealtMin=5, dealtMax=5))['total'] == 0
    # Click the same position on either branch, then drill into a two-way cell.
    run(query())
    for branch, expected in [('target', {64: -6.5, 65: -6.5, 66: 8.5, 67: 8.5, 68: -6.5}),
                             ('fullLine', {64: -6.5, 65: -6.5})]:
        selected = run(query(branch=branch, status='hit', bucket={'position': 'BTN'}))
        assert selected['reused']
        check_evidence(selected, expected)
    q = query(groupBy=['position', 'next_action'])
    first = run(q)
    assert not first['reused']
    for branch, hits in [('target', TARGET), ('fullLine', PROFITS['call'])]:
        pages = [run(dict(q, branch=branch, page=i)) for i in (1, 2, 3)]
        assert all(p['reused'] and p['fingerprint'] == first['fingerprint'] for p in pages)
        assert [len(p['evidence']) for p in pages] == [40, 40, 35]
        rows = [r for p in pages for r in p['evidence']]
        assert len({r['site_id'] for r in rows}) == 115
        assert all(r['profit'] is None for r in rows if r['status'] == 'miss')
        assert sum(r['status'] == 'hit' for r in rows) == len(hits)
    key = dict(position='BTN', next_action='river.fold')
    cell = dict(q, bucket=key, status='hit')
    folds = run(cell)
    assert folds['reused']
    check_evidence(folds, {66: 8.5, 67: 8.5})
    assert run(dict(cell, branch='fullLine'))['total'] == 0
    misses = run(dict(cell, branch='fullLine', status='miss'))
    assert misses['total'] == 2 and all(r['profit'] is None for r in misses['evidence'])
    for row in folds['evidence']:
        hand = w.call('hand', dict(scope=HERO, id=row['id'], pid=row['pid']))
        bet, reply = hand['actions'][row['decision'] - 1:row['decision'] + 1]
        assert (bet['name'], bet['action'], bet['amount']) == ('Hero', 'bet', 6.5)
        assert (reply['name'], reply['action']) == ('Defender', 'fold')


def check_native(w):
    with closing(store.connect(w.path(w.current))) as db:
        db.projection_folder = w.index
        identity_bridge.bind_views(db)
        scope = identity_bridge.scope_for(db, dict(dealtMin=6, dealtMax=6))

        def run(request):
            result = lines.run(db, scope, request)
            assert db.last_reader == 'line-reduce' and db.last_candidates > db.last_replay, request
            return result

        check_branches(run, False)


def check_positions(folder):
    w = workspace.Workspace(folder / 'local')
    try:
        import_fixture(w, folder, nine=True)
        for pos in ['UTG+1', 'UTG+2', 'LJ']:
            scope = dict(subject={'hero': True}, positions=[pos])
            stats = w.call('basic-stats', dict(scope=scope))['stats']
            assert tuple(stats['vpip.' + pos]) == (1, 1)
            for by_role in (True, False):
                q = query(None, openers=[pos])
                if not by_role:
                    del q['openers'], q['callers']
                    for step in q['steps']:
                        step['actor'] = pos if step['actor'] == 'opener' else 'BB'
                result = w.call('lines', dict(scope=scope, request=q))
                assert result['target']['overall']['hits'] == 1, (pos, by_role)
        print('Nine-seat filters, role and explicit positions OK')
    finally:
        w.stop()


def run(folder):
    check_positions(folder / 'nine')
    for hero, test in [(True, check_hero), (False, check_native)]:
        root = folder / ('hero' if hero else 'native')
        w = workspace.Workspace(root / 'local')
        try:
            import_fixture(w, root, dealt=hero)
            with patch.dict(os.environ, EUBOULIA_FAST_VIEW='1', EUBOULIA_STRICT_VIEW='1',
                            EUBOULIA_LINES_REDUCE='0' if hero else '1', EUBOULIA_LINES_REDUCE_AT='1'):
                test(w)
            print(test.__name__, 'OK, 12/115 bets, 4 calls, 6 folds, 2 raises')
        finally:
            w.stop()


if __name__ == '__main__':
    with TemporaryDirectory() as tmp:
        run(Path(tmp))
