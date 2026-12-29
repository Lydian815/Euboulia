"""Constrained repair of PKNG 8-max live-straddle exports.

This recorder sometimes omits a single contribution *and* uses the truncated
pot to print both the total and the collection. Never use the printed
collection to choose an action. Infer the missing amount from an independent
call price, require the exact truncation, verify the winning cards (including
ties), then run the full unmodified ledger again. Preserve the raw export.
"""
import itertools
import re
from collections import Counter
import store

def _money(n):
    return f'{n//100}.{n%100:02d}'

def _rank(cards):
    ranks=sorted(('23456789TJQKA'.index(c[0])+2 for c in cards),reverse=True)
    grouped=sorted(((v,k) for k,v in Counter(ranks).items()),reverse=True)
    flush=len({c[1] for c in cards})==1
    straight=0
    if len(grouped)==5:
        if ranks[0]-ranks[-1]==4:straight=ranks[0]
        elif ranks==[14,5,4,3,2]:straight=5
    counts=tuple(c for c,_ in grouped)
    if flush and straight:return (8,straight)
    if counts[0]==4:tier=7
    elif counts==(3,2):tier=6
    elif flush:tier=5
    elif straight:return (4,straight)
    elif counts[0]==3:tier=3
    elif counts[:2]==(2,2):tier=2
    elif counts[0]==2:tier=1
    else:tier=0
    return (tier,*(k for _,k in grouped))

def _settle(rows,extra):
    import wpk_parser as p
    end=rows.index('*** SUMMARY ***')
    total=p.TOTAL.fullmatch(rows[end+1])
    if not total or store.money(total[2]):return False
    pot=store.money(total[1])
    awards={};won={}
    for n,row in enumerate(rows):
        if m:=p.AWARD.fullmatch(row):
            if m[1] in awards:return False
            awards[m[1]]=n,store.money(m[2])
        if n>end and (m:=p.RESULT.fullmatch(row)):
            prize=re.search(r'(?:collected|won) \(\$([\d,.]+)\)',row)
            if prize:won[m[2]]=n,store.money(prize[1])
    if (not awards or sum(v for _,v in awards.values())!=pot or
            {k:v for k,(_,v) in awards.items()}!={k:v for k,(_,v) in won.items()}):return False
    raw='\n'.join(rows)
    names=store.dealt_names(raw)
    live=set(names)
    co=next((m[2] for row in rows[end+1:] if (m:=p.RESULT.fullmatch(row))
             and m[4]=='lost' and not any(x.startswith(m[2]+': ') for x in rows[:end])),None)
    if co:live.discard(co)
    paid=Counter()
    # Some refunds appear after the runout. The strict ledger locates
    # their exact street, here we need only the total paid by each seat.
    play=[]
    for line in rows:
        if refund:=store.RETURN.fullmatch(line):
            paid[refund[2]]-=store.money(refund[1])
        else:play.append(line)
    for _,name,v,d,_,_ in store._moves('\n'.join(play),{k:k for k in names}):
        if v=='fold':live.discard(name)
        paid[name]+=d
    if sum(paid.values())!=pot+extra or not live:return False
    if len(live)>1:
        board=next((store.BOARD.findall(r) for r in rows[end:] if r.startswith('Board [')),[])
        shown={m[2]:m[3].split() for row in rows[:end] if (m:=store.KNOWN_CARDS.match(row)) and m[2]}
        if len(board)!=5 or not live<=shown.keys():return False
        scores={k:max(map(_rank,itertools.combinations(shown[k]+board,5))) for k in live}
        # Each side pot must go to the same verified winner(s).
        winners={k for k in live if scores[k]==max(scores.values())}
        for cap in set(paid.values()):
            if cap and not all(paid[k]>=cap for k in winners):return False
        live=winners
    if live!=awards.keys():return False
    # In a split the absent chips are missing from exactly one award. The
    # unmodified half and the independently evaluated tie pin its amount.
    if len(live)>2:return False
    if len(live)==2:
        amounts=sorted(v for _,v in awards.values())
        if amounts[1]-amounts[0]!=extra:return False
    who=min(live,key=lambda k:awards[k][1])
    i,original=awards[who]
    j,_=won[who]
    # The exporter can leave a final unmatched bet inside the printed
    # award. Return that exact difference once, on the correct street.
    if len(live)==1 and not any(store.RETURN.match(x) for x in rows):
        diff=paid[who]-max(v for k,v in paid.items() if k!=who)
        if diff>0:
            extra-=diff
            rows.insert(i,'Uncalled bet ($'+_money(diff)+') returned to '+who)
            i+=1
            j+=1
            end+=1
    rows[i]=f'{who} collected $'+_money(original+extra)+' from pot'
    rows[j]=re.sub(r'\(\$[\d,.]+\)','($'+_money(original+extra)+')',rows[j],count=1)
    rows[end+1]='Total pot $'+_money(pot+extra)+' | Rake $0'
    return True

def _forms(rows,order,names,st):
    hole=rows.index('*** HOLE CARDS ***')
    pre=[]; flop=[]
    street=0
    for j,line in enumerate(rows[hole+1:],hole+1):
        if line.startswith('*** FLOP '):street=1;continue
        if line.startswith('*** '):break
        if m:=store.MOVE.fullmatch(line):
            (flop if street else pre).append((j,m))
    co=order[-1]
    # A later non-all-in call from CO fixes their previous contribution.
    # A raise-to alone does not. Never guess an open size in that case.
    active=set(order)
    high=st
    first_co=None
    posts={m[1]:store.money(m[3]) for row in rows[:hole] if (m:=store.MOVE.fullmatch(row)) and m[2] in ('posts small blind','posts big blind','posts straddle')}
    minimum=st
    for j,m in pre:
        name,v=m[1],m[2]
        if name==co:
            if first_co and v in ('calls','raises'):
                idx,old,minimum=first_co
                target=None
                # A cold call behind CO (before a new raise) fixes the
                # price independently, including the caller's live blind.
                for t,b in pre:
                    if t<idx:continue
                    if t>=j:break
                    if b[2]=='raises':
                        if (not b[5] and store.money(b[4])<old+2*minimum
                                and b[1] in order[:4]):
                            target=old
                        break
                    if b[2]=='calls' and not b[5]:
                        target=store.money(b[3])+posts.get(b[1],0)
                        break
                if v=='calls' and not m[5]:
                    price=high-store.money(m[3])
                    if target is not None and target!=price:return
                    target=price
                if target is not None and old<=target<high:
                    out=rows.copy()
                    if target==old:
                        line=co+': calls $'+_money(target)
                    else:
                        line=co+': raises $'+_money(target-old)+' to $'+_money(target)
                    for t,b in pre:
                        if t<idx:continue
                        if t>=j:break
                        if b[2]=='raises':
                            amount=store.money(b[4])-target
                            if amount<=0:return
                            out[t]=b[1]+': raises $'+_money(amount)+' to $'+b[4]+(b[5] or '')
                            break
                    if m[5] and v=='calls':
                        if store.money(m[3])<=target:return
                        out[j]=co+': calls $'+_money(store.money(m[3])-target)+' and is all-in'
                    out.insert(idx,line)
                    yield out,(0 if v=='raises' or m[5] else target),'co_price',co
                return
            first_co=False
        if first_co is None and name in order[:4]:first_co=(j,high,minimum)
        if v=='folds':active.remove(name)
        if v=='raises':minimum,high=store.money(m[4])-high,store.money(m[4])
    if not flop:return
    if co not in {m[1] for _,m in pre} and any(x==f'Seat {names[co]}: {co} lost' for x in rows):
        active.discard(co)
    left=[x for x in order[1:]+order[:1] if x in active]
    if len(left)>2:
        # Occasionally the first active seat checked, then folded to a
        # bet. The order of the other players and the next street pin both.
        absent=left[0]
        if not any(m[1]==absent for _,m in flop) and flop[0][1][1]==left[1]:
            k=next((n for n,line in enumerate(rows) if re.fullmatch(
                rf'Seat {names[absent]}: {absent}(?: \([a-z ]+\))? lost',line)),None)
            bet=next((m for _,m in flop if m[2]=='bets'),None)
            if k and bet and flop[0][1][2]=='checks':
                j=next((j for j,m in flop if m[1]==left[1] and m[2]=='calls'),None)
                if j:
                    out=rows.copy()
                    out[k]=out[k][:-4]+'folded on the Flop'
                    out.insert(j,absent+': folds')
                    out.insert(flop[0][0],absent+': checks')
                    yield out,0,'flop_check_fold',absent
    if len(left)!=2:return
    oop,ip=left
    j,m=flop[-1]
    typ=[x[2] for _,x in flop]
    # In a heads-up flop the other player must have bet exactly the price
    # called. A short all-in call would only give a lower bound.
    if (typ==['calls'] and m[1]==ip or typ==['checks','calls'] and m[1]==oop and flop[0][1][1]==oop) and not m[5]:
        bettor=oop if m[1]==ip else ip
        amount=store.money(m[3])
        out=rows.copy()
        remaining=next(store.money(x[3]) for x in store.SEAT.finditer('\n'.join(rows)) if x[2]==bettor)
        remaining-=sum(d for _,i,_,d,_,_ in store._moves('\n'.join(rows[:flop[0][0]]),names) if i==names[bettor])
        out.insert(j,bettor+': bets $'+_money(amount)+(' and is all-in' if remaining==amount else ''))
        yield out,amount,'flop_bet',bettor
    # A full call is forced by both players still deciding on the next
    # street. Terminal all-ins and silent runouts supply no such evidence.
    if typ==['bets'] and m[1]==oop and not m[5]:
        seen=set()
        for x in rows[j+1:]:
            if x.startswith('*** RIVER'):break
            if b:=store.MOVE.fullmatch(x):seen.add(b[1])
        if seen==active:
            out=rows.copy()
            amount=store.money(m[3])
            out.insert(j+1,ip+': calls $'+_money(amount))
            yield out,amount,'flop_call',ip
    if typ==['bets','calls'] and m[1]==oop and not m[5] and flop[0][1][1]==ip:
        # Missing lead. The recorder printed the raise-to as an initial bet.
        idx,b=flop[0]
        high=store.money(b[3])
        size=high-store.money(m[3])
        if size>0:
            out=rows.copy()
            out[idx]=ip+': raises $'+_money(high-size)+' to $'+_money(high)+(b[5] or '')
            out.insert(idx,oop+': bets $'+_money(size))
            yield out,size,'flop_lead',oop


    if typ==['bets','calls'] and m[1]==oop and not m[5] and flop[0][1][1]==oop:
        increment=store.money(m[3])
        amount=store.money(flop[0][1][3])+increment
        out=rows.copy()
        out.insert(j,ip+': raises $'+_money(increment)+' to $'+_money(amount))
        yield out,amount,'flop_raise',ip

def recover(text,repairs,parse_strict,reason):
    import wpk_parser as p
    if not isinstance(text,str) or len(text)>100_000:return
    if str(reason) not in {'action_order','missing_action','unexpected_action','invalid_call'}:return
    try:
        rows=[l.strip().replace('¥','$') for l in text.lstrip('\ufeff').splitlines() if l.strip()]
        if len(rows)>256 or '$' in text or not p.HEADER.fullmatch(rows[0].replace('$','¥')):return
        table=p.TABLE.fullmatch(rows[1])
        names=store.dealt_names('\n'.join(rows))
        if not table or table[2]!='8' or len(names)!=8:return
        order=sorted(names,key=lambda x:(names[x]<int(table[3]),names[x]))
        st=next(store.money(m[3]) for x in rows if (m:=store.MOVE.fullmatch(x)) and m[2]=='posts straddle')
        result=None
        for out,amount,mark,name in _forms(rows,order,names,st):
            if not _settle(out,amount):continue
            flags=[]
            try:candidate=parse_strict('\n'.join(out).replace('$','¥'),repairs=flags)
            except ValueError:continue
            if result is not None:return
            result=candidate
            details=flags+[mark+':'+str(names[name]),'pot_rebuilt:'+str(amount)]
        if result is not None:
            if repairs is not None:repairs.extend(details)
            return result
    except (ValueError,KeyError,IndexError,StopIteration,TypeError):
        return



def _variants(raw, reference=None):
    """Only for diagnosis, or to check the exact price in a separate export.
    Sampling prices cannot prove uniqueness. Never admit a sampled price.
    """
    import wpk_parser as p
    if len(raw)>100000 or '$' in raw:return
    rows=[l.strip().replace('¥','$') for l in raw.lstrip('\ufeff').splitlines() if l.strip()]
    if len(rows)>256 or not p.HEADER.fullmatch(rows[0].replace('$','¥')):return
    table=p.TABLE.fullmatch(rows[1])
    names=store.dealt_names('\n'.join(rows))
    if not table or table[2]!='8' or len(names)!=8:return
    ring=sorted(names,key=lambda x:(names[x]<int(table[3]),names[x]))
    pos=rows.index('*** HOLE CARDS ***')
    pre=[];flop=[];street='preflop'
    for i in range(pos+1,len(rows)):
        if rows[i].startswith('*** FLOP '):street='flop';continue
        if rows[i].startswith('*** '):break
        if m:=store.MOVE.fullmatch(rows[i]):
            (flop if street=='flop' else pre).append((i,m))
    actor=ring[-1]
    idx=next(i for i,m in pre if m[1]==ring[0])
    minimum=old=next(store.money(m[3]) for row in rows[:pos]
                     if (m:=store.MOVE.fullmatch(row)) and m[2]=='posts straddle')
    if any(m[1]==actor for i,m in pre if i<idx):
        if len(flop)<3 or flop[0][1][2]!='bets' or flop[1][1][2]!='raises':return
        idx=flop[1][0]
        actor=flop[2][1][1]
        minimum=old=store.money(flop[0][1][3])
        moves=flop
    else:
        moves=pre
        for i,m in pre:
            if i>=idx:break
            if m[2]=='raises':old,minimum=store.money(m[4]),store.money(m[3])
    j,m=next((i,m) for i,m in moves if i>=idx and m[2]=='raises')
    high=store.money(m[4])
    k,follow=next((i,b) for i,b in moves if i>j and b[1]==actor)
    if follow[2]!='raises' and not (follow[2]=='calls' and follow[5]):return
    if reference is not None:
        target='preflop' if moves is pre else 'flop'
        prices=[next(t for s,n,v,_,t,_ in store._moves(reference,{n:n for n in names})
                     if n==actor and s==target and v in ('raise','call'))]
    else:
        prices=dict.fromkeys((old,old+minimum,old+minimum+100,old+minimum+1,high//2,high//2+100))
    for price in prices:
        if price<old or price>=high:continue
        new=rows.copy()
        new[j]=m[1]+': raises $'+_money(high-price)+' to $'+m[4]+(m[5] or '')
        if follow[2]=='calls':
            rem=store.money(follow[3])-price
            if rem<=0:continue
            new[k]=actor+': calls $'+_money(rem)+' and is all-in'
        new.insert(idx,actor+(': calls $'+_money(old) if price==old else
                              ': raises $'+_money(price-old)+' to $'+_money(price)))
        try:parsed=p._parse_strict('\n'.join(new).replace('$','¥'))
        except ValueError:continue
        yield parsed


def diagnose(raw,reason):
    if reason not in ('action_order','unexpected_action','invalid_call','missing_action'):return reason
    try:
        choices=_variants(raw)
        if next(choices,None) and next(choices,None):return 'ambiguous_price'
    except (ValueError,TypeError,IndexError,KeyError,StopIteration,RuntimeError):pass
    return reason


def from_reference(raw,blob,ts,sign):
    """Require identical players, accounting, board, actions and compatible cards."""
    import multi_keys
    try:
        parsed=next(_variants(raw,store.unpack(blob)),None)
        if not parsed:return
        hand=parsed[0]
        sig,_=multi_keys.signature(parsed,'CNY','UTC')
        if multi_keys.compare(blob,ts,sign,store.unpack(hand[4]),hand[1],sig)=='same':
            return parsed
    except (ValueError,TypeError,IndexError,KeyError,StopIteration,RuntimeError):pass
