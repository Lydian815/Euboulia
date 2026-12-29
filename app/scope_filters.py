"""Optional hand and starting-stack filters. No persistent tables or indexes."""
import sys
import store

FIELDS={'bb','minStack','maxStack','dealtMin','dealtMax','potType','currency','straddle'}
POTS=('unraised','limped','single_raised','three_bet','four_bet_plus','straddled')

def validate(scope):
    if scope.get('currency','') not in ('','CNY','USD','EUR','GBP','$'):
        raise ValueError('Unsupported currency')
    for field in ('bb','straddle','minStack','maxStack'):
        v=scope.get(field)
        if v is None:continue
        if type(v) not in (int,float) or not 0<=v<=sys.float_info.max or (field=='bb' and v==0):
            raise ValueError('大盲需为正数，筹码范围需为非负数，不能填写文字、布尔值或无穷大。')
        if type(v)==int and v>2**63-1:
            scope[field]=float(v)
    for field in ('dealtMin','dealtMax'):
        v=scope.get(field)
        if v is not None and (type(v)!=int or not 2<=v<=9):
            raise ValueError('发牌人数须为 2 至 9 的整数。')
    for low,high,name in (('minStack','maxStack','开局筹码'),('dealtMin','dealtMax','发牌人数')):
        if scope.get(low) is not None and scope.get(high) is not None and scope[low]>scope[high]:
            raise ValueError(name+'下限不得大于上限。')
    kind=scope.get('potType','')
    if type(kind)!=str or (kind and kind not in POTS):
        raise ValueError('底池类型无效，请选择已支持的翻前结构。')

def pot_type(raw,bb):
    """Classify once preflop ends. A short all-in is not a full raise."""
    if not bb or bb<=0:return None
    text=store.unpack(raw).partition('*** FLOP')[0].partition('*** FIRST FLOP')[0]
    names=store.dealt_names(text)
    required=round(bb*100)
    highest=raises=0
    called=acted=False
    for street,_,action,_,total,_ in store._moves(text,names):
        if street!='preflop':break
        if action=='straddle':return 'straddled'
        if action in ('check','fold','call','raise','bet'):acted=True
        if action=='call':called=True
        if total>highest:
            size=total-highest
            if size>=required:
                required=size
                if action=='raise':raises+=1
            highest=total
    if not acted:return None
    if not raises:return 'limped' if called else 'unraised'
    return ('single_raised','three_bet','four_bet_plus')[min(raises,3)-1]

def register(db,scope):
    if not scope.get('potType') or scope.get('_packed') or scope.get('_multi'):return
    # One read snapshot, one connection. Each registration replaces the old
    # closure. Zero is unseen, one is classified but unknown. Never cache raw.
    labels=(None,None)+POTS
    codes={label:i for i,label in enumerate(labels)}
    pages={}
    def classify(hid,raw,bb):
        page,index=divmod(hid,4096)
        data=pages.get(page)
        if data is None:
            # Cap sparse or very large databases at 16 MiB of classification
            # bytes. Holes in hand IDs do not cause a large allocation.
            if len(pages)>=4096:return pot_type(raw,bb)
            data=pages[page]=bytearray(4096)
        code=data[index]
        if not code:
            code=data[index]=codes[pot_type(raw,bb)]
        return labels[code]
    db.create_function('sand_preflop',3,classify,deterministic=True)

def add_sql(scope,tests,args,player=True):
    event=[]
    for key,column in (('tournament','tournament'),('level','level'),('mttSB','sb'),('mttAnte','ante')):
        if scope.get(key) not in (None,''):
            event.append(column+'=?')
            args.append(scope[key])
    if event:
        tests.append('h.id IN (SELECT hid FROM mtt_hands WHERE '+' AND '.join(event)+')')
    if scope.get('currency'):
        tests.append('h.currency=?')
        args.append(scope['currency'])
    # Zero is an explicit ordinary game. None means either structure.
    if scope.get('straddle') is not None:
        tests.append('h.straddle=?')
        args.append(scope['straddle'])
    if scope.get('bb') is not None:
        tests.append('h.bb=?')
        args.append(scope['bb'])
    lower,upper=scope.get('dealtMin'),scope.get('dealtMax')
    if lower is not None or upper is not None:
        tests.append('((h.layout & 32767)/2268+2) BETWEEN ? AND ?' if scope.get('_packed') else
                     '(SELECT count(*) FROM seats dealt WHERE dealt.hid=h.id) BETWEEN ? AND ?')
        args.extend((lower if lower is not None else 2,upper if upper is not None else 9))
    if player:
        for field,op in (('minStack','>='),('maxStack','<=')):
            if scope.get(field) is not None:
                # Convert dollars to whole cents before dividing, so e.g.
                # $0.30/$0.10 lies exactly on the inclusive 3 BB boundary.
                tests.append('round(s.stack*100.0)/nullif(round(h.bb*100.0),0)'+op+'?')
                args.append(scope[field])
    if scope.get('potType'):
        if scope.get('_multi'):
            if scope['potType']=='straddled':tests.append('h.straddle>0')
            else:
                tests.append('h.kind=?')
                args.append(scope['potType'])
        elif scope.get('_packed'):
            tests.append('((h.layout & 32767)/324)%7=?')
            args.append(1+POTS.index(scope['potType']))
        else:
            tests.append('sand_preflop(h.id,h.raw,h.bb)=?')
            args.append(scope['potType'])

POSTINGS="""SELECT j.value FROM main.players p
 JOIN main.postings ix ON ix.pn=p.pn CROSS JOIN json_each(eu_ids(ix.ids)) j
 WHERE p.id IN (WITH wanted(id) AS (SELECT value FROM json_each(?))
     SELECT id FROM wanted UNION ALL SELECT pid FROM main.alias_links WHERE alias IN (SELECT id FROM wanted))"""

def stack_matches(scope,stack,bb_cents):
    if stack is None or bb_cents<=0:return False
    size=round(stack*100)/bb_cents
    low,high=scope.get('minStack'),scope.get('maxStack')
    return (low is None or size>=low) and (high is None or size<=high)
