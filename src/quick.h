#pragma once
#include "quick_index.h"
// Read existing packed action tapes. Only selected hand references, counters
// and one evidence page are retained. Query codes match quick.py.
namespace view { namespace quick {
using namespace ggparser;
enum Spot { Any, Open, VsOpen, VsThree, VsFour, Squeeze, VsSqueeze, Steal, Blind, Limp,
            CBet, VsCB, CheckRaise, VsXR, Donk, VsDonk, Stab, VsBet, Probe, VsProbe, Delay, VsDelay };
struct Input {
    U street,spot,actors,opponents,relative,effective,pot,verb,offset,nranges,inclusive;
    U low,high,limit,ranges[12],prefetch; // hundredths of BB or percent
};
struct Stat {
    L n=0,hits=0,known=0,evKnown=0,shown=0,shownKnown=0,shownWon=0,won=0,verbs[5]{};
    double net=0,profit=0,ev=0,matched=0,pot=0;
    void merge(const Stat& s){
        n+=s.n;hits+=s.hits;known+=s.known;evKnown+=s.evKnown;
        shown+=s.shown;shownKnown+=s.shownKnown;shownWon+=s.shownWon;won+=s.won;
        for(int i=0;i<5;i++)verbs[i]+=s.verbs[i];
        net+=s.net;profit+=s.profit;ev+=s.ev;matched+=s.matched;pot+=s.pot;
    }
    void add(U v,bool hit,const Seat& s,double blind,double adj,double sunk,double before){
        ++n;++verbs[v-4];
        if(!hit)return;
        ++hits;pot+=before;
        bool sd=(s.bits&16)!=0;
        shown+=sd;
        if(s.net==missing)return;
        ++known;shownKnown+=sd;shownWon+=sd&&s.net>0;won+=s.net>0;
        net+=s.net/blind;profit+=(s.net+sunk)/blind;
        if(std::isfinite(adj)){++evKnown;ev+=adj*100/blind;matched+=s.net/blind;}
    }
};
struct Item {U ref,block,index,mask;};
struct Proof {U id,pn,day,time,seat,decision,position,verb;double size,net;char site[32],board[16];};
struct Query {
    View& view;Plan plan;Input f;
    std::vector<Item> rows;
    std::map<L,Stat> table;
    std::vector<Proof> page;
    size_t at=0,packStart=0;
    L scanned=0,skipped=0;
    Decoder decoder;S events,tape,data;
    Query(View& v,Plan p,Input x):view(v),plan(p),f(x){}
    void accept(const Item& r,U who,U other,U verb,U decision,L before,L sunk,L amount,L denom){
        if(!(r.mask&bit(who)))return;
        auto& b=view.blocks[r.block];U n=b.count(r.index);
        auto& h=b.hands[r.index];auto seats=b.group(r.index,n);auto a=seats[who];
        U pos=a.bits&15,opp=other<n?seats[other].bits&15:9;
        if(!(f.actors&bit(pos))||(f.opponents&&!(f.opponents&bit(opp))))return;
        if(plan.rivals&&(other==n||!plan.member(seats[other].pn,2)))return;
        U ip=other==n?0:seat_order(pos,n)>seat_order(opp,n)?1:2;
        if(f.relative&&ip!=f.relative)return;
        U stack=a.stack;
        if(f.effective){
            if(other==n||stack==none||seats[other].stack==none)return;
            stack=std::min(stack,seats[other].stack);
        }
        double depth=stack==none?-1:double(stack)/h.bb;
        if(f.nranges){
            bool ok=false;
            for(U j=0;j<f.nranges;j++){
                U lo=f.ranges[2*j],hi=f.ranges[2*j+1];
                if(stack!=none && L(stack)*100>=L(lo)*h.bb&&(hi==none||L(stack)*100<L(hi)*h.bb))ok=true;
            }
            if(!ok)return;
        }
        // Compare rational sizes before rounding for display.
        L scaled=amount*(f.street?10000ULL:100ULL);
        if(f.low!=none){
            if(!denom||scaled<L(f.low)*denom)return;
            if(f.high!=none&&(scaled>L(f.high)*denom||(!f.inclusive&&scaled==L(f.high)*denom)))return;
        }
        const bool hit=!f.verb||verb==f.verb;
        double adj=b.adjusted(r.index,who,a.net/100.);
        auto add=[&](U kind,U id,bool match){
            table[(L(kind)<<32)|id].add(verb,match,a,h.bb,adj,double(sunk),double(before)/h.bb);
        };
        add(0,0,hit);add(1,pos,hit);add(2,opp,hit);add(3,ip,hit);
        add(4,depth<0?5:depth<40?0:depth<80?1:depth<120?2:depth<200?3:4,hit);
        add(5,h.day/100,hit);add(6,verb,true);
        auto& ex=b.extra[r.index];
        U code=0,made=0,detail=0,profile=0,draw=0;
        if(a.hole){
            U first=a.hole&255,last=a.hole>>8;
            if(first<last)std::swap(first,last);
            if(first<=52&&last){
                U x=(first-1)/4,y=(last-1)/4;
                code=1+(13*x+y)*3+(x==y?0:(first-1)%4==(last-1)%4?1:2);
                if(f.street){
                    static const Request req=[]{
                        Request spec{};spec.retrospective=1;
                        spec.group=bit(1)|bit(line_cards::HandDetail)|bit(line_cards::HandProfile)|bit(line_cards::DrawClass);
                        return spec;
                    }();
                    Dims d;
                    if(dimensions(d,req,a,ex,f.street,ip,f.street)){
                        made=d.value[1];detail=d.value[line_cards::HandDetail];
                        profile=d.value[line_cards::HandProfile];draw=d.value[line_cards::DrawClass];
                    }
                }
            }
        }
        add(7,code,hit);
        if(f.street){
            add(8,made,hit);add(9,detail,hit);add(10,profile,hit);add(11,draw,hit);
        }
        if(hit&&page.size()<f.limit&&table[0].hits>f.offset){
            Proof item{h.id,a.pn,h.day,h.clock,U(a.bits>>9),decision,pos,verb,
                denom?double(scaled)/denom/100:-1,a.net==missing?NAN:double(a.net)/h.bb,{},{}};
            std::memcpy(item.site,ex.site,32);
            if(f.street)std::memcpy(item.board,ex.board,(f.street+2)*3-1);
            page.push_back(item);
        }
    }
    void run(const Item& r,V moves,U drop){
        auto& b=view.blocks[r.block];U n=b.count(r.index);auto seats=b.group(r.index,n);
        U bb=b.hands[r.index].bb;
        require(moves.size()%10==0&&n<=9&&bb,"bad quick history");
        int ids[128];std::fill_n(ids,128,-1);
        for(U i=0;i<n;i++)ids[seats[i].bits>>9]=int(i);
        U gone=0,jammed=0,seen=0,first=n,last=n,second=n,caller=n,raises=0,calls=0,lastTo=0;
        U pre=n,prev=n,chain=n,street=0,bets=0,checked=0,bettor=n;
        bool squeezed=false,limped=false,previousChecked=false,delayed=false,lead=false,cb=false,probing=false;
        L pot=drop,paid[9]{},onStreet[9]{},stake=0,base=0,minRaise=bb;
        U spot=f.spot;
        for(size_t j=0;j<moves.size();j+=10){
            U tag=B(moves[j]),id=B(moves[j+1]),v=tag&15,t=(tag>>4)&3;
            if(t>f.street)break;
            require(id<128&&ids[id]>=0&&v<=RETURN&&t>=street,"bad quick move");
            U i=U(ids[id]),amt=get<U>(moves,j+2),to=get<U>(moves,j+6),pos=seats[i].bits&15;
            if(t!=street){
                if(!street){
                    if(howMany(gone)+2!=int(n)||jammed||!raises)return;
                    if(f.pot&&std::min(raises,3u)!=f.pot)return;
                    pre=prev=chain=last;
                }else{
                    if(gone&bit(i)||jammed||howMany(gone)+2!=int(n))return;
                    previousChecked=!bets;
                    chain=cb&&bets==1?bettor:n;
                    if(bets)prev=bettor;
                }
                std::fill_n(onStreet,9,0);minRaise=bb;
                street=t;seen=checked=bets=0;bettor=n;cb=delayed=lead=probing=false;
            }
            bool act=v>=FOLD&&v<=RAISE;
            if(!street){
                if(v==STRADDLE||v==ANTE||drop)return;
                if(act){
                    bool raise=v==RAISE,fold=v==FOLD,firstTime=!(seen&bit(i));
                    bool open=!raises&&!limped&&pos!=8;
                    bool direct=raises==1&&!limped&&!calls;
                    bool facing3=raises==2&&!limped&&i==first&&!calls;
                    bool match=false;U other=raises?last:caller;
                    switch(spot){
                    case Any:match=firstTime;break;
                    case Open:match=open;break;
                    case Steal:match=open&&pos>=5;break;
                    case VsOpen:match=direct;break;
                    case Blind:match=direct&&pos>=7&&(seats[first].bits&15)>=5;break;
                    case VsThree:match=facing3&&!squeezed;break;
                    case VsFour:match=raises==3&&!squeezed&&!limped&&!calls&&i==second&&last==first;break;
                    case Squeeze:match=raises==1&&!limped&&calls==1;break;
                    case VsSqueeze:match=facing3&&squeezed;break;
                    case Limp:match=firstTime&&!raises&&calls==1;break;
                    }
                    if(f.verb==RAISE&&match){
                        const U others=(bit(n)-1)&~(gone|jammed|bit(i));
                        L high=raises?lastTo:bb;
                        if(!others||seats[i].stack==none||seats[i].stack<=high||
                           (!firstTime&&high<onStreet[i]+minRaise))match=false;
                    }
                    if(!f.street&&match)accept(r,i,other,v,U(j/10+1),pot,paid[i],lastTo,raises?bb:0);
                    seen|=bit(i);
                    if(raise){
                        if(!raises)first=i;
                        if(raises==1){second=i;squeezed=calls>0;}
                        U high=raises?lastTo:bb;
                        if(to>high)minRaise=std::max<L>(minRaise,to-high);
                        ++raises;last=i;lastTo=to;calls=0;
                    }else if(v==CALL){
                        if(!raises)limped=true;
                        ++calls;caller=i;
                    }
                    if(fold)gone|=bit(i);
                }
            }else if(act){
                U other=0;
                while(other<n&&(other==i||(gone&bit(other))))++other;
                if(other==n)return;
                bool oop=seat_order(pos,n)<seat_order(seats[other].bits&15,n);
                bool initial=!bets,firstTime=!(seen&bit(i));
                bool isCB=initial&&i==chain;
                bool isLead=initial&&i!=prev&&oop&&!previousChecked;
                bool isProbe=initial&&previousChecked&&oop&&prev!=i;
                bool isDelay=initial&&previousChecked&&prev==i&&pre==i;
                bool match=false;
                switch(spot){
                 case Any:match=f.low==none?firstTime:bets==1;break;
                 case CBet:match=isCB;break;
                 case VsCB:match=bets==1&&cb;break;
                 case CheckRaise:match=bets==1&&(checked&bit(i));break;
                 case VsXR:match=bets==2&&(checked&bit(other));break;
                 case Donk:match=isLead;break;
                 case VsDonk:match=bets==1&&lead;break;
                 case Stab:match=initial&&!oop&&prev==other&&(checked&bit(other));break;
                 case VsBet:match=bets==1;break;
                 case Probe:match=isProbe;break;
                 case VsProbe:match=bets==1&&probing;break;
                 case Delay:match=isDelay;break;
                 case VsDelay:match=bets==1&&delayed;break;
                }
                // Do not count a forced call/fold as a raise opportunity.
                const bool canRaise=!(jammed&bit(other))&&seats[i].stack!=none&&
                    L(seats[i].stack)+onStreet[i]>paid[i]+onStreet[other];
                if(f.verb==RAISE&&!canRaise)match=false;
                if(street==f.street&&match)accept(r,i,other,v,U(j/10+1),pot,paid[i],stake,bets?base:0);
                seen|=bit(i);
                if(v==CHECK)checked|=bit(i);
                if(v==FOLD)gone|=bit(i);
                if(v==BET||v==RAISE){
                    if(!bets){cb=isCB;lead=isLead;probing=isProbe;delayed=isDelay;}
                    stake=amt;base=pot;bettor=i;++bets;
                }
            }
            if((tag&64)||(amt&&v!=RETURN&&paid[i]+amt>=seats[i].stack))jammed|=bit(i);
            if(v==RETURN){
                if(paid[i]<amt||pot<amt)return;
                paid[i]-=amt;pot-=amt;
            }else{paid[i]+=amt;pot+=amt;onStreet[i]+=amt;}
        }
    }
    struct Window {
        U from=0,to=none;
        Row first{},last{};
        bool contains(const View& v,const Block& b,U k,U j)const{
            auto& h=b.hands[j];
            if(h.day<from||h.day>to)return false;
            Row r{h.clock,k,j,0};
            return (h.day!=from||!before(v,r,first))&&(h.day!=to||!before(v,last,r));
        }
    } window;
    void scan(U begin,U end,const std::map<U,const Index*>& byBatch,std::vector<U>& totals,bool evidence=false){
        std::vector<Packet> packets;
        for(U k=begin;k<end;k++){
            plan.check();
            auto& b=view.blocks[k];
            if(!plan.accept(b.batch)||!b.hdr.n)continue;
            if((plan.start&&b.hands[b.hdr.n-1].day<plan.start)||(plan.end&&b.hands[0].day>plan.end))continue;
            if(window.from>b.hands[b.hdr.n-1].day||window.to<b.hands[0].day)continue;
            auto it=byBatch.find(b.batch);require(it!=byBatch.end(),"missing quick batch");
            const Index& index=*it->second;
#ifdef _WIN32
            // Issue a sequential read hint only for the first broad scan.
            // Avoid faulting unrelated history, summary and player files.
            if(f.prefetch&&!plan.sparse&&!evidence){
                const char* start=reinterpret_cast<const char*>(b.marks);
                const char* stop=reinterpret_cast<const char*>(f.street?b.events:reinterpret_cast<const char*>(b.extra));
                WIN32_MEMORY_RANGE_ENTRY range{const_cast<char*>(start),SIZE_T(stop-start)};
                PrefetchVirtualMemory(GetCurrentProcess(),1,&range,0);
            }
#endif
            U base=b.hands[0].ref>>9;
            for(U j=1;j<b.hdr.n;j++)base=std::min(base,b.hands[j].ref>>9);
            L prev=table[0].hits;
            const bool all=unfiltered(plan);
            auto visit=[&](U j){
                const auto& h=b.hands[j];
                if((plan.lo||plan.hi)&&!window.contains(view,b,k,j))return;
                if(!plan.day(h.day)||b.count(j)!=6||!plan.hand(h.bb,6,U(b.marks[j]&32767)/324%7))return;
                U mask=all?63:plan.match(b,j,6,b.group(j,6));
                if(!mask)return;
                ++scanned;
                if(((b.marks[j]&32767)/81)%4<f.street)return;
                U id=h.ref>>9,slot=h.ref&511;
                // In normal libraries packs are contiguous within a block.
                // Bound the packet cache even for sparse legacy references.
                U pos=(id-base)%128;
                if(pos>=packets.size())packets.resize(pos+1);
                Packet& p=packets[pos];
                if(p.number!=id)p.load(id,index,decoder);
                require(slot<p.n,"quick pack slot");
                U len=get<uint16_t>(p.content,slot*2);
                if(len>=65534){skipped+=len==65534;return;}
                run({h.ref,k,j,mask},V(p.content.data()+p.offsets[slot],len),0);
            };
            if(plan.sparse){
                require(plan.sparse->owner==&view,"quick roster");
                for(U j:plan.sparse->blocks[k])visit(j);
            }else for(U j=0;j<b.hdr.n;j++)visit(j);
            if(!evidence)totals[k]=U(table[0].hits-prev);
        }
    }
    void indexed(const Index* index,U count){
        validate(plan);
        require(index&&count&&f.limit<=400,"invalid quick scan");
        if(plan.lo||plan.hi){
            // Resolve global graph ordinals before narrowing the scene or seat.
            auto prefix=ranks(view,plan);
            if(prefix.empty()||!prefix.back()||plan.lo>prefix.back())return;
            auto locate=[&](U rank,U& day,Row& row){
                size_t i=size_t(std::lower_bound(prefix.begin(),prefix.end(),rank)-prefix.begin())-1;
                std::vector<Row> work;
                ordered(view,view.days.at(i),plan,work);
                day=view.days[i].day;row=work.at(rank-prefix[i]-1);
            };
            if(plan.lo)locate(plan.lo,window.from,window.first);
            if(plan.hi&&plan.hi<prefix.back())locate(plan.hi,window.to,window.last);
        }
        std::map<U,const Index*> byBatch;
        for(U i=0;i<count;i++)byBatch[index[i].batch]=index+i;
        const U blocks=U(view.blocks.size());
        const U ranges=std::min(blocks,plan.nthreads*4);
        std::vector<U> totals(blocks);
        std::vector<std::unique_ptr<Query>> jobs(ranges);
        parallel(ranges,plan.nthreads,[&](U j,U){
            auto& part=jobs[j];
            part=std::make_unique<Query>(view,plan,f);
            part->window=window;
            if(f.offset)part->f.limit=0;
            part->scan(U(L(blocks)*j/ranges),U(L(blocks)*(j+1)/ranges),byBatch,totals);
        });
        for(auto& part:jobs){
            scanned+=part->scanned;skipped+=part->skipped;
            for(auto& p:part->table)if(p.second.n)table[p.first].merge(p.second);
            for(auto& x:part->page)if(page.size()<f.limit)page.push_back(x);
        }
        if(f.offset){
            // Seek the requested page using per-block hit counts. Never
            // retain earlier pages, even for very deep pagination.
            L prefix=0;
            for(U k=0;k<blocks&&page.size()<f.limit;k++){
                if(prefix+totals[k]>f.offset&&totals[k]){
                    Query part(view,plan,f);part.window=window;
                    part.f.offset=prefix>=f.offset?0:U(f.offset-prefix);
                    part.f.limit=f.limit-U(page.size());
                    part.scan(k,k+1,byBatch,totals,true);
                    page.insert(page.end(),part.page.begin(),part.page.end());
                }
                prefix+=totals[k];
            }
        }
    }
    void select(){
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
                if(b.count(row.index)!=6)continue;
                if(!(++scanned%4096))plan.check();
                if(((b.marks[row.index]&32767)/81)%4<f.street)continue;
                auto& ex=b.extra[row.index];
                Item item{b.hands[row.index].ref,row.block,row.index,row.mask};
                if(ex.len>=4){
                    V v(b.events+ex.pos,ex.len);
                    run(item,v.substr(4),get<U>(v,0));
                }else rows.push_back(item);
            }
            if(plan.hi&&rank>=plan.hi)break;
        }
        std::sort(rows.begin(),rows.end(),[](auto a,auto b){return a.ref<b.ref;});
    }
};
API Query* quick_open(View* v,Plan* plan,Input* f,U bytes){
 try{
    require(bytes==sizeof(Input)&&f->nranges<=6&&f->street<=3&&f->spot<=VsDelay,"quick layout");
    auto q=std::make_unique<Query>(*v,*plan,*f);
    q->select();return q.release();
 }RECOVER(nullptr)
}
API Query* quick_scan(View* v,Plan* plan,Input* f,U bytes,const Index* index,U count){
 try{
    require(bytes==sizeof(Input)&&f->nranges<=6&&f->street<=3&&f->spot<=VsDelay,"quick layout");
    auto q=std::make_unique<Query>(*v,*plan,*f);
    q->indexed(index,count);return q.release();
 }RECOVER(nullptr)
}
API const char* quick_result(Query* q,U* bytes){
 try{
    S& data=q->data;data.clear();
    put(data,q->scanned);put(data,q->skipped);put(data,L(q->table.size()));
    for(auto& x:q->table){put(data,x.first);put(data,x.second);}
    for(auto& x:q->page)put(data,x);
    *bytes=U(data.size());return data.data();
 }RECOVER(nullptr)
}
API void quick_close(Query* q){delete q;}
API U quick_next(Query* q){return q->at<q->rows.size()?q->rows[q->at].ref>>9:0;}
API int quick_pack(Query* q,U id,U n,const char* tape,U nt,const char* acts,U na,U* retry){
 try{
    q->plan.check();
    require(n&&n<=512&&quick_next(q)==id&&id,"invalid pack");
    bool tapeReady=false;
    if(na)q->decoder.decode(V(acts,na),q->events);
    U count=0;
    q->packStart=q->at;
    while(quick_next(q)==id){
        auto& row=q->rows[q->at++];
        U j=row.ref&511;
        require(j<n&&q->at-q->packStart<=512,"hand outside pack");
        V a=na?field(q->events,8,j,n):V();
        if(a.size()>=4)q->run(row,a.substr(4),get<U>(a,0));
        else{
            if(!tapeReady){
                q->decoder.decode(V(tape,nt),q->tape);
                tapeReady=true;
            }
            ggparser::Hand hand;
            if(hand.parse(field(q->tape,8,j,n)))q->run(row,hand.events,U(hand.drop));
            else retry[++count]=j;
        }
    }
    retry[0]=count;return 1;
 }RECOVER(0)
}
API int quick_retry(Query* q,U j,const char* a,U size){
 try{
    for(size_t i=q->packStart;i<q->at;i++)if((q->rows[i].ref&511)==j){
        if(size>=4)q->run(q->rows[i],V(a+4,size-4),get<U>(V(a,size),0));
        else ++q->skipped;
        return 1;
    }
    return 0;
 }RECOVER(0)
}
}
}
