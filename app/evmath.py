"""Showdown equity of live hole cards conditional only on the locked board."""
from pathlib import Path
from functools import lru_cache
from itertools import permutations
import ctypes,struct,math,os,sys
DIR=Path(__file__).resolve().parent
EQUITY=DIR/('euequity'+('.dll' if os.name=='nt' else '.dylib' if sys.platform=='darwin' else '.so'))
_CARDS={r+s:i+13*j for i,r in enumerate('23456789TJQKA') for j,s in enumerate('cdhs')}
def cards(text):
    return tuple(_CARDS[v] for v in text.split())
@lru_cache(maxsize=1)
def engine():
    dll=ctypes.CDLL(str(EQUITY))
    fn=dll.eu_equity
    fn.argtypes=[ctypes.c_int,ctypes.c_int,ctypes.c_char_p,ctypes.POINTER(ctypes.c_double)]
    fn.restype=ctypes.c_int
    return fn
def exact(key,n):
    if len(key)-2*n not in (0,3,4,5) or not 2<=n<=9:raise ValueError('不支持的牌面')
    out=(ctypes.c_double*n)()
    runs=engine()(n,len(key)-2*n,key,out)
    if not runs:raise ValueError('底牌或公共牌重复')
    return tuple(out)
_REMAP=[bytes.maketrans(bytes(range(52)),bytes(13*s[i//13]+i%13 for i in range(52))) for s in permutations(range(4))]
@lru_cache(maxsize=32768)
def canonical(hands):
    # Match permutations of suits and seats without discarding suit blockers.
    order=tuple(sorted(range(len(hands)),key=lambda i:tuple(sorted((hands[i][0]%13,hands[i][1]%13)))))
    h=bytes(c for i in order for c in hands[i])
    key=min(b''.join(bytes((min(a,b),max(a,b))) for a,b in struct.iter_unpack('BB',h.translate(t))) for t in _REMAP)
    return key,order
@lru_cache(maxsize=1)
def lookup():
    p=DIR/'preflop.eqt'
    if not p.is_file():return {}
    data=p.read_bytes()
    import hashlib
    if len(data)<32 or hashlib.sha256(data[32:]).digest()!=data[:32] or (len(data)-32)%12:return {}
    return {k:(v,1-v) for k,v in struct.iter_unpack('<4sd',data[32:]) if 0<=v<=1}
@lru_cache(maxsize=65536)
def pre(key):
    if len(key)==4:
        x=lookup().get(key)
        if x:return x
    return exact(key,len(key)//2)
@lru_cache(maxsize=8192)
def dead_equity(hands,board,dead):
    # Side-pot runouts also depend on excluded cards. Do not key on live hands alone.
    data=bytes(c for h in hands for c in h)+bytes(board)+bytes(dead)
    fn=ctypes.CDLL(str(EQUITY)).eu_dead
    fn.argtypes=engine().argtypes+[ctypes.c_int]
    fn.restype=ctypes.c_int
    out=(ctypes.c_double*len(hands))()
    if not fn(len(hands),len(board),data,out,len(dead)):raise ValueError('无效边池')
    return tuple(out)

def equity(hands,board,dead=()):
    if not 2<=len(hands)<=9 or any(len(h)!=2 for h in hands):raise ValueError('底牌不完整')
    if dead:return dead_equity(tuple(map(tuple,hands)),tuple(board),tuple(sorted(dead)))
    if board:return exact(bytes(c for h in hands for c in h)+bytes(board),len(hands))
    key,order=canonical(hands)
    scores=pre(key)
    r=[0.0]*len(hands)
    for i,v in zip(order,scores):r[i]=v
    return tuple(r)
