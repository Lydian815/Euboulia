"""Manual-line sizing regression. Add --native <build dir> for packed/native parity."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import ctypes
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
NATIVE = '--native' in sys.argv
APP = Path(sys.argv[sys.argv.index('--native') + 1]) if NATIVE else ROOT / 'app'
sys.path.insert(0, str(APP.resolve()))
import block_import
import line_sizes
import lines
import store


SAMPLE = """Poker Hand #QA000001: Hold'em No Limit ($0.50/$1.00) - 2025/01/02 04:05:06
Table 'Testing' 2-max Seat #1 is the button
Seat 1: Hero ($45 in chips)
Seat 2: B ($45 in chips)
Hero: posts small blind $0.50
B: posts big blind $1
*** HOLE CARDS ***
Dealt to Hero [As Ad]
Hero: raises $1.50 to $2.50
B: calls $1.50
*** FLOP *** [3s 4d 8h]
B: checks
Hero: bets $1.25
B: raises $2.50 to $3.75
Hero: raises $3.75 to $7.50
B: calls $3.75
*** TURN *** [3s 4d 8h] [5s]
B: bets $12.50
Hero: calls $12.50
*** RIVER *** [3s 4d 8h 5s] [6c]
B: bets $22.50 and is all-in
Hero: calls $22.50 and is all-in
*** SHOWDOWN ***
B: shows [7d 7h] (a straight, Eight high)
Hero: shows [As Ad] (a pair of Aces)
B collected $89.50 from pot
*** SUMMARY ***
Total pot $90 | Rake $0.50 | Jackpot $0 | Bingo $0 | Fortune $0 | Tax $0
Board [3s 4d 8h 5s 6c]
Seat 1: Hero (button) showed [As Ad] and lost
Seat 2: B (big blind) showed [7d 7h] and won ($89.50)
"""
EVENTS = store.actions(SAMPLE)
SEATS = {i: dict(position=pos, pid=str(i), stack=45, net=None, showdown=True)
         for i, pos in ((1, 'BTN'), (2, 'BB'))}


def query(target=4, **changes):
    steps = [dict(street=e['street'], actor='opener' if e['seat']==1 else 'caller',
                  action=e['action']) for e in EVENTS[4:]]
    steps[0].update(spr=[8.5, 8.5])
    steps[1].update(potPct=[[75, 100], [24.95, 25.5]], allIn=False)
    steps[2].update(raiseX=[[1.01, 2.7], [3, 3]], raiseBB=[3.75, 3.75],
                    potPct=[60, 60], spr=[3.875, 3.875], allIn=False)
    # Already invested $1.25 on the flop. Raise to $7.50, adding only $6.25.
    steps[3].update(raiseX=[2, 2], raiseBB=[7.5, 7.5], potPct=[75, 75],
                    spr=[28/13, 28/13], allIn=False)
    steps[4].update(spr=[1.75, 1.75], allIn=False)
    steps[5].update(potPct=[62.5, 62.5], sizeDelta=[[-15, -14], [-12.5, -12.5]])
    steps[7].update(potPct=[50, 50], sizeDelta=[-12.5, -12.5], spr=[0, 0], allIn=True)
    steps[8].update(spr=[0, 0], allIn=True)
    for key, fields in changes.items():
        steps[int(key[1:])-1].update(fields)
    return dict(steps=steps, openers=['BTN'], callers=['BB'], targetStep=target)


def cases():
    yield query(), ('hit','hit')
    yield query(3), ('hit','hit')
    yield query(6), ('hit','hit')
    yield query(9), ('hit','hit')
    yield query(s4=dict(potPct=[[1, 74.99], [75.01, 99]])), ('miss','miss')
    yield query(s4=dict(raiseX=[3, 3])), ('miss','miss')
    yield query(s4=dict(raiseBB=[6.25, 6.25])), ('miss','miss')
    yield query(s4=dict(spr=[2.16, 2.2])), ('miss','miss')
    yield query(s4=dict(allIn=True)), ('miss','miss')
    yield query(s2=dict(potPct=[[0, 24.99], [25.01, 100]])), None
    yield query(s3=dict(raiseX=[2.1, 2.9])), None
    yield query(s6=dict(sizeDelta=[2.5, 2.5])), ('hit','miss')
    yield query(8, s8=dict(allIn=False)), ('miss','miss')
    yield query(s9=dict(allIn=False)), ('hit','miss')
    yield query(s2=dict(potPct=[[i, i] for i in range(60)])), ('hit','hit')
    yield query(2, s2=dict(sizeDelta=[-141.67, -141.66])), ('hit','hit')


def check_reference():
    for q, expected in cases():
        lines.validate(q)
        decision = lines.evaluate(q, {}, SEATS, EVENTS, 100)
        assert (decision[1:] if decision else decision) == expected, (q, decision)
    for step, change in [
            ('s1', dict(raiseX=[1, 2])), ('s1', dict(allIn=False)),
            ('s1', dict(potPct=[1, 2])), ('s1', dict(sizeDelta=[0, 1])),
            ('s2', dict(raiseBB=[0, 5])), ('s2', dict(allIn=1)),
            ('s3', dict(raiseX=[2, 1])), ('s3', dict(raiseBB=[-1, 2])),
            ('s3', dict(spr=[])), ('s3', dict(spr=[True, 1])),
            ('s3', dict(spr=[[0, 1], []])), ('s3', dict(spr=[0, [1, 2]])),
            ('s3', dict(spr=[float('nan'), 1])), ('s3', dict(spr=[0, float('inf')]))]:
        try:
            lines.validate(query(**{step: change}))
        except ValueError:
            continue
        raise AssertionError((step, change))
    # The small blind's raise-to includes the forced post. The increment does not.
    opening = dict(street='preflop', actor='BTN', action='raise', raiseX=[2.5,2.5],
                   raiseBB=[2.5,2.5], potPct=[166.66,166.67], spr=[42.5/3.5,42.5/3.5])
    q = dict(steps=[opening], targetStep=1)
    lines.validate(q)
    assert lines.evaluate(q, {}, SEATS, EVENTS, 100)[1:] == ('hit','hit')
    # A checked-through turn leaves a known miss, even if the flop had a bet.
    checked = store.actions(SAMPLE.replace('B: bets $12.50', 'B: checks')
                                  .replace('Hero: calls $12.50', 'Hero: checks'))
    q = dict(steps=[dict(street='river', actor='BB', action='bet', sizeDelta=[-1000,1000])],
             targetStep=1)
    assert lines.evaluate(q, {}, SEATS, checked, 100)[1:] == ('miss','miss')
    # Reverse accumulation includes cash drops and returns in each historical pot.
    assert line_sizes.matches(dict(sizeDelta=[-10, -10]), dict(street='river', action='bet', amount=2),
                              {}, [dict(street='turn', action='bet', amount=2.5),
                                   dict(street='turn', action='return', amount=.5)],
                              1000, 100, lines.cents) is False
    assert line_sizes.matches(dict(sizeDelta=[-11.25, -11.25]), dict(street='river', action='bet', amount=2),
                              {}, [dict(street='turn', action='bet', amount=2.5),
                                   dict(street='turn', action='return', amount=.5)],
                              1000, 100, lines.cents)
    assert line_sizes.bet_bounds(dict(potPct=[[75,100],[25.1,25.2]])) == (26,101)
    assert line_sizes.bet_bounds(dict(potPct=[20000,30000])) == (16383,16383)
    steps = query()['steps']
    packet = line_sizes.pack([0]*30, steps, lines.STREETS, lines.ROLES, block_import.VERB)
    assert ctypes.sizeof(packet) == (31 + 64*10)*4 + packet[30]*16
    print('Manual line intervals, raise-to amounts, SPR, size changes and all-in flags OK')


def check_native(folder):
    import fast_view
    import packed_store
    import identity_bridge
    source = folder / 'test.txt'
    # Actual dealt cards deliberately trigger replay in the default reader.
    source.write_text(SAMPLE.replace('Dealt to Hero [As Ad]\n', ''), 'utf8')
    with closing(store.connect(folder / 'test.db')) as db:
        packed_store.initialize(db)
        result = store.import_file(db, source)
        assert result['added'] == 1, result
        fast_view.build(db)
        identity_bridge.bind_views(db)
        scope = identity_bridge.scope_for(db, {})
        for q, _ in cases():
            # Suppress the evidence page so the native reducer must classify the hand.
            q['status'] = 'unknown'
            with patch.dict(os.environ, EUBOULIA_FAST_VIEW='0'):
                reference = lines.run(db, scope, q)
            db.last_reader = None
            actual = lines.run(db, scope, q)
            assert db.last_reader == 'line-reduce' and db.last_replay == 0, (db.last_reader, q)
            assert actual == reference, (q, actual, reference)
    print('SQLite, packed candidates and native line reducer agree')


if __name__ == '__main__':
    check_reference()
    if NATIVE:
        with TemporaryDirectory() as folder, patch.dict(os.environ, EUBOULIA_FAST_VIEW='1',
                EUBOULIA_LINES_REDUCE='1', EUBOULIA_LINES_REDUCE_AT='0', EUBOULIA_STRICT_VIEW='1'):
            try:
                check_native(Path(folder))
            finally:
                import fast_view
                fast_view.release()
