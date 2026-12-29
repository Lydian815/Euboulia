#pragma once
// One pass over the same selection, EV, contribution and action indexes as
// the curve. No persistent table, all-hand result vector or text expansion.
namespace view { namespace profit {
enum Field { Hands, Known, Net, NetBB, EVKnown, EV, EVBB, Matched,
             VHit, VOpp, PHit, POpp, ThreeHit, ThreeOpp, Saw, Shown,
             ShownKnown, ShownWon, SawKnown, SawWon, Rake, Covered, Decisions, Fields };
struct Totals {
    double value[Fields]{};
    void add(const Totals& x){
        for(U i=0;i<Fields;++i)value[i]+=x.value[i];
    }
};
using Groups=std::map<std::pair<U,U>,Totals>;
struct Report {
    Totals pos[9];
    Groups other;
    // One representative hand per immutable batch identifies its source.
    std::map<U,U> samples;
    void merge(const Report& x){
        for(U j=0;j<9;j++)pos[j].add(x.pos[j]);
        for(auto& row:x.other)other[row.first].add(row.second);
        samples.insert(x.samples.begin(),x.samples.end());
    }
};
struct Pre {
    U folded=0,three=0,raised=0;
    bool known=false;
    void read(V seq,const Seat* s,U n,U bb){
        using namespace ggparser;
        require(seq.size()%10==0,"invalid action length");
        known=true;
        bool eligible=n==6,open=false;
        for(U j=0;j<n;j++)if(!s[j].stack||s[j].stack==none)eligible=false;
        U paid[9]{},high=0;
        for(size_t k=0;k<seq.size();k+=10){
            U tag=B(seq[k]),id=B(seq[k+1]),v=tag&15;
            if((tag>>4)&3)break;
            U i=0;
            while(i<n&&U(s[i].bits>>9)!=id)++i;
            require(i<n&&v<=RETURN,"invalid seat in history");
            if(v==FOLD)folded|=1u<<i;
            // GG scorecard definition. Exclude limps, squeezes, ante,
            // all-in opens and non-standard sizes from the opportunity set.
            if(!eligible)continue;
            U amount=get<U>(seq,k+2),to=get<U>(seq,k+6);
            paid[i]+=amount;
            if(v==SB||v==BB){
                if(open||(s[i].bits&15)!=(v==SB?7:8)||to>bb)eligible=false;
                high=std::max(high,to);
            }else if(v!=FOLD&&v!=RAISE&&v!=CALL)eligible=false;
            else if(high<bb)eligible=false;
            else if(open){
                three|=1u<<i;
                if(v==RAISE)raised|=1u<<i;
                if(v!=FOLD)eligible=false;
            }else if(v!=FOLD){
                open=v==RAISE&&(s[i].bits&15)!=8&&!(tag&64)&&paid[i]<s[i].stack
                     &&L(to)>=2ull*bb&&L(to)*10<33ull*bb;
                eligible=open;
            }
        }
    }
};
static void record(Report& out,const Block& b,U idx,U mask,V fees,const Pre& pre,bool usd){
    const Hand& h=b.hands[idx];
    U n=b.count(idx);
    const Seat* seats=b.group(idx,n);
    bool flop=pre.known&&b.extra[idx].board[0]!=0;
    Totals hand{};
    for(U i=0;i<n;i++)if(mask&(1u<<i)){
        auto& s=seats[i];
        U pos=s.bits&15,v=(s.bits>>5)&3,p=(s.bits>>7)&3;
        require(pos<9&&h.bb,"invalid position or blind");
        Totals seat{};
        auto a=seat.value;
        a[Hands]=1;
        if(v<2){a[VHit]=v;a[VOpp]=1;}
        if(p<2){a[PHit]=p;a[POpp]=1;}
        a[Decisions]=pre.known;
        a[ThreeHit]=(pre.raised>>i)&1;
        a[ThreeOpp]=(pre.three>>i)&1;
        bool saw=flop&&!(pre.folded&(1u<<i)),shown=saw&&(s.bits&16);
        a[Saw]=saw;a[Shown]=shown;
        if(s.net!=missing){
            a[Known]=1;
            a[NetBB]=double(s.net)/h.bb;
            a[Net]=usd?s.net/100.:a[NetBB];
            double ev=b.adjusted(idx,i,s.net/100.);
            if(std::isfinite(ev)){
                a[EVKnown]=1;
                a[EVBB]=ev*100/h.bb;
                a[EV]=usd?ev:a[EVBB];
                a[Matched]=a[Net];
            }
            a[ShownKnown]=shown;a[ShownWon]=shown&&s.net>0;
            a[SawKnown]=saw;a[SawWon]=saw&&s.net>0;
        }
        Metrics m{};
        allocate(m,fees,h,seats,n,1u<<i,1);
        a[Rake]=m.base+m.extra;
        a[Covered]=m.covered;
        out.pos[pos].add(seat);
        hand.add(seat);
    }
    // Keep straddled and ordinary games separate, even at the same BB.
    bool straddle=(b.marks[idx]&32767)/324%7==6;
    out.other[{straddle?2u:1u,h.bb}].add(hand);
    out.other[{3,h.day/100}].add(hand);
    out.other[{4,b.batch}].add(hand);
    out.samples.emplace(b.batch,h.id);
}
API char* eq_profit_table(View* view,Plan* query,const quick::Index* indices,U count,
                          const char* data,L size,U width,U* bytes){
 try{
    require(width==Fields&&indices&&count&&bytes,"profit table version");
    V fees(data,size_t(size));
    require(get<L>(fees,0)==size,"fee cache size");
    auto& q=*view;auto f=*query;validate(f);
    quick::Query::Window window;
    if(f.lo||f.hi){
        auto prefix=ranks(q,f);
        if(prefix.empty()||!prefix.back()||f.lo>prefix.back())window.to=0;
        else{
            auto locate=[&](U rank,U& day,Row& row){
                size_t i=size_t(std::lower_bound(prefix.begin(),prefix.end(),rank)-prefix.begin())-1;
                std::vector<Row> rows;
                ordered(q,q.days.at(i),f,rows);
                day=q.days[i].day;row=rows.at(rank-prefix[i]-1);
            };
            if(f.lo)locate(f.lo,window.from,window.first);
            if(f.hi&&f.hi<prefix.back())locate(f.hi,window.to,window.last);
        }
    }
    if(f.sparse)require(f.sparse->owner==&q,"stale player selection");
    std::map<U,const quick::Index*> byBatch;
    for(U i=0;i<count;i++)byBatch[indices[i].batch]=indices+i;
    U blocks=U(q.blocks.size()),ranges=std::min(blocks,2*f.nthreads);
    std::vector<Report> parts(ranges);
    parallel(ranges,f.nthreads,[&](U t,U){
        Decoder decoder;
        quick::Packet packet;
        std::vector<Row> rows;
        for(U k=U(L(blocks)*t/ranges);k<L(blocks)*(t+1)/ranges;k++){
            f.check();
            auto& b=q.blocks[k];
            if(!f.accept(b.batch)||!b.hdr.n)continue;
            const auto& index=*byBatch.at(b.batch);
            rows.clear();
            auto visit=[&](U i){
                auto& h=b.hands[i];
                U n=b.count(i);
                if(!f.day(h.day)||!f.hand(h.bb,n,U(b.marks[i]&32767)/324%7))return;
                if((f.lo||f.hi)&&!window.contains(q,b,k,i))return;
                U mask=f.match(b,i,n,b.group(i,n));
                if(mask)rows.push_back({h.ref,k,i,mask});
            };
            if(f.sparse){for(U i:f.sparse->blocks[k])visit(i);}
            else for(U i=0;i<b.hdr.n;i++)visit(i);
            // At most one block and one decompressed action pack per worker.
            auto byPack=[](Row x,Row y){return x.tick<y.tick;};
            if(!std::is_sorted(rows.begin(),rows.end(),byPack))std::sort(rows.begin(),rows.end(),byPack);
            for(auto r:rows){
                U pack=r.tick>>9,slot=r.tick&511;
                if(packet.number!=pack){f.check();packet.load(pack,index,decoder);}
                require(slot<packet.n,"quick pack slot");
                U len=get<uint16_t>(packet.content,slot*2);
                Pre pre;
                if(len<65534){
                    auto seq=V(packet.content).substr(packet.offsets[slot],len);
                    U n=b.count(r.index);
                    pre.read(seq,b.group(r.index,n),n,b.hands[r.index].bb);
                }
                record(parts[t],b,r.index,r.mask,fees,pre,f.usd!=0);
            }
        }
    });
    Report all;
    for(auto& part:parts)all.merge(part);
    for(U i=0;i<9;i++)if(all.pos[i].value[Hands])all.other[{0,i}]=all.pos[i];
    S out;
    for(auto& item:all.other){
        U dim=item.first.first,key=item.first.second;
        put(out,dim);put(out,dim==4?all.samples.at(key):key);
        put(out,item.second);
    }
    require(out.size()<UINT32_MAX,"too many groups");
    *bytes=U(out.size());
    auto ptr=new char[out.size()];
    if(!out.empty())std::memcpy(ptr,out.data(),out.size());
    return ptr;
 }RECOVER(nullptr)
}
}}
