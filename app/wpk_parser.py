"""Validate one PKNG cash hand and build the store's internal replay record.

The importer retains the original WPK text. Only the internal copy uses the
store's dollar delimiters and moves a late refund back to its betting street.
"""
import datetime
import re
from collections import Counter

import store


HEADER = re.compile(
    r"PokerStars Hand #([0-9]+): Hold'em No Limit \(¥([\d,.]+)/¥([\d,.]+) (?:CNY|RMB)\)"
    r" - (\d{4}/\d\d/\d\d \d\d:\d\d:\d\d) UTC", re.ASCII)
TABLE = re.compile(r"Table '(PKNG[\w .-]*)' ([2-9])-max Seat #([1-9]) is the button", re.ASCII)
SEAT = re.compile(r"Seat ([1-9]): ([0-9]+) \(\$([\d,.]+) in chips\)")
MONEY = re.compile(r'(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]{1,2})?')
TOTAL = re.compile(r'Total pot \$([\d,.]+) \| Rake \$([\d,.]+)')
AWARD = re.compile(r'([0-9]+) collected \$([\d,.]+) from pot')
RESULT = re.compile(r'Seat ([1-9]): ([0-9]+)(?: \((button|small blind|big blind)\))? (.+)')
WON = re.compile(r'(?:collected|won) \(\$([\d,.]+)\)')
SHOWED = re.compile(r'showed \[([^]]+)\] and (lost|won \(\$[\d,.]+\))(?: with [^$\[\]]+)?')
STREETS = ('preflop', 'FLOP', 'TURN', 'RIVER')
BOARD = (
    None,
    re.compile(r'\*\*\* FLOP \*\*\* \[([^]]+)\]'),
    re.compile(r'\*\*\* TURN \*\*\* \[([^]]+)\] \[([^]]+)\]'),
    re.compile(r'\*\*\* RIVER \*\*\* \[([^]]+)\] \[([^]]+)\]'),
)


def _amount(token, *, zero=False):
    if not token or len(token) > 19 or not MONEY.fullmatch(token):
        raise ValueError('invalid_amount')
    value = store.money(token)
    if value >= 10**12 or (not value and not zero):
        raise ValueError('invalid_amount')
    return value


def _seat(names, name):
    if name not in names:
        raise ValueError('unknown_player')
    return names[name]


def _cards(known, seat, pair):
    cards = pair.split(' ')
    if len(cards) != 2 or any(not store.BOARD.fullmatch(c) for c in cards):
        raise ValueError('invalid_cards')
    if seat in known and set(known[seat]) != set(cards):
        raise ValueError('card_conflict')
    known[seat] = cards


class _Ledger:
    """Amounts in cents. Forced antes consume stack but never reduce a call."""

    def __init__(self, stacks, button, sb, bb):
        self.stacks = stacks
        self.order = sorted(stacks, key=lambda i: (i < button, i))
        self.small = self.order[0 if len(stacks) == 2 else 1]
        self.big = self.order[1 if len(stacks) == 2 else 2]
        self.sb, self.bb = sb, bb
        self.live = set(stacks)
        self.folded = {}
        self.allin = set()
        self.spent = Counter()
        self.paid = Counter()
        self.antes = {}
        self.posts = []
        self.unmatched = []
        self.street = 0

    def _pay(self, seat, amount, allin, ante=False):
        self.spent[seat] += amount
        if self.spent[seat] > self.stacks[seat]:
            raise ValueError('over_stack')
        if allin != (self.spent[seat] == self.stacks[seat]):
            raise ValueError('allin_mismatch')
        if allin:
            self.allin.add(seat)
        if not ante:
            self.paid[seat] += amount

    def post(self, seat, action, value, to, flag):
        if to or seat in self.allin:
            raise ValueError('invalid_post')
        amount = _amount(value)
        if action == 'ante':
            # Some writers list a lone big-blind ante immediately after
            # both blinds. Never infer a missing blind or reorder other posts.
            late_bb = (not self.antes and seat == self.big and
                       self.posts == [('sb', self.small, self.sb), ('bb', self.big, self.bb)])
            if seat in self.antes or (self.posts and not late_bb):
                raise ValueError('invalid_post')
            self.antes[seat] = amount
        else:
            self.posts.append((action, seat, amount))
        self._pay(seat, amount, bool(flag), action == 'ante')

    def start(self, street):
        self.street = street
        if not street:
            if self.antes and self.antes.keys() != {self.big}:
                # Every dealt-in player must post. The only exception to
                # equal amounts is a shorter ante consuming the entire stack.
                # Being all-in later on a blind does not prove a short ante.
                full = max(self.antes.values())
                if self.antes.keys() != self.live or any(
                        amount != full and (seat not in self.allin or amount != self.stacks[seat])
                        for seat, amount in self.antes.items()):
                    raise ValueError('invalid_ante')
            if self.posts[:2] != [('sb', self.small, self.sb), ('bb', self.big, self.bb)]:
                raise ValueError('invalid_blinds')
            if self.posts[2:] and (len(self.order) < 3 or
                    self.posts[2:] != [('straddle', self.order[3 % len(self.order)], 2 * self.bb)]):
                raise ValueError('unsupported_post')
            _, self.last, self.high = self.posts[-1]
            self.minimum = self.high
        else:
            if len(self.live) < 2:
                raise ValueError('street_after_fold')
            self.last = self.order[0]
            self.paid.clear()
            self.high = 0
            self.minimum = self.bb
        self.pending = self.live - self.allin
        self.acted_at = {}
        self._close_if_done()

    def _close_if_done(self):
        active = self.live - self.allin
        if len(self.live) <= 1 or (len(active) == 1 and self.paid[next(iter(active))] >= self.high):
            self.pending.clear()

    def next_seat(self):
        k = self.order.index(self.last) + 1
        return next((i for i in self.order[k:] + self.order[:k] if i in self.pending), None)

    def act(self, seat, action, value, to, flag):
        if action not in store.DECISION or seat not in self.pending:
            raise ValueError('unexpected_action')
        if seat != self.next_seat():
            raise ValueError('action_order')
        self.last = seat
        self.pending.remove(seat)
        old = self.paid[seat]
        if action in ('fold', 'check'):
            if value or to or flag:
                raise ValueError('invalid_action')
            if action == 'fold':
                self.live.remove(seat)
                self.folded[seat] = self.street
            elif old != self.high:
                raise ValueError('invalid_check')
        else:
            amount = _amount(value)
            if action != 'raise' and to:
                raise ValueError('invalid_action')
            if action == 'call':
                if old + amount > self.high or (old + amount < self.high and not flag):
                    raise ValueError('invalid_call')
                self._pay(seat, amount, bool(flag))
            else:
                target = _amount(to) if action == 'raise' else amount
                if (action == 'raise') != bool(self.high) or target != self.high + amount:
                    raise ValueError('invalid_raise')
                if (amount < self.minimum and not flag) or len(self.live - self.allin) < 2:
                    raise ValueError('invalid_raise')
                if seat in self.acted_at and self.high - self.acted_at[seat] < self.minimum:
                    raise ValueError('invalid_raise')
                self._pay(seat, target - old, bool(flag))
                self.high = target
                self.minimum = max(self.minimum, amount)
                self.pending = self.live - self.allin - {seat}
        self.acted_at[seat] = self.high
        self._close_if_done()

    def close(self, offset):
        if self.pending:
            raise ValueError('missing_action')
        top = self.paid.most_common(2)
        if not top:
            return
        seat, amount = top[0]
        excess = amount - (top[1][1] if len(top) > 1 else 0)
        if excess:
            # A walk can include the entire live blind in both pot and award.
            walk = (not self.street and self.live == {seat} and
                    self.posts[-1][1:] == (seat, amount) and seat not in self.acted_at)
            self.unmatched.append((seat, excess, offset, walk))

    def contestable(self):
        """Contributions for side-pot caps, excluding a lone BB ante."""
        if self.antes.keys() != {self.big}:
            return self.spent
        paid = self.spent.copy()
        paid[self.big] -= self.antes[self.big]
        return paid

    def reconcile(self, refunds, awards, pot, rake, lines, *, drop=0):
        edits = []
        for seat, amount, offset, line in refunds:
            match = [m for m in self.unmatched if m[:2] == (seat, amount) and m[2] <= offset]
            if len(match) != 1 or seat not in self.live:
                raise ValueError('refund_mismatch')
            self.unmatched.remove(match[0])
            self.spent[seat] -= amount
            edits.append((match[0][2], line))
        if any(not walk for _, _, _, walk in self.unmatched):
            raise ValueError('missing_refund')
        if sum(self.spent.values()) != pot:
            raise ValueError('pot_mismatch')
        # Promotional dead money is in the award, not a player's investment.
        if drop < 0 or not awards or sum(awards.values()) + rake != pot + drop:
            raise ValueError('award_mismatch')
        if not awards.keys() <= self.live:
            raise ValueError('folded_winner')
        # A short stack cannot receive the side pot of two deeper players.
        # A BB ante is paid by one player on behalf of the table. Everyone
        # may win it, and it gives the BB no additional claim to side pots.
        paid = self.contestable()
        dead = drop + (self.antes[self.big] if self.antes.keys() == {self.big} else 0)
        for cap in {paid[i] for i in awards}:
            claimed = sum(v for i, v in awards.items() if paid[i] <= cap)
            if claimed > dead + sum(min(cap, v) for v in paid.values()):
                raise ValueError('ineligible_award')
        for index, line in sorted(edits, reverse=True):
            lines.insert(index, line)


def _summary(rows, ledger, names, board, known, awards):
    total = TOTAL.fullmatch(rows[0]) if rows else None
    if not total:
        raise ValueError('missing_total')
    pot, rake = _amount(total[1]), _amount(total[2], zero=True)
    offset = 1
    if board:
        if len(rows) < 2 or rows[1] != 'Board [' + ' '.join(board) + ']':
            raise ValueError('board_mismatch')
        offset += 1
    seen = set()
    roles = {'button': ledger.order[0], 'small blind': ledger.small, 'big blind': ledger.big}
    for line in rows[offset:]:
        m = RESULT.fullmatch(line)
        if not m:
            raise ValueError('invalid_summary')
        seat, result = int(m[1]), m[4]
        if seat in seen or names.get(m[2]) != seat or (m[3] and roles[m[3]] != seat):
            raise ValueError('summary_seat')
        seen.add(seat)
        if seat in ledger.folded:
            street = ledger.folded[seat]
            expected = 'folded on the ' + STREETS[street].title() if street else 'folded before Flop'
            if result != expected and not (not street and result == expected + " (didn't bet)"):
                raise ValueError('summary_fold')
            continue
        shown = SHOWED.fullmatch(result)
        if shown:
            _cards(known, seat, shown[1])
            result = shown[2]
        won = WON.fullmatch(result)
        if not won and result != 'lost':
            raise ValueError('invalid_summary')
        if (_amount(won[1]) if won else 0) != awards[seat]:
            raise ValueError('summary_award')
    if seen != ledger.stacks.keys():
        raise ValueError('summary_seat')
    return pot, rake


def _exclude_missing_seats(rows, index, end, names, ledger, flags):
    # PKNG sometimes prints a stack and only "lost" for a seat missing
    # from the entire record. Keep its physical position, never count an
    # invented fold. A post, deal, action, refund or reveal vetoes removal.
    for summary in rows[end+1:]:
        if not summary.endswith(' lost'):
            continue
        m = RESULT.fullmatch(summary)
        if not m or m[4] != 'lost':
            continue
        seat, name = int(m[1]), m[2]
        if names.get(name) != seat or seat in ledger.order[1:4]:
            continue
        if m[3] and not (m[3]=='button' and seat==ledger.order[0]):
            continue
        if any(line.startswith((name + ':', name + ' ', 'Dealt to ' + name + ' '))
               or line.endswith(' returned to ' + name) for line in rows[index:end]):
            continue
        for n in range(2, index):
            if rows[n].startswith(f'Seat {seat}: '):
                rows[n] += ' is sitting out'
                break
        rows.remove(summary)
        del names[name], ledger.stacks[seat]
        ledger.live.remove(seat)
        flags.append(('missing_co:' if seat == ledger.order[-1] else 'missing_seat:') + str(seat))


def _closing_call(ledger, seat, move):
    # All opponents are already all-in. PKNG may report the last caller
    # pushing more chips than can be matched and getting the excess back.
    # Record a call only after checking both the stack and the exact refund.
    amount, target = _amount(move[3]), _amount(move[4])
    paid = ledger.paid[seat]
    remaining = ledger.stacks[seat] - ledger.spent[seat]
    if (target != ledger.high + amount or target - paid > remaining
            or bool(move[5]) != (target - paid == remaining) or paid >= ledger.high):
        raise ValueError('invalid_raise')
    call = ledger.high - paid
    return f'{move[1]}: calls ${call // 100}.{call % 100:02d}', amount


def _expected_refund(ledger, line, names):
    ret = store.RETURN.fullmatch(line)
    if not ret:
        return False
    top = ledger.paid.most_common(2)
    if not top:
        return False
    excess = top[0][1] - (top[1][1] if len(top) > 1 else 0)
    return names.get(ret[2]) == top[0][0] and _amount(ret[1]) == excess


def parse(text, *, repairs=None):
    """Return (hand, people, seats, False) or a stable ValueError reason code.

    If supplied, repairs receives seat-specific PKNG recovery flags only
    after all card, sequence, stack, summary, pot and payout checks pass.
    """
    try:
        return _parse_strict(text, repairs=repairs)
    except ValueError as reason:
        if str(reason) in ('action_order', 'missing_action', 'unexpected_action',
                           'invalid_call', 'award_mismatch') and len(text) <= 100_000:
            import wpk_repair
            import pkng_recovery
            for recover in (wpk_repair.recover, pkng_recovery.recover):
                result = recover(text, repairs, _parse_strict, reason)
                if result is not None:
                    return result
        raise


def _parse_strict(text, *, repairs=None):
    if not isinstance(text, str) or len(text) > 2_000_000 or '$' in text:
        raise ValueError('invalid_format')
    rows = [line.strip() for line in text.lstrip('\ufeff').splitlines() if line.strip()]
    h = HEADER.fullmatch(rows[0]) if rows else None
    if not h:
        raise ValueError('unsupported_header')
    try:
        datetime.datetime.fromisoformat(h[4].replace('/', '-'))
    except ValueError:
        raise ValueError('invalid_time') from None
    table = TABLE.fullmatch(rows[1]) if len(rows) > 1 else None
    if not table:
        raise ValueError('unsupported_table')
    sb, bb = _amount(h[2]), _amount(h[3])
    if sb > bb:
        raise ValueError('invalid_blinds')
    rows = [line.replace('¥', '$') for line in rows]
    rows[0] = "Poker Hand #{}: Hold'em No Limit (${}/${}) - {}".format(h[1], h[2], h[3], h[4])
    try:
        hole = rows.index('*** HOLE CARDS ***')
        end = rows.index('*** SUMMARY ***', hole + 1)
    except ValueError:
        raise ValueError('missing_section') from None
    stacks, names = {}, {}
    index = 2
    while index < hole and rows[index].startswith('Seat '):
        seat = SEAT.fullmatch(rows[index])
        if not seat or int(seat[1]) > int(table[2]) or int(seat[1]) in stacks or seat[2] in names:
            raise ValueError('invalid_seat')
        names[seat[2]] = int(seat[1])
        stacks[int(seat[1])] = _amount(seat[3])
        index += 1
    if len(stacks) < 2 or int(table[3]) not in stacks:
        raise ValueError('invalid_seat')
    ledger = _Ledger(stacks, int(table[3]), sb, bb)
    for line in rows[index:hole]:
        move = store.MOVE.fullmatch(line)
        if not move or move[2] not in ('posts the ante', 'posts ante', 'posts small blind',
                                      'posts big blind', 'posts straddle'):
            raise ValueError('invalid_post')
        ledger.post(_seat(names, move[1]), store.VERBS[move[2]], move[3], move[4], move[5])
    flags = []
    eight = (table[2] == '8' and len(stacks) == 8 and
             ledger.posts[2:] == [('straddle', ledger.order[3], 2 * bb)])
    if eight:
        if (sb, bb) == (25, 50) and ledger.posts[0] == ('sb', ledger.small, 20):
            # This stake is printed as 0.25/0.50 but actually posts 0.20/0.50/1.
            ledger.sb = 20
            rows[0] = rows[0].replace('($' + h[2] + '/', '($0.20/')
            flags.append(f'small_blind:{ledger.small}')
        _exclude_missing_seats(rows, index, end, names, ledger, flags)
    ledger.start(0)
    lines = rows[:hole + 1]
    board, known, refunds, awards = [], {}, [], Counter()
    dealt = showdown = closed = False
    closing_refund = None
    inferred = set()
    unconfirmed_checks = set()
    for source_index in range(hole + 1, end):
        line = rows[source_index]
        if eight and not closed and ledger.pending:
            # Some captures flush quick-fold notifications out of order.
            # Move folds only. The sequence of wager sizes and all other
            # decisions stays byte-for-byte intact on the same street.
            seat = ledger.next_seat()
            if (ledger.street and line.endswith(': folds') and names.get(line[:-7]) != seat):
                j = source_index
                while j < end and rows[j].endswith(': folds') and names.get(rows[j][:-7]) != seat:
                    j += 1
                move = store.MOVE.fullmatch(rows[j]) if j < end else None
                if (move and names.get(move[1]) == seat
                        and (move[2]=='folds' or (ledger.high and move[2]=='calls')
                             or (move[2]=='bets' and names.get(line[:-7]) in ledger.acted_at))):
                    line = rows.pop(j)
                    rows.insert(source_index,line)
                    flags.append(f'fold_order:{seat}')
            # Live SB / BB posts prove participation. A missing response
            # with a bare loss must cost zero and cannot be a check facing
            # a straddle. Do not apply this to a missing straddle option.
            while (ledger.street==0 and seat in (ledger.small, ledger.big)
                   and seat not in ledger.acted_at and ledger.paid[seat]<ledger.high
                   and (nxt := store.MOVE.fullmatch(line)) and names.get(nxt[1]) != seat):
                name = next(n for n, i in names.items() if i == seat)
                role = 'small' if seat==ledger.small else 'big'
                summary = f'Seat {seat}: {name} ({role} blind) lost'
                if summary not in rows[end+1:] or any(s.startswith(name+': ') for s in rows[source_index:end]):
                    break
                rows[rows.index(summary,end+1)] = summary[:-4] + 'folded before Flop'
                ledger.act(seat,'fold',None,None,None)
                lines.append(name+': folds')
                flags.append(f'preflop_fold:{seat}')
                seat = ledger.next_seat()
            if seat is None:
                raise ValueError('unexpected_action')
            # Do not infer both a check and a later fold for a player
            # with no intervening decision. A free fold also fits.
            st = ledger.street
            tag = STREETS[st].lower()
            if st and not ledger.high and (st, 'check') not in inferred:
                nxt = store.MOVE.fullmatch(line)
                advanced = (BOARD[st+1].fullmatch(line) if st < 3
                            else line == '*** SHOW DOWN ***')
                # An out-of-turn fold by a different player is not proof
                # of a wager. A subsequent explicit check rules one out.
                followed_by_check = (nxt and nxt[2]=='folds' and source_index+1 < end
                                     and rows[source_index+1].endswith(': checks'))
                if ((nxt and (nxt[2] in ('checks', 'bets') or followed_by_check)
                     and names.get(nxt[1]) != seat)
                        or (len(ledger.pending) == 1 and advanced)):
                    name = next(n for n, i in names.items() if i == seat)
                    ledger.act(seat, 'check', None, None, None)
                    lines.append(name + ': checks')
                    flags.append(f'{tag}_check:{seat}')
                    inferred.add((st, 'check'))
                    unconfirmed_checks.add(seat)
                elif (len(ledger.live)==2 and ledger.pending=={seat} and seat not in unconfirmed_checks
                      and (award:=AWARD.fullmatch(line)) and names.get(award[1])==ledger.last
                      and ledger.last in ledger.acted_at):
                    # In HU the other player checked and won this street
                    # without showdown, payment or refund. Only a free
                    # fold closes the hand with that exact ledger.
                    name = next(n for n, i in names.items() if i == seat)
                    for n in range(end+1,len(rows)):
                        if re.fullmatch(rf'Seat {seat}: {name}(?: \((?:button|small blind|big blind)\))? lost',rows[n]):
                            rows[n] = rows[n][:-4] + 'folded on the ' + tag.title()
                            ledger.act(seat,'fold',None,None,None)
                            lines.append(name+': folds')
                            flags.append(f'{tag}_fold:{seat}')
                            break
            elif (ledger.high > ledger.paid[seat] and (st, 'fold') not in inferred
                  and (st or seat in ledger.acted_at) and seat not in unconfirmed_checks
                  and (line.startswith('*** ') or _expected_refund(ledger, line, names)
                       or ((nxt := store.MOVE.fullmatch(line)) and names.get(nxt[1]) != seat))):
                # This player already participated, is facing a wager, and
                # has no later action or showdown claim. A call or raise
                # would require an extra payment. Reconcile every cent
                # against the pot, refunds and awards before accepting.
                name = next(n for n, i in names.items() if i == seat)
                lost = re.compile(rf'Seat {seat}: {name}(?: \((?:button|small blind|big blind)\))? lost')
                for n in range(end + 1, len(rows)):
                    if lost.fullmatch(rows[n]):
                        status = 'folded on the ' + tag.title() if st else 'folded before Flop'
                        rows[n] = rows[n][:-4] + status
                        ledger.act(seat, 'fold', None, None, None)
                        lines.append(name + ': folds')
                        flags.append(f'{tag}_fold:{seat}')
                        inferred.add((st, 'fold'))
                        break
        if line.startswith('*** '):
            if not closed:
                ledger.close(len(lines))
            if showdown or awards:
                raise ValueError('invalid_street')
            if line == '*** SHOW DOWN ***':
                closed = showdown = True
                line = '*** SHOWDOWN ***'
            else:
                street = ledger.street + 1
                m = BOARD[street].fullmatch(line) if street < len(BOARD) else None
                if not m or (board and m[1].split(' ') != board):
                    raise ValueError('invalid_street')
                board.extend(m[m.lastindex].split(' '))
                if len(board) != street + 2 or any(not store.BOARD.fullmatch(c) for c in board):
                    raise ValueError('invalid_cards')
                ledger.start(street)
                closed = False
        elif move := store.MOVE.fullmatch(line):
            if closed or refunds or move[2] == 'Bet & Muck':
                raise ValueError('unexpected_action')
            seat = _seat(names, move[1])
            if move[2] == 'raises' and ledger.live - ledger.allin == {seat}:
                line, excess = _closing_call(ledger, seat, move)
                closing_refund = (seat, excess)
                flags.append(f'closing_call:{seat}')
                move = store.MOVE.fullmatch(line)
            ledger.act(seat, store.VERBS[move[2]], move[3], move[4], move[5])
            unconfirmed_checks.discard(seat)
        elif card := store.KNOWN_CARDS.fullmatch(line):
            seat = _seat(names, card[1] or card[2])
            if card[1]:
                if dealt or closed or ledger.street or ledger.acted_at:
                    raise ValueError('invalid_deal')
                dealt = True
            else:
                if not closed:
                    ledger.close(len(lines))
                closed = True
                if awards:
                    # Voluntary reveals after a fold are retrospective only.
                    # Neither the winner's reveal nor the loser's creates a
                    # showdown or changes who held the pot.
                    if len(ledger.live) != 1 or set(awards) != ledger.live or showdown:
                        raise ValueError('invalid_show')
                    label = 'winner_show' if seat in ledger.live else 'folded_show'
                    flags.append(f'{label}:{seat}')
                elif seat not in ledger.live:
                    if not (eight and showdown and seat in ledger.folded):
                        raise ValueError('invalid_show')
                    flags.append(f'folded_show:{seat}')
            _cards(known, seat, card[3])
        else:
            refund = store.RETURN.fullmatch(line)
            award = AWARD.fullmatch(line)
            if not refund and not award:
                raise ValueError('invalid_amount' if '$-' in line else 'unknown_action')
            if not closed:
                ledger.close(len(lines))
            closed = True
            if refund:
                if awards:
                    raise ValueError('refund_mismatch')
                payment = (_seat(names, refund[2]), _amount(refund[1]))
                if payment == closing_refund:
                    closing_refund = None
                else:
                    refunds.append((*payment, len(lines), line))
                continue
            awards[_seat(names, award[1])] += _amount(award[2])
        lines.append(line)
    if not closed:
        ledger.close(len(lines))
    if showdown != (len(ledger.live) > 1) or (showdown and len(board) != 5):
        raise ValueError('invalid_showdown')
    pot, rake = _summary(rows[end + 1:], ledger, names, board, known, awards)
    cards = board + [c for pair in known.values() for c in pair]
    if len(set(cards)) != len(cards):
        raise ValueError('card_conflict')
    if closing_refund:
        raise ValueError('missing_refund')
    ledger.reconcile(refunds, awards, pot, rake, lines)
    canonical = '\n'.join(lines + rows[end:])
    try:
        hand, people, seats = store.parse(canonical, 'WPK', compact=False)
    except (ValueError, KeyError, TypeError, IndexError, OverflowError):
        raise ValueError('canonical_record') from None
    if not hand[-1]:
        raise ValueError('canonical_record')
    if repairs is not None:
        repairs.extend(flags)
    return hand, people, seats, False
