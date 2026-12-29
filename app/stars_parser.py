"""PMS exports and English PokerStars NLHE cash hands. Times stay as printed."""
import re
from collections import Counter, defaultdict
from itertools import combinations

import store
import pms_recovery
from wpk_parser import _Ledger, _amount, _cards, _seat, BOARD, STREETS

PREFIX = r"PokerStars(?: Zoom)? (?:Hand|Game) #"
HEADER = re.compile(PREFIX + r"([0-9]+):\s*Hold'em No Limit \(([$€£])([\d,.]+)/\2([\d,.]+)(?: (USD|EUR|GBP))?\) - "
                    r"(\d{4}/\d\d/\d\d) (\d{1,2}:\d\d:\d\d)(?: ([A-Z]{2,6}(?:[+-]\d\d?:\d\d)?))?"
                    r"(?: \[\d{4}/\d\d/\d\d \d{1,2}:\d\d:\d\d [A-Z]{2,6}\])?")
TABLE = re.compile(r"Table '(.+)' ([2-9])-max Seat #([1-9]) is the button")
PLAYER = re.compile(r"Seat ([1-9]): (.+?) \(\$([\d,.]+) in chips\)( is sitting out)?")
AWARD = re.compile(r"(.+) collected \$([\d,.]+) from (?:(?:main|side) )?pot(?:-\d+)?")
FEE = re.compile(r"(Rake|Jackpot|Bingo|Fortune|Tax) \$([\d,.]+)")
SHOW = re.compile(r"(.+): shows \[([^]]+)\](?: \(.*\))?")
WON = re.compile(r"(?:collected|won) \(\$([\d,.]+)\)(?: with .+)?")
PAIR = re.compile(r"showed \[([^]]+)\] and (.*)")
BLINDS = re.compile(r'^(?:\((?:button|small blind|big blind)\) )+')
CURRENCY = {'$': 'USD', '€': 'EUR', '£': 'GBP'}
RUNS = ('FIRST', 'SECOND', 'THIRD')


def metadata(first, platform):
    m = HEADER.fullmatch(first)
    if not m:
        if 'Tournament #' in first:
            raise ValueError('tournament')
        raise ValueError('unsupported_header')
    if m[5] and m[5] != CURRENCY[m[2]]:
        raise ValueError('currency_mismatch')
    if platform == 'PMS':
        if m[2] != '$':
            raise ValueError('unsupported_pms')
        return m, m[5] or '$', m[8] or ''
    # Generic converter output with neither a currency nor a zone is ambiguous.
    if not m[5] and not m[8]:
        raise ValueError('ambiguous_source')
    return m, m[5] or CURRENCY[m[2]], m[8] or ''


def _deal(line, street, board):
    m = BOARD[street].fullmatch(line) if street < len(BOARD) else None
    if not m or (board and m[1].split() != board):
        raise ValueError('invalid_street')
    board.extend(m[m.lastindex].split(' '))
    if len(board) != street+2 or any(not store.BOARD.fullmatch(c) for c in board):
        raise ValueError('invalid_cards')


def _runouts(rows, board, ledger, names, known):
    """PMS runs one locked pot two or three times from the same deck.

    No more actions may follow the split. Keep all numbered street and
    showdown markers so replay can show every run without extra decisions.
    """
    from pkng_recovery import _rank
    if ledger.street >= 3 or len(ledger.live) < 2 or len(ledger.live - ledger.allin) > 1:
        raise ValueError('invalid_showdown')
    boards = []
    i = 0
    for label in RUNS:
        if i == len(rows) or not rows[i].startswith('*** ' + label + ' '):
            break
        run = board.copy()
        for street in range(ledger.street + 1, 4):
            prefix = '*** ' + label + ' '
            if i == len(rows) or not rows[i].startswith(prefix):
                raise ValueError('invalid_street')
            _deal('*** ' + rows[i][len(prefix):], street, run)
            i += 1
        boards.append(run)
    if len(boards) < 2:
        raise ValueError('multiple_boards')
    runs = []
    for label, run in zip(RUNS, boards):
        if i == len(rows) or rows[i] != '*** ' + label + ' SHOW DOWN ***':
            raise ValueError('invalid_showdown')
        i += 1
        seen = set()
        while i < len(rows) and (shown := SHOW.fullmatch(rows[i])):
            seat = _seat(names, shown[1])
            if seat not in ledger.live or seat in seen:
                raise ValueError('invalid_show')
            _cards(known, seat, shown[2])
            seen.add(seat)
            i += 1
        if seen != ledger.live:
            raise ValueError('invalid_show')
        awards = Counter()
        while i < len(rows) and (won := AWARD.fullmatch(rows[i])):
            seat = _seat(names, won[1])
            if seat in awards or not rows[i].endswith(' from pot'):
                raise ValueError('invalid_award')
            awards[seat] = _amount(won[2])
            i += 1
        if not awards:
            raise ValueError('award_mismatch')
        runs.append((run, awards))
    if i != len(rows):
        raise ValueError('unexpected_action')
    cards = board + [c for run in boards for c in run[len(board):]]
    cards.extend(c for pair in known.values() for c in pair)
    if len(set(cards)) != len(cards):
        raise ValueError('card_conflict')
    for run, awards in runs:
        scores = {s: max(map(_rank, combinations(known[s] + run, 5))) for s in ledger.live}
        winners = {s for s, score in scores.items() if score == max(scores.values())}
        if awards.keys() != winners or max(awards.values()) - min(awards.values()) > 1:
            raise ValueError('ineligible_award')
    return runs


def _run_summary(result, seat, runs):
    parts = result.split(', and ')
    if len(parts) != len(runs):
        raise ValueError('summary_award')
    for part, (_, awards) in zip(parts, runs):
        match = re.fullmatch(r'(?:won \(\$([\d,.]+)\)|lost)(?: with [^$\[\]]+)?', part)
        if not match or (_amount(match[1]) if match[1] else 0) != awards[seat]:
            raise ValueError('summary_award')


def _settlement(rows, board, ledger, players, known, awards, platform, runs, flags, award_parts, drop):
    fields = rows[0].split(' | ') if rows else []
    m = re.fullmatch(r'Total pot \$([\d,.]+)(?: (?:Main|Side) pot(?:-\d+)? \$[\d,.]+\.)*', fields[0]) if fields else None
    if not m:
        raise ValueError('invalid_summary')
    pot = _amount(m[1])
    parts = re.findall(r'(Main|Side) pot(?:-\d+)? \$([\d,.]+?)\.(?= |$)', fields[0])
    if parts and (parts[0][0] != 'Main' or any(k != 'Side' for k,_ in parts[1:])
                  or sum(_amount(v) for _,v in parts) != pot):
        raise ValueError('pot_mismatch')
    fees = {}
    for field in fields[1:]:
        fee = FEE.fullmatch(field)
        if not fee or fee[1] in fees:
            raise ValueError('unknown_fee')
        fees[fee[1]] = _amount(fee[2], zero=True)
    if 'Rake' not in fees:
        raise ValueError('missing_rake')
    summary = rows[1:]
    if runs:
        if parts:
            raise ValueError('multiple_boards')
        expected = ['Hand was run twice' if len(runs) == 2 else 'Hand was run 3 times']
        expected.extend(label + ' Board [' + ' '.join(run) + ']' for label, (run, _) in zip(RUNS, runs))
        if summary[:len(expected)] != expected:
            raise ValueError('summary_board')
        summary = summary[len(expected):]
        # One or two odd cents can be assigned to a single run. All
        # distributions must still add up exactly in ledger.reconcile.
        share = (pot + drop - sum(fees.values())) // len(runs)
        amounts = [sum(prizes.values()) for _, prizes in runs]
        if 'multiple_runs' in flags:
            # Shared-reveal exports can withhold different fees per board.
            # Each prize must still fit its gross share including odd cents.
            # The ledger and per-seat summaries check every cent separately.
            gross, odd = divmod(pot + drop, len(runs))
            if max(amounts) > gross + odd:
                raise ValueError('award_mismatch')
        elif min(amounts) < share:
            raise ValueError('award_mismatch')
    elif board:
        if not summary or summary[0] != 'Board ['+' '.join(board)+']':
            raise ValueError('summary_board')
        summary = summary[1:]
    seen = set()
    for index, line in enumerate(summary, len(rows)-len(summary)):
        seat = re.match(r'Seat ([1-9]): ', line)
        if not seat:
            raise ValueError('invalid_summary')
        i = int(seat[1])
        if i not in players or i in seen or not line[seat.end():].startswith(players[i] + ' '):
            raise ValueError('summary_seat')
        seen.add(i)
        result = line[seat.end()+len(players[i])+1:]
        if labels := BLINDS.match(result):
            roles = {'button':ledger.order[0], 'small blind':ledger.small, 'big blind':ledger.big}
            markers = re.findall(r'\(([^)]+)\)',labels[0])
            if len(set(markers)) != len(markers) or any(roles[k] != i for k in markers):
                raise ValueError('summary_seat')
            result = result[labels.end():]
        if i in ledger.folded:
            if platform == 'PMS' and (' collected (' in result or result.startswith('showed ')):
                if ' collected (' in result:
                    rows[index] = line.rsplit(' collected (', 1)[0]
                result = pms_recovery.folded_result(result, i, award_parts, known, flags)
            street = ledger.folded[i]
            expected = 'folded on the ' + STREETS[street].title() if street else 'folded before Flop'
            if result not in (expected, expected + " (didn't bet)"):
                raise ValueError('summary_fold')
            continue
        if shown := PAIR.fullmatch(result):
            _cards(known, i, shown[1])
            result = shown[2]
        if runs:
            if not shown:
                raise ValueError('invalid_show')
            _run_summary(result, i, runs)
            continue
        if muck := re.fullmatch(r'mucked \[([^]]+)\]', result):
            _cards(known, i, muck[1])
        # A PMS walk can repeat the identical summary phrase. Only the
        # collection lines in the play section count towards the payout.
        if platform == 'PMS' and (repeat := re.fullmatch(r'(collected \(\$[\d,.]+\)) \1', result)):
            result = repeat[1]
        if platform == 'PMS' and ', and won (' in result:
            combined = pms_recovery.combined_prize(result, award_parts.get(i, ()), flags)
            rows[index] = line[:-len(result)] + combined
            result = combined
        win = WON.fullmatch(result)
        if not win and not re.fullmatch(r'lost(?: with .+)?|mucked(?: \[[^]]+\])?', result):
            raise ValueError('invalid_summary')
        if (_amount(win[1]) if win else 0) != awards[i]:
            raise ValueError('summary_award')
    if seen != players.keys():
        raise ValueError('summary_seat')
    return pot, sum(fees.values())


def parse(text, platform='PokerStars', repairs=None):
    """Return the same internal representation as wpk_parser.parse()."""
    rows = [l.strip() for l in text.lstrip('\ufeff').splitlines() if l.strip()]
    flags = set()
    pms = platform == 'PMS'
    h, _, _ = metadata(rows[0] if rows else '', platform)
    table = TABLE.fullmatch(rows[1]) if len(rows) > 1 else None
    if not table or table[1].startswith('PKNG') or (platform == 'PMS') != table[1].startswith('PMS'):
        raise ValueError('unsupported_table')
    # Change delimiters in amounts only. Keep all screen names verbatim.
    if h[2] != '$':
        if any(re.search(r'\$\d', l) or re.search(r'^Seat \d+: .*?[€£]\d.*? \([€£]',l)
               for l in rows[1:]):
            raise ValueError('currency_mismatch')
        rows = [re.sub(re.escape(h[2])+r'(?=\d)', '$', l) for l in rows]
    rows[0] = f"Poker Hand #{h[1]}: Hold'em No Limit (${h[3]}/${h[4]}) - {h[6]} {h[7].zfill(8)}"
    sb, bb = _amount(h[3]), _amount(h[4])
    if sb > bb:
        raise ValueError('invalid_blinds')
    try:
        hole = rows.index('*** HOLE CARDS ***')
        end = rows.index('*** SUMMARY ***', hole+1)
    except ValueError:
        raise ValueError('missing_section') from None
    if pms and ('Cashout' in text or '*** FIRST ' in text):
        if 'Cashout' in text:
            rows = pms_recovery.without_cashout(rows, flags)
        if any(s.startswith('*** FIRST ') for s in rows[hole+1:]):
            rows = pms_recovery.numbered_runs(rows, flags)
        end = rows.index('*** SUMMARY ***', hole+1)
    lines = rows[:2]
    names, players, stacks, inactive = {}, {}, {}, {}
    i = 2
    while i < hole and rows[i].startswith('Seat '):
        seat = PLAYER.fullmatch(rows[i])
        if not seat or int(seat[1]) > int(table[2]) or int(seat[1]) in players or int(seat[1]) in inactive or seat[2] in names or seat[2] in inactive.values():
            raise ValueError('invalid_seat')
        n = int(seat[1])
        if seat[4]:
            inactive[n] = seat[2]
        else:
            names[seat[2]] = n
            players[n] = seat[2]
            stacks[n] = _amount(seat[3])
            lines.append(rows[i])
        i += 1
    button = int(table[3])
    if len(players) < 2 or button not in players:
        raise ValueError('invalid_seat')
    ledger = _Ledger(stacks, button, sb, bb)
    drop = 0
    for line in rows[i:hole]:
        if pms and (bonus := store.DROP.fullmatch(line)):
            if drop:
                raise ValueError('repeated_cash_drop')
            drop = _amount(bonus[1])
            flags.add('cash_drop')
            continue
        move = store.MOVE.fullmatch(line)
        if not move or not move[2].startswith('posts '):
            raise ValueError('unsupported_post')
        seat = _seat(names, move[1])
        args = pms_recovery.complete_allin(ledger, seat, move, flags) if pms else move.groups()[2:]
        ledger.post(seat, store.VERBS[move[2]], *args)
        if args[2] and not move[5]:
            line += args[2]
        lines.append(line)
    if drop:
        lines.append('Cash Drop to Pot : total $%d.%02d' % divmod(drop, 100))
    lines.append(rows[hole])
    ledger.start(0)
    board, known, refunds, awards = [], {}, [], Counter()
    award_parts = defaultdict(list)
    closed = dealt = showdown = False
    runs = None
    for offset, line in enumerate(rows[hole+1:end], hole+1):
        if line.startswith(('*** FIRST ', '*** SECOND ', '*** THIRD ')):
            if platform != 'PMS' or showdown or awards or (closed and not refunds):
                raise ValueError('multiple_boards')
            if not closed:
                ledger.close(len(lines))
            runs = _runouts(rows[offset:end], board, ledger, names, known)
            for _, prizes in runs:
                awards.update(prizes)
            lines.extend(rows[offset:end])
            closed = showdown = True
            break
        if ': Chooses to EV Cashout' in line or ': Pays Cashout Risk' in line:
            raise ValueError('cashout')
        if line.startswith('***'):
            if not closed:
                ledger.close(len(lines))
            if showdown or awards:
                raise ValueError('invalid_street')
            if line in ('*** SHOW DOWN ***', '*** SHOWDOWN ***'):
                showdown = closed = True
                line = '*** SHOWDOWN ***'
            else:
                street = ledger.street+1
                _deal(line, street, board)
                ledger.start(street)
                closed = False
        elif move := store.MOVE.fullmatch(line):
            if closed or refunds or move[2] == 'Bet & Muck':
                raise ValueError('unexpected_action')
            seat = _seat(names, move[1])
            args = pms_recovery.complete_allin(ledger, seat, move, flags) if pms else move.groups()[2:]
            ledger.act(seat, store.VERBS[move[2]], *args)
            if args[2] and not move[5]:
                line += args[2]
        elif line.startswith('Dealt to ') and (card := store.KNOWN_CARDS.fullmatch(line)):
            if dealt or ledger.street or closed or ledger.acted_at:
                raise ValueError('invalid_deal')
            dealt = True
            _cards(known, _seat(names, card[1]), card[3])
        elif re.fullmatch(r'.+ (?:is disconnected|is connected|has timed out|has returned|joins the table at seat #\d+|leaves the table)', line) or re.fullmatch(r'.+ said, ".*"', line):
            continue
        else:
            if not closed:
                ledger.close(len(lines))
            closed = True
            if refund := store.RETURN.fullmatch(line):
                if awards:
                    raise ValueError('refund_mismatch')
                refunds.append((_seat(names, refund[2]), _amount(refund[1]), len(lines), line))
                continue
            if show := SHOW.fullmatch(line):
                seat = _seat(names, show[1])
                if seat not in ledger.live:
                    raise ValueError('invalid_show')
                _cards(known, seat, show[2])
                line = f"{show[1]}: shows [{show[2]}]"
            elif award := AWARD.fullmatch(line):
                winner, amount = _seat(names, award[1]), _amount(award[2])
                awards[winner] += amount
                award_parts[winner].append(amount)
            elif muck := re.fullmatch(r"(.+): (?:doesn't show hand|mucks hand)", line):
                _seat(names, muck[1])
                continue
            else:
                raise ValueError('unknown_action')
        lines.append(line)
    if not closed:
        ledger.close(len(lines))
    # PMS prints a collection marker even when everyone folded.
    if showdown and platform == 'PMS' and len(ledger.live) == 1:
        showdown = False
    if showdown != (len(ledger.live) > 1) or (showdown and not runs and len(board) != 5):
        raise ValueError('invalid_showdown')
    summary = []
    for line in rows[end+1:]:
        match = re.match(r'Seat ([1-9]): ',line)
        if match and int(match[1]) in inactive:
            if line[match.end():] != inactive[int(match[1])]+' is sitting out':
                raise ValueError('summary_seat')
            continue
        summary.append(line)
    pot, fees = _settlement(summary, board, ledger, players, known, awards, platform,
                            runs, flags, award_parts, drop)
    cards = board + [c for pair in known.values() for c in pair]
    if runs:
        cards.extend(c for run, _ in runs for c in run[len(board):])
    if len(set(cards)) != len(cards):
        raise ValueError('card_conflict')
    ledger.reconcile(refunds, awards, pot, fees, lines, drop=drop)
    if runs:
        paid = ledger.contestable()
        # A side pot needs its own per-run settlement and eligibility data.
        if len({paid[i] for i in ledger.live}) != 1:
            raise ValueError('multiple_boards')
    try:
        hand, people, seats = store.parse('\n'.join(lines+[rows[end]]+summary), platform)
    except (ValueError, TypeError, IndexError, KeyError, OverflowError):
        raise ValueError('canonical_record') from None
    if not hand[-1]:
        raise ValueError('canonical_record')
    if flags and sum(round(100*s[4]) for s in seats) + round(100*hand[10]) != drop:
        raise ValueError('award_mismatch')
    if repairs is not None:
        repairs.extend(sorted(flags))
    return hand, people, seats, False
