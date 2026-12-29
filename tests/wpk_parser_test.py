"""Synthetic PKNG cash games. No private hand histories required."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import store
import wpk_parser


def walk():
    return """PokerStars Hand #900001: Hold'em No Limit (¥1/¥2 CNY) - 2026/01/01 12:34:56 UTC
Table 'PKNG100' 4-max Seat #1 is the button
Seat 1: 101 (¥20 in chips)
Seat 2: 102 (¥20 in chips)
Seat 3: 103 (¥20 in chips)
Seat 4: 104 (¥12 in chips)
102: posts small blind ¥1
103: posts big blind ¥2
104: posts straddle ¥4
*** HOLE CARDS ***
Dealt to 101 [As Ah]
101: folds
102: folds
103: folds
104 collected ¥7 from pot
*** SUMMARY ***
Total pot ¥7 | Rake ¥0
Seat 1: 101 (button) folded before Flop (didn't bet)
Seat 2: 102 (small blind) folded before Flop
Seat 3: 103 (big blind) folded before Flop
Seat 4: 104 collected (¥7)"""


def allin():
    return walk().partition('101: folds')[0].replace('900001', '900002').replace(' CNY)', ' RMB)') + """101: raises ¥16 to ¥20 and is all-in
102: folds
103: folds
104: calls ¥8 and is all-in
*** FLOP *** [2c 3d 7s]
*** TURN *** [2c 3d 7s] [8d]
*** RIVER *** [2c 3d 7s 8d] [9h]
*** SHOW DOWN ***
101: shows [As Ah]
104: shows [Ks Kh]
Uncalled bet (¥8) returned to 101
101 collected ¥27 from pot
*** SUMMARY ***
Total pot ¥27 | Rake ¥0
Board [2c 3d 7s 8d 9h]
Seat 1: 101 (button) showed [As Ah] and won (¥27)
Seat 2: 102 (small blind) folded before Flop
Seat 3: 103 (big blind) folded before Flop
Seat 4: 104 showed [Ks Kh] and lost"""


def flop_bet():
    return walk().partition('101: folds')[0].replace('900001', '900003') + """101: calls ¥4
102: folds
103: folds
104: checks
*** FLOP *** [2c 3d 7s]
104: checks
101: bets ¥5.60
104: folds
Uncalled bet (¥5.60) returned to 101
101 collected ¥10.75 from pot
*** SUMMARY ***
Total pot ¥11 | Rake ¥0.25
Board [2c 3d 7s]
Seat 1: 101 (button) collected (¥10.75)
Seat 2: 102 (small blind) folded before Flop
Seat 3: 103 (big blind) folded before Flop
Seat 4: 104 folded on the Flop"""


def eight():
    prefix = walk().partition('101: folds')[0].replace('900001', '900004')
    prefix = prefix.replace('4-max', '8-max').replace('¥12', '¥50')
    more = ''.join(f'Seat {i}: 10{i} (¥40 in chips)\n' for i in range(5, 9))
    return prefix.replace('102: posts small', more + '102: posts small') + """105: raises ¥4 to ¥8
106: folds
107: folds
108: folds
101: folds
102: folds
103: folds
104: raises ¥12 to ¥20
105: folds
Uncalled bet (¥12) returned to 104
104 collected ¥19 from pot
*** SUMMARY ***
Total pot ¥19 | Rake ¥0
Seat 1: 101 (button) folded before Flop (didn't bet)
Seat 2: 102 (small blind) folded before Flop
Seat 3: 103 (big blind) folded before Flop
Seat 4: 104 collected (¥19)
Seat 5: 105 folded before Flop
Seat 6: 106 folded before Flop
Seat 7: 107 folded before Flop
Seat 8: 108 folded before Flop"""


def eight_flop():
    """A complete single-raised pot. Blind values are 1/2/4."""
    return eight().split('105: raises')[0] + """105: raises ¥5 to ¥9
106: folds
107: folds
108: folds
101: folds
102: folds
103: folds
104: calls ¥5
*** FLOP *** [Th 5h 6s]
104: checks
105: bets ¥12
104: folds
Uncalled bet (¥12) returned to 105
105 collected ¥21 from pot
*** SUMMARY ***
Total pot ¥21 | Rake ¥0
Board [Th 5h 6s]
Seat 1: 101 (button) folded before Flop (didn't bet)
Seat 2: 102 (small blind) folded before Flop
Seat 3: 103 (big blind) folded before Flop
Seat 4: 104 folded on the Flop
Seat 5: 105 collected (¥21)
Seat 6: 106 folded before Flop (didn't bet)
Seat 7: 107 folded before Flop (didn't bet)
Seat 8: 108 folded before Flop (didn't bet)"""


class PKNG(unittest.TestCase):
    def parse(self, text):
        hand, people, seats, accounts = wpk_parser.parse(text)
        self.assertIs(accounts, False)
        self.assertTrue(all(p[2:] == ('WPK', 'label') for p in people))
        self.assertEqual(hand[5], 'WPK')
        self.assertEqual(hand[-1], 1)
        self.assertEqual(store.parse(store.unpack(hand[4]), 'WPK'), (hand, people, seats))
        self.assertAlmostEqual(sum(seat[4] for seat in seats), -hand[8])
        return hand, seats, store.actions(hand[4])

    def reject(self, text, reason):
        with self.assertRaisesRegex(ValueError, '^' + reason + '$'):
            wpk_parser.parse(text)

    def test_straddle_walk(self):
        hand, seats, actions = self.parse('\ufeff' + walk().replace('\n', '\r\n'))
        self.assertEqual(hand[:4], ('900001', '2026-01-01 12:34:56', 2, ''))
        self.assertEqual(hand[6:9], ('PKNG100', 7, 0))
        self.assertEqual([s[4] for s in seats], [0, -1, -2, 3])
        self.assertEqual([s[5] for s in seats], [0, 0, 0, 0])
        self.assertEqual(seats[0][3], 'As Ah')
        self.assertEqual(seats[3][7:9], (None, None))
        self.assertEqual([m['action'] for m in actions], ['sb', 'bb', 'straddle', 'fold', 'fold', 'fold'])

    def test_early_and_late_refund_have_same_replay(self):
        late = allin()
        refund = 'Uncalled bet (¥8) returned to 101\n'
        early = late.replace(refund, '').replace('*** FLOP', refund + '*** FLOP')
        self.assertEqual(self.parse(early), self.parse(late))
        hand, seats, moves = self.parse(late)
        self.assertEqual(hand[3], '2c 3d 7s 8d 9h')
        self.assertEqual([s[4] for s in seats], [15, -1, -2, -12])
        self.assertEqual([s[5] for s in seats], [1, 0, 0, 1])
        self.assertEqual(seats[0][7:9], (1, 1))
        self.assertEqual(seats[3][7:9], (1, 0))
        self.assertEqual(moves[-1], dict(street='preflop', seat=1, action='return',
                                         amount=8, total=12, allin=False))
        self.assertEqual(moves[-2]['total'], 12)
        self.assertTrue(moves[-2]['allin'])

    def test_flop_award_rake_and_refund(self):
        hand, seats, moves = self.parse(flop_bet())
        self.assertEqual(hand[7:9], (11, .25))
        self.assertEqual([s[4] for s in seats], [6.75, -1, -2, -4])
        self.assertEqual((moves[-1]['street'], moves[-1]['total']), ('flop', 0))
        self.assertEqual(moves[-1]['amount'], 5.6)

    def test_eight_seat_raise_increment(self):
        _, seats, moves = self.parse(eight())
        self.assertEqual(len(seats), 8)
        self.assertEqual(moves[3]['seat'], 5)
        self.assertEqual((moves[-3]['amount'], moves[-3]['total']), (16, 20))
        self.assertEqual((moves[-1]['amount'], moves[-1]['total']), (12, 8))
        self.assertEqual([s[4] for s in seats], [0, -1, -2, 11, -8, 0, 0, 0])
        self.assertEqual(seats[3][7:9], (1, 1))
        self.reject(eight().replace('106: folds\n', ''), 'action_order')

    def test_missing_cutoff_is_never_a_fake_fold(self):
        raw = eight_flop().replace('108: folds\n', '').replace(
            "108 folded before Flop (didn't bet)", '108 lost')
        flags = []
        hand, people, seats, _ = wpk_parser.parse(raw, repairs=flags)
        self.assertEqual(flags, ['missing_co:8'])
        self.assertEqual([s[1] for s in seats], list(range(1, 8)))
        self.assertEqual(len(people), 7)
        self.assertIn('Seat 8: 108 ($40 in chips) is sitting out', store.unpack(hand[4]))
        self.assertFalse(any(a['seat'] == 8 for a in store.actions(hand[4])))
        self.assertEqual(store.parse(store.unpack(hand[4]), 'WPK'), (hand, people, seats))
        self.assertEqual(seats[3][4], -9)
        # Any deal or later fold vetoes exclusion.
        self.reject(raw.replace('Dealt to 101', 'Dealt to 108'), 'action_order')
        self.reject(raw.replace('104: calls', '108: folds\n104: calls'), 'action_order')
        wrong = eight_flop().replace('107: folds\n', '').replace(
            "107 folded before Flop (didn't bet)", '107 lost')
        other_flags = []
        _, _, other_seats, _ = wpk_parser.parse(wrong, repairs=other_flags)
        self.assertEqual(other_flags, ['missing_seat:7'])
        self.assertEqual([s[1] for s in other_seats], [1,2,3,4,5,6,8])
        self.reject(wrong.replace('Dealt to 101', 'Dealt to 107'), 'action_order')
        flags.clear()
        with self.assertRaisesRegex(ValueError, 'award_mismatch'):
            wpk_parser.parse(raw.replace('Rake ¥0', 'Rake ¥1'), repairs=flags)
        self.assertEqual(flags, [])

    def test_multiple_missing_seats_and_posted_blinds(self):
        raw = eight_flop().replace('Dealt to 101','Dealt to 104')
        for n in (1,2,3,8):
            raw=raw.replace(f'10{n}: folds\n','')
        raw=raw.replace("folded before Flop (didn't bet)",'lost')
        for n in (6,7):
            raw=raw.replace(f'10{n} lost',f'10{n} folded before Flop')
        raw=raw.replace('blind) folded before Flop','blind) lost')
        flags=[]
        hand, _, seats, _=wpk_parser.parse(raw,repairs=flags)
        self.assertEqual(set(flags),{'missing_seat:1','missing_co:8','preflop_fold:2','preflop_fold:3'})
        self.assertEqual([s[1] for s in seats],[2,3,4,5,6,7])
        self.assertEqual([s[4] for s in seats],[-1,-2,-9,12,0,0])
        self.assertEqual([m['seat'] for m in store.actions(hand[4])[:3]],[2,3,4])
        self.assertIn('Seat 1: 101 ($20 in chips) is sitting out',store.unpack(hand[4]))
        with self.assertRaises(ValueError):
            wpk_parser.parse(raw.replace('pot ¥21','pot ¥22'))

    def test_fold_order_never_reorders_bets(self):
        raw=eight_flop().replace('106: folds','106: calls ¥9')
        raw=raw.replace('104: folds','106: folds\n104: folds').replace('¥21','¥30')
        raw=raw.replace("106 folded before Flop (didn't bet)",'106 folded on the Flop')
        flags=[]
        hand, _, seats, _=wpk_parser.parse(raw,repairs=flags)
        self.assertEqual(flags,[])
        reversed_order=raw.replace('106: folds\n104: folds','104: folds\n106: folds')
        self.assertEqual(wpk_parser.parse(reversed_order,repairs=flags)[0],hand)
        self.assertEqual(flags,['fold_order:6'])
        self.assertEqual([s[4] for s in seats],[0,-1,-2,-9,21,-9,0,0])

    def test_allin_raise_priced_by_last_full_call(self):
        prefix=eight_flop().partition('104: calls')[0].replace('106: folds','106: calls ¥9')
        prefix+='104: folds\n*** FLOP *** [Th 5h 6s]\n105: bets ¥7\n'
        ending="""*** TURN *** [Th 5h 6s] [8d]
*** RIVER *** [Th 5h 6s 8d] [Js]
*** SHOW DOWN ***
105: shows [Kd Kc]
106: shows [Qh Qc]
105 collected ¥TOTAL from pot
*** SUMMARY ***
Total pot ¥TOTAL | Rake ¥0
Board [Th 5h 6s 8d Js]
Seat 1: 101 (button) folded before Flop (didn't bet)
Seat 2: 102 (small blind) folded before Flop
Seat 3: 103 (big blind) folded before Flop
Seat 4: 104 folded before Flop
Seat 5: 105 showed [Kd Kc] and won (¥TOTAL)
Seat 6: 106 showed [Qh Qc] and lost
Seat 7: 107 folded before Flop (didn't bet)
Seat 8: 108 folded before Flop (didn't bet)"""
        for deep,total,sequence,price in (
                (105,56,'105: calls ¥24\n',31),
                (106,72,'105: raises ¥24 to ¥31 and is all-in\n106: calls ¥16\n',15)):
            raw=prefix.replace(f'{deep} (¥40', f'{deep} (¥60') + sequence + ending.replace('TOTAL',str(total))
            flags=[]
            hand, _, seats, _=wpk_parser.parse(raw,repairs=flags)
            self.assertEqual(flags,['flop_raise:6',f'pot_rebuilt:{price*100}'])
            self.assertEqual(hand[7],87)
            self.assertEqual([s[4] for s in seats],[0,-1,-2,-4,47,-40,0,0])
            self.assertEqual([m['total'] for m in store.actions(hand[4])
                              if m['seat']==6 and m['action']=='raise'],[price])
            with self.assertRaises(ValueError):
                wpk_parser.parse(raw.replace('Qh Qc','7h 9d'))

    def test_only_proven_flop_decisions(self):
        complete = eight_flop()
        for raw, reason in (
            (complete.replace('104: checks\n', ''), 'flop_check:4'),
            (complete.replace('104: folds\n', '').replace('104 folded on the Flop', '104 lost'),
             'flop_fold:4')
        ):
            flags = []
            self.assertEqual(wpk_parser.parse(raw, repairs=flags), wpk_parser.parse(complete))
            self.assertEqual(flags, [reason])
        self.reject(raw.replace('bet (¥12)', 'bet (¥11)'), 'missing_action')
        self.reject(raw.replace('Uncalled bet (¥12) returned to 105\n', ''), 'missing_action')
        self.reject(complete.replace('105: bets ¥12\n', ''), 'unexpected_action')
        self.reject(complete.replace('104: calls ¥5\n', ''), 'missing_action')

    def test_only_last_check_missing_before_turn(self):
        complete = eight_flop().replace('105: bets', '105: checks\n*** TURN *** [Th 5h 6s] [2s]\n'
                                       '104: checks\n105: bets')
        complete = complete.replace('Board [Th 5h 6s]', 'Board [Th 5h 6s 2s]').replace(
            '104 folded on the Flop', '104 folded on the Turn')
        flags = []
        self.assertEqual(wpk_parser.parse(complete.replace('105: checks\n', ''), repairs=flags),
                         wpk_parser.parse(complete))
        self.assertEqual(flags, ['flop_check:5'])
        self.reject(complete.replace('105: checks\n', '').replace('104: checks\n', '', 1),
                    'missing_action')

    def test_missing_turn_or_river_payment_and_refund(self):
        complete = eight_flop()
        board = 'Th 5h 6s'
        for street, card in [('Turn','2c'),('River','Js')]:
            complete = complete.replace('105: bets', f'105: checks\n*** {street.upper()} *** '
                                        f'[{board}] [{card}]\n104: checks\n105: bets')
            board += ' ' + card
            complete = complete.replace('Board [' + board[:-3] + ']', 'Board [' + board + ']')
            complete = complete.replace('folded on the Flop', 'folded on the ' + street)
            complete = complete.replace('folded on the Turn', 'folded on the ' + street)
            missing = complete.replace('105: bets ¥12\n', '').replace(
                'Uncalled bet (¥12) returned to 105\n', '')
            missing = missing.replace('collected ¥21', 'collected ¥33').replace(
                'collected (¥21)', 'collected (¥33)')
            flags = []
            hand = wpk_parser.parse(missing, repairs=flags)[0]
            self.assertEqual(flags, [street.lower() + '_payment:5'])
            self.assertEqual(store.actions(hand[4]), self.parse(complete)[2])
            missing = complete.replace('104: folds\n','').replace(
                '104 folded on the ' + street, '104 lost')
            flags.clear()
            self.assertEqual(wpk_parser.parse(missing, repairs=flags), wpk_parser.parse(complete))
            self.assertEqual(flags, [street.lower() + '_fold:4'])
            # No evidence for whether this seat folded immediately or
            # checked then folded. Never synthesize both choices.
            self.reject(missing.replace('104: checks\n105: bets','105: bets'), 'missing_action')

    def test_missing_co_allin_and_folded_show(self):
        raw = eight_flop().partition('105: raises')[0] + """105: raises ¥36 to ¥40 and is all-in
106: folds
107: folds
101: folds
102: folds
103: folds
104: folds
*** FLOP *** [Th 5h 6s]
*** TURN *** [Th 5h 6s] [8d]
*** RIVER *** [Th 5h 6s 8d] [Js]
*** SHOW DOWN ***
105: shows [Kd Kc]
108: shows [Qh Qc]
106: shows [Jd Jh]
Uncalled bet (¥36) returned to 105
105 collected ¥51 from pot
*** SUMMARY ***
Total pot ¥11 | Rake ¥0
Board [Th 5h 6s 8d Js]
Seat 1: 101 (button) folded before Flop (didn't bet)
Seat 2: 102 (small blind) folded before Flop
Seat 3: 103 (big blind) folded before Flop
Seat 4: 104 folded before Flop
Seat 5: 105 showed [Kd Kc] and won (¥51)
Seat 6: 106 folded before Flop (didn't bet)
Seat 7: 107 folded before Flop (didn't bet)
Seat 8: 108 showed [Qh Qc] and lost"""
        flags = []
        hand, _, seats, _ = wpk_parser.parse(raw, repairs=flags)
        self.assertEqual(flags, ['co_payment:8','pot_rebuilt:7600','folded_show:6'])
        self.assertEqual(hand[7], 87)
        self.assertEqual(seats[5][5], 0)
        self.assertEqual(seats[7][4:6], (-40,1))
        self.assertEqual([s[4] for s in seats], [0,-1,-2,-4,47,0,0,-40])
        self.assertEqual(store.actions(hand[4])[6]['action'], 'call')
        self.assertTrue(store.actions(hand[4])[6]['allin'])
        for broken in (raw.replace('108: shows [Qh Qc]\n',''),
                       raw.replace('Jd Jh','Jd Js'), raw.replace('Qh Qc','7h 9d'),
                       raw.replace('collected ¥51','collected ¥52')):
            with self.assertRaises(ValueError):
                wpk_parser.parse(broken)

    def test_missing_raise_between_straddle_raises(self):
        raw = eight().replace('104: raises ¥12 to ¥20\n',
                              '104: raises ¥12 to ¥20\n104: raises ¥30 to ¥50 and is all-in\n')
        raw = raw.replace('bet (¥12)', 'bet (¥42)').replace(
            'collected ¥19','collected ¥43').replace('collected (¥19)','collected (¥43)')
        flags = []
        hand, _, seats, _ = wpk_parser.parse(raw, repairs=flags)
        self.assertEqual(flags, ['preflop_payment:5','pot_rebuilt:4800'])
        self.assertEqual(hand[7], 67)
        self.assertEqual([s[4] for s in seats], [0,-1,-2,35,-32,0,0,0])
        self.assertEqual([m['total'] for m in store.actions(hand[4]) if m['action']=='raise'],
                         [8,20,32,50])
        # An under-sized non-all-in raise is illegal.
        self.reject(raw.replace('¥43','¥42'), 'unexpected_action')

    def test_straddle_raise_requires_call_and_payout_to_agree(self):
        raw = eight().replace('106: folds','106: calls ¥8')
        raw = raw.replace('104: raises ¥12 to ¥20\n','').replace(
            '105: folds\nUncalled bet (¥12) returned to 104',
            '105: folds\n106: calls ¥12\n*** FLOP *** [Th 5h 6s]\n104: bets ¥12\n'
            '106: folds\nUncalled bet (¥4) returned to 106')
        raw = raw.replace('¥19', '¥63').replace('Total pot ¥63 | Rake ¥0',
                'Total pot ¥43 | Rake ¥0\nBoard [Th 5h 6s]').replace(
                "106 folded before Flop", "106 folded on the Flop")
        flags = []
        hand, _, seats, _ = wpk_parser.parse(raw, repairs=flags)
        self.assertEqual(flags, ['preflop_payment:4','pot_rebuilt:800'])
        self.assertEqual(hand[7], 51)
        self.assertEqual([s[4] for s in seats], [0,-1,-2,31,-8,-20,0,0])
        self.assertEqual([m['total'] for m in store.actions(hand[4]) if m['action']=='raise'],
                         [8,20])
        self.reject(raw.replace('¥63','¥64'), 'unexpected_action')

    def test_excess_above_allin_is_a_call_only_with_exact_refund(self):
        raw = allin().replace('101: raises ¥16 to ¥20 and is all-in', '101: calls ¥4')
        raw = raw.replace('104: calls ¥8 and is all-in',
                          '104: raises ¥8 to ¥12 and is all-in\n101: raises ¥8 to ¥20 and is all-in')
        flags = []
        hand, _, seats, _ = wpk_parser.parse(raw, repairs=flags)
        self.assertEqual(flags, ['closing_call:1'])
        self.assertEqual(store.actions(hand[4])[-1], dict(street='preflop', seat=1, action='call',
                                                          amount=8, total=12, allin=False))
        self.assertEqual([s[4] for s in seats], [15, -1, -2, -12])
        self.assertEqual(seats[0][7:9], (1, 0))
        self.reject(raw.replace('bet (¥8)', 'bet (¥7)'), 'missing_refund')
        self.reject(raw.replace('returned to 101', 'returned to 104'), 'missing_refund')
        self.reject(raw.replace('to ¥20 and is all-in', 'to ¥20'), 'invalid_raise')
        self.reject(raw.replace('raises ¥8 to ¥20', 'raises ¥8 to ¥21'), 'invalid_raise')

    def test_post_award_reveals_do_not_create_showdown(self):
        for seat, label in ((4, 'folded_show'), (5, 'winner_show')):
            raw = eight_flop().replace('*** SUMMARY', f'10{seat}: shows [9d 9c]\n*** SUMMARY')
            flags = []
            hand, _, seats, _ = wpk_parser.parse(raw, repairs=flags)
            self.assertEqual(flags, [f'{label}:{seat}'])
            self.assertEqual(seats[seat - 1][3], '9d 9c')
            self.assertFalse(any(s[5] for s in seats))
            self.assertEqual(store.actions(hand[4]), self.parse(eight_flop())[2])
            self.reject(raw.replace('9d 9c', 'As Ah'), 'card_conflict')

    def test_specific_small_blind_discrepancy(self):
        raw = eight_flop().replace('¥1/¥2', '¥0.25/¥0.50').replace('blind ¥1', 'blind ¥0.20')
        raw = raw.replace('blind ¥2', 'blind ¥0.50').replace('straddle ¥4', 'straddle ¥1')
        raw = raw.replace('raises ¥5 to ¥9', 'raises ¥8 to ¥9').replace('calls ¥5', 'calls ¥8')
        raw = raw.replace('¥21', '¥18.70')
        flags = []
        hand, _, seats, _ = wpk_parser.parse(raw, repairs=flags)
        self.assertEqual(flags, ['small_blind:2'])
        self.assertEqual(hand[2], .5)
        self.assertEqual(seats[1][4], -.20)
        self.assertIn('($0.20/$0.50)', store.unpack(hand[4]))
        self.reject(raw.replace('blind ¥0.20', 'blind ¥0.19'), 'invalid_blinds')

    def test_omitted_flop_bet_gross_credit(self):
        complete = eight_flop()
        raw = complete.replace('105: bets ¥12\n', '').replace(
            'Uncalled bet (¥12) returned to 105\n', '')
        raw = raw.replace('collected ¥21', 'collected ¥33').replace(
            'collected (¥21)', 'collected (¥33)')
        flags = []
        hand, _, seats, _ = wpk_parser.parse(raw, repairs=flags)
        self.assertIn('flop_payment:5', flags)
        self.assertEqual(store.actions(hand[4]), self.parse(complete)[2])
        self.assertEqual([s[4] for s in seats], [0, -1, -2, -9, 12, 0, 0, 0])
        self.assertEqual(hand[7], 21)
        for old, new in (('collected (¥33)', 'collected (¥34)'),
                         ('Total pot ¥21', 'Total pot ¥20'),
                         ('Rake ¥0', 'Rake ¥1')):
            with self.assertRaises(ValueError):
                wpk_parser.parse(raw.replace(old, new))

    def test_paid_gaps_on_both_preflop_and_flop(self):
        prefix = eight_flop().partition('105: raises')[0]
        raw = prefix + """105: folds
106: folds
107: folds
101: folds
102: folds
103: folds
104: raises ¥16 to ¥20
108: calls ¥11
*** FLOP *** [Th 5h 6s]
108: folds
Uncalled bet (¥9) returned to 104
104 collected ¥51 from pot
*** SUMMARY ***
Total pot ¥25 | Rake ¥0
Board [Th 5h 6s]
Seat 1: 101 (button) folded before Flop (didn't bet)
Seat 2: 102 (small blind) folded before Flop
Seat 3: 103 (big blind) folded before Flop
Seat 4: 104 collected (¥51)
Seat 5: 105 folded before Flop (didn't bet)
Seat 6: 106 folded before Flop (didn't bet)
Seat 7: 107 folded before Flop (didn't bet)
Seat 8: 108 folded on the Flop"""
        flags = []
        hand, _, seats, _ = wpk_parser.parse(raw, repairs=flags)
        self.assertEqual(set(flags), {'co_payment:8','flop_payment:4','pot_rebuilt:1800'})
        self.assertEqual(hand[7], 43)
        self.assertEqual([s[4] for s in seats], [0, -1, -2, 23, 0, 0, 0, -20])
        moves = store.actions(hand[4])
        self.assertEqual([(m['seat'],m['action'],m['total']) for m in moves
                          if m['action'] in ('raise','bet','call','return')],
                         [(8,'raise',9),(4,'raise',20),(8,'call',20),(4,'bet',17),(4,'return',0)])
        self.assertIn('104: raises $11.00 to $20.00', store.unpack(hand[4]))
        with self.assertRaises(ValueError):
            wpk_parser.parse(raw.replace('bet (¥9)', 'bet (¥10)'))

    def test_allin_conflicting_credit_requires_complete_showdown(self):
        prefix = eight_flop().partition('105: raises')[0]
        raw = prefix + """105: raises ¥36 to ¥40 and is all-in
106: folds
107: folds
108: folds
101: folds
102: folds
103: folds
104: calls ¥36
*** FLOP *** [Th 5h 6s]
*** TURN *** [Th 5h 6s] [8d]
*** RIVER *** [Th 5h 6s 8d] [Js]
*** SHOW DOWN ***
104: shows [Kd Kc]
105: shows [Qh Qc]
104 collected ¥83 from pot
105 collected ¥6 from pot
*** SUMMARY ***
Total pot ¥83 | Rake ¥0
Board [Th 5h 6s 8d Js]
Seat 1: 101 (button) folded before Flop (didn't bet)
Seat 2: 102 (small blind) folded before Flop
Seat 3: 103 (big blind) folded before Flop
Seat 4: 104 showed [Kd Kc] and won (¥83)
Seat 5: 105 showed [Qh Qc] and won (¥6)
Seat 6: 106 folded before Flop (didn't bet)
Seat 7: 107 folded before Flop (didn't bet)
Seat 8: 108 folded before Flop (didn't bet)"""
        flags = []
        hand, _, seats, _ = wpk_parser.parse(raw, repairs=flags)
        self.assertEqual(flags, ['showdown_credit:5'])
        self.assertEqual([s[4] for s in seats], [0, -1, -2, 43, -40, 0, 0, 0])
        self.assertIn('105 showed [Qh Qc] and lost', store.unpack(hand[4]))
        for old, new in (('Qh Qc', 'Jh Jc'), ('105: shows [Qh Qc]\n', ''),
                         ('104 collected ¥83', '104 collected ¥84'),
                         ('105 collected ¥6', '105 collected ¥7')):
            with self.assertRaises(ValueError):
                wpk_parser.parse(raw.replace(old, new))

    def test_delayed_flop_refund(self):
        text = allin().replace('101: raises ¥16 to ¥20 and is all-in', '101: calls ¥4')
        text = text.replace('104: calls ¥8 and is all-in\n', '104: checks\n')
        text = text.replace('*** TURN', '104: checks\n101: bets ¥16 and is all-in\n'
                            '104: calls ¥8 and is all-in\n*** TURN')
        _, _, moves = self.parse(text)
        self.assertEqual((moves[-1]['street'], moves[-1]['total']), ('flop', 8))

    def test_short_stack_cannot_win_entire_side_pot(self):
        raw = allin().replace('102: folds', '102: calls ¥19 and is all-in')
        raw = raw.replace('Uncalled bet (¥8) returned to 101\n', '').replace('¥27', '¥54')
        raw = raw.replace('102 (small blind) folded before Flop', '102 (small blind) lost')
        self.parse(raw)
        raw = raw.replace('101 collected', '104 collected')
        raw = raw.replace('[As Ah] and won (¥54)', '[As Ah] and lost')
        raw = raw.replace('[Ks Kh] and lost', '[Ks Kh] and won (¥54)')
        self.reject(raw, 'ineligible_award')

    def test_ante_observer_and_no_straddle(self):
        text = walk().replace('Dealt to 101 [As Ah]\n', '').replace('104: posts straddle ¥4\n', '')
        text = text.replace('101: folds\n102: folds\n103: folds', '104: folds\n101: folds\n102: folds')
        text = text.replace('104 collected', '103 collected', 1)
        text = text.replace('103 (big blind) folded before Flop\nSeat 4: 104 collected (¥7)',
                            '103 (big blind) collected (¥7)\nSeat 4: 104 folded before Flop')
        antes = ''.join(f'{i}: posts the ante ¥1\n' for i in (101, 102, 103, 104))
        text = text.replace('102: posts small', antes + '102: posts small')
        _, seats, moves = self.parse(text)
        self.assertTrue(all(s[3] is None for s in seats))
        self.assertEqual([s[4] for s in seats], [-1, -2, 4, -1])
        self.assertEqual([m['total'] for m in moves[:6]], [0, 0, 0, 0, 1, 2])
        self.reject(text.replace('104: posts the ante ¥1\n', ''), 'invalid_ante')

    def test_multiple_awards(self):
        text = allin().replace('101 collected ¥27', '101 collected ¥13.50 from pot\n104 collected ¥13.50')
        text = text.replace('won (¥27)', 'won (¥13.50)').replace('and lost', 'and won (¥13.50)')
        text = text.replace('2c 3d 7s', '5d 6d 7d').replace('9h', '9d')
        _, seats, _ = self.parse(text)
        self.assertEqual([s[4] for s in seats], [1.5, -1, -2, 1.5])

    def test_reject_non_pkng_and_bad_seats(self):
        for old, new, code in (
            (' CNY', ' USD', 'unsupported_header'),
            (' UTC', ' ET', 'unsupported_header'),
            ('2026/01', '2026/13', 'invalid_time'),
            ('PKNG', 'PMS', 'unsupported_table'),
            ('¥12 in chips', '¥1.234 in chips', 'invalid_amount'),
            ('Seat 4: 104', 'Seat 4: 103', 'invalid_seat'),
            ('Seat 4: 104', 'Seat 3: 104', 'invalid_seat'),
            ('#1 is the button', '#5 is the button', 'invalid_seat'),
            ('posts small blind ¥1', 'posts small blind ¥0.8', 'invalid_blinds'),
            ('posts straddle ¥4', 'posts straddle ¥6', 'unsupported_post'),
        ):
            with self.subTest(old=old):
                self.reject(walk().replace(old, new, 1), code)

    def test_reject_missing_and_illegal_actions(self):
        for old, new, code in (
            ('102: folds\n', '', 'action_order'),
            ('103: folds\n104: calls', '104: calls', 'action_order'),
            ('102: folds', '102: checks', 'invalid_check'),
            ('102: folds', '102: calls ¥-1', 'invalid_amount'),
            ('102: folds', '105: folds', 'unknown_player'),
            ('102: folds', '102: dances', 'unknown_action'),
            ('raises ¥16', 'raises ¥12', 'invalid_raise'),
            ('calls ¥8', 'calls ¥20', 'invalid_call'),
            ('calls ¥8 and is all-in', 'calls ¥8', 'invalid_call'),
            ('calls ¥8', 'calls ¥7', 'allin_mismatch'),
            ('calls ¥8', 'calls ¥9', 'over_stack'),
            ('104: calls ¥8 and is all-in\n', '', 'missing_action'),
            ('104: calls', '103: folds\n104: calls', 'unexpected_action'),
            ('*** SHOW DOWN ***\n', '', 'invalid_showdown'),
        ):
            with self.subTest(old=old, new=new):
                self.reject(allin().replace(old, new, 1), code)

    def test_reject_bad_cards_or_summaries(self):
        for old, new, code in (
            ('shows [As Ah]', 'shows [Ad Ac]', 'card_conflict'),
            ('Ks Kh', 'As Kh', 'card_conflict'),
            ('Ks Kh', 'Ks Ks', 'card_conflict'),
            ('Ks Kh', '2c Kh', 'card_conflict'),
            ('TURN *** [2c', 'TURN *** [2s', 'invalid_street'),
            ('Board [2c', 'Board [2s', 'board_mismatch'),
            ('won (¥27)', 'won (¥25)', 'summary_award'),
            ('Seat 4: 104 showed', 'Seat 4: 101 showed', 'summary_seat'),
            ('folded before Flop', 'folded on the Turn', 'summary_fold'),
            (' | Rake ¥0', '', 'missing_total'),
        ):
            with self.subTest(old=old):
                self.reject(allin().replace(old, new), code)

    def test_reject_unreconciled_money(self):
        refund = 'Uncalled bet (¥8) returned to 101\n'
        self.reject(allin().replace(refund, ''), 'missing_refund')
        self.reject(allin().replace(refund, refund * 2), 'refund_mismatch')
        self.reject(allin().replace('returned to 101', 'returned to 104'), 'refund_mismatch')
        self.reject(allin().replace('bet (¥8)', 'bet (¥7)'), 'refund_mismatch')
        self.reject(allin().replace('Total pot ¥27', 'Total pot ¥28'), 'pot_mismatch')
        self.reject(allin().replace('Rake ¥0', 'Rake ¥1'), 'award_mismatch')


if __name__ == '__main__':
    unittest.main()
