#include "euquery.cpp"
namespace view {
// Directory indexed by pack id, then a uint16 offset per hand. 0 is a
// known zero. 1 means no reliable allocation. Other values point to a
// pair of charges and a list of (seat id, contributed cents) entries.
static void charge_record(V raw, S& out, U i){
    using namespace ggparser;
    const size_t at=raw.find("*** SUMMARY ***");
    if(at==V::npos)return;
    V summary=raw.substr(at+15);trim(summary);
    V line1=line(summary);
    if(!begins(line1,"Total pot ")||summary.find("\nTotal pot ")!=V::npos)return;
    int64_t fees[3]={-1,-1,-1};
    while(!line1.empty()){
        V x=take(line1,"|");trim(x);
        int k=remove(x,"Rake $")?0:remove(x,"Jackpot $")?1:remove(x,"Total pot $")?2:-1;
        if(k<0)continue;
        auto value=ggparser::cents(x);
        if(fees[k]>=0||value<0||value>INT32_MAX)return;
        fees[k]=value;
    }
    if(fees[0]<0 || fees[1]<0)return;
    uint16_t entry=0;
    if(fees[0] || fees[1]){
        ggparser::Hand h;
        V text=raw.substr(0,at);
        if(text.find('\0')!=V::npos)return;
        // Skip header and table; accept the same GG action grammar as import.
        line(text);line(text);
        while(begins(text,"Seat ")){
            V l=line(text);
            if(l.find("sitting out")!=V::npos)continue;
            l.remove_prefix(5);
            int id=number(take(l,": "));
            V name=take(l," ($");
            if(id<1||id>127||h.n>=9||name.empty()||h.find(id)>=0||h.seat(name)>=0)return;
            h.s[h.n].id=id;h.s[h.n++].name=name;
        }
        if(h.n<2)return;
        h.events.reserve(240);
        while(!text.empty()){
            V l=line(text);trim(l);
            if(begins(l,"***")){
                if(l.find("FLOP")!=V::npos || l.find("TURN")!=V::npos || l.find("RIVER")!=V::npos)
                    for(int j=0;j<h.n;j++)h.s[j].total=0;
                continue;
            }
            if(begins(l,"Dealt to ")||l.empty())continue;
            if(begins(l,"Uncalled bet (")||begins(l,"Cash Drop to Pot : ")){
                if(!h.move(l))return;
                continue;
            }
            auto pos=l.find(": ");
            if(pos==V::npos)continue;
            V action=l.substr(pos+2);
            if(begins(action,"posts ")||begins(action,"calls ")||begins(action,"raises ")||begins(action,"bets ")||begins(action,"Bet & Muck "))
                if(!h.move(l))return;
        }
        if(h.contrib<=0 || fees[2]<0)return;
        bool mismatch=fees[2]!=h.contrib && fees[2]!=h.contrib+h.drop;
        for(int j=0;j<h.n;j++)if(h.s[j].amt<0||h.s[j].amt>UINT32_MAX)return;
        entry=uint16_t(out.size());
        view::put(out,U(fees[0]));view::put(out,U(fees[1]));
        size_t count=out.size();out.push_back(mismatch?64:0);
        for(int j=0;j<h.n;j++)if(h.s[j].amt){
            ++out[count];out.push_back(char(h.s[j].id));view::put(out,U(h.s[j].amt));
        }
    }
    std::memcpy(out.data()+2*i,&entry,2);
}
API int eq_unpack_shares(const char* z,U len,U n,char* dst){
 try{
    thread_local Decoder decoder;thread_local S raw;
    decoder.decode(V(z,len),raw);
    require(raw.substr(0,4)=="EUT1" && n && n<=512 && get<U>(raw,4)==n,"fee tape");
    S out;out.reserve(32768);
    for(U i=0;i<n;i++)view::put(out,uint16_t(1));
    for(U i=0;i<n;i++)charge_record(field(raw,8,i,n),out,i);
    require(out.size()<=32768,"fee records");
    std::memcpy(dst,out.data(),out.size());
    return int(out.size());
 }RECOVER(0)
}
struct Metrics {
    double sd,ns,base,extra,baseUSD,extraUSD,covered,total,players,evBB,evKnown,mismatch;
};
static void allocate(Metrics& m,V data,const Hand& h,const Seat* seats,U n,U mask,U selected){
    L start=get<L>(data,size_t(h.ref>>9)*8);
    require(start>0 && start<data.size(),"pack offset");
    V pack=data.substr(size_t(start));
    U offset=get<uint16_t>(pack,(h.ref&511)*2);
    if(offset==1)return;
    if(!offset){m.covered+=selected;return;}
    U base=get<U>(pack,offset),extra=get<U>(pack,offset+4);
    double fraction=1.;
    U header=get<B>(pack,offset+8);
    if(header&64)m.mismatch++;
    if(selected<n){
        U count=header&63;
        require(count>0 && count<=n,"contribution count");
        L all=0,chosen=0;
        for(U k=0;k<count;k++){
            U pos=offset+9+5*k,id=get<B>(pack,pos),centsPaid=get<U>(pack,pos+1);
            all+=centsPaid;
            U j=0;
            for(;j<n && U(seats[j].bits>>9)!=id;j++){}
            require(j<n,"seat identity");
            if(mask&(1u<<j))chosen+=centsPaid;
        }
        require(all>0,"empty pot");
        fraction=double(chosen)/double(all);
    }
    // Preserve sub-cent shares until display, including across mixed stakes.
    m.base+=base*fraction/h.bb;m.extra+=extra*fraction/h.bb;
    m.baseUSD+=base*fraction;m.extraUSD+=extra*fraction;m.covered+=selected;
}
API int eq_shares(View* view,Plan* plan,const char* data,L size,Metrics* result){
 try{
    V fees(data,size_t(size));
    require(get<L>(fees,0)==size,"fee cache size");
    auto& q=*view;auto f=*plan;validate(f);
    bool zoom=f.lo||f.hi;
    std::vector<U> prefix;
    if(zoom)prefix=ranks(q,f);
    std::vector<Metrics> sums(q.days.size());
    parallel(U(q.days.size()),f.nthreads,[&](U k,U){
        f.check();
        if(!f.day(q.days[k].day))return;
        if(zoom && (prefix[k+1]<(f.lo?f.lo:1)|| (f.hi && prefix[k]>=f.hi)))return;
        std::vector<Row> rows;
        ordered(q,q.days[k],f,rows);
        auto& m=sums[k];
        U rank=zoom?prefix[k]:0;
        for(auto r:rows){
            ++rank;
            if(rank<f.lo || (f.hi && rank>f.hi))continue;
            auto& b=q.blocks[r.block];auto& h=b.hands[r.index];
            U n=b.count(r.index);auto s=b.group(r.index,n);
            U selected=0;
            for(U j=0;j<n;j++)if(r.mask&(1u<<j)){
                ++selected;
                if(s[j].net==missing)continue;
                (s[j].bits&16?m.sd:m.ns)+=double(s[j].net)/h.bb;
                double ev=b.adjusted(r.index,j,s[j].net/100.);
                if(std::isfinite(ev)){m.evBB+=ev/(h.bb/100.);++m.evKnown;}
            }
            ++m.total;m.players+=selected;
            allocate(m,fees,h,s,n,r.mask,selected);
        }
    });
    Metrics a{};
    for(auto m:sums){
        a.sd+=m.sd;a.ns+=m.ns;a.base+=m.base;a.extra+=m.extra;
        a.baseUSD+=m.baseUSD;a.extraUSD+=m.extraUSD;a.covered+=m.covered;a.total+=m.total;
        a.players+=m.players;a.evBB+=m.evBB;a.evKnown+=m.evKnown;a.mismatch+=m.mismatch;
    }
    *result=a;return 1;
 }RECOVER(0)
}
}
#include "basic_stats.h"
#include "quick.h"
#include "profit_table.h"
