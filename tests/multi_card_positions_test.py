"""Cross-check cash Popup and quick-filter opportunities on synthetic hands."""
import json
from pathlib import Path
import sys
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app' if (ROOT / 'app').is_dir() else ROOT))
import identity_bridge
import multi_card
import multi_quick
import multi_store
import quick
import store
import wpk_import


# Act first to last, independent of the seat ring used to build the fixture.
PLAIN = {
    2: 'BTN BB',
    3: 'BTN SB BB',
    4: 'CO BTN SB BB',
    5: 'HJ CO BTN SB BB',
    6: 'UTG HJ CO BTN SB BB',
    7: 'UTG LJ HJ CO BTN SB BB',
    8: 'UTG UTG+1 LJ HJ CO BTN SB BB',
    9: 'UTG UTG+1 UTG+2 LJ HJ CO BTN SB BB',
}
LIVE = {
    3: 'SB BB BTN/ST',
    4: 'BTN SB BB ST',
    5: 'CO BTN SB BB ST',
    6: 'HJ CO BTN SB BB ST',
    7: 'UTG HJ CO BTN SB BB ST',
    8: 'UTG LJ HJ CO BTN SB BB ST',
    9: 'UTG UTG+1 LJ HJ CO BTN SB BB ST',
}


def steal(site, n, live=False, ante=False, actor=0, jam=False, table='PKNG', button=1, cap=None):
    """Each player folds except one open. Refund only the unmatched raise."""
    ring = list(range(button,n+1)) + list(range(1,button))
    small, big = ring[:2] if n==2 else ring[1:3]
    posts = {small:1, big:2}
    if live:
        posts[ring[3%n]] = 4
    last = ring.index(next(reversed(posts)))
    order = ring[last+1:] + ring[:last+1]
    opener = order[actor]
    high, target = (4,8) if live else (2,6)
    pot = sum(posts.values()) + high - posts.get(opener,0) + n*ante
    lines = [f"PokerStars Hand #{site}: Hold'em No Limit (¥1/¥2 CNY) - 2026/01/01 12:00:00 UTC",
             f"Table '{table}Test' {cap or n}-max Seat #{button} is the button"]
    for i in range(1,n+1):
        amount = target+ante if i==opener and jam else 200
        lines.append(f'Seat {i}: 10{i} (¥{amount} in chips)')
    if ante:
        lines.extend(f'10{i}: posts the ante ¥1' for i in ring)
    for (i,value),kind in zip(posts.items(),('small blind','big blind','straddle')):
        lines.append(f'10{i}: posts {kind} ¥{value}')
    lines.extend(['*** HOLE CARDS ***',f'Dealt to 10{opener} [As Ks]'])
    for i in order:
        if i==opener:
            suffix=' and is all-in' if jam else ''
            lines.append(f'10{i}: raises ¥{target-high} to ¥{target}{suffix}')
        else:
            lines.append(f'10{i}: folds')
    lines.extend([f'Uncalled bet (¥{target-high}) returned to 10{opener}',
                  f'10{opener} collected ¥{pot} from pot','*** SUMMARY ***',f'Total pot ¥{pot} | Rake ¥0'])
    for i in range(1,n+1):
        outcome=f'collected (¥{pot})' if i==opener else 'folded before Flop'
        lines.append(f'Seat {i}: 10{i} {outcome}')
    text='\n'.join(lines)
    return text if table=='PKNG' else text.replace('¥','$').replace('CNY','USD')


FORCED_ALL_IN = """PokerStars Hand #110: Hold'em No Limit ($1/$2 USD) - 2026/01/01 12:00:00 ET
Table 'Test' 6-max Seat #1 is the button
Seat 1: Star ($200 in chips)
Seat 2: Comet ($200 in chips)
Seat 3: Moon ($2 in chips)
Comet: posts small blind $1
Moon: posts big blind $2 and is all-in
*** HOLE CARDS ***
Dealt to Star [As Ks]
Star: raises $4 to $6
Comet: calls $5
*** FLOP *** [Ah 7s 2c]
Comet: checks
Star: checks
*** TURN *** [Ah 7s 2c] [5d]
Comet: checks
Star: checks
*** RIVER *** [Ah 7s 2c 5d] [Qs]
Comet: checks
Star: checks
*** SHOW DOWN ***
Star: shows [As Ks]
Comet: shows [Jh Tc]
Moon: shows [6c 6d]
Star collected $14 from pot
*** SUMMARY ***
Total pot $14 | Rake $0
Board [Ah 7s 2c 5d Qs]
Seat 1: Star showed [As Ks] and won ($14)
Seat 2: Comet showed [Jh Tc] and lost
Seat 3: Moon showed [6c 6d] and lost"""


class CashPopup(unittest.TestCase):
    def setUp(self):
        self.db=store.connect(':memory:')
        self.addCleanup(self.db.close)
        multi_store.initialize(self.db)
        self.batch=self.db.execute("INSERT INTO batches(filename,status,added) VALUES('test','done',1)").lastrowid

    def ingest(self,*hands):
        with self.db:
            for text in hands:
                flags=[]
                data=wpk_import.parse(text,wpk_import.classify(text),repairs=flags)
                self.assertEqual(multi_store.save(self.db,self.batch,text,*data,flags),'added')
        identity_bridge.bind_views(self.db)

    def card(self,table_type='',**scope):
        return multi_card.calculate(self.db,identity_bridge.scope_for(self.db,scope),0,table_type)

    def counts(self,spot,action='',**data):
        result=quick.calculate(self.db,identity_bridge.scope_for(self.db,{}),dict(spot=spot,action=action,**data))
        a=result['groups'][0].get(0,{})
        return [a.get('hits',0),a.get('n',0)]

    def test_all_layouts_with_and_without_antes(self):
        texts=[]
        expected={}
        for table,source in [('PKNG','WPK'),('PMS','PMS'),('Star','PokerStars')]:
            for live,cases in ((False,PLAIN),(True,LIVE)):
                for n,seats in cases.items():
                    for ante in (False,True):
                        order=seats.split()
                        for actor in range(n-1):
                            texts.append(steal(len(texts)+1,n,live,ante,actor,table=table,button=n))
                        expected[source,n,live,ante]=order
        self.ingest(*texts)
        total=self.card()
        self.assertEqual(total['n'],len(texts))
        self.assertEqual(len(total['tableTypes']),len(expected))
        for row in total['tableTypes']:
            n=row['dealt']
            with self.subTest(row=row):
                order=expected[row['site'],n,bool(row['straddle']),bool(row['ante'])]
                card=self.card(row['id'])
                self.assertEqual(card['positions'],order)
                self.assertEqual(card['n'],n-1)
                self.assertEqual(card['players'],n*(n-1))
                self.assertEqual(card['stealPositions'],[p for p in order if p in ('CO','BTN','SB')])
                pairs=[p+'.'+o for j,p in enumerate(order) if p in ('SB','BB','ST','BTN/ST')
                       for o in order[:j] if o in ('CO','BTN','SB','BB')]
                self.assertEqual(card['blindPairs'],pairs)
                for pair in pairs:
                    self.assertEqual(card['stats']['blind.'+pair+'.fold'],[1,1])
                    self.assertEqual(card['stats']['blind.'+pair+'.raise'],[0,1])
                for i,p in enumerate(order):
                    self.assertEqual(card['stats']['vpip.'+p],[int(i<n-1),n-1])
                    self.assertEqual(card['stats']['pfr.'+p],[int(i<n-1),n-1])
                    self.assertEqual(card['stats'].get('three.'+p,[0,0]),[0,i])
                    self.assertEqual(card['stats'].get('rfi.'+p,[0,0]),[int(i<n-1),n-i-1])
        for spot,action,metric in [('open','RFI','rfi'),('steal','Steal','steal'),('vs','3-Bet','three')]:
            self.assertEqual(self.counts(spot,action),total['stats'][metric])
        for pair in total['blindPairs']:
            defender,opener=pair.split('.')
            self.assertEqual(self.counts('blind','Fold',me=[defender],opp=[opener]),
                             total['stats']['blind.'+pair+'.fold'])

    def test_nine_max_short_tables_and_legacy_descriptor(self):
        self.ingest(steal(101,2,cap=9),steal(102,8,cap=9,ante=True),
                    steal(103,8,cap=9,live=True),steal(104,9))
        card=self.card()
        self.assertEqual(len(card['tableTypes']),4)
        for row in card['tableTypes']:
            self.assertEqual(row['maxSeats'],9)
            roles=(LIVE if row['straddle'] else PLAIN)[row['dealt']].split()
            self.assertEqual(self.card(row['id'])['positions'],roles)
        self.assertEqual(self.counts('vs',me=['UTG+1']),[2,2])
        self.assertEqual(self.counts('vs',me=['UTG+2']),[1,1])
        # Simulate the preview's unstraddled 8-handed seat naming. Leave
        # the 9-handed UTG+2 and all straddled seats as originally dealt.
        legacy=store.connect(':memory:')
        self.addCleanup(legacy.close)
        self.db.backup(legacy)
        self.db=legacy
        with self.db:
            self.db.execute("UPDATE main.seats SET position='UTG+2' WHERE hid=2 AND position='UTG+1'")
            self.db.execute('ALTER TABLE main.hands DROP COLUMN hud')
        multi_store.upgrade(self.db)
        self.db.multi=True
        identity_bridge.bind_views(self.db)
        self.assertEqual(self.counts('vs',me=['UTG+1']),[2,2])
        self.assertEqual(self.counts('vs',me=['UTG+2']),[1,1])
        before=self.db.total_changes
        multi_store.upgrade(self.db)
        self.assertEqual(self.card(),card)
        self.assertEqual(self.db.total_changes,before)

    def test_indexed_table_filter_and_blind_response_need_no_raw_hand(self):
        self.ingest(steal(101,3,live=True,ante=True),steal(102,8,True,False,6))
        self.db.execute("UPDATE main.hands SET raw=X'00'")
        card=self.card()
        self.assertEqual(card['players'],11)
        for row in card['tableTypes']:
            selected=self.card(row['id'])
            three=row['dealt']==3
            self.assertEqual((row['ante'],row['straddle']),(.5 if three else 0,2))
            self.assertEqual(selected['players'],row['dealt'])
            self.assertEqual(selected['n'],1)
            pair='BTN/ST.SB' if three else 'ST.BB'
            self.assertEqual(selected['stats']['blind.'+pair+'.fold'],[1,1])
        self.assertEqual(self.card('absent')['n'],0)

    def test_free_fold_does_not_create_a_bet_or_a_call_opportunity(self):
        # A PKNG hand where the opener folds free after ST checks. The
        # summary and pot identify the unique missing action.
        hand=steal(101,8,live=True).partition('104: folds')[0]
        hand+='104: calls ¥4\n*** FLOP *** [7s 2h 2c]\n104: checks\n104 collected ¥19 from pot\n'
        hand+='*** SUMMARY ***\nTotal pot ¥19 | Rake ¥0\nBoard [7s 2h 2c]\n'
        hand+='\n'.join(f'Seat {i}: 10{i} '+{4:'collected (¥19)',5:'lost'}.get(i,'folded before Flop')
                        for i in range(1,9))
        self.ingest(hand)
        self.assertIn('flop_fold:5',self.db.execute('SELECT repairs FROM hands').fetchone()[0])
        stats=self.card(positions=['UTG'])['stats']
        self.assertNotIn('srp.fold.flop',stats)
        self.assertNotIn('srp.line.C',stats)
        self.assertNotIn('srp.cbet.flop',stats)
        self.assertEqual(self.counts('c1',stage=1,me=['UTG']),[0,0])
        self.assertEqual(self.counts('any1','Fold',stage=1,me=['UTG']),[1,1])
        blob=self.db.execute('SELECT events FROM card_index').fetchone()[0]
        events=json.loads(zlib.decompress(blob))
        events['5'].extend([['srp.fold.flop',1,4],['srp.line.C',0,4]])
        self.db.execute('UPDATE card_index SET events=?',(zlib.compress(json.dumps(events).encode()),))
        self.db.execute('UPDATE multi_quick SET spots=spots | ? WHERE stage=1 AND seat=5',(multi_quick.CB,))
        self.assertEqual(self.card(positions=['UTG'])['stats'],stats)
        self.assertEqual(self.counts('c1',stage=1,me=['UTG']),[0,0])

    def test_missing_co_does_not_turn_lj_into_co(self):
        hand=steal(101,8,live=True).replace('108: folds\n','').replace('108 folded before Flop','108 lost')
        self.ingest(hand)
        card=self.card(positions=['LJ'])
        self.assertEqual(card['positions'],'UTG LJ HJ BTN SB BB ST'.split())
        self.assertTrue(all('.CO' not in key for key in card['blindPairs']))
        self.assertEqual(card['stats']['three.LJ'],[0,1])
        self.assertEqual(card['tableTypes'][0]['dealt'],7)
        self.assertEqual(card['tableTypes'][0]['maxSeats'],8)

    def test_all_in_raiser_leaves_no_last_blind_reraise(self):
        self.ingest(steal(101,2,ante=True,jam=True),steal(102,3,True,True,1,True))
        for defender,opener in [('BB','BTN'),('BTN/ST','BB')]:
            key='blind.'+defender+'.'+opener
            stats=self.card(positions=[defender])['stats']
            self.assertEqual(stats[key+'.fold'],[1,1])
            self.assertNotIn(key+'.raise',stats)
            self.assertEqual(self.counts('blind','3-Bet',me=[defender],opp=[opener]),[0,0])
        # Pre-fix blobs logged an impossible 0/1 raise when the opener
        # was all-in and there was no one left to contest a side pot.
        blob=self.db.execute('SELECT events FROM card_index WHERE hid=1').fetchone()[0]
        events=json.loads(zlib.decompress(blob))
        events['2'].append(['blind.BB.BTN.raise',0,1])
        self.db.execute('UPDATE card_index SET events=? WHERE hid=1',(zlib.compress(json.dumps(events).encode()),))
        self.assertNotIn('blind.BB.BTN.raise',self.card()['stats'])

    def test_forced_all_in_third_player_is_not_heads_up(self):
        self.ingest(FORCED_ALL_IN)
        for legacy in (False,True):
            if legacy:
                blob=self.db.execute('SELECT events FROM card_index').fetchone()[0]
                events=json.loads(zlib.decompress(blob))
                for seat,rival in [(1,2),(2,1)]:
                    events[str(seat)].extend([['hu',1,rival],['srp.bet.flop',0,rival]])
                self.db.execute('UPDATE card_index SET events=?',(zlib.compress(json.dumps(events).encode()),))
            card=self.card()
            self.assertEqual(card['hu'],0)
            self.assertEqual(card['stats']['vpip'],[2,2])
            self.assertEqual(card['stats']['wtsd'],[3,3])
            for s in [card,self.card(positions=['BTN'])]:
                self.assertNotIn('srp.bet.flop',s['stats'])
                self.assertEqual(s['hu'],0)
            self.assertEqual(self.counts('any1',stage=1),[0,0])


if __name__=='__main__':
    unittest.main()
