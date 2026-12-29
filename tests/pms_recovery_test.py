"""Synthetic PMS dialect tests. No external databases or fixtures needed."""
import os
from pathlib import Path
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor

HERE = Path(__file__).resolve().parent
sys.path[:0] = [os.environ.get('EUBOULIA_TEST_APP', str(HERE.parent / 'app')), str(HERE)]
import stars_parser
import store
import wpk_import
from multi_runouts_test import sample


FOLD = """PokerStars Hand #21: Hold'em No Limit ($1/$2) - 2026/01/02 03:04:05
Table 'PMS21' 3-max Seat #1 is the button
Seat 1: Indigo ($60 in chips)
Seat 2: Blue Sky ($50 in chips)
Seat 3: Rose ($40 in chips)
Cash Drop to Pot : total $10
Blue Sky: posts small blind $1
Rose: posts big blind $2
*** HOLE CARDS ***
Dealt to Indigo [Ac Jc]
Indigo: raises $4 to $6
Blue Sky: folds
Rose: calls $4
*** FLOP *** [6d 7s 9c]
Rose: checks
Indigo: bets $5
Rose: folds
Uncalled bet ($5) returned to Indigo
*** SHOWDOWN ***
Indigo collected $22.50 from pot
*** SUMMARY ***
Total pot $13 | Rake $0.25 | Jackpot $0.25
Board [6d 7s 9c]
Seat 1: Indigo (button) collected ($22.50)
Seat 2: Blue Sky (small blind) folded before Flop collected ($22.50)
Seat 3: Rose (big blind) showed [8h 8s] and lost folded on the Flop"""


SIDE = """PokerStars Hand #22: Hold'em No Limit ($1/$2) - 2026/01/02 03:04:05
Table 'PMS22' 3-max Seat #1 is the button
Seat 1: Indigo ($100 in chips)
Seat 2: Blue Sky ($50 in chips)
Seat 3: Rose ($100 in chips)
Blue Sky: posts small blind $1
Rose: posts big blind $2
*** HOLE CARDS ***
Indigo: raises $98 to $100
Blue Sky: calls $49
Rose: calls $98
Indigo: shows [Ac As]
Blue Sky: shows [Kh Kd]
Rose: shows [Qs Qc]
Indigo: Chooses to EV Cashout
*** FLOP *** [2h 3d 7s]
*** TURN *** [2h 3d 7s] [8c]
*** RIVER *** [2h 3d 7s 8c] [Th]
Indigo: Pays Cashout Risk ($24.00)
*** SHOWDOWN ***
Indigo collected $147 from pot
Indigo collected $98 from pot
*** SUMMARY ***
Total pot $250 | Rake $5
Board [2h 3d 7s 8c Th]
Seat 1: Indigo (button) showed [Ac As] and won ($147), and won ($98), Cashout Risk ($24.00)
Seat 2: Blue Sky (small blind) showed [Kh Kd] and lost
Seat 3: Rose (big blind) showed [Qs Qc] and lost"""


def shared_reveal(shared=3, count=2, single=False):
    rows = sample(shared, count).splitlines()
    reveals = ['Opal: shows [Ah Ad]', 'Sage: shows [Kh Kd]']
    result = []
    inserted = False
    for row in rows:
        if row in reveals:
            continue
        if row.startswith('*** FIRST ') and not inserted:
            result.extend(reveals)
            inserted = True
        if ' SHOW DOWN ***' in row:
            if single and 'FIRST' not in row:
                continue
            row = '*** SHOWDOWN ***' if single else row.replace('SHOW DOWN', 'SHOWDOWN')
        if row.startswith(('SECOND Board', 'THIRD Board')):
            lead, cards = row.removesuffix(']').split('[')
            row = lead + '[' + ' '.join(cards.split()[shared:]) + ']'
        if single and ' showed ' in row:
            lead, outcomes = row.split(' and ', 1)
            won = [s for s in outcomes.split(', and ') if s != 'lost']
            row = lead + ' and ' + (', and '.join(won) if won else 'lost')
        result.append(row.replace('run twice', 'run twice times').replace('run 3 times', 'run three times'))
    return '\n'.join(result)


class PMSRecovery(unittest.TestCase):
    def parse(self, text, expected):
        flags = []
        (hand, people, seats, _), currency, zone = wpk_import.parse(text, 'PMS', repairs=flags)
        self.assertEqual((currency, zone, flags), ('$', '', sorted(expected)))
        canonical = store.unpack(hand[4])
        self.assertEqual(store.parse(canonical, 'PMS'), (hand, people, seats))
        return canonical, seats

    def test_drop_fold_and_echo(self):
        text, seats = self.parse(FOLD, ['cash_drop', 'folded_show', 'echoed_award'])
        self.assertIn('Cash Drop to Pot : total $10.00', text)
        self.assertNotIn('folded before Flop collected', text)
        self.assertEqual(sum(s[4] for s in seats), 9.5)
        self.assertEqual(next(s[3] for s in seats if s[1] == 3), '8h 8s')

    def test_allin_cashout_and_side_award(self):
        text, seats = self.parse(SIDE, ['cashout_pot_only', 'stack_allin', 'separate_prizes'])
        self.assertEqual(text.count('and is all-in'), 3)
        self.assertIn('won ($245.00)', text)
        self.assertNotIn('Cashout', text)
        self.assertEqual(sum(s[4] for s in seats), -5)
        self.assertEqual(next(s[4] for s in seats if s[1] == 1), 145)

    def test_three_prizes_must_all_be_accounted_for(self):
        raw = (SIDE.replace('3-max', '4-max')
               .replace('Blue Sky: posts', 'Seat 4: Gold ($25 in chips)\nBlue Sky: posts')
               .replace('Indigo: raises $98', 'Gold: raises $23 to $25\nIndigo: raises $75')
               .replace('Rose: shows', 'Gold: shows [Jc Jh]\nRose: shows')
               .replace('Indigo collected $147', 'Indigo collected $98 from pot\nIndigo collected $74')
               .replace('Total pot $250', 'Total pot $275')
               .replace('won ($147)', 'won ($98), and won ($74)')
               + '\nSeat 4: Gold showed [Jc Jh] and lost')
        text, seats = self.parse(raw, ['cashout_pot_only', 'stack_allin', 'separate_prizes'])
        self.assertIn('won ($270.00)', text)
        self.assertEqual(sum(s[4] for s in seats), -5)
        with self.assertRaisesRegex(ValueError, 'side_award'):
            stars_parser.parse(raw.replace('won ($98), and won ($74)', 'won ($99), and won ($73)'), 'PMS')

    def test_two_three_runs_and_short_summaries(self):
        for shared in (0, 3, 4):
            for count in (2, 3):
                canonical, seats = self.parse(sample(shared, count), [])
                for single in (True, False):
                    with self.subTest(shared=shared, count=count, single=single):
                        raw = shared_reveal(shared, count, single)
                        self.assertEqual(self.parse(raw, ['multiple_runs']), (canonical, seats))

    def test_uneven_fees_still_balance_exactly(self):
        text = shared_reveal().replace('97.76', '96.76').replace('97.77', '98.77')
        _, seats = self.parse(text, ['multiple_runs'])
        self.assertAlmostEqual(sum(s[4] for s in seats), -4.47)

    def test_ambiguous_or_inconsistent_data_stays_rejected(self):
        single = shared_reveal(single=True)
        once = shared_reveal()
        for text, old, new in [
            (FOLD, 'total $10', 'total $11'),
            (FOLD, 'total $10', 'total $10\nCash Drop to Pot : total $10'),
            (FOLD, 'Flop collected ($22.50)', 'Flop collected ($22.51)'),
            (FOLD, '[8h 8s]', '[8h Ac]'),
            (FOLD, 'folded on the Flop', 'folded on the Turn'),
            (SIDE, 'calls $49', 'calls $48'),
            (SIDE, '($100 in chips)', '($200 in chips)'),
            (SIDE, '($147), and won ($98)', '($146), and won ($99)'),
            (SIDE, ', Cashout Risk ($24.00)', ', Cashout Risk ($25.00)'),
            (SIDE, 'Indigo: Chooses', 'Unknown: Chooses'),
            (once, '*** SECOND TURN', 'Sage: checks\n*** SECOND TURN'),
            (once, 'SECOND Board [6s Kc]', 'SECOND Board [6h Kc]'),
            (once, '6s', 'Ad'),
            (once, 'Rake $4.47', 'Rake $4.46'),
            (single, 'Sage collected', 'Opal collected'),
            (single, 'won ($97.77)', 'won ($97.76)'),
            (single, '*** SECOND RIVER', '*** THIRD RIVER'),
        ]:
            with self.subTest(old=old, new=new):
                flags = []
                self.assertIn(old, text)
                with self.assertRaises(ValueError):
                    stars_parser.parse(text.replace(old, new), 'PMS', repairs=flags)
                self.assertEqual(flags, [])
        impossible = once.replace('97.76', '90.76').replace('97.77', '104.77')
        with self.assertRaisesRegex(ValueError, 'award_mismatch'):
            stars_parser.parse(impossible, 'PMS')

    def test_no_leaks_between_records_threads_or_platforms(self):
        def parse(text):
            flags = []
            stars_parser.parse(text, 'PMS', repairs=flags)
            return 'cash_drop' in flags
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(parse, [FOLD, SIDE] * 25)), [True, False] * 25)
        ordinary = FOLD.replace("PMS21", "Stars").replace("$1/$2)", "$1/$2 USD)")
        with self.assertRaisesRegex(ValueError, 'unsupported_post'):
            stars_parser.parse(ordinary, 'PokerStars')


if __name__ == '__main__':
    unittest.main()
