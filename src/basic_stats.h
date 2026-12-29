#pragma once
// Fixed player scorecard. A selection holds only references into the current
// overview view. It is consumed in pack order, without writing a second index.
namespace view {
namespace basic {
struct Rate {
    L hits=0,opps=0;
    void add(bool hit,bool eligible=true){ if(eligible){++opps;hits+=hit;} }
};
enum Pre { Vol, Pfr, Open, Cold, Three, Sq, Fold3, Call3, Four, Fold4, Steal, NPre };
enum Post { Bet, Continuation, Missed, Lead, CheckRaise, Agg, FoldBet, FoldCB, CallCB, RaiseCB, FoldRaise, Factor, NPost };
struct Stats {
    L hands=0,players=0,known=0,first=0,last=0,skipped=0,hu=0,six=0;
    double profit=0;
    Rate pre[NPre][11]{},blind[11][3]{},show[3]{};
    Rate post[2][NPost][3]{},lines[2][12][3]{};
};
static_assert(sizeof(Stats)==8*(9+2*(11*11+33+3+2*12*3+2*12*3)));
struct Move { U actor,street,verb,to;bool allin,canRaise; };
struct Game {
    const Seat* seats;U n,mask,bb;
    const Plan& plan;
    Stats& totals;
    U straddle=0;
    static int order(int p){return p==10?7:p>=7?p-7:p+3;}
    U pos(U i)const{
        U p=seats[i].bits&15;
        if(n==8 && p==2)p=1; // normalize earlier GG packs
        if(!straddle||n<3)return p;
        if(n==3)return p==6?10:p;
        if(p>=6)return p;
        static constexpr U early[7][6]={{},{5},{4,5},{0,4,5},{0,3,4,5},{0,1,3,4,5},{0,1,2,3,4,5}};
        for(U j=0;j<n-3;++j)if(p==early[n-3][j])return j?early[n-4][j-1]:9;
        return p;
    }
    bool selected(U i)const{return mask&(1u<<i);}
    bool versus(U i)const{return !plan.rivals||plan.member(seats[i].pn,2);}
    void pre(U i,Pre key,bool hit){if(selected(i))totals.pre[key][pos(i)].add(hit);}
    // As in the cash index, forced chips never create a decision.
    void opening(const std::vector<Move>& moves){
        using namespace ggparser;
        U high=0,step=bb,op=n,cold=0,reraiser=n;
        bool four=false;
        for(auto m:moves){
            U i=m.actor,p=pos(i),v=m.verb;
            if(m.street||v==RETURN||v==CHECK||v==BET)break;
            if(v==ANTE)continue;
            if(v==SB||v==BB||v==STRADDLE){
                if(v==STRADDLE)step=m.to;
                high=std::max(high,m.to);continue;
            }
            const bool raise=v==RAISE,fold=v==FOLD,full=L(m.to)>=L(high)+step;
            if(raise){if(full)step=m.to-high;high=m.to;}
            if(op==n){
                if(!plan.rivals&&m.canRaise){
                    pre(i,Open,raise);
                    if(p>=5&&p<=7)pre(i,Steal,raise);
                }
                if(fold)continue;
                if(!raise||!full)break;
                op=i;
            }else if(reraiser==n){
                if(!cold&&versus(op)){
                    if(m.canRaise)pre(i,Three,raise);
                    if(p<8)pre(i,Cold,v==CALL);
                    U o=pos(op);
                    if(selected(i)&&p>=7&&o>=5&&o<p&&(p!=10||(o==7||o==8))){
                        U slot=(p==7?0u:p==8?2u:p==9?5u:7u)+o-5;
                        if(slot<11)for(U a=0;a<3;++a)
                            totals.blind[slot][a].add(a==(fold?0u:raise?2u:1u),a!=2||m.canRaise);
                    }
                }
                if(cold==1&&m.canRaise&&versus(op))pre(i,Sq,raise);
                if(fold)continue;
                if(raise){if(cold||!full)break;reraiser=i;}
                else ++cold;
            }else if(i!=(four?reraiser:op)){
                if(!fold)break;
            }else if(four){
                if(versus(op))pre(i,Fold4,fold);
                break;
            }else{
                if(versus(reraiser)){
                    pre(i,Fold3,fold);pre(i,Call3,v==CALL);if(m.canRaise)pre(i,Four,raise);
                }
                if(!raise||!full)break;
                four=true;
            }
        }
    }
    static void paths(const S (&played)[3],const bool (&legal)[3][3],Rate (&rates)[12][3]){
        static constexpr const char* seq[12][3]={
            {"B","B","B"},{"B","X","B"},{"X","B","B"},{"X","X","B"},{"XR","B","B"},{"XC","B","B"},
            {"C","C","C"},{"C","C","F"},{"XC","XC","XC"},{"XC","XC","XF"},{"XC","XR","B"},{"B","X","C"}
        };
        for(int i=0;i<12;++i)for(int t=0;t<3;++t){
            V want=seq[i][t],did=played[t];
            size_t j=want.size()-1;
            if(did.size()<=j||did.substr(0,j)!=want.substr(0,j))break;
            char v=want[j],actual=did[j];
            if((v=='B'||v=='X')!=(actual=='B'||actual=='X'))break;
            rates[i][t].add(v==actual,v!='R'||legal[t][j]);
            if(did!=want)break;
        }
    }
    void headsUp(const std::vector<Move>& moves){
        using namespace ggparser;
        U high=0,step=bb,opened=n,last=n,caller=n,num=0,folded=0,allin=0;
        size_t start=0;
        for(;start<moves.size()&&!moves[start].street;++start){
            auto m=moves[start];
            if(m.allin)allin|=1u<<m.actor;
            if(m.verb==STRADDLE)step=m.to;
            if(m.verb==BET||m.verb==CHECK)return;
            if(m.verb==FOLD)folded|=1u<<m.actor;
            if(m.verb==RAISE){
                if(caller!=n||L(m.to)<L(high)+step||++num>2)return;
                if(num==1)opened=m.actor;
                last=m.actor;
            }
            if(m.verb==CALL){
                if(!num||caller!=n)return;
                caller=m.actor;
            }
            if(m.verb!=ANTE&&m.verb!=RETURN&&m.to>high){
                if(m.to-high>=step)step=m.to-high;
                high=m.to;
            }
        }
        if(start==moves.size()||caller==n||last==n||last==caller||(num==2&&caller!=opened))return;
        U both=(1u<<caller)|(1u<<last);
        if((both&allin)||((folded|both)!=(1u<<n)-1))return;
        for(U hero:{last,caller}){
            const U other=hero==last?caller:last;
            if(!selected(hero)||!versus(other))continue;
            ++totals.hu;
            auto& s=seats[hero];bool sd=(s.bits&16)!=0;
            totals.show[0].add(sd);
            totals.show[1].add(s.net>0,sd&&s.net!=missing);
            totals.show[2].add(s.net>0,s.net!=missing);
            auto& post=totals.post[num-1];
            S played[3];bool legal[3][3]{};
            size_t next=start;bool chain=true;
            for(U t=0;t<3;++t){
                U bets=0,bettor=n;bool checked=false,passed=false;
                while(next<moves.size()&&moves[next].street==t+1){
                    const auto& m=moves[next++];
                    U v=m.verb;
                    if(v<FOLD||v>RAISE)continue;
                    bool bet=v==BET,raise=v==RAISE,fold=v==FOLD;
                    if(m.actor==hero){
                        size_t j=played[t].size();
                        played[t].push_back("FXCBR"[v-FOLD]);
                        if(j<3){
                            legal[t][j]=m.canRaise;
                            post[Agg][t].add(bet||raise);
                            post[Factor][t].hits+=bet||raise;
                            post[Factor][t].opps+=v==CALL;
                            if(bet||v==CHECK){
                                post[Bet][t].add(bet);
                                if(chain&&hero==last&&!j)post[Continuation][t].add(bet);
                                if(hero==caller){
                                    // A missed c-bet is the OOP aggressor checking while
                                    // the same continuation sequence is still live.
                                    if(chain&&passed&&order(pos(hero))>order(pos(other)))post[Missed][t].add(bet);
                                    if(chain&&!passed)post[Lead][t].add(bet);
                                }
                            }else if(j==0||(j==1&&checked)){
                                post[FoldBet][t].add(fold);
                                if(checked)post[CheckRaise][t].add(raise,m.canRaise);
                                if(chain&&hero==caller&&bettor==last){
                                    post[FoldCB][t].add(fold);post[CallCB][t].add(v==CALL);
                                    post[RaiseCB][t].add(raise,m.canRaise);
                                }
                            }else if(bets==2&&bettor==hero)post[FoldRaise][t].add(fold);
                        }
                        if(v==CHECK)checked=true;
                    }
                    if(v==CHECK&&m.actor==last)passed=true;
                    if(bet)bettor=m.actor;
                    if(bet||raise)++bets;
                }
                // A continuation is the aggressor's B / B B / B B B prefix.
                chain=chain&&(hero==last?played[t]=="B":(bets==1&&bettor==last));
            }
            paths(played,legal,totals.lines[num-1]);
        }
    }
    void run(V data){
        using namespace ggparser;
        require(data.size()%10==0,"invalid actions");
        int lookup[128];std::fill_n(lookup,128,-1);
        for(U i=0;i<n;++i)lookup[seats[i].bits>>9]=int(i);
        std::vector<Move> moves;moves.reserve(data.size()/10);
        int64_t paid[9]{};U street=0,high=0,step=bb,in[9]{},turn[9]{};
        bool jam=false;U live=(1u<<n)-1;
        for(size_t k=0;k<data.size();k+=10){
            U tag=B(data[k]),id=B(data[k+1]),v=tag&15,t=(tag>>4)&3;
            require(id<128&&lookup[id]>=0&&v<=RETURN&&t>=street,"bad move");
            U i=U(lookup[id]),d=get<U>(data,k+2),to=get<U>(data,k+6);
            if(street!=t){street=t;step=bb;high=0;jam=false;std::fill_n(in,9,0);}
            bool ai=(tag&64)||(v!=RETURN&&d&&paid[i]+d>=seats[i].stack);
            bool can=(t?!jam&&high>in[i]:bool(live&~(1u<<i)))&&paid[i]+high-in[i]<seats[i].stack&&
                (!turn[i]||turn[i]!=t||high-in[i]>=step);
            moves.push_back({i,t,v,to,ai,can});
            if(v==BET||v==RAISE)jam=ai;
            if(v==FOLD||ai)live&=~(1u<<i);
            if(v==STRADDLE)step=to;
            if(v>=FOLD&&v<=RAISE)turn[i]=t;
            if(v!=ANTE&&v!=RETURN&&to>high){if(to-high>=step)step=to-high;high=to;}
            if(v!=ANTE)in[i]=to;
            paid[i]+=v==RETURN?-int64_t(d):int64_t(d);
        }
        opening(moves);
        headsUp(moves);
    }
};
struct Selected {U ref,block,index,mask;};
struct Query {
    View& view;Plan plan;Stats& stats;
    std::vector<Selected> rows;
    using Shape=std::array<U,8>;
    std::map<Shape,L> distribution;
    Shape filter{};
    std::array<U,512> capacity{};
    size_t at=0,packStart=0;
    Decoder decode;S tape,events;
    Query(View& v,Plan p,Stats& dest):view(v),plan(p),stats(dest){}
    Game game(const Selected& row){
        auto& b=view.blocks[row.block];U n=b.count(row.index);
        return {b.group(row.index,n),n,row.mask,b.hands[row.index].bb,plan,stats};
    }
    void count(const Selected& row,U cap,V data,bool readable=true){
        using namespace ggparser;
        auto g=game(row);
        U sb=0,ante=0,antes=0,kind=0,anteSeat=0,big=0,mask=0;
        bool different=false;
        for(size_t k=0;k+10<=data.size();k+=10){
            U v=B(data[k])&15,id=B(data[k+1]),d=get<U>(data,k+2);
            if(v==SB)sb=d;
            else if(v==BB)big=id;
            else if(v==STRADDLE)g.straddle=get<U>(data,k+6);
            else if(v==ANTE){
                if(antes&&d!=ante)different=true;
                ++antes;ante=std::max(ante,d);anteSeat=id;
            }else break;
        }
        if(!readable)kind=4;
        else if(antes){
            kind=antes==g.n&&!different?1:antes==1&&anteSeat==big?2:3;
        }
        for(U i=0;i<g.n;++i)mask|=1u<<g.pos(i);
        Shape key{g.n,g.bb,g.straddle,cap,mask,sb,kind,ante};
        ++distribution[key];
        if(filter[0]&&key!=filter)return;
        auto& h=view.blocks[row.block].hands[row.index];
        if(!stats.first||h.day<stats.first)stats.first=h.day;
        if(h.day>stats.last)stats.last=h.day;
        ++stats.hands;
        if(g.n==6)++stats.six;
        for(U i=0;i<g.n;++i)if(g.selected(i)){
            ++stats.players;
            auto& x=g.seats[i];
            if(x.net!=missing){stats.profit+=double(x.net)/g.bb;++stats.known;}
            if(!(x.bits&64))g.pre(i,Vol,x.bits&32);
            if(!(x.bits&256))g.pre(i,Pfr,x.bits&128);
        }
        if(readable)g.run(data);
        else ++stats.skipped;
    }
    void select(U batch){
        validate(plan);
        // A legacy pack can label an eight-handed UTG+1 as UTG+2.
        // Apply the physical HUD position before ordinal range and batch.
        auto base=plan;
        base.mask=511;
        U rank=0;
        for(auto& day:view.days){
            plan.check();
            if(!plan.day(day.day))continue;
            std::vector<Row> work;
            ordered(view,day,base,work);
            for(auto row:work){
                if(plan.mask!=511){
                    auto& block=view.blocks[row.block];
                    auto g=game({0,row.block,row.index,row.mask});
                    g.straddle=(U(block.marks[row.index]&32767)/324%7)==6;
                    for(U i=0;i<g.n;++i){
                        U p=g.pos(i);
                        if(!(plan.mask&(1u<<(p==10?6:p))))row.mask&=~(1u<<i);
                    }
                    if(!row.mask)continue;
                }
                if(++rank<plan.lo)continue;
                if(plan.hi&&rank>plan.hi)break;
                auto& b=view.blocks[row.block];
                if(batch&&batch!=b.batch)continue;
                auto& h=b.hands[row.index];
                rows.push_back({h.ref,row.block,row.index,row.mask});
            }
            if(plan.hi&&rank>=plan.hi)break;
        }
        std::sort(rows.begin(),rows.end(),[](auto a,auto b){return a.ref<b.ref;});
    }
};
API Query* basic_open(View* v,Plan* plan,U batch,Stats* dest,U bytes){
 try{
    require(bytes==sizeof(Stats),"counter layout");
    auto q=std::make_unique<Query>(*v,*plan,*dest);
    q->select(batch);return q.release();
 }RECOVER(nullptr)
}
API void basic_filter(Query* q,const U* key){std::copy_n(key,8,q->filter.begin());}
API U basic_tables(Query* q,L* out,U capacity){
    U size=U(q->distribution.size());
    if(capacity>=size)for(const auto& entry:q->distribution){
        for(U v:entry.first)*out++=v;
        *out++=entry.second;
    }
    return size;
}
API void basic_close(Query* q){delete q;}
API U basic_next(Query* q){return q->at<q->rows.size()?q->rows[q->at].ref>>9:0;}
API int basic_pack(Query* q,U id,U n,const char* tape,U nt,const char* acts,U na,U* retry){
 try{
    q->plan.check();
    require(n&&n<=512&&basic_next(q)==id&&id,"invalid pack");
    // Only the original table line contains the declared capacity. Never
    // infer it from dealt seats. Decode once per pack including legacy packs.
    q->decode.decode(V(tape,nt),q->tape);
    if(na)q->decode.decode(V(acts,na),q->events);
    U count=0;
    q->packStart=q->at;
    while(basic_next(q)==id){
        auto& row=q->rows[q->at++];
        U j=row.ref&511;
        require(j<n&&q->at-q->packStart<=512,"hand outside pack");
        V a=na?field(q->events,8,j,n):V();
        V raw=field(q->tape,8,j,n);
        auto mark=raw.find("-max Seat #");
        U cap=0;
        if(mark!=V::npos&&mark&&raw[mark-1]>='2'&&raw[mark-1]<='9')cap=raw[mark-1]-'0';
        q->capacity[j]=cap;
        if(a.size()>=4)q->count(row,cap,a.substr(4));
        else{
            ggparser::Hand hand;
            if(hand.parse(raw))q->count(row,cap,hand.events);
            else retry[++count]=j;
        }
    }
    retry[0]=count;return 1;
 }RECOVER(0)
}
API int basic_retry(Query* q,U j,const char* a,U size){
 try{
    for(size_t i=q->packStart;i<q->at;i++)if((q->rows[i].ref&511)==j){
        q->count(q->rows[i],q->capacity[j],size>=4?V(a+4,size-4):V(),size>=4);
        return 1;
    }
    return 0;
 }RECOVER(0)
}
}
}
