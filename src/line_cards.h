#pragma once
// Included inside namespace view. Numeric codes mirror app/line_cards.py.
namespace line_cards {
enum Group : U {
    HandDetail=10, HandProfile, DrawClass, Runout, StraightRun, StraightDensity,
    StraightCombos, StraightChange
};
enum Detail : Code {
    Unknown, AceHigh, KingHigh, LowHigh, OverpairAA, OverpairKK, OverpairQQ,
    OverpairLow, PocketSecond, PocketThird, PocketFourth, Underpair,
    TPTK, TPSK, TP3K, TPWK, MiddlePair, ThirdPair, FourthPair, BottomPair,
    BoardPair, TopTwo, TwoPair, BoardTwoPair, PairedPair, PairedPocket,
    Set, Trips, BoardTrips, Straight, Flush, FullHouse, Quads, StraightFlush,
    PocketFifth, Overpair, Air, ProfileFD, ProfileOESD, ProfileDoubleGutshot,
    ProfileGutshot, ProfileOneEnded, ProfileCombo, WeakPair
};
enum Draw : Code {
    NoDraw=1, FD, OESD, DoubleGutshot, Gutshot, OneEnded, Combo, BackdoorStraight, BackdoorFlush
};
enum Change : Code {Unchanged=1, NewStraight, MoreStraights, FourToStraight, BoardStraight};
enum RiverTurn : Code {Brick=1, BoardPaired, FlushCompleted, StraightCompleted};

struct Cards {
    U ranks=0, pairs=0, trips=0, quads=0, suited[4]{}, n=0;
    L seen=0;
    bool add(U cardId) {
        L mask=1ULL<<(cardId-1);
        if(seen & mask)return false;
        seen|=mask;
        U r=bit((cardId-1)/4);
        quads|=trips&r; trips|=pairs&r; pairs|=ranks&r; ranks|=r;
        suited[(cardId-1)%4]|=r;
        n++;
        return true;
    }
};

struct Shape {U run, density, combos, singles;};
inline Shape shape(U ranks,U n) {
    // Duplicate the ace at the low end only. K-A-2 is not a run of three.
    U run=0;
    for(U trail=(ranks<<1)|(ranks>>12);trail;trail&=trail>>1)run++;
    U density=0,singles=0,missingPairs[10],size=0;
    for(int hi=3;hi<=12;hi++){
        U need=window(hi)&~ranks;
        int gap=howMany(need);
        density=std::max(density,U(5-gap));
        if(!gap)return {run,5,(52-n)*(51-n)/2,0};
        if(gap==1)singles|=need;
        if(gap==2){
            U k=0;
            while(k<size && missingPairs[k]!=need)k++;
            if(k==size)missingPairs[size++]=need;
        }
    }
    U pairs=0;
    for(U j=0;j<size;j++)pairs+=!(missingPairs[j]&singles);
    // Each missing rank is absent from the board, so all four suits remain.
    // All hands containing any single, plus disjoint pairs of missing ranks.
    U one=U(howMany(singles)),k=4*one;
    return {run,density,k*(2*(52-n)-k-1)/2+16*pairs,one};
}

inline void public_dims(Dims& d,const Cards& b,U group) {
    Shape info=shape(b.ranks,b.n);
    d.value[StraightRun]=Code(info.run);
    d.value[StraightDensity]=Code(info.density);
    d.value[StraightCombos]=Code(1+info.combos);
    if(!(group&1))return;
    U textures=0,colors=0;
    if(b.pairs)textures|=bit(1);
    if(howMany(b.pairs)>1)textures|=bit(2);
    if(b.trips)textures|=bit(3);
    for(U suited:b.suited){
        colors+=(suited!=0);
        if(howMany(suited)>=3)textures|=bit(11);
    }
    if(b.n==3)textures|=bit(3+colors);
    textures|=bit(info.run==1?7:info.run==2?8:9);
    if(info.combos>=32)textures|=bit(10);
    if(info.run>=4)textures|=bit(12);
    d.board=textures;
}

inline void runout(Dims& d,const Cards& b,U last) {
    U r=bit((last-1)/4);
    bool paired=(b.pairs&r)!=0;
    Shape after=shape(b.ranks,b.n),before=shape(paired?b.ranks:b.ranks^r,b.n-1);
    Change change=Unchanged;
    if(after.density==5)change=BoardStraight;
    else if(after.density==4 && before.density<4)change=FourToStraight;
    else if(after.combos && !before.combos)change=NewStraight;
    else if(after.singles>before.singles || after.combos>before.combos)change=MoreStraights;
    d.value[StraightChange]=change;
    d.value[Runout]=howMany(b.suited[(last-1)%4])>=3 ? FlushCompleted :
        paired ? BoardPaired : change==Unchanged ? Brick : StraightCompleted;
}

inline U lowest(U bits){return bits&(~bits+1u);}
inline U above(U rankBit){return 0x1fffU&~(2*rankBit-1);}

inline Code detail(U made,const Cards& b,U a,U h) {
    U matched=h&b.ranks;
    bool pocket=howMany(h)==1;
    if(made==1)return a==12?AceHigh:a==11?KingHigh:LowHigh;
    if(made==2){
        if(pocket){
            int higher=howMany(b.ranks&above(h));
            if(!higher)return a==12?OverpairAA:a==11?OverpairKK:a==10?OverpairQQ:OverpairLow;
            if(higher==howMany(b.ranks))return Underpair;
            return higher==4?Code(PocketFifth):Code(PocketSecond+higher-1);
        }
        if(!matched)return BoardPair;
        int which=howMany(b.ranks&above(matched));
        if(which)return which==howMany(b.ranks)-1?Code(BottomPair):Code(MiddlePair+which-1);
        int better=howMany(above(h^matched)&~b.ranks);
        return Code(TPTK+std::min(3,better));
    }
    if(made==3){
        if(howMany(b.pairs)==2 && (pocket?h:matched)<lowest(b.pairs))return BoardTwoPair;
        if(pocket)return PairedPocket;
        if(!matched)return BoardTwoPair;
        if(matched!=h)return PairedPair;
        return (b.ranks&~matched)<lowest(h)?TopTwo:TwoPair;
    }
    if(made==4)return pocket?Set:matched?Trips:BoardTrips;
    return Code(Straight+made-5);
}

inline bool straight(U ranks,int first=3) {
    for(int hi=first;hi<=12;hi++)if(!(window(hi)&~ranks))return true;
    return false;
}
inline Code straight_draw(U ranks,const Cards& b) {
    U prev=0,outs=0;
    bool inside=false,backdoor=false;
    for(int hi=3;hi<=12;hi++){
        U w=window(hi),miss=w&~ranks;
        int gap=howMany(miss);
        if(gap!=1 && !(b.n==3 && gap==2))continue;
        // A straight playing on the board, or lower than it, is not a personal draw.
        if(b.n+gap==5 && straight(b.ranks|miss,hi))continue;
        if(gap==2){backdoor=true;continue;}
        outs|=miss;
        if(miss&(bit(hi)|bit(hi==3?12:hi-4))){
            U present=w^miss;
            if(present==prev)return OESD;
            prev=present;
        }else inside=true;
    }
    if(howMany(outs)>1)return DoubleGutshot;
    if(outs)return inside?Gutshot:OneEnded;
    return backdoor?Code(BackdoorStraight):Code(Unknown);
}

inline void hand_dims(Dims& d,const Cards& b,const Cards& all,U a,U other) {
    U suit=0;
    for(U i=1;i<4;i++)if(howMany(all.suited[i])>howMany(all.suited[suit]))suit=i;
    int suited=howMany(all.suited[suit]),pairs=howMany(all.pairs);
    Code made=suited>=5?(straight(all.suited[suit])?9:6):all.quads?8:
        all.trips && pairs>=2?7:straight(all.ranks)?5:all.trips?4:pairs>=2?3:pairs?2:1;
    d.value[1]=made;
    Code category=detail(made,b,a,bit(a)|bit(other));
    d.value[HandDetail]=category;
    Code direct=Unknown;
    if(b.n<5){
        bool usesHole=all.suited[suit]!=b.suited[suit],fd=suited==4 && usesHole;
        U draws=fd?bit(FD):0;
        direct=fd?FD:NoDraw;
        if(made<5){
            Code sd=straight_draw(all.ranks,b);
            if(sd){
                draws|=bit(sd);
                if(sd!=BackdoorStraight){
                    direct=fd?Code(Combo):sd;
                    if(fd)draws|=bit(Combo);
                }
            }
        }
        if(b.n==3 && suited==3 && usesHole)draws|=bit(BackdoorFlush);
        d.draw=draws?draws:bit(NoDraw);
    }
    d.value[DrawClass]=direct;
    Code profile=category;
    if(made==1)profile=direct>=FD?Code(ProfileFD+direct-FD):Code(a==12?AceHigh:Air);
    else if(category>=OverpairAA && category<=OverpairLow)profile=Overpair;
    else if((category>=PocketSecond && category<=Underpair) || category==PocketFifth ||
            (category>=MiddlePair && category<=BottomPair))profile=WeakPair;
    d.value[HandProfile]=profile;
}
} // namespace line_cards

inline bool dimensions(Dims& d,const Request& req,Seat s,const Extra& extra,U street,U ip,U targetStreet) {
    using namespace line_cards;
    if(street>3 || targetStreet>3)return false;
    d.value[3]=Code((s.bits&15)+1);d.value[6]=3;d.value[7]=Code(ip);
    d.board=1;d.draw=1;
    U obs=street?street+2:0,target=targetStreet?targetStreet+2:0;
    bool needChange=(req.group&(bit(Runout)|bit(StraightChange))) && target>=4;
    Cards seen,board;
    for(U i=0;i<(needChange?std::max(obs,target):obs);i++){
        const char* p=extra.board+3*i;
        if(!*p || (i && p[-1]!=' '))return false;
        U id=card(*p,p[1]);
        if(!seen.add(id))return false;
        if(i+1==obs)board=seen;
        if(needChange && i+1==target)runout(d,seen,id);
    }
    if(obs && (req.group&(1|bit(StraightRun)|bit(StraightDensity)|bit(StraightCombos))))
        public_dims(d,board,req.group);
    if(!req.retrospective || !s.hole)return true;
    U a=s.hole&255,b=s.hole>>8;
    if(a<1||b<1||a>52||b>52)return false;
    if(a<b)std::swap(a,b);
    Cards all=board;
    if(!all.add(a) || !all.add(b))return true;
    d.visible=true;
    U ar=(a-1)/4,br=(b-1)/4;
    d.value[4]=Code(1+(ar*13+br)*3+(ar==br?0:(a-1)%4==(b-1)%4?1:2));
    d.value[5]=Code(a*256+b);
    if(obs && (req.group&(6|bit(HandDetail)|bit(HandProfile)|bit(DrawClass))))
        hand_dims(d,board,all,ar,br);
    return true;
}
