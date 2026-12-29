"""Manual-line sizing in cents. Keep the wire format in sync with line_sizes.h."""
import ctypes
import struct

import store


METRICS = ('potPct', 'raiseX', 'raiseBB', 'spr', 'sizeDelta')
FIELDS = frozenset((*METRICS, 'allIn'))
LIMIT = 4294967295
_STEP = struct.Struct('<10I')
_INTERVAL = struct.Struct('<dd')


def _ranges(value):
    # A single pair remains valid for saved lines from older releases.
    return value if isinstance(value[0], list) else (value,)


def validate(node, index):
    action = node['action']
    aggressive = action in ('bet', 'raise')
    if 'allIn' in node and (type(node['allIn']) is not bool or not (aggressive or action == 'call')):
        raise ValueError(f'第 {index} 步仅跟注、下注或加注可指定是否全下。')
    for name in METRICS:
        if name not in node:
            continue
        if ((name in ('raiseX', 'raiseBB') and action != 'raise') or
                (name in ('potPct', 'sizeDelta') and not aggressive) or
                (name == 'sizeDelta' and node['street'] == 'preflop')):
            raise ValueError(f'第 {index} 步的街或动作不支持 {name}。')
        value = node[name]
        lower = -LIMIT if name == 'sizeDelta' else 0
        if not isinstance(value, list) or not value or any(
                not isinstance(pair, list) or len(pair) != 2 or
                any(type(v) not in (int, float) for v in pair) or
                not lower <= pair[0] <= pair[1] <= LIMIT
                for pair in _ranges(value)):
            raise ValueError(f'请检查第 {index} 步 {name} 的区间上下限，范围含两端。')


def bet_bounds(node):
    """The packed layout stores floor(% pot) + 1 for the first postflop bet."""
    if 'potPct' not in node:
        return 1, 16383
    spans = _ranges(node['potPct'])
    lo = min(pair[0] for pair in spans)
    hi = max(pair[1] for pair in spans)
    return 1 + min(16382, int(lo)), 1 + min(16382, int(hi))


def matches(node, event, seat, before, pot, bb, cents):
    """True/False are a known match/miss. None requires unknown evidence."""
    if 'allIn' in node and bool(event['allin']) != node['allIn']:
        return False

    def inside(name, value):
        return any(lo <= value <= hi for lo, hi in _ranges(node[name]))

    def contribution(move):
        return cents(move['amount']) * (-1 if move['action'] == 'return' else 1)

    paid = cents(event['amount'])
    total = cents(event['total']) if event['action'] == 'raise' else paid
    if 'potPct' in node:
        if pot <= 0 or total <= 0:
            return None
        if not inside('potPct', 100 * total / pot):
            return False
    if 'raiseX' in node:
        # The outstanding street total includes the actor's own earlier wager.
        high = max((cents(y['total']) for y in before if y['street'] == event['street']), default=0)
        if high <= 0 or total <= 0:
            return None
        if not inside('raiseX', total / high):
            return False
    if 'raiseBB' in node:
        if bb <= 0 or total <= 0:
            return None
        if not inside('raiseBB', total / bb):
            return False
    if 'spr' in node:
        if seat['stack'] is None or pot + paid <= 0:
            return None
        committed = sum(contribution(y) for y in before if y['seat'] == event['seat'])
        remaining = cents(seat['stack']) - committed - paid
        if remaining < 0:
            return None
        if not inside('spr', remaining / (pot + paid)):
            return False
    if 'sizeDelta' in node:
        prev = store.STREET[event['street']] - 1
        old_pot = pot
        for y in reversed(before):
            old_pot -= contribution(y)
            street = store.STREET[y['street']]
            if street < prev:
                break
            if street == prev and y['action'] in ('bet', 'raise'):
                old_total = cents(y['total'] if y['action'] == 'raise' else y['amount'])
                if min(pot, total, old_pot, old_total) <= 0:
                    return None
                # Subtract rational percentages before rounding to a double.
                delta = 100 * (total * old_pot - old_total * pot) / (pot * old_pot)
                return inside('sizeDelta', delta)
        return False
    return True


def pack(header, steps, streets, roles, verbs):
    """Append the interval count, 64 step records, then all closed ranges."""
    records = bytearray(64 * _STEP.size)
    intervals = bytearray()
    for i, node in enumerate(steps):
        first = len(intervals) // _INTERVAL.size
        counts = []
        for name in METRICS:
            ranges = _ranges(node[name]) if name in node else ()
            counts.append(len(ranges))
            for lo, hi in ranges:
                intervals.extend(_INTERVAL.pack(lo, hi))
        all_in = 1 + int(node['allIn']) if 'allIn' in node else 0
        _STEP.pack_into(records, i * _STEP.size, streets.index(node['street']),
                        roles.index(node['actor']), verbs[node['action']], all_in, first, *counts)
    raw = bytearray(struct.pack(f'<{len(header) + 1}I', *header, len(intervals) // _INTERVAL.size))
    raw.extend(records)
    raw.extend(intervals)
    return (ctypes.c_uint32 * (len(raw) // 4)).from_buffer(raw)
