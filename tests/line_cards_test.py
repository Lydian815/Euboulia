"""Standalone line card tests. Add --native 100000 in an x64 MSVC developer shell.

The optional differential test compiles the actual query translation unit into
a temporary command-line program. No player data, database or app DLL required.
"""
import argparse
from collections import Counter
from functools import lru_cache
from itertools import combinations
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
import line_cards as cards

DECK = [r + s for r in '23456789TJQKA' for s in 'cdhs']
STRAIGHTS = [set('A2345')] + [set('23456789TJQKA'[i:i + 5]) for i in range(9)]
TURN = 'Ks 7d 2c 3h'


def classify(hole, board=TURN, target=None):
    return cards.classify(hole.split(), board.split(), (target or board).split())


def best_five(hand):
    """Traditional strength oracle using exactly five cards."""
    counts = sorted(Counter(c[0] for c in hand).values(), reverse=True)
    straight = {c[0] for c in hand} in STRAIGHTS
    flush = len({c[1] for c in hand}) == 1
    if straight and flush:
        return 9
    if counts[0] == 4:
        return 8
    if counts == [3, 2]:
        return 7
    if flush:
        return 6
    if straight:
        return 5
    if counts[0] == 3:
        return 4
    return 3 if counts[1] == 2 else counts[0]


class LineCards(unittest.TestCase):
    def test_turn_profile(self):
        samples = {
            'Ah Ac': 'overpair', 'As Kc': 'tptk', 'Kc Qd': 'tpsk', 'Jh Kh': 'tp3k',
            'Kh 5d': 'tpwk', 'Qs Qh': 'weak_pair', '8c 7h': 'weak_pair',
            '6s 5s': 'gutshot', '9s 8s': 'air', 'As 9h': 'ace_high',
        }
        for hand, profile in samples.items():
            self.assertEqual(classify(hand)['hand_profile'], profile, hand)
        self.assertEqual(classify('As Kc', 'Ah Qh 4h')['hand_detail'], 'tptk')
        self.assertEqual(classify('Kc Jh', 'Ks Qh 2d')['hand_detail'], 'tpsk')
        self.assertEqual(classify('Qs Qh')['hand_detail'], 'pocket_second')
        self.assertEqual(classify('8c 7h')['hand_detail'], 'middle_pair')
        self.assertEqual(classify('8c 2h')['hand_profile'], 'weak_pair')
        self.assertEqual(classify('5h 5d', 'Ad Qh 9c 8c 2s')['hand_profile'], 'weak_pair')
        self.assertEqual(classify('9c 8d', 'Ad Qh 2c 2s')['hand_profile'], 'board_pair')

    def test_detail(self):
        examples = [
            ('Ah Ac', TURN, 'overpair_aa'), ('Ks Kh', 'Jd 4d 2c', 'overpair_kk'),
            ('Qd Qh', 'Jd 4d 2c', 'overpair_qq'), ('8s 8h', '6s 5s 3h', 'overpair_low'),
            ('6c 6d', TURN, 'pocket_third'), ('8h 8d', 'Ad Qh 9c 4c', 'pocket_fourth'),
            ('5h 5d', 'Ad Qh 9c 8c 2s', 'pocket_fifth'), ('3h 3d', 'Ad Qh 9c', 'pocket_under'),
            ('3c 9d', TURN, 'third_pair'), ('3c 9d', TURN + ' Jh', 'fourth_pair'),
            ('2d 9c', TURN, 'bottom_pair'), ('7c 7h', TURN, 'set'),
            ('7c Qh', '7d 7h 6s', 'trips'), ('Kc Qh', '7d 7h 7s', 'trips_board'),
            ('Kh 7s', TURN, 'top_two'), ('3s 7s', TURN, 'two_pair'),
            ('Kc Jd', '7s 7c 3d', 'board_pair'), ('Kc Jd', '7s 7c 3d Kh', 'paired_plus_pair'),
            ('6h 6s', '7s 7c 3d Kh', 'paired_plus_pocket'),
            ('2h 2c', '7s 7c 3d 3s Kh', 'board_two_pair'),
            ('7s 7c', '7h 3h 3s 3d', 'full_house'),
            ('As 5c', '2h 3s 4d', 'straight'), ('Ac 5c', '2c 3c 4c', 'straight_flush'),
        ]
        for hole, board, detail in examples:
            self.assertEqual(classify(hole, board)['hand_detail'], detail, (hole, board))

    def test_draws(self):
        cases = [
            ('6s 5s', TURN, 'gutshot'),  # Only a four completes a straight.
            ('6s 5s', 'Ks 7d 4c 3h', 'no_direct_draw'),  # Already a straight.
            ('6s 5s', 'Ks 7d 4c', 'open_ended'), ('7s 9c', '5h 8c Js', 'double_gutshot'),
            ('As Kh', '2c 3d 4h', 'one_ended'), ('Ac Qc', 'Jc Th 2h', 'gutshot'),
            ('8c 2h', 'Td Jh Qs Kc', 'no_direct_draw'),  # Nine plays the board.
            ('Jh 2c', '6h 7d 8s 9c', 'gutshot'),  # Ten improves on the board.
            ('Kh Kd', '2s 4s 6s 8s', 'no_direct_draw'), ('Ks Kd', '2s 4s 6s', 'flush_draw'),
            ('Ks 9s', '7s 8d 6s', 'combo_draw'), ('Ks 9s', '7s 8d 6s 9d Ac', 'unknown'),
        ]
        for hole, board, direct in cases:
            self.assertEqual(classify(hole, board)['draw_class'], direct, (hole, board))
        self.assertEqual(cards.strength(['Ks','9s'], '7s 8d 6s'.split())[1],
                         ['flush_draw', 'open_ended', 'combo_draw'])
        self.assertEqual(cards.strength(['Kh','Kd'], '2s 4s 6s'.split())[1], ['none'])
        self.assertEqual(cards.strength(['Qh','9h'], '2s 4s 6c'.split())[1], ['none'])
        self.assertEqual(classify('Kh Kd', '2s 4s 6s')['draw_class'], 'no_direct_draw')

    def test_visibility_and_time(self):
        self.assertEqual(set(cards.classify([], [], []).values()), {'unknown'})
        for hole in ('', '9h 9h', 'Ks Ah'):
            observed = classify(hole)
            self.assertEqual(observed['hand_profile'], 'unknown')
            self.assertEqual(observed['straight_density'], 'density_2')
        for river, runout in [('Kd', 'board_paired'), ('Qd', 'brick'), ('4c', 'straight_completed')]:
            result = classify('6d 5h', TURN, TURN + ' ' + river)
            self.assertEqual(result['hand_profile'], 'gutshot')
            self.assertEqual(result['straight_combos'], 'straight_combos_0')
            self.assertEqual(result['runout'], runout)
        both = classify('', '6h 7h 8c 9s', '6h 7h 8c 9s Th')
        self.assertEqual(both['runout'], 'flush_completed')
        self.assertEqual(both['straight_change'], 'board_straight')
        self.assertEqual(classify('', '8c 2h Td Jh')['straight_change'], 'straight_new')
        self.assertEqual(classify('', '6s 8h Td Jc')['straight_change'], 'straight_more')
        self.assertEqual(classify('', 'Ac 2s 3d 5h')['straight_change'], 'four_to_straight')
        self.assertEqual(classify('', 'Ac 2s 3d 5h 3h')['straight_change'], 'straight_unchanged')

    def test_unpaired_turn_straight_outs(self):
        """Every four-distinct-rank turn and two different hole ranks, ignoring suits."""
        @lru_cache(None)
        def highest(rs):
            low = rs | {1} if 14 in rs else rs
            return max((r for r in range(5, 15) if set(range(r-4, r+1)) <= low), default=0)

        expected = {None: 0, 'open_ended': 2, 'double_gutshot': 2, 'gutshot': 1, 'one_ended': 1}
        ranks = frozenset(range(2, 15))
        for board in combinations(ranks, 4):
            public = frozenset(board)
            for hole in combinations(ranks, 2):
                all_ranks = public.union(hole)
                if highest(all_ranks):
                    continue
                outs = sum(highest(all_ranks | {r}) > highest(public | {r}) for r in ranks - all_ranks)
                direct = cards._straight_draw(all_ranks, public, False)
                self.assertEqual(expected[direct], outs, (board, hole, direct))

    def test_connectivity(self):
        connected = cards.texture('As Qh Kd'.split())
        heavy = cards.texture('6s 8h Td Jc'.split())
        self.assertIn('connected', connected)
        self.assertNotIn('straight_heavy', connected)
        self.assertNotIn('connected', heavy)
        self.assertIn('straight_heavy', heavy)
        self.assertIn('four_connected', cards.texture('Ac 2s 3h 4d'.split()))
        self.assertNotIn('four_connected', cards.texture('Ac 2s 3h 5d'.split()))
        self.assertEqual(classify('', 'Ks Ac 2d')['straight_run'], 'run_2')
        self.assertEqual(classify('', '6s 8h Td')['straight_run'], 'run_1')
        self.assertEqual(classify('', '6s 8h Td')['straight_density'], 'density_3')

    def test_combos_by_physical_enumeration(self):
        rng = random.Random(1094)
        boards = ['2h 3d 4s 5c', 'As 2d 3h 4h', '7s 8c 9h', '2c 3d 4s 5h 6c', '2c 2d 4s 5h 6c']
        boards.extend(' '.join(rng.sample(DECK, 3 + i % 3)) for i in range(250))
        for text in boards:
            board = text.split()
            ranks = {c[0] for c in board}
            total = 0
            for a, b in combinations(set(DECK).difference(board), 2):
                hand = ranks | {a[0], b[0]}
                total += any(w <= hand for w in STRAIGHTS)
            self.assertEqual(classify('', text)['straight_combos'], f'straight_combos_{total}', text)

    def test_traditional_strength(self):
        rng = random.Random(2008)
        for i in range(5000):
            hand = rng.sample(DECK, 5 + i % 3)
            expected = max(map(best_five, combinations(hand, 5)))
            self.assertEqual(cards.strength(hand[:2], hand[2:])[0], cards.MADE[expected], hand)


HARNESS = r"""
#include "euquery.cpp"
#include <iostream>
int main(){
    using namespace view;
    U obs, target, a, b;
    while(std::cin >> obs >> target >> a >> b){
        Dims dims;
        Request req{};
        req.group=(1u<<lineDimensions)-1;
        req.retrospective=1;
        Seat seat{};
        seat.hole=uint16_t(a|(b<<8));
        Extra extra{};
        for(int i=0;i<5;i++){
            U x; std::cin >> x;
            extra.board[3*i]="23456789TJQKA"[(x-1)/4];
            extra.board[3*i+1]="cdhs"[(x-1)%4];
            if(i<4)extra.board[3*i+2]=' ';
        }
        if(!dimensions(dims,req,seat,extra,obs,1,target))return 1;
        std::cout<<dims.board<<' '<<dims.value[1]<<' '<<dims.draw;
        for(U i=10;i<lineDimensions;i++)std::cout<<' '<<dims.value[i];
        std::cout<<'\n';
    }
}
"""


def differential(count):
    vendor = ROOT / 'deps' / 'vendor'
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, 'check.cpp').write_text(HARNESS, encoding='ascii')
        subprocess.run(['cl.exe', '/nologo', '/O2', '/W4', '/std:c++17', '/EHsc', '/utf-8', '/MT',
                        '/I', str(ROOT / 'src'), '/I', str(vendor), 'check.cpp',
                        str(vendor / 'zstd.lib'), 'bcrypt.lib'], cwd=tmp, check=True)
        rng = random.Random(104)
        inputs = []
        for i in range(count):
            a, b, *community = rng.sample(range(1, 53), 7)
            observe = 0 if i % 53 == 0 else i % 3 + 1
            target = rng.randint(observe, 3)
            if i % 97 == 0:
                a = b = 0
            inputs.append((observe, target, a, b, *community))
        lines = ''.join(' '.join(map(str, row)) + '\n' for row in inputs)
        data = subprocess.run([str(Path(tmp, 'check.exe'))], input=lines, text=True,
                              cwd=tmp, stdout=subprocess.PIPE, check=True).stdout.splitlines()
    if len(data) != count:
        raise AssertionError(('native output length', len(data), count))
    codebooks = [dict(zip(labels, range(len(labels)))) for labels in cards.LABELS]
    for line, row in zip(data, inputs):
        observe, target, a, b, *ids = row
        board = [DECK[x - 1] for x in ids]
        hole = [DECK[a - 1], DECK[b - 1]] if a else []
        public = board[:observe + 2] if observe else []
        end = board[:target + 2] if target else []
        textures = cards.texture(public)
        made, draws = cards.strength(hole, public)
        dims = cards.classify(hole, public, end)
        expected = [sum(1 << cards.TEXTURES.index(x) for x in textures), cards.MADE.index(made),
                    sum(1 << cards.DRAWS.index(x) for x in draws)]
        expected.extend(book[dims[g]] for book, g in zip(codebooks, cards.GROUPS))
        if list(map(int, line.split())) != expected:
            raise AssertionError((hole, public, end, textures, made, draws, dims, expected, line))
    print(f'{count:,} seeded native/Python card comparisons passed.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--native', type=int, default=0)
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(LineCards)
    if not unittest.TextTestRunner().run(suite).wasSuccessful():
        sys.exit(1)
    if args.native:
        differential(args.native)
