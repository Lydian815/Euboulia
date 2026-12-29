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
    Rate pre[NPre][9]{},blind[5][3]{},show[3]{};
    Rate post[2][NPost][3]{},lines[2][12][3]{};
};
static_assert(sizeof(Stats)==8*(9+2*(11*9+15+3+2*12*3+2*12*3)));
struct Move { U actor,street,verb,to;bool allin,canRaise; };
struct Game {
    const Seat* seats;U n,mask,bb;
    const Plan& plan;
    Stats& totals;
    static int order(int pos){return pos>=7?pos-7:pos+2;}
    U pos(U i)const{return seats[i].bits&15;}
    bool selected(U i)const{return mask&(1u<<i);}
    bool versus(U i)const{return !plan.rivals||plan.member(seats[i].pn,2);}
    void pre(U i,Pre key,bool hit){if(selected(i))totals.pre[key][pos(i)].add(hit);}
    // The open/defend report is six-handed. A direct defence has no intervening caller.
    void opening(const std::vector<Move>& moves,U drop){
        using namespace ggparser;
        if(n!=6||drop)return;
        for(U j=0;j<n;++j)if(!seats[j].stack||seats[j].stack==UINT32_MAX)return;
        U high=0,step=bb,op=n,cold=n,reraiser=n;
        bool inBand=false,four=false;
        for(auto m:moves){
            U i=m.actor,p=pos(i),v=m.verb;
            if(m.street||v==RETURN||v==CHECK)break;
            if(v==SB||v==BB){
                if(op!=n||p!=(v==SB?7u:8u)||m.to>bb)return;
                high=std::max(high,m.to);continue;
            }
            if(v==ANTE||v==STRADDLE||v==BET||high<bb)return;
            const bool raise=v==RAISE,fold=v==FOLD;
            bool stop=m.allin;
            if(raise){
                if(L(m.to)<L(high)+step)stop=true;
                if(m.to>high)step=m.to-high;
                high=m.to;
            }
            if(op==n){
                if(p==8)break;
                if(!plan.rivals){
                    pre(i,Open,raise);
                    if(p>=5)pre(i,Steal,raise);
                }
                if(fold)continue;
                if(!raise||stop)break;
                op=i;inBand=L(m.to)>=2ull*bb && L(m.to)*10<33ull*bb;
            }else if(reraiser==n){
                if(p<=pos(op))break;
                if(cold==n&&inBand&&versus(op)){
                    pre(i,Three,raise);
                    if(p!=8)pre(i,Cold,v==CALL);
                    if(selected(i)&&p>=7&&pos(op)>=5){
                        U slot=(p==8?2u:0u)+pos(op)-5;
                        if(slot<5)for(U a=0;a<3;++a)totals.blind[slot][a].add(a==(fold?0u:raise?2u:1u));
                    }
                }
                if(cold!=n&&versus(op))pre(i,Sq,raise);
                if(fold)continue;
                if(stop)break;
                if(raise){if(cold!=n)break;reraiser=i;}
                else if(cold!=n)break;
                else cold=i;
            }else if(i!=(four?reraiser:op)){
                if(!fold)break;
            }else if(four){
                if(versus(op))pre(i,Fold4,fold);
                break;
            }else{
                if(versus(reraiser)){
                    pre(i,Fold3,fold);pre(i,Call3,v==CALL);pre(i,Four,raise);
                }
                if(!raise||stop)break;
                four=true;
            }
        }
    }
    // Each row describes Hero's actions only. Earlier streets must be exact.
    // The final action is conditional on having a legal decision of that type.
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
            if(m.verb==STRADDLE||m.verb==BET||m.verb==CHECK)return;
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
    void run(V data,U drop){
        using namespace ggparser;
        require(data.size()%10==0,"invalid actions");
        int lookup[128];std::fill_n(lookup,128,-1);
        for(U i=0;i<n;++i)lookup[seats[i].bits>>9]=int(i);
        std::vector<Move> moves;moves.reserve(data.size()/10);
        int64_t paid[9]{};U street=0,high=0,step=bb,in[9]{},turn[9]{};
        bool jam=false;
        for(size_t k=0;k<data.size();k+=10){
            U tag=B(data[k]),id=B(data[k+1]),v=tag&15,t=(tag>>4)&3;
            require(id<128&&lookup[id]>=0&&v<=RETURN&&t>=street,"bad move");
            U i=U(lookup[id]),d=get<U>(data,k+2),to=get<U>(data,k+6);
            if(street!=t){street=t;step=bb;high=0;jam=false;std::fill_n(in,9,0);}
            bool ai=(tag&64)||(v!=RETURN&&d&&paid[i]+d>=seats[i].stack);
            bool can=!jam&&high>in[i]&&paid[i]+high-in[i]<seats[i].stack&&
                (!turn[i]||turn[i]!=t||high-in[i]>=step);
            moves.push_back({i,t,v,to,ai,can});
            if(v==BET||v==RAISE)jam=ai;
            if(v>=FOLD&&v<=RAISE)turn[i]=t;
            if(v!=ANTE&&v!=RETURN&&to>high){if(to-high>=step)step=to-high;high=to;}
            if(v!=ANTE)in[i]=to;
            paid[i]+=v==RETURN?-int64_t(d):int64_t(d);
        }
        opening(moves,drop);
        headsUp(moves);
    }
};
struct Selected {U ref,block,index,mask;};
struct Query {
    View& view;Plan plan;Stats& stats;
    std::vector<Selected> rows;
    size_t at=0,packStart=0;
    Decoder decode;S tape,events;
    Query(View& v,Plan p,Stats& dest):view(v),plan(p),stats(dest){}
    Game game(const Selected& row){
        auto& b=view.blocks[row.block];U n=b.count(row.index);
        return {b.group(row.index,n),n,row.mask,b.hands[row.index].bb,plan,stats};
    }
    void select(U batch){
        validate(plan);
        U rank=0;
        for(auto& day:view.days){
            plan.check();
            if(!plan.day(day.day))continue;
            std::vector<Row> work;
            ordered(view,day,plan,work);
            for(auto row:work){
                if(++rank<plan.lo)continue;
                if(plan.hi&&rank>plan.hi)break;
                auto& b=view.blocks[row.block];
                if(batch&&batch!=b.batch)continue;
                auto& h=b.hands[row.index];
                rows.push_back({h.ref,row.block,row.index,row.mask});
                if(!stats.first)stats.first=h.day;
                stats.last=h.day;++stats.hands;
                Game g=game(rows.back());
                if(g.n==6)++stats.six;
                for(U i=0;i<g.n;++i)if(g.selected(i)){
                    ++stats.players;
                    auto& s=g.seats[i];
                    if(s.net!=missing){stats.profit+=double(s.net)/h.bb;++stats.known;}
                    if(!(s.bits&64))g.pre(i,Vol,s.bits&32);
                    if(!(s.bits&256))g.pre(i,Pfr,s.bits&128);
                }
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
API void basic_close(Query* q){delete q;}
API U basic_next(Query* q){return q->at<q->rows.size()?q->rows[q->at].ref>>9:0;}
API int basic_pack(Query* q,U id,U n,const char* tape,U nt,const char* acts,U na,U* retry){
 try{
    q->plan.check();
    require(n&&n<=512&&basic_next(q)==id&&id,"invalid pack");
    bool tapeReady=false;
    if(na)q->decode.decode(V(acts,na),q->events);
    U count=0;
    q->packStart=q->at;
    while(basic_next(q)==id){
        auto& row=q->rows[q->at++];
        U j=row.ref&511;
        require(j<n&&q->at-q->packStart<=512,"hand outside pack");
        V a=na?field(q->events,8,j,n):V();
        auto game=q->game(row);
        if(a.size()>=4)game.run(a.substr(4),get<U>(a,0));
        else{
            if(!tapeReady){
                q->decode.decode(V(tape,nt),q->tape);
                tapeReady=true;
            }
            ggparser::Hand hand;
            if(hand.parse(field(q->tape,8,j,n)))game.run(hand.events,U(hand.drop));
            else retry[++count]=j;
        }
    }
    retry[0]=count;return 1;
 }RECOVER(0)
}
API int basic_retry(Query* q,U j,const char* a,U size){
 try{
    for(size_t i=q->packStart;i<q->at;i++)if((q->rows[i].ref&511)==j){
        if(size>=4)q->game(q->rows[i]).run(V(a+4,size-4),get<U>(V(a,size),0));
        else ++q->stats.skipped;
        return 1;
    }
    return 0;
 }RECOVER(0)
}
}
}
