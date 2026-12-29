"""Hold'em line dimensions. Only runout and straight_change see the target street.

The order in each vocabulary is the wire format shared with src/line_cards.h.
Multi-valued textures and draws are retained separately from disjoint classes.
"""
from collections import Counter
from functools import lru_cache

RANKS = '23456789TJQKA'
WINDOWS = (frozenset((14, 2, 3, 4, 5)),) + tuple(
    frozenset(range(high - 4, high + 1)) for high in range(6, 15))
TEXTURES = ('unknown paired double_paired trips_board monotone two_tone rainbow '
            'disconnected semi_connected connected straight_heavy flush_heavy four_connected').split()
MADE = ('unknown high_card one_pair two_pair three_of_a_kind straight flush '
        'full_house four_of_a_kind straight_flush').split()
DRAWS = ('unknown none flush_draw open_ended double_gutshot gutshot one_ended '
         'combo_draw backdoor_straight_draw backdoor_flush_draw').split()
GROUPS = ('hand_detail', 'hand_profile', 'draw_class', 'runout', 'straight_run',
          'straight_density', 'straight_combos', 'straight_change')
DETAIL = ('unknown ace_high king_high low_high overpair_aa overpair_kk overpair_qq '
          'overpair_low pocket_second pocket_third pocket_fourth pocket_under '
          'tptk tpsk tp3k tpwk middle_pair third_pair fourth_pair bottom_pair '
          'board_pair top_two two_pair board_two_pair paired_plus_pair paired_plus_pocket '
          'set trips trips_board straight flush full_house four_of_a_kind straight_flush pocket_fifth').split()
PROFILE = DETAIL + 'overpair air flush_draw open_ended double_gutshot gutshot one_ended combo_draw weak_pair'.split()
DIRECT = ['unknown', 'no_direct_draw', *DRAWS[2:8]]
RUNOUT = 'unknown brick board_paired flush_completed straight_completed'.split()
CHANGE = ('unknown straight_unchanged straight_new straight_more '
          'four_to_straight board_straight').split()
LABELS = (
    DETAIL, PROFILE, DIRECT, RUNOUT,
    ['unknown'] + [f'run_{n}' for n in range(1, 6)],
    ['unknown'] + [f'density_{n}' for n in range(1, 6)],
    ['unknown'] + [f'straight_combos_{n}' for n in range(1177)],
    CHANGE,
)


def _rank(card):
    return RANKS.index(card[0]) + 2


def _board_valid(board):
    return 3 <= len(board) <= 5 and len(set(board)) == len(board)


@lru_cache(maxsize=4096)
def _shape(rs, n):
    """Count each legal physical hole pair once, even if it makes several straights."""
    # Only A can wrap. K-A-2 is never three consecutive ranks.
    trail = run = int(14 in rs)
    for rank in range(2, 15):
        trail = trail + 1 if rank in rs else 0
        run = max(run, trail)
    gaps = {w - rs for w in WINDOWS}
    density = 5 - min(map(len, gaps))
    remaining = 52 - n
    if density == 5:
        return run, density, remaining * (remaining - 1) // 2, 0
    singles = set().union(*(g for g in gaps if len(g) == 1))
    pairs = sum(len(g) == 2 and g.isdisjoint(singles) for g in gaps)
    # Each missing rank still has all four suits. Count all pairs containing
    # any one-card completion, then only two-card completions not already covered.
    k = 4 * len(singles)
    combos = k * (2 * remaining - k - 1) // 2 + 16 * pairs
    return run, density, combos, len(singles)


def _board_shape(board):
    return _shape(frozenset(map(_rank, board)), len(board))


def texture(board):
    if not _board_valid(board):
        return ['unknown']
    suits = Counter(c[1] for c in board)
    counts = Counter(c[0] for c in board).values()
    pairs = sum(n >= 2 for n in counts)
    labels = ['paired'] if pairs else []
    if pairs > 1:
        labels.append('double_paired')
    if max(counts) >= 3:
        labels.append('trips_board')
    if len(board) == 3:
        labels.append(('monotone', 'two_tone', 'rainbow')[len(suits) - 1])
    run, _, combos, _ = _board_shape(board)
    labels.append('disconnected' if run == 1 else 'semi_connected' if run == 2 else 'connected')
    if combos >= 32:
        labels.append('straight_heavy')
    if max(suits.values()) >= 3:
        labels.append('flush_heavy')
    if run >= 4:
        labels.append('four_connected')
    return labels


def _runout(board):
    if len(board) < 4 or not _board_valid(board):
        return 'unknown', 'unknown'
    _, density, count, singles = _board_shape(board)
    _, old_density, old_count, old_singles = _board_shape(board[:-1])
    # A new one-card completion or a new distinct pair of missing ranks
    # expands the straight range. One fewer available card alone does not.
    if density == 5:
        change = 'board_straight'
    elif density == 4 and old_density < 4:
        change = 'four_to_straight'
    elif count and not old_count:
        change = 'straight_new'
    elif singles > old_singles or count > old_count:
        change = 'straight_more'
    else:
        change = 'straight_unchanged'
    last = board[-1]
    if sum(c[1] == last[1] for c in board) >= 3:
        return 'flush_completed', change
    if any(c[0] == last[0] for c in board[:-1]):
        return 'board_paired', change
    return ('brick' if change == 'straight_unchanged' else 'straight_completed'), change


def _detail(made, hand, board):
    ranks = sorted(set(board), reverse=True)
    pocket = hand[0] == hand[1]
    matched = set(hand).intersection(ranks)
    if made == 'high_card':
        return 'ace_high' if 14 in hand else 'king_high' if 13 in hand else 'low_high'
    if made == 'one_pair':
        if pocket:
            higher = sum(r > hand[0] for r in ranks)
            if not higher:
                return {14: 'overpair_aa', 13: 'overpair_kk', 12: 'overpair_qq'}.get(hand[0], 'overpair_low')
            if higher == len(ranks):
                return 'pocket_under'
            return DETAIL[7 + higher] if higher < 4 else 'pocket_fifth'
        if not matched:
            return 'board_pair'
        which = ranks.index(next(iter(matched)))
        if which:
            return 'bottom_pair' if which == len(ranks) - 1 else DETAIL[15 + which]
        kicker = next(rank for rank in hand if rank != ranks[0])
        better = sum(rank not in ranks for rank in range(kicker + 1, 15))
        return DETAIL[12 + min(3, better)]
    if made == 'two_pair':
        public_pairs = [rank for rank in ranks if board.count(rank) == 2]
        if len(public_pairs) == 2 and max(matched, default=hand[0] if pocket else 0) < public_pairs[1]:
            return 'board_two_pair'
        if pocket:
            return 'paired_plus_pocket'
        if not matched:
            return 'board_two_pair'
        if len(matched) == 1:
            return 'paired_plus_pair'
        return 'top_two' if matched == set(ranks[:2]) else 'two_pair'
    if made == 'three_of_a_kind':
        return 'set' if pocket else 'trips' if matched else 'trips_board'
    return made


def _straight_draw(rs, public, flop):
    """Exclude board-only completions and straights beaten by the new board itself."""
    ends, inside, outs = set(), set(), set()
    backdoor = open_ended = False
    for high, window in enumerate(WINDOWS, 5):
        miss = window - rs
        if len(miss) != 1 and not (flop and len(miss) == 2):
            continue
        if len(public) + len(miss) == 5 and public | miss in WINDOWS[high - 5:]:
            continue
        if len(miss) == 2:
            backdoor = True
            continue
        outs.update(miss)
        if miss.intersection((high, 14 if high == 5 else high - 4)):
            present = window - miss
            open_ended |= present in ends
            ends.add(present)
        else:
            inside.update(miss)
    if open_ended:
        return 'open_ended'
    if len(outs) > 1:
        return 'double_gutshot'
    if outs:
        return 'gutshot' if inside else 'one_ended'
    return 'backdoor_straight_draw' if backdoor else None


def _hand(hole, board):
    if not hole or len(hole) != 2 or not _board_valid(board) or len(set(hole).difference(board)) != 2:
        return 'unknown', ['unknown'], 'unknown', 'unknown', 'unknown'
    hand = tuple(map(_rank, hole))
    public = tuple(map(_rank, board))
    counts = Counter(hand + public)
    rs = set(counts)
    mult = sorted(counts.values(), reverse=True)
    cards = (*hole, *board)
    suit, suited = Counter(c[1] for c in cards).most_common(1)[0]
    if suited >= 5:
        flush_ranks = {_rank(c) for c in cards if c[1] == suit}
        made = 'straight_flush' if any(w <= flush_ranks for w in WINDOWS) else 'flush'
    elif mult[0] == 4:
        made = 'four_of_a_kind'
    elif mult[0] == 3 and mult[1] >= 2:
        made = 'full_house'
    elif any(w <= rs for w in WINDOWS):
        made = 'straight'
    elif mult[0] == 3:
        made = 'three_of_a_kind'
    elif mult[1] == 2:
        made = 'two_pair'
    else:
        made = 'one_pair' if mult[0] == 2 else 'high_card'
    detail = _detail(made, hand, public)
    draws = []
    direct = 'unknown' if len(board) == 5 else 'no_direct_draw'
    if len(board) < 5:
        fd = suited == 4 and any(c[1] == suit for c in hole)
        if fd:
            direct = 'flush_draw'
            draws.append(direct)
        if made in MADE[1:5]:
            sd = _straight_draw(rs, frozenset(public), len(board) == 3)
            if sd:
                draws.append(sd)
                if sd != 'backdoor_straight_draw':
                    direct = 'combo_draw' if fd else sd
                    if fd:
                        draws.append(direct)
        if len(board) == 3 and suited == 3 and any(c[1] == suit for c in hole):
            draws.append('backdoor_flush_draw')
    if made == 'high_card':
        profile = direct if direct in DRAWS[2:8] else 'ace_high' if 14 in hand else 'air'
    elif detail.startswith('pocket_') or detail in ('middle_pair', 'third_pair', 'fourth_pair', 'bottom_pair'):
        profile = 'weak_pair'
    else:
        profile = 'overpair' if detail.startswith('overpair_') else detail
    return made, (draws or ['none']) if len(board) < 5 else ['unknown'], detail, profile, direct


def strength(hole, board):
    return _hand(hole, board)[:2]


def classify(hole, board, target_board):
    """Disjoint dimensions. Missing hole cards do not hide known public textures."""
    result = dict.fromkeys(GROUPS, 'unknown')
    if _board_valid(board):
        _, _, detail, profile, direct = _hand(hole, board)
        run, density, count, _ = _board_shape(board)
        result.update(hand_detail=detail, hand_profile=profile, draw_class=direct,
                      straight_run=f'run_{run}', straight_density=f'density_{density}',
                      straight_combos=f'straight_combos_{count}')
    result['runout'], result['straight_change'] = _runout(target_board)
    return result
