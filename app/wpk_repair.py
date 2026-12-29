"""PKNG reconstruction for omitted contributions.

The affected exporter derives its refund and Total pot from the truncated
action log, but prints each player's independently credited amount. Test the
two possible treatments of a source refund and accept only a unique, strictly
legal sequence. For a multi-credit all-in, re-rank exposed cards and verify
each side pot. Unprovable amounts and ambiguous reconstructions stay out.
"""
from collections import Counter
from itertools import combinations
import re

import store
from pkng_recovery import _rank
from wpk_parser import TABLE, SEAT, TOTAL, AWARD, RESULT, HEADER, _amount


def _fmt(amount):
    return '$%d.%02d' % divmod(amount, 100)


def _refund(paid):
    if len(paid) < 2:
        raise ValueError('incomplete_posts')
    (who,top),(_,second) = paid.most_common(2)
    return (who,top-second) if top>second else (None,0)


def _read(text, *, allow_equal=False):
    if not isinstance(text,str) or len(text)>100_000 or '$' in text:
        raise ValueError('unsupported_format')
    rows = [l.strip().replace('¥','$') for l in text.lstrip('\ufeff').splitlines() if l.strip()]
    table = TABLE.fullmatch(rows[1])
    if not table or table[2] != '8' or len(rows)>256 or not HEADER.fullmatch(rows[0].replace('$','¥')):
        raise ValueError('unsupported_table')
    hole = rows.index('*** HOLE CARDS ***')
    end = rows.index('*** SUMMARY ***',hole+1)
    total = TOTAL.fullmatch(rows[end+1])
    if not total or _amount(total[2],zero=True):
        raise ValueError('unsupported_fee')
    pot = _amount(total[1])
    labels,stacks = {},{}
    for line in rows[2:10]:
        m = SEAT.fullmatch(line)
        if not m:
            raise ValueError('invalid_seat')
        labels[int(m[1])] = m[2]
        stacks[m[2]] = _amount(m[3])
    ring = [labels[(int(table[3])+j-1)%8+1] for j in range(8)]
    if hole!=13 or not rows[12].startswith(ring[3]+': posts straddle '):
        raise ValueError('unsupported_post')
    actions,awards,refunds = [],{},[]
    folded = set()
    paid = Counter()
    street = 0
    already = Counter()
    high = 0
    for j in range(10,end):
        line=rows[j]
        if m:=store.MOVE.fullmatch(line):
            if awards or refunds:
                raise ValueError('late_action')
            who,v = m[1],store.VERBS[m[2]]
            amount = _amount(m[3]) if m[3] else 0
            if ((v in ('fold','check')) == bool(amount)
                    or (v=='raise') != bool(m[4]) or v not in ('sb','bb','straddle',*store.DECISION)):
                raise ValueError('malformed_action')
            if v=='raise':
                target = _amount(m[4])
                if amount+high!=target:
                    raise ValueError('invalid_increment')
                amount = target-already[who]
            if amount<0:
                raise ValueError('negative_amount')
            paid[who]+=amount
            already[who]+=amount
            if j>hole:
                actions.append((j,street,who,v,high,already[who]))
                if not street and v=='fold':
                    folded.add(who)
            high=max(high,already[who])
        elif line.startswith(('*** FLOP','*** TURN','*** RIVER')):
            street+=1
            already.clear()
            high=0
        elif m:=store.RETURN.fullmatch(line):
            if awards:
                raise ValueError('late_refund')
            refunds.append((m[2],_amount(m[1])))
        elif m:=AWARD.fullmatch(line):
            if m[1] in awards:
                raise ValueError('duplicate_payout')
            awards[m[1]]=_amount(m[2])
    refund=_refund(paid)
    if (allow_equal and not refunds and sum(awards.values())==pot==sum(paid.values())
            and '*** SHOW DOWN ***' in rows):
        # With a missing flop raise, a covered call in the source no
        # longer appears matched. No refund was actually recorded.
        refund=(None,0)
    if refunds!=([refund] if refund[1] else []) or sum(paid.values())-refund[1]!=pot:
        raise ValueError('inconsistent_source')
    gap=sum(awards.values())-pot
    if gap<0 or (gap==0 and not allow_equal):
        raise ValueError('not_overpaid')
    return rows,end,ring,stacks,folded,actions,paid,awards,refund,gap


def _gaps(ring,folded,actions,shown=()):
    pre=[a for a in actions if a[1]==0]
    co=ring[-1]
    if (len(pre)>3 and [a[2] for a in pre[:3]]==ring[4:7] and pre[3][2]!=co
            and (co in shown or any(a[2]==co for a in pre[4:]))):
        yield pre[3][0],co,pre[3][4],0
    if (len(pre)>2 and [a[2] for a in pre[:3]]==[ring[4],ring[5],ring[0]]
            and not any(a[2]==ring[6] for a in actions)
            and any(a[2]==co and a[3]=='call' for a in pre[3:])):
        yield pre[2][0],co,pre[2][4],0
    if (len(pre)==6 and [a[2] for a in pre]==ring[4:]+[ring[0],ring[3]]
            and all(a[3]=='fold' for a in pre[:5]) and pre[-1][3]=='call'
            and ring[1] in shown and ring[3] in shown):
        # Both blind responses are absent. Only the small blind remains
        # on the board and the live straddle's full call fixes its price.
        yield pre[5][0],ring[1],pre[5][4],0
    if (len(pre)>7 and [a[2] for a in pre[:7]]==ring[4:]+ring[:3]
            and pre[7][2]!=ring[3] and any(a[1] and a[2]==ring[3] for a in actions)):
        # The straddle acted postflop but is skipped on the first orbit.
        # A full call after that gap independently pins down the raise.
        yield pre[7][0],ring[3],pre[7][4],0
    if (len(pre)>=10 and [a[2] for a in pre[:8]]==ring[4:]+ring[:4]
            and pre[7][2]==pre[8][2] and pre[7][3]==pre[8][3]=='raise'
            and pre[9][3]=='fold' and sum(a[3]!='fold' for a in pre[:8])==2
            and any(a[2]==pre[9][2] and a[3]=='raise' for a in pre[:7])):
        # Only the original raiser could raise between two successive
        # aggressions by the live straddle. The pot gap is the extra cost.
        yield pre[8][0],pre[9][2],pre[8][4],0
    active=[n for n in ring[1:]+ring[:1] if n not in folded and any(a[2]==n for a in pre)]
    for st in (1,2,3):
        moves=[a for a in actions if a[1]==st]
        if len(active)==2 and moves:
            if moves[0][2]!=active[0]:
                yield moves[0][0],active[0],0,st
            elif len(moves)==1 or moves[1][2]!=active[1]:
                yield moves[0][0]+1,active[1],moves[0][5],st
        elif (len(active)>2 and len(moves)>=len(active)
              and all(a[2]==n and a[3]=='check' for a,n in zip(moves,active[:-1]))
              and moves[len(active)-1][2]==active[0]):
            # Action returns to the first checker without the in-position
            # player's bet. Its amount must fit both the calls and payouts.
            yield moves[len(active)-1][0],active[-1],0,st
        active=[n for n in active if not any(a[2]==n and a[3]=='fold' for a in moves)]


def _change(rows,stacks,actions,location,amount):
    index,actor,high,street=location
    if amount<=0:
        raise ValueError('no_missing_payment')
    before=street_paid=0
    for s in rows[10:index]:
        if s.startswith(('*** FLOP','*** TURN','*** RIVER')):
            street_paid=0
        m=store.MOVE.fullmatch(s)
        if m and m[1]==actor:
            contribution=store.money(m[4])-street_paid if m[4] else (store.money(m[3]) if m[3] else 0)
            street_paid+=contribution
            before+=contribution
    allin = stacks[actor]==before+amount
    price=street_paid+amount
    if price>high:
        move = f'raises {_fmt(price-high)} to {_fmt(price)}' if high else 'bets '+_fmt(amount)
    else:
        move = 'calls '+_fmt(amount)
    if allin:
        move+=' and is all-in'
    # Only the very next aggressor can have a different increment. Never
    # change an explicit target or the cost of a call.
    for j,t,n,v,_,target in actions:
        if j<index or t!=street:
            continue
        if n==actor and v=='raise':
            raise ValueError('unverifiable_second_raise')
        if v in ('raise','bet') and price>high:
            flag=' and is all-in' if rows[j].endswith(' and is all-in') else ''
            if target<=price:
                if not flag:
                    raise ValueError('short_raise')
                rows[j]=f'{n}: calls {_fmt(target-high)}'+flag
            else:
                rows[j]=f'{n}: raises {_fmt(target-price)} to {_fmt(target)}'+flag
        if v in ('raise','bet'):
            break
    return actor+': '+move


def _settled(rows,ring,charged):
    # Independently settle each side pot by ranking every live player's
    # best five cards. Never estimate a mucked hand or award an odd chip.
    end=rows.index('*** SUMMARY ***')
    board=next((store.BOARD.findall(s) for s in rows[end:] if s.startswith('Board [')),[])
    live=set(ring)
    shown={}
    for s in rows[:end]:
        if m:=store.MOVE.fullmatch(s):
            if m[2]=='folds':
                live.remove(m[1])
        elif (m:=store.KNOWN_CARDS.fullmatch(s)) and m[2]:
            shown[m[2]]=m[3].split()
    if len(live)==1:
        return Counter({next(iter(live)):sum(charged.values())})
    if not live or len(board)!=5 or not live<=shown.keys():
        raise ValueError('incomplete_showdown')
    ranks={n:max(map(_rank,combinations(board+shown[n],5))) for n in live}
    expected=Counter()
    last=0
    for cap in sorted(set(charged.values())-{0}):
        layer=(cap-last)*sum(v>=cap for v in charged.values())
        eligible={n:r for n,r in ranks.items() if charged[n]>=cap}
        winners=[n for n,r in eligible.items() if r==max(eligible.values())]
        if not winners:
            raise ValueError('unclaimed')
        part,remainder=divmod(layer,len(winners))
        if remainder:
            raise ValueError('odd_chips')
        for n in winners:
            expected[n]+=part
        last=cap
    return expected


def _rewrite(rows,end,awards,final,returned,excess,edits):
    rows[end+1]='Total pot '+_fmt(sum(final.values()))+' | Rake $0'
    verified=set()
    for j in range(end+2,len(rows)):
        m=RESULT.fullmatch(rows[j])
        if not m or m[2] not in awards:
            continue
        n=m[2]
        won=re.search(r'(won|collected) \(\$([\d,.]+)\)',m[4])
        if not won or _amount(won[2])!=awards[n]:
            raise ValueError('summary_award')
        verified.add(n)
        result=(won[1]+' ('+_fmt(final[n])+')') if final[n] else 'lost'
        rows[j]=rows[j].replace(won[0],result)
    if verified!=awards.keys():
        raise ValueError('missing_summary')
    output=[]
    refunded=False
    for j,line in enumerate(rows):
        if j in edits:
            output.append(edits[j])
        if store.RETURN.fullmatch(line):
            continue
        if m:=AWARD.fullmatch(line):
            if excess and not refunded:
                output.append(f'Uncalled bet ({_fmt(excess)}) returned to {returned}')
                refunded=True
            if not final[m[1]]:
                continue
            line=f'{m[1]} collected {_fmt(final[m[1]])} from pot'
        output.append(line)
    return '\n'.join(output).replace('$','¥')


def _proposal(data,locations,subtract):
    original,end,ring,stacks,folded,actions,paid,awards,refund,gap=data
    rows=original.copy()
    owner,reported=refund
    # Let P be the pot printed from the incomplete log, R the printed
    # uncalled amount and C the sum of collection lines. Depending on whether
    # the exporter already deducted R from its owner's collection, the
    # missing contribution is C-P or C-P-R. Test both, never pick the nearer.
    amount=gap-(0 if subtract else reported)
    charged=paid.copy()
    marks=[]
    edits={}
    def number(n):
        return (int(TABLE.fullmatch(rows[1])[3])+ring.index(n)-1)%8+1
    for index,actor,high,street in locations:
        value=amount
        if not street and len(locations)==2:
            # A later full CO call fixes the exact opening price even when a
            # second omitted flop action contributes to the total discrepancy.
            later=next((a for a in actions if a[0]>index and a[1]==0 and a[2]==actor),None)
            if not later or later[3]!='call' or rows[later[0]].endswith(' and is all-in'):
                raise ValueError('unknown_open')
            value=later[4]-later[5]
        edits[index]=_change(rows,stacks,actions,(index,actor,high,street),value)
        charged[actor]+=value
        amount-=value
        tag=('preflop','flop','turn','river')[street]
        if not street and actor==ring[-1] and not any(a[2]==actor and a[0]<index for a in actions):
            tag='co'
        marks.append(tag+'_payment:'+str(number(actor)))
    returned,excess=_refund(charged)
    if excess:
        charged[returned]-=excess
    delta=sum(charged.values())-(sum(paid.values())-reported)
    if delta:
        marks.append(f'pot_rebuilt:{delta}')
    # A fully inactive CO is handled separately by the strict parser.
    participants=[n for n in ring if any(a[2]==n for a in actions) or any(g[1]==n for g in locations)]
    expected=_settled(rows,participants,charged)
    if not edits:
        # A completely recorded all-in may contain an extra credit to one
        # player. Only a showdown with all hole cards and all pot layers
        # solved independently can disprove that credit.
        surplus=Counter(awards)-expected
        if (len(awards)<2 or len(surplus)!=1 or expected-Counter(awards)
                or not any(s.endswith(' and is all-in') for s in rows[:end])
                or '*** SHOW DOWN ***' not in rows):
            raise ValueError('uncertain_credit')
        marks.append('showdown_credit:'+str(number(next(iter(surplus)))))
        final=expected
    else:
        final=Counter(awards)
        if subtract:
            if not reported or (not final[owner] and refund!=(returned,excess)):
                raise ValueError('no_recorded_credit')
            final[owner]+=reported
        elif reported and final[owner]>=reported:
            raise ValueError('unexplained_credit')
        if excess:
            final[returned]-=excess
        if final!=expected:
            raise ValueError('settlement_conflict')
    return _rewrite(rows,end,awards,final,returned,excess,edits),marks


def _equal(data,repairs,parse_strict):
    # No accounting gap. Only an independent full call can price the
    # omitted raise. The recorder may include the earlier payment in
    # an all-in call instead of separating it from the final payment.
    import pkng_recovery as pr
    rows,end,ring,stacks,folded,actions,paid,awards,refund,gap=data
    names=store.dealt_names('\n'.join(rows))
    st=_amount(store.MOVE.fullmatch(rows[12])[3])
    if len(awards)>1:
        choices=[]
        for out,extra,mark,name in pr._forms(rows,ring,names,st):
            if extra or mark!='co_price':
                continue
            text='\n'.join(out).replace('$','¥')
            fixed=_read(text,allow_equal=True)
            charged=fixed[6].copy()
            owner,excess=fixed[8]
            if excess:
                charged[owner]-=excess
            if _settled(out,ring,charged)==Counter(awards):
                choices.append((text,[f'{mark}:{names[name]}']))
        if len(choices)!=1:
            return None
        text,flags=choices[0]
    else:
        flop=[a for a in actions if a[1]==1]
        active=[n for n in ring[1:]+ring[:1] if n not in folded and any(a[2]==n and not a[1] for a in actions)]
        if (len(active)!=2 or len(flop) not in (2,3) or any(a[1]>1 for a in actions)
                or flop[0][3]!='bet' or flop[-1][3]!='call' or flop[0][2]!=active[0]
                or flop[1][2]!=active[0] or rows[flop[-1][0]].endswith(' and is all-in')):
            return None
        oop,ip=active
        high=flop[0][5]
        idx=flop[1][0]
        out=rows.copy()
        if len(flop)==2:
            price=flop[1][5]
            if paid[ip]+price!=stacks[ip]:
                return None
            flag=' and is all-in'
        else:
            if (flop[1][3]!='raise' or flop[-1][2]!=ip
                    or not rows[idx].endswith(' and is all-in')):
                return None
            price=flop[1][5]-flop[2][5]
            out[idx]=f'{oop}: raises {_fmt(flop[1][5]-price)} to {_fmt(flop[1][5])} and is all-in'
            flag=''
        if price<=high:
            return None
        out.insert(idx,f'{ip}: raises {_fmt(price-high)} to {_fmt(price)}'+flag)
        if not pr._settle(out,price):
            return None
        text='\n'.join(out).replace('$','¥')
        flags=[f'flop_raise:{names[ip]}',f'pot_rebuilt:{price}']
    candidate=parse_strict(text,repairs=flags)
    if repairs is not None:
        repairs.extend(flags)
    return candidate


def recover(text,repairs,parse_strict,reason):
    if str(reason) not in ('action_order','missing_action','invalid_call','unexpected_action','award_mismatch'):
        return None
    try:
        data=_read(text,allow_equal=True)
        if data[-1]==0:
            return _equal(data,repairs,parse_strict)
    except (ValueError,KeyError,IndexError,StopIteration):
        return None
    rows,end,ring,stacks,folded,actions,paid,awards,refund,gap=data
    shown={m[2] for line in rows[:end] if (m:=store.KNOWN_CARDS.fullmatch(line)) and m[2]}
    locations=list(_gaps(ring,folded,actions,shown))
    hypotheses=[[g] for g in locations]
    if locations and locations[0][3]==0 and locations[0][1]==ring[-1] and locations[0][0]==actions[3][0]:
        hypotheses.extend([locations[0],g] for g in locations[1:] if g[3]==1)
    if str(reason)=='award_mismatch':
        hypotheses.append([])
    accepted=[]
    for loc in hypotheses:
        for subtract in ((False,True) if loc and refund[1] else (False,)):
            try:
                proposal,flags=_proposal(data,loc,subtract)
                candidate=parse_strict(proposal,repairs=flags)
                if not loc and any(s.startswith(('flop_','turn_','river_','preflop_')) for s in flags):
                    continue
            except (ValueError,IndexError,KeyError):
                continue
            accepted.append((candidate,flags))
    if len(accepted)==1:
        candidate,flags=accepted[0]
        if repairs is not None:
            repairs.extend(flags)
        return candidate
