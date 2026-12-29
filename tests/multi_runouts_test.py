"""PMS two- and three-run boards. All histories are synthetic."""
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app' if (ROOT / 'app').is_dir() else ROOT))
import identity_bridge
import evmath
import multi_store
import quick
import stars_parser
import store
import wpk_import


def sample(shared=3, count=2):
    """One heads-up pot, $200 before fees, last decision on the shared board."""
    rows = [
        "PokerStars Hand #111: Hold'em No Limit ($1/$2) - 2026/01/01 3:04:05",
        "Table 'PMS789' 2-max Seat #1 is the button",
        "Seat 1: Opal ($105 in chips)",
        "Seat 2: Sage ($100 in chips)",
        "Opal: posts small blind $1",
        "Sage: posts big blind $2",
        "*** HOLE CARDS ***",
        "Dealt to Opal [Ah Ad]",
    ]
    if shared:
        rows += ['Opal: raises $4 to $6', 'Sage: calls $4', '*** FLOP *** [2c 3s 7h]']
        if shared == 4:
            rows += ['Sage: checks', 'Opal: checks', '*** TURN *** [2c 3s 7h] [4c]']
        rows += ['Sage: bets $94 and is all-in', 'Opal: calls $94']
    else:
        rows += ['Opal: raises $103 to $105 and is all-in', 'Sage: calls $98 and is all-in',
                 'Uncalled bet ($5) returned to Opal']
    first = '2c 3s 7h 4c 8d'.split()
    boards = [first, first[:shared] + '9c Jh Qd 6s Kc'.split()[shared:],
              first[:shared] + '7c 3c 5h As Js'.split()[shared:]]
    labels = ['FIRST', 'SECOND', 'THIRD'][:count]
    for label, board in zip(labels, boards):
        if shared == 0:
            rows.append(f"*** {label} FLOP *** [{' '.join(board[:3])}]")
        if shared < 4:
            rows.append(f"*** {label} TURN *** [{' '.join(board[:3])}] [{board[3]}]")
        rows.append(f"*** {label} RIVER *** [{' '.join(board[:4])}] [{board[4]}]")
    amounts = ['97.76', '97.77'] if count == 2 else ['65.17', '65.17', '65.19']
    results = {'Opal': [], 'Sage': []}
    for label, amount, winner in zip(labels, amounts, ('Opal', 'Sage', 'Opal')):
        rows += [f'*** {label} SHOW DOWN ***', 'Opal: shows [Ah Ad]', 'Sage: shows [Kh Kd]',
                 f'{winner} collected ' + '$' + amount + ' from pot']
        for name in results:
            results[name].append('won ($' + amount + ')' if name == winner else 'lost')
    rows += ['*** SUMMARY ***', 'Total pot $200 | Rake $4.47',
             'Hand was run twice' if count == 2 else 'Hand was run 3 times']
    rows.extend(f"{label} Board [{' '.join(board)}]" for label, board in zip(labels, boards))
    rows += ["Seat 1: Opal (button) (small blind) showed [Ah Ad] and " + ', and '.join(results['Opal']),
             "Seat 2: Sage (big blind) showed [Kh Kd] and " + ', and '.join(results['Sage'])]
    return '\n'.join(rows)


class Runouts(unittest.TestCase):
    def test_shared_flop_turn_and_three_preflop_runs(self):
        for shared in (0, 3, 4):
            for count in (2, 3):
                with self.subTest(shared=shared, count=count):
                    raw = sample(shared, count)
                    hand, players, seats, _ = stars_parser.parse(raw, 'PMS')
                    canonical = store.unpack(hand[4])
                    self.assertEqual(store.parse(canonical, 'PMS'), (hand, players, seats))
                    self.assertEqual(hand[3], '2c 3s 7h 4c 8d')
                    self.assertEqual(canonical.partition('*** SUMMARY ***')[2],
                                     raw.partition('*** SUMMARY ***')[2])
                    self.assertEqual(canonical.count(' SHOW DOWN ***'), count)
                    self.assertEqual((hand[7], hand[8], hand[10], hand[11]), (200, 4.47, 4.47, 1))
                    self.assertAlmostEqual(sum(s[4] for s in seats), -4.47)
                    self.assertAlmostEqual(seats[0][4], -2.24 if count == 2 else 30.36)
                    actions = store.actions(hand[4])
                    self.assertEqual(actions[-1]['street'], {0:'preflop', 3:'flop', 4:'turn'}[shared])
                    self.assertEqual(sum(a['amount'] * (-1 if a['action'] == 'return' else 1)
                                         for a in actions), 200)

    def test_one_indexed_hand_no_future_cards_and_distinct_digest(self):
        db = store.connect(':memory:')
        self.addCleanup(db.close)
        multi_store.initialize(db)
        batch = db.execute("INSERT INTO batches(filename,status) VALUES('test','done')").lastrowid
        raw = sample()
        parsed, ccy, zone = wpk_import.parse(raw, 'PMS')
        with patch.object(evmath, 'equity', return_value=(.8, .2)) as equity:
            self.assertEqual(multi_store.save(db, batch, raw, parsed, ccy, zone, []), 'added')
            self.assertEqual(multi_store.save(db, batch, raw, parsed, ccy, zone, []), 'duplicates')
            equity.assert_called_once()
            self.assertEqual(equity.call_args.args[1], evmath.cards('2c 3s 7h'))
        self.assertEqual(db.execute('SELECT count(*) FROM hands').fetchone()[0], 1)
        self.assertEqual(db.execute('SELECT count(*) FROM seats').fetchone()[0], 2)
        self.assertEqual(store.unpack(db.execute('SELECT original FROM hands').fetchone()[0]), raw)
        # A different SECOND run must not silently deduplicate as the first.
        other = raw.replace('6s', '6d')
        other_parsed, _, _ = wpk_import.parse(other, 'PMS')
        self.assertNotEqual(wpk_import._fingerprint(parsed, ccy, zone)[0],
                            wpk_import._fingerprint(other_parsed, ccy, zone)[0])
        identity_bridge.bind_views(db)
        result = quick.calculate(db, identity_bridge.scope_for(db, {}),
                                 dict(stage=1, spot='any1', action='Call'))
        self.assertEqual(len(result['hands']), 1)
        self.assertEqual(result['hands'][0]['board'], '2c 3s 7h')

    def test_tie_on_one_run_and_scoop_on_the_other(self):
        # The first board itself plays a six-high straight, the second
        # gives Sage a set. The first run must be chopped once only.
        raw = (sample().replace('7h', '5h').replace('8d', '6d')
               .replace('Opal collected $97.76 from pot',
                        'Opal collected $48.88 from pot\nSage collected $48.88 from pot')
               .replace('won ($97.76)', 'won ($48.88)')
               .replace('lost, and won ($97.77)', 'won ($48.88), and won ($97.77)'))
        _, _, seats, _ = stars_parser.parse(raw, 'PMS')
        self.assertEqual([s[4] for s in seats], [-51.12, 46.65])
        with self.assertRaises(ValueError):
            stars_parser.parse(raw.replace('48.88', '48.86', 1).replace('48.88', '48.90', 1), 'PMS')

    def test_invalid_runout_cannot_enter_stats(self):
        raw = sample()
        variants = {
            'duplicate card across runs': raw.replace('6s', '8d'),
            'hole card on second board': raw.replace('6s', 'Ad'),
            'wrong shared flop': raw.replace('2c 3s 7h] [6s]', '2c 3s 7c] [6s]'),
            'wrong summary board': raw.replace('6s Kc]', '6s Ks]'),
            'wrong number of runs': raw.replace('run twice', 'run 3 times'),
            'missing reveal': raw.replace('Sage: shows [Kh Kd]\n', '', 1),
            'inconsistent reveal': raw.replace('Sage: shows [Kh Kd]', 'Sage: shows [Kh Ks]', 1),
            'pending response': raw.replace('Opal: calls $94\n', ''),
            'post-split decision': raw.replace('*** SECOND TURN', 'Opal: checks\n*** SECOND TURN'),
            'post-split action rights': raw.replace('$100 in chips', '$105 in chips')
                                           .replace('$94 and is all-in', '$94'),
            'duplicate payout': raw.replace('*** SUMMARY', 'Sage collected $1 from pot\n*** SUMMARY'),
            'incorrect summary result': raw.replace('won ($97.76)', 'won ($97.77)'),
            'wrong winner despite balanced ledger': raw.replace('Kc]', 'Qc]'),
            'wrong shares despite balanced ledger': raw.replace('97.76', '90.76').replace('97.77', '104.77'),
            'missing run': re.sub(r'^\*\*\* SECOND .+\n', '', raw, flags=re.M),
            'unsupported side pot': raw.replace('from pot', 'from side pot'),
        }
        for label, text in variants.items():
            with self.subTest(label=label):
                self.assertNotEqual(raw, text)
                with self.assertRaises(ValueError):
                    stars_parser.parse(text, 'PMS')


if __name__ == '__main__':
    unittest.main()
