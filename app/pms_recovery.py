"""Verified dialect conversions for PMS cash exports.

These helpers only canonicalize explicit evidence in one record. The ordinary
Stars parser validates actions, cards, awards and the ledger afterwards.
"""
from collections import Counter
from itertools import combinations
import re

import store
from wpk_parser import _amount, _cards

_RISK = re.compile(r'(.+): (?:Chooses to EV Cashout|Pays Cashout Risk \(\$(-?[\d,.]+)\))')
_SUFFIX = re.compile(r'(?:, Cashout Risk \(\$-?[\d,.]+\))+$')
_FOLDED = re.compile(r'showed \[([^]]+)\] and lost (folded .+)')
_ECHO = re.compile(r'(folded .+) collected \(\$([\d,.]+)\)')
_PRIZES = re.compile(r'won \(\$[\d,.]+\)(?:, and won \(\$[\d,.]+\))+')
_RIVER = re.compile(r'\*\*\* (FIRST|SECOND|THIRD) RIVER \*\*\* \[([^]]+)\] \[([^]]+)\]')
_LABELS = ('FIRST', 'SECOND', 'THIRD')


def complete_allin(ledger, seat, move, flags):
    """Infer only a missing marker on an exact stack exhaustion."""
    value, to, flag = move.groups()[2:]
    if value and not flag:
        delta = _amount(to) - ledger.paid[seat] if to else _amount(value)
        if delta > 0 and ledger.spent[seat] + delta == ledger.stacks[seat]:
            flags.add('stack_allin')
            flag = ' and is all-in'
    return value, to, flag


def without_cashout(rows, flags):
    """Exclude separate insurance transfers, preserving every pot payout."""
    from stars_parser import PLAYER
    hole = rows.index('*** HOLE CARDS ***')
    end = rows.index('*** SUMMARY ***', hole+1)
    players = {int(m[1]): m[2] for line in rows[2:hole] if (m := PLAYER.fullmatch(line)) and not m[4]}
    risks = Counter()
    result = []
    for i, line in enumerate(rows):
        if hole < i < end and (event := _RISK.fullmatch(line)):
            if event[1] not in players.values():
                raise ValueError('unknown_player')
            if event[2]:
                _amount(event[2].lstrip('-'), zero=True)
                risks[event[1], event[2]] += 1
            flags.add('cashout_pot_only')
            continue
        if i > end and (seat := re.match(r'Seat ([1-9]): ', line)) and (suffix := _SUFFIX.search(line)):
            player = players.get(int(seat[1]))
            for amount in re.findall(r'Cashout Risk \(\$(-?[\d,.]+)\)', suffix[0]):
                risks[player, amount] -= 1
                if risks[player, amount] < 0:
                    raise ValueError('cashout_mismatch')
            line = line[:suffix.start()]
        result.append(line)
    return result


def folded_result(result, seat, parts, known, flags):
    # The winner's own summary is independently matched to the payout in
    # _settlement. An echoed number never constitutes a second payment.
    if echo := _ECHO.fullmatch(result):
        if len(parts) != 1 or seat in parts or next(iter(parts.values())) != [_amount(echo[2])]:
            raise ValueError('summary_award')
        result = echo[1]
        flags.add('echoed_award')
    if shown := _FOLDED.fullmatch(result):
        _cards(known, seat, shown[1])
        result = shown[2]
        flags.add('folded_show')
    return result


def combined_prize(result, prizes, flags):
    if not _PRIZES.fullmatch(result):
        raise ValueError('invalid_summary')
    printed = [_amount(v) for v in re.findall(r'\$([\d,.]+)', result)]
    if sorted(printed) != sorted(prizes):
        raise ValueError('side_award')
    flags.add('separate_prizes')
    cents = sum(prizes)
    return 'won ($%d.%02d)' % divmod(cents, 100)


def _individual_showdowns(rows, start, end, reveals, count):
    """Recover numbered runs when PMS prints just one SHOWDOWN marker.

    Two players only. Determine winners from each actual board, in order.
    Never split a total payment or reorder the listed payments to fit.
    """
    from stars_parser import SHOW, AWARD
    from pkng_recovery import _rank
    if len(reveals) != 2 or rows.count('*** SHOWDOWN ***') != 1:
        raise ValueError('invalid_showdown')
    showdown = rows.index('*** SHOWDOWN ***')
    if not start < showdown < end:
        raise ValueError('invalid_showdown')
    known = {}
    for line in reveals:
        show = SHOW.fullmatch(line)
        _cards(known, show[1], show[2])
    rivers = [m for line in rows[start:showdown] if (m := _RIVER.fullmatch(line))]
    if len(known) != 2 or tuple(m[1] for m in rivers) != _LABELS[:count]:
        raise ValueError('invalid_street')
    output = rows[:showdown]
    per_player = {name: [] for name in known}
    cursor = showdown+1
    for marker in rivers:
        board = marker[2].split() + [marker[3]]
        if len(board) != 5 or not all(store.BOARD.fullmatch(card) for card in board):
            raise ValueError('invalid_cards')
        if len(set(board + [c for cards in known.values() for c in cards])) != 9:
            raise ValueError('card_conflict')
        scores = {name: max(map(_rank, combinations(cards+board, 5))) for name, cards in known.items()}
        winners = {name for name, score in scores.items() if score == max(scores.values())}
        output.append('*** ' + marker[1] + ' SHOWDOWN ***')
        group = {}
        for _ in range(len(winners)):
            pay = AWARD.fullmatch(rows[cursor]) if cursor < end else None
            if not pay or pay[1] not in winners or pay[1] in group:
                raise ValueError('ineligible_award')
            group[pay[1]] = pay[2]
            output.append(rows[cursor])
            cursor += 1
        for name in known:
            per_player[name].append('won ($' + group[name] + ')' if name in group else 'lost')
    if cursor != end:
        raise ValueError('invalid_award')
    # Summaries omit losing runs unless every run was lost.
    seen = set()
    for line in rows[end:]:
        if m := re.fullmatch(r'(Seat [1-9]: (.+?) (?:\([^)]+\) )*showed \[([^]]+)\] and )(.+)', line):
            name = m[2]
            if name not in known or name in seen or m[3].split() != known[name]:
                raise ValueError('invalid_show')
            seen.add(name)
            details = per_player[name]
            if m[4] != (', and '.join(d for d in details if d != 'lost') or 'lost'):
                raise ValueError('summary_award')
            line = m[1] + ', and '.join(details)
        output.append(line)
    if seen != known.keys():
        raise ValueError('summary_seat')
    return output


def numbered_runs(rows, flags):
    """Translate the shared-reveal dialect to the normal PMS run format."""
    from stars_parser import SHOW
    start = next(i for i, line in enumerate(rows) if line.startswith('*** FIRST '))
    end = rows.index('*** SUMMARY ***')
    if start >= end or end+2 >= len(rows):
        raise ValueError('missing_section')
    begin = start
    while begin and SHOW.fullmatch(rows[begin-1]):
        begin -= 1
    if begin == start:
        return rows  # Already a numbered run with per-run reveals.
    reveals = rows[begin:start]
    if len(reveals) < 2 or any(SHOW.fullmatch(s) for s in rows[:begin]):
        raise ValueError('invalid_show')
    count = {'Hand was run twice times': 2, 'Hand was run three times': 3,
             'Hand was run twice': 2, 'Hand was run 3 times': 3}.get(rows[end+2])
    if not count:
        raise ValueError('summary_board')
    if '*** SHOWDOWN ***' in rows:
        rows = _individual_showdowns(rows, start, end, reveals, count)
        end = rows.index('*** SUMMARY ***')
    result = rows[:begin]
    seen = 0
    for row in rows[start:end]:
        if SHOW.fullmatch(row):
            raise ValueError('invalid_show')
        if seen < count and row == '*** ' + _LABELS[seen] + ' SHOWDOWN ***':
            result.append('*** ' + _LABELS[seen] + ' SHOW DOWN ***')
            result.extend(reveals)
            seen += 1
        else:
            result.append(row)
    if seen != count:
        raise ValueError('invalid_showdown')
    # SECOND/THIRD Board may list just the newly dealt cards. The regular
    # validator rechecks the common prefix and every numbered street.
    marker = re.fullmatch(r'\*\*\* FIRST (TURN|RIVER) \*\*\* \[([^]]+)\] \[[^]]+\]', rows[start])
    if marker:
        prefix = marker[2].split()
        for j, label in enumerate(_LABELS[1:count], 1):
            idx = end+3+j
            suffix = re.fullmatch(label + r' Board \[([^]]+)\]', rows[idx]) if idx < len(rows) else None
            if suffix and len(suffix[1].split()) + len(prefix) == 5:
                rows[idx] = label + ' Board [' + ' '.join(prefix + suffix[1].split()) + ']'
    rows[end+2] = 'Hand was run twice' if count == 2 else 'Hand was run 3 times'
    result.extend(rows[end:])
    flags.add('multiple_runs')
    return result
