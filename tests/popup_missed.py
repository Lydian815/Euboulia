"""Six-handed Popup regression. Exercise real imports, position filters and missed CBets."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'out' / 'Euboulia'))
import workspace


SEATS = ['BTN', 'SB', 'BB', 'UTG', 'HJ', 'CO']
STREETS = ['*** FLOP *** [2d 5c 8s]', '*** TURN *** [2d 5c 8s] [9c]',
           '*** RIVER *** [2d 5c 8s 9c] [Jd]']
# Each word describes one street, OOP first. All bets and raises get called.
PLAYS = {
    'XX': (0, ['checks', 'checks']),
    'XB': (3, ['checks', 'bets $3', 'calls $3']),
    'B': (3, ['bets $3', 'calls $3']),
    'BR': (6, ['bets $3', 'raises $3 to $6', 'calls $3']),
}


def cases():
    # UTG opens, calls a blind 3-bet, then acts IP. Only an uninterrupted
    # CBet sequence gives the aggressor another CBet opportunity next street.
    lines = (['XB XX XX'] * 14 + ['XX XX XX'] * 16 +
             ['B XB XX', 'B XB XX', 'B XX XX', 'B B XB', 'B B XX',
              'BR XX XX', 'B BR XX', 'B B B'])
    for i, line in enumerate(lines):
        yield ('SB' if i % 2 else 'BB'), True, line
    # UTG calls BTN's 3-bet OOP. Leading into the aggressor is a donk.
    for line in ['B XX XX', 'XB B XX', 'XB XB B', 'XX B XX']:
        yield 'BTN', True, line
    # Hero is now BTN, calling UTG's open in a single-raised pot.
    for line in ['XB XX XX', 'XX XB XX', 'B XB XX', 'B B XB', 'B B XX',
                 'B BR XX', 'BR XX XX']:
        yield 'BTN', False, line


def histories():
    for n, (other, three_bet, line) in enumerate(cases(), 1):
        hero = 'UTG' if three_bet else 'BTN'
        names = {p: 'Hero' if p == hero else p for p in SEATS}
        roster = '\n'.join(f'Seat {j}: {names[p]} ($100 in chips)' for j, p in enumerate(SEATS, 1))
        # SB makes a legal minimum 3-bet over 2.50. BB and BTN make it 8.
        paid = (4 if other == 'SB' else 8) if three_bet else 2.5
        pre = ['raises $1.50 to $2.50', 'folds', 'folds', 'folds', 'folds', 'folds']
        order = SEATS[3:] + SEATS[:3]
        pre[order.index(other)] = f'raises ${paid - 2.5:.2f} to ${paid}' if three_bet else 'calls $2.50'
        actions = [f'{names[p]}: {a}' for p, a in zip(order, pre)]
        if three_bet:
            actions.append(f'Hero: calls ${paid - 2.5:.2f}')
        actors = ['UTG', other] if other == 'BTN' else [other, 'UTG']
        for street, token in zip(STREETS, line.split(), strict=True):
            actions.append(street)
            cost, moves = PLAYS[token]
            paid += cost
            actions.extend(f'{names[actors[j % 2]]}: {move}' for j, move in enumerate(moves))
        play = '\n'.join(actions)
        pot = 2 * paid + {'SB': 1, 'BB': .5, 'BTN': 1.5}[other]
        rival = other if three_bet else 'UTG'
        yield f"""Poker Hand #QA{82000000 + n}: Hold'em No Limit ($0.50/$1.00) - 2025/01/02 04:05:{n:02}
Table 'Popup {n}' 6-max Seat #1 is the button
{roster}
SB: posts small blind $0.50
BB: posts big blind $1
*** HOLE CARDS ***
Dealt to Hero [As Ah]
{play}
*** SHOWDOWN ***
Hero: shows [As Ah]
{rival}: shows [Ks Kh]
Hero collected ${pot - .5:.2f} from pot
*** SUMMARY ***
Total pot ${pot:.2f} | Rake $0.50 | Jackpot $0 | Bingo $0 | Fortune $0 | Tax $0
Board [2d 5c 8s 9c Jd]
Seat {SEATS.index(hero) + 1}: Hero showed [As Ah] and won (${pot - .5:.2f})
Seat {SEATS.index(rival) + 1}: {rival} showed [Ks Kh] and lost

"""


def check(w):
    def read(**scope):
        report = w.call('basic-stats', dict(scope=scope))
        assert not report['skipped'], report
        return report['stats']

    def streets(stats, key):
        return [tuple(stats[key + '.' + s]) for s in ('flop', 'turn', 'river')]

    all_players = read(positions=[])
    utg = read(positions=['UTG'])
    for p in SEATS:
        assert all_players['vpip.' + p][1] == 49
        assert utg['vpip.' + p][1] == (49 if p == 'UTG' else 0)
    hero = read(subject={'hero': True})
    early = read(subject={'hero': True}, positions=['UTG'])
    button = read(subject={'hero': True}, positions=['BTN'])
    assert tuple(hero['pfr']) == (42, 49)
    assert tuple(early['pfr']) == (42, 42) and tuple(early['pfr.BTN']) == (0, 0)
    assert tuple(button['pfr']) == (0, 7) and tuple(button['pfr.UTG']) == (0, 0)
    assert read(subject={'hero': True}, positions=['UTG', 'BTN']) == hero
    assert streets(early, '3bp.donk') == [(1, 4), (1, 2), (1, 1)]
    blinds = read(positions=['SB', 'BB'])
    assert streets(blinds, '3bp.cbet') == [(8, 38), (4, 7), (1, 3)]
    assert streets(utg, 'srp.cbet') == [(5, 7), (3, 4), (0, 2)]
    assert streets(blinds, 'any.probe') == [(0, 0)] * 3
    # A missed CBet and a decision for the IP caller are two sides of one event.
    missed = streets(early, '3bp.probe')
    assert missed == [(14, 30), (2, 3), (1, 2)], missed
    assert streets(utg, 'any.probe') == missed
    assert streets(early, 'srp.probe') == [(0, 0)] * 3
    assert streets(button, 'srp.probe') == [(1, 2), (1, 1), (1, 2)]
    assert streets(hero, 'any.probe') == [(15, 32), (3, 4), (2, 4)]
    assert streets(all_players, 'any.probe') == streets(hero, 'any.probe')
    assert tuple(hero['any.probe.all']) == (20, 40)


def run(folder):
    w = workspace.Workspace(folder / 'local')
    try:
        path = folder / 'popup.txt'
        with path.open('w', encoding='utf8') as f:
            f.writelines(histories())
        w.call('import', dict(source='GG', path=str(path)))
        end = time.monotonic() + 120
        while w.job()['state'] == 'running':
            assert time.monotonic() < end, w.job()
            time.sleep(.05)
        job = w.job()
        assert job['state'] == 'done' and job['added'] == 49 and job['buildReady'], job
        assert not job['errors'] and not job['unbalanced'], job
        check(w)
        print('Popup position filters and Bet vs Miss on all streets OK')
    finally:
        w.stop()


if __name__ == '__main__':
    with TemporaryDirectory() as tmp:
        run(Path(tmp))
