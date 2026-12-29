"""Synthetic cash hands covering big blind antes and forced short antes."""
from contextlib import closing
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [os.environ.get('EUBOULIA_TEST_APP', str(HERE.parent / 'app')), str(HERE)]
import allin
import identity_bridge
import multi_card
import multi_store
import store
import wpk_import
from multi_runouts_test import sample


BBA = """PokerStars Hand #3500: Hold'em No Limit ($1/$2 USD) - 2026/01/01 12:00:00 UTC
Table 'Orchid' 3-max Seat #1 is the button
Seat 1: 101 ($20 in chips)
Seat 2: 102 ($20 in chips)
Seat 3: 103 ($23 in chips)
103: posts the ante $3
102: posts small blind $1
103: posts big blind $2
*** HOLE CARDS ***
101: raises $18 to $20 and is all-in
102: folds
103: calls $18 and is all-in
*** FLOP *** [2s 4c 7d]
*** TURN *** [2s 4c 7d] [9h]
*** RIVER *** [2s 4c 7d 9h] [Th]
*** SHOWDOWN ***
101 collected $44 from pot
*** SUMMARY ***
Total pot $44 | Rake $0
Board [2s 4c 7d 9h Th]
Seat 1: 101 (button) showed [Ah Ad] and won ($44)
Seat 2: 102 (small blind) folded before Flop
Seat 3: 103 (big blind) showed [Kh Kd] and lost"""

SHORT = """PokerStars Hand #3501: Hold'em No Limit ($1/$2 USD) - 2026/01/01 12:00:01 UTC
Table 'Orchid' 3-max Seat #1 is the button
Seat 1: 101 ($0.25 in chips)
Seat 2: 102 ($2.50 in chips)
Seat 3: 103 ($2.50 in chips)
101: posts ante $0.25 and is all-in
102: posts ante $0.50
103: posts ante $0.50
102: posts small blind $1
103: posts big blind $2 and is all-in
*** HOLE CARDS ***
102: calls $1 and is all-in
*** FLOP *** [2s 4c 7d]
*** TURN *** [2s 4c 7d] [9h]
*** RIVER *** [2s 4c 7d 9h] [Th]
*** SHOWDOWN ***
101 collected $0.75 from pot
102 collected $4.50 from pot
*** SUMMARY ***
Total pot $5.25 | Rake $0
Board [2s 4c 7d 9h Th]
Seat 1: 101 (button) showed [Ah Ad] and won ($0.75)
Seat 2: 102 (small blind) showed [Kh Kd] and won ($4.50)
Seat 3: 103 (big blind) showed [Qh Qd] and lost"""


def export(text, room):
    if room == 'PMS':
        return text.replace('Orchid','PMS999').replace(' USD)',')').replace(' UTC\n','\n')
    if room == 'PKNG':
        return text.replace('Orchid','PKNG999').replace('USD','CNY').replace('$','¥').replace('SHOWDOWN','SHOW DOWN')
    return text


def parse(text, room='PokerStars'):
    raw = export(text, room)
    assert wpk_import.classify(raw) == room
    return wpk_import.parse(raw,room)[0]


def fair(hands, face, dead=()):
    return (1/len(hands),)*len(hands)


class Antes(unittest.TestCase):
    def test_one_big_blind_ante_and_no_side_pot(self):
        late = BBA.replace('103: posts the ante $3\n','').replace(
            '*** HOLE CARDS ***','103: posts ante $3\n*** HOLE CARDS ***')
        for room in ('PokerStars','PKNG','PMS'):
            for text in (BBA, late):
                with self.subTest(room=room,late=text==late):
                    hand,_,seats,_ = parse(text,room)
                    raw = store.unpack(hand[4])
                    self.assertEqual(hand[7],44)
                    self.assertEqual({s[1]:s[4] for s in seats},{1:24,2:-1,3:-23})
                    live = {s[1]:(s[3],s[4]) for s in seats if s[5]}
                    info = {}
                    with patch.object(allin.evmath,'equity',side_effect=fair):
                        values, status = allin.evaluate(raw,live,hand[3],0,info,cash_antes=True)
                    self.assertEqual(status,'preflop')
                    self.assertEqual(values,{1:2,3:-1})
                    self.assertNotIn('pots',info)

    def test_forced_short_ante_has_only_the_main_pot(self):
        for room in ('PokerStars','PKNG','PMS'):
            with self.subTest(room=room):
                hand,_,seats,_ = parse(SHORT,room)
                self.assertEqual({s[1]:s[4] for s in seats},{1:.5,2:2,3:-2.5})
                raw = store.unpack(hand[4])
                live = {s[1]:(s[3],s[4]) for s in seats if s[5]}
                info = {}
                with patch.object(allin.evmath,'equity',side_effect=fair):
                    values, status = allin.evaluate(raw,live,hand[3],0,info,cash_antes=True)
                self.assertEqual(status,'preflop')
                self.assertEqual(values,{1:0,2:0,3:0})
                self.assertEqual([x['netPot'] for x in info['pots']],[.75,4.50])
                self.assertEqual(set(info['pots'][1]['shares']),{2,3})

    def test_big_blind_ante_with_multiple_runouts(self):
        text = (sample().replace('Sage ($100', 'Sage ($103')
                .replace('Opal: posts small', 'Sage: posts ante $3\nOpal: posts small')
                .replace('pot $200', 'pot $203').replace('97.76','99.26').replace('97.77','99.27'))
        hand,_,_,_ = wpk_import.parse(text,'PMS')[0]
        self.assertEqual(hand[7],203)

    def test_big_blind_ante_belongs_to_main_pot_only(self):
        # Three 5-unit commitments plus the 3-unit BBA make the main pot.
        # The two deeper players compete separately for 2 x (20 - 5).
        text = (BBA.replace('102 ($20', '102 ($5')
                .replace('102: folds', '102: calls $4 and is all-in')
                .replace('101 collected $44', '102 collected $18 from pot\n101 collected $30')
                .replace('Total pot $44','Total pot $48')
                .replace('[Ah Ad] and won ($44)', '[Ks Kd] and won ($30)')
                .replace('folded before Flop','showed [Ah Ad] and won ($18)')
                .replace('[Kh Kd]', '[Qs Qd]'))
        for room in ('PokerStars','PKNG','PMS'):
            with self.subTest(room=room):
                hand,_,seats,_ = parse(text,room)
                live = {s[1]:(s[3],s[4]) for s in seats if s[5]}
                info = {}
                with patch.object(allin.evmath,'equity',side_effect=fair):
                    values, status = allin.evaluate(store.unpack(hand[4]),live,hand[3],0,info,cash_antes=True)
                self.assertEqual(status,'preflop')
                self.assertEqual(values,{1:1,2:1,3:-2})
                self.assertEqual([x['netPot'] for x in info['pots']],[18,30])
                self.assertEqual(set(info['pots'][1]['shares']),{1,3})
                self.assertEqual(info['paid'],{1:20,2:5,3:23})
                with self.assertRaisesRegex(ValueError,'ineligible_award'):
                    parse(text.replace('$18 from', '$19 from').replace('($18)', '($19)')
                          .replace('$30 from', '$29 from').replace('($30)', '($29)'), room)

    def test_ante_metadata_and_call_price(self):
        with closing(store.connect(':memory:')) as db, patch.object(allin.evmath,'equity',side_effect=fair):
            multi_store.initialize(db)
            db.execute("INSERT INTO batches(id,filename,status,added) VALUES (1,'sample','done',2)")
            for raw in (BBA,SHORT):
                hand,cur,zone = wpk_import.parse(raw,'PokerStars')
                self.assertEqual(multi_store.save(db,1,raw,hand,cur,zone,[]),'added')
            # The big blind must still call 18, not 15. The ante has already
            # entered the pot and the BB's sunk cost.
            self.assertEqual(tuple(db.execute('SELECT before,sunk FROM multi_quick WHERE hid=1 AND seat=3').fetchone()),
                             (2600,500))
            self.assertFalse(db.execute('SELECT 1 FROM multi_quick WHERE hid=2 AND seat=1').fetchone())
            identity_bridge.bind_views(db)
            scope = identity_bridge.scope_for(db,{})
            types = multi_card.calculate(db,scope,0)['tableTypes']
            self.assertEqual({(row['anteKind'],row['ante']) for row in types},{('bb',1.5),('mixed',None)})

    def test_reject_unproven_ante_and_side_awards(self):
        cases = [
            (BBA.replace('103: posts the ante', '102: posts the ante'), 'invalid_ante'),
            (BBA.replace('103: posts the ante $3', '103: posts ante $2\n103: posts ante $1'), 'invalid_post'),
            (BBA.replace('103: posts big blind $2\n',''), 'invalid_blinds'),
            (BBA.replace('103: calls $18 and is all-in','103: calls $15'), 'invalid_call'),
            (BBA.replace('Total pot $44','Total pot $41'), 'pot_mismatch'),
            (SHORT.replace('102: posts ante $0.50\n',''), 'invalid_ante'),
            (SHORT.replace('101 ($0.25','101 ($0.26'), 'allin_mismatch'),
            (SHORT.replace('101 ($0.25','101 ($0.26').replace('ante $0.25 and is all-in','ante $0.25'), 'invalid_ante'),
            (SHORT.replace('103 ($2.50','103 ($2.40').replace('103: posts ante $0.50','103: posts ante $0.40'), 'invalid_ante'),
            (SHORT.replace('0.75','0.76').replace('4.50','4.49'), 'ineligible_award'),
        ]
        for room in ('PokerStars','PKNG','PMS'):
            for i,(text,why) in enumerate(cases):
                with self.subTest(room=room,case=i),self.assertRaisesRegex(ValueError,'^'+why+'$'):
                    parse(text,room)


if __name__ == '__main__':
    unittest.main()
