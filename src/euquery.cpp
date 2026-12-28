// R4 disposable analytical index. Little-endian x64, no machine-specific ISA.
// Cells contain original cent values and the complete layout. Never round a
// starting stack to a BB bucket. All offsets are validated before dereference.
#include <cstdint>
#include <cstring>
#include <cmath>
#include <charconv>
#include <algorithm>
#include <array>
#include <atomic>
#include <stdexcept>
#include <numeric>
#include <queue>
#include <map>
#include <unordered_map>
#include <vector>
#include <memory>
#include <thread>
#include <future>
#include <string>
#include <string_view>
#include <zstd.h>
#include <limits>
#include "hand_parser.h"
#define API extern "C" __declspec(dllexport)
namespace view {
using U=uint32_t;using L=uint64_t;using B=unsigned char;using S=std::string;using V=std::string_view;
constexpr U none=0xffffffffU;
constexpr int missing=INT32_MIN;
constexpr U magic=0x41345145;
constexpr U maxRows=65536;
inline void require(bool v,const char* what){if(!v)throw std::runtime_error(what);}
thread_local S error;
API const char* eq_error() noexcept{return error.c_str();}
#define RECOVER(ret) catch(const std::exception& e){error=e.what();return ret;}catch(...){error="native projection";return ret;}
template<class T> T read(const char *p){T x;std::memcpy(&x,p,sizeof(x));return x;}
template<class T> T get(V v,size_t at){
    require(at<=v.size() && v.size()-at>=sizeof(T),"read beyond block");return read<T>(v.data()+at);
}
struct Reader{
    V in;
    V take(size_t n){require(n<=in.size(),"truncated block");V v=in.substr(0,n);in.remove_prefix(n);return v;}
    template<class T>T val(){return read<T>(take(sizeof(T)).data());}
};
template<class T>void put(S& s,const T& obj){s.append(reinterpret_cast<const char*>(&obj),sizeof(T));}
template<class T>void write(S& s,const std::vector<T>& v){
    if(!v.empty())s.append(reinterpret_cast<const char*>(v.data()),v.size()*sizeof(T));
    s.resize((s.size()+7)&~size_t(7),0);
}
struct Decoder {
    ZSTD_DCtx* ctx=ZSTD_createDCtx();
    Decoder(){if(!ctx)throw std::bad_alloc();}
    ~Decoder(){ZSTD_freeDCtx(ctx);}
    void decode(V z,S& x){
        auto n=ZSTD_getFrameContentSize(z.data(),z.size());
        require(n>0 && n<=(16u<<20),"invalid zstd length");
        x.resize(size_t(n));size_t out=ZSTD_decompressDCtx(ctx,x.data(),x.size(),z.data(),z.size());
        require(out==n,"invalid zstd record");
    }
};
inline V field(V in,U start,U i,U count){
    size_t off=start+size_t(i)*4,head=start+(size_t(count)+1)*4;
    U a=get<U>(in,off),b=get<U>(in,off+4);
    require(i<count && a<=b && head+b<=in.size(),"invalid offsets");
    return in.substr(head+a,b-a);
}
inline int cents(V c,U i){
    int64_t value=get<int64_t>(c,1+size_t(i)*8);
    if(c[0]=='I'){
        if(value==INT64_MIN)return missing;
        require(value>INT32_MIN && value<=INT32_MAX,"cent range");
        return int(value);
    }
    require(c[0]=='F',"unknown money encoding");
    double x=read<double>(reinterpret_cast<const char*>(&value));
    if(std::isnan(x))return missing;
    double y=std::round(x*100.);
    require(y>INT32_MIN && y<=INT32_MAX && y/100.==x,"subcent money");
    return int(y);
}
inline double evValue(V c,U i){
    if(!c.empty() && c[0]=='F')return get<double>(c,1+size_t(i)*8);
    int x=cents(c,i);return x==missing?NAN:x/100.;
}
inline U decimal(const char* s,int n){
    U v=0;for(int i=0;i<n;i++){
        require(s[i]>='0' && s[i]<='9',"invalid date");v=v*10+U(s[i]-'0');
    }
    return v;
}
inline uint16_t card(char r,char s){
    constexpr V ranks="23456789TJQKA",suits="cdhs";
    size_t a=ranks.find(r),b=suits.find(s);
    require(a<13 && b<4,"card encoding");
    return uint16_t(1+a*4+b);
}
struct Hand {
    U id,day,clock,first,bb,pot,ev,ref;
};
struct Seat {
    U pn,stack; int net;uint16_t bits,hole;
};
struct Extra {
    char site[32],board[16];U pos,len;
};
struct Slice {U day,first,end;};
struct Header {
    U version,bytes,n,m,ne,na,ns,maxpn;
    U bblo,bbhi,minId,maxId;
};
static_assert(sizeof(Hand)==32 && sizeof(Seat)==16 && sizeof(Extra)==56 && sizeof(Header)==48);
struct Raw {Hand h;Extra ex;L mark;U count;};
static bool earlier(const Raw& a,const Raw& b){
    if(a.h.day!=b.h.day)return a.h.day<b.h.day;
    if(a.h.clock!=b.h.clock)return a.h.clock<b.h.clock;
    int cmp=std::memcmp(a.ex.site,b.ex.site,32);
    return cmp?cmp<0:a.h.id<b.h.id;
}
struct Encoder {
    Decoder dec;
    std::vector<Raw> rows;
    std::vector<Seat> seats;
    std::vector<double> ev;
    S events,unpacked,actions,tape;
    Header hdr{magic,0,0,0,0,0,0,0,none,0,none,0};
    void add(Reader& input,Reader& keys){
        U n=input.val<U>(),pack=input.val<U>(),base=input.val<U>(),nf=input.val<U>(),
          ni=input.val<U>(),np=input.val<U>(),na=input.val<U>(),nt=input.val<U>();
        require(n>=1 && n<=512 && rows.size()+n<=maxRows && pack && pack<(1<<23) && (!ni||ni==n*8) && np%10==0,"pack envelope");
        auto zf=input.take(nf),ids=input.take(ni),patch=input.take(np),za=input.take(na),marks=input.take(n*8),zt=input.take(nt);
        tape.clear();
        dec.decode(zf,unpacked);
        V f=unpacked;
        require(f.substr(0,4)=="EUF1" && get<U>(f,4)==n,"fact record");
        U m=get<U>(f,8);
        require(m>=2*n && m<=9*n && np<=m*10,"seat count");
        V c[16];for(U j=0;j<16;j++)c[j]=field(f,12,j,16);
        require(c[0].size()==19*n && c[8].size()==4*(n+1) && c[12].size()==5*m &&
                get<U>(c[8],0)==0 && get<U>(c[8],4*n)==m,"fact directory");
        if(na){
            dec.decode(za,actions);
            require(actions.size()>=8 && actions.compare(0,4,"EUA1")==0 && get<U>(actions,4)==n,"action directory");
        }
        std::vector<double> adjusted(m);
        for(U i=0;i<m;i++){
            int net=cents(c[13],i);
            double x=evValue(c[14],i);
            if(std::isnan(x) && net!=missing)x=net/100.;
            adjusted[i]=x;
        }
        for(U j=0;j<np;j+=10){
            U i=get<uint16_t>(patch,j);
            require(i<m,"EV offset");
            adjusted[i]=get<double>(patch,j+2);
        }
        for(U j=0;j<n;j++){
            L id=ni?get<L>(ids,j*8):L(base)+j;
            U a=get<U>(c[8],j*4),b=get<U>(c[8],j*4+4);
            require(a+2<=b && b<=a+9 && b<=m,"seat offsets");
            Raw r{};r.count=b-a;
            r.mark=get<L>(marks,8*j);
            require(((r.mark&32767)/2268)+2==r.count,"layout/seats mismatch");
            auto& h=r.h;
            h.id=keys.val<U>();
            require(id==h.id && h.id,"hand/pack order");
            h.ref=(pack<<9)+j;
            std::memcpy(r.ex.site,keys.take(32).data(),32);
            V board=field(c[2],0,j,n);
            require(board.size()<16,"board size");
            std::memcpy(r.ex.board,board.data(),board.size());
            const char* t=c[0].data()+19*j;
            h.day=decimal(t,4)*10000+decimal(t+5,2)*100+decimal(t+8,2);
            h.clock=decimal(t+11,2)*10000+decimal(t+14,2)*100+decimal(t+17,2);
            require(t[4]=='-'&&t[7]=='-'&&t[10]==' '&&t[13]==':'&&t[16]==':',"timestamp format");
            int bb=cents(c[1],j),pot=cents(c[4],j);
            require(bb>0 && (pot>=0||pot==missing),"blind or pot");
            h.bb=U(bb);h.pot=pot==missing?none:U(pot);
            hdr.bblo=std::min(h.bb,hdr.bblo);hdr.bbhi=std::max(h.bb,hdr.bbhi);
            hdr.minId=std::min(h.id,hdr.minId);hdr.maxId=std::max(h.id,hdr.maxId);
            h.first=U(seats.size());h.ev=none;
            bool changed=false;
            for(U i=a;i<b;i++){
                Seat s{};s.pn=get<U>(c[9],i*4);
                int stack=cents(c[15],i);s.stack=stack==missing?none:U(stack);
                s.net=cents(c[13],i);
                int64_t seat=get<int64_t>(c[10],i*8);
                U flags=get<uint16_t>(c[11],i*2);
                require(s.pn>0 && (stack==missing || stack>=0) && seat>0 && seat<=127 && (flags&15)<9 && flags<512,"seat domain");
                s.bits=uint16_t(flags|(U(seat)<<9));
                auto p=c[12].data()+5*i;
                s.hole=p[0]?uint16_t(card(p[0],p[1])|(card(p[3],p[4])<<8)):0;
                hdr.maxpn=std::max(hdr.maxpn,s.pn);
                if(s.net!=missing && adjusted[i]!=s.net/100.)changed=true;
                seats.push_back(s);
            }
            if(changed){h.ev=U(ev.size());ev.insert(ev.end(),adjusted.begin()+a,adjusted.begin()+b);}
            if((r.mark&32767)%81 && ((r.mark&32767)/81)%4){
                V v=na?field(actions,8,j,n):V{};
                // Older v3 imports emitted an empty action tape for every
                // placeholder. Recover from the original grammar, leaving
                // actual dealt cards, templates and anomalies to Python.
                S recovered;
                if(v.empty() && nt){
                    if(tape.empty()){
                        dec.decode(zt,tape);
                        require(tape.size()>=8 && tape.compare(0,4,"EUT1")==0 && get<U>(tape,4)==n,"history directory");
                    }
                    V text=field(tape,8,j,n);
                    ggparser::Hand decoded;
                    if(decoded.parse(text) && !decoded.has_dealt && decoded.n==int(b-a) &&
                       decoded.bb==bb && decoded.mark==r.mark && decoded.drop>=0 && decoded.drop<=UINT32_MAX){
                        put(recovered,U(decoded.drop));recovered+=decoded.events;v=recovered;
                    }
                }
                require(v.empty() || (v.size()>=4 && (v.size()-4)%10==0),"event bytes");
                require(events.size()+v.size()<(96u<<20),"event budget");
                r.ex.pos=U(events.size());r.ex.len=U(v.size());
                events.append(v);
            }
            rows.push_back(r);
        }
    }
    S finish(){
        std::sort(rows.begin(),rows.end(),earlier);
        std::vector<Slice> slices;std::vector<Hand> hands;std::vector<Extra> extras;
        std::vector<L> marks;std::vector<Seat> sorted;
        hands.reserve(rows.size());extras.reserve(rows.size());marks.reserve(rows.size());sorted.reserve(seats.size());
        for(auto& r:rows){
            auto h=r.h;
            if(slices.empty()||slices.back().day!=h.day)slices.push_back(Slice{h.day,U(hands.size()),0});
            slices.back().end=U(hands.size()+1);
            U index=h.first;h.first=U(sorted.size());
            sorted.insert(sorted.end(),seats.begin()+index,seats.begin()+index+r.count);
            hands.push_back(h);extras.push_back(r.ex);marks.push_back(r.mark);
        }
        hdr.n=U(rows.size());hdr.m=U(seats.size());hdr.ne=U(ev.size());
        hdr.na=U(events.size());hdr.ns=U(slices.size());
        S out;out.reserve(128+hdr.n*104+hdr.m*16+hdr.na+hdr.ne*8);
        put(out,hdr);write(out,slices);write(out,marks);write(out,hands);write(out,sorted);
        write(out,ev);write(out,extras);out+=events;out.resize((out.size()+7)&~size_t(7));
        hdr.bytes=U(out.size());std::memcpy(out.data(),&hdr,sizeof(hdr));
        return out;
    }
};
API char* eq_make(const char* data,U len,const char* keys,U bytes,U* size) noexcept{
    try{
        require(data && keys && size && bytes && !(bytes%36) && bytes/36<=maxRows,"batch");
        Encoder e;Reader r{V(data,len)},k{V(keys,bytes)};
        e.rows.reserve(bytes/36);e.seats.reserve(bytes/6);
        while(!r.in.empty())e.add(r,k);
        require(k.in.empty(),"unused keys");
        S out=e.finish();*size=U(out.size());
        char* ptr=new char[out.size()];std::memcpy(ptr,out.data(),out.size());return ptr;
    }RECOVER(nullptr)
}
API void eq_free(char* p) noexcept{delete[] p;}
struct Cursor{
    const char* at;size_t left;
    template<class T>const T* array(size_t n){
        require(n<=left/sizeof(T),"cache count");
        size_t bytes=(n*sizeof(T)+7)&~size_t(7);
        require(bytes<=left,"cache size");
        auto p=reinterpret_cast<const T*>(at);at+=bytes;left-=bytes;return p;
    }
};
struct Block {
    Header hdr;
    const Slice* days;const L* marks;const Hand* hands;const Seat* seats;
    const double* ev;const Extra* extra;const char* events;U batch;
    Block(const char* data,size_t len,U bid):batch(bid){
        require(len>=sizeof(Header),"truncated index");
        hdr=read<Header>(data);
        require(hdr.version==magic && hdr.bytes<=len && hdr.bytes>=sizeof(Header) && hdr.bytes<(144u<<20)
            && hdr.n && hdr.n<=maxRows && hdr.m>=2*hdr.n && hdr.m<=9*hdr.n &&
            hdr.ns>0 && hdr.ns<=hdr.n && hdr.ne<=hdr.m,"bad index header");
        Cursor c{data+sizeof(Header),hdr.bytes-sizeof(Header)};
        days=c.array<Slice>(hdr.ns);marks=c.array<L>(hdr.n);hands=c.array<Hand>(hdr.n);
        seats=c.array<Seat>(hdr.m);ev=c.array<double>(hdr.ne);extra=c.array<Extra>(hdr.n);
        events=c.array<char>(hdr.na);
        require(!c.left,"trailing index");
        U pos=0;
        for(U i=0;i<hdr.ns;i++){
            const auto& d=days[i];
            require(d.first==pos && d.end>d.first && d.end<=hdr.n && (!i || days[i-1].day<d.day),"bad day span");
            pos=d.end;
        }
        require(pos==hdr.n,"incomplete day span");
    }
    inline U count(U i)const{return U((marks[i]&32767)/2268+2);}
    inline const Seat* group(U i,U n)const{
        U p=hands[i].first;
        require(n>=2 && n<=9 && n<=hdr.m && p<=hdr.m-n,"bad seat offset");
        return seats+p;
    }
    inline double adjusted(U i,U j,double net)const{
        auto p=hands[i].ev;if(p==none)return net;
        require(p<hdr.ne && j<hdr.ne-p,"EV range");
        return ev[p+j];
    }
};
struct Locator {
    const uint16_t* dense=nullptr;
    const L* sorted=nullptr;
    U first=0,width=0;
};
inline void emitOrder(S& s,const Block& b){
    const auto& h=b.hdr;
    require(h.minId && h.maxId>=h.minId,"bad id limits");
    U w=h.maxId-h.minId+1;
    if(w<=h.n*3){
        std::vector<uint16_t> a(w,UINT16_MAX);
        for(U i=0;i<h.n;i++){
            U j=b.hands[i].id-h.minId;require(j<w,"id range");a[j]=uint16_t(i);
        }
        write(s,a);
    }else{
        std::vector<L> a(h.n);
        for(U i=0;i<h.n;i++)a[i]=(L(b.hands[i].id)<<32)|i;
        std::sort(a.begin(),a.end());write(s,a);
    }
}
inline void attachOrder(Locator& dst,const Block& b,Cursor& c){
    const auto& h=b.hdr;
    require(h.minId && h.maxId>=h.minId,"order header");
    U w=h.maxId-h.minId+1;
    dst.first=h.minId;
    if(w<=h.n*3){dst.width=w;dst.dense=c.array<uint16_t>(w);}
    else{dst.width=h.n;dst.sorted=c.array<L>(h.n);}
}
inline U lookup(const Locator& index,const Block& b,U id){
    U i=none;
    if(index.dense){
        require(id>=index.first && id-index.first<index.width,"posting range");
        i=index.dense[id-index.first];
    }else{
        require(index.sorted && index.width==b.hdr.n,"sparse posting");
        auto end=index.sorted+index.width;
        auto pos=std::lower_bound(index.sorted,end,L(id)<<32);
        require(pos<end && U(*pos>>32)==id,"missing id");i=U(*pos);
    }
    require(i<b.hdr.n && b.hands[i].id==id,"posting not indexed");return i;
}

struct Sum {
    double value=0,err=0;
    void add(double x){
        double y=value+x;
        err+=std::abs(value)>std::abs(x)?(value-y)+x:(x-y)+value;
        value=y;
    }
    double total()const{return value+err;}
};
struct Count {
    U n=0,k=0,v=0,vn=0,p=0,pn=0;
    Sum bb,usd;
    inline void add(Seat s,double blind){
        n++;U a=(s.bits>>5)&3,b=(s.bits>>7)&3;
        if(a<2){vn++;v+=a;}if(b<2){pn++;p+=b;}
        if(s.net!=missing){k++;double x=s.net/100.;usd.add(x);bb.add(x/blind);}
    }
    void merge(const Count& a){
        require(UINT32_MAX-n>=a.n,"counter overflow");
        n+=a.n;k+=a.k;v+=a.v;vn+=a.vn;p+=a.p;pn+=a.pn;
        bb.add(a.bb.value);bb.add(a.bb.err);usd.add(a.usd.value);usd.add(a.usd.err);
    }
};
struct Profile {
    Count c;
    L first=UINT64_MAX,last=0;
    void add(Seat s,double blind,L date){
        c.add(s,blind);first=std::min(first,date);last=std::max(last,date);
    }
    void merge(const Profile& row){
        if(!row.c.n)return;
        c.merge(row.c);first=std::min(first,row.first);last=std::max(last,row.last);
    }
};
using ByPosition=std::array<Count,9>;
constexpr U posMagic=0x36534f50;
inline void appendPositions(S& out,const std::vector<ByPosition>& rows){
    if(rows.empty())return;
    put(out,posMagic);put(out,U(rows.size()));write(out,rows);
}
struct Level {L key;Count c;};
// Consecutive exact stack values sharing every other predicate. A closed
// interval can consume their exact sum, or inspect the boundary rows only.
struct Band {L key;U high,begin,end,pad;Count total;};
std::vector<Band> intervals(const std::vector<Level>& sorted){
    std::vector<Band> bands;
    const U size=U(sorted.size());
    if(size<4096)return bands;
    const U limit=std::min(size/8,131072u);
    bands.reserve(size/192+64);
    for(U i=0;i<size;){
        if(bands.size()>=limit)return {};
        Band b{};b.key=sorted[i].key;b.begin=i;
        do {
            b.high=U(sorted[i].key);
            b.total.merge(sorted[i].c);
            ++i;
        }while(i<size && i-b.begin<192 && (sorted[i].key>>32)==(b.key>>32) && U(sorted[i].key)!=none);
        b.end=i;bands.push_back(b);
    }
    return bands;
}
struct Footer {U version,n,players,reserved;};
struct Hash {
    size_t operator()(L k)const noexcept{
        k^=k>>30;k*=0xbf58476d1ce4e5b9ULL;k^=k>>27;k*=0x94d049bb133111ebULL;return size_t(k^(k>>31));
    }
};
// Only bounded accelerators. A very high cardinality dimension disables
// the corresponding rollup. Raw rows remain available for every query.
struct Rollup {
    std::unordered_map<L,Count,Hash> levels;
    std::vector<Profile> players;
    std::vector<ByPosition> positions;
    bool keepPositions=true;
    U cap,pcap;
    S out,order;
    bool includeOrder=true;
    Rollup(U c,U p):cap(c),pcap(p){}
    void add(Block& b){
        if(includeOrder){
            emitOrder(order,b);
            if(order.size()>512u<<20){includeOrder=false;S().swap(order);}
        }
        if(pcap && b.hdr.maxpn>=pcap){pcap=0;std::vector<Profile>().swap(players);}
        if(pcap && players.size()<=b.hdr.maxpn)players.resize(b.hdr.maxpn+1);
        if(keepPositions && (!pcap || b.hdr.maxpn>=pcap/3)){
            keepPositions=false;std::vector<ByPosition>().swap(positions);
        }
        if(keepPositions && positions.size()<players.size())positions.resize(players.size());
        if(cap && b.hdr.bbhi>65535){cap=0;decltype(levels)().swap(levels);}
        for(U i=0;i<b.hdr.n;i++){
            const auto& h=b.hands[i];U n=b.count(i),pot=U(b.marks[i]&32767)/324%7;
            L group=(L(h.bb)<<16)|(n<<8)|(pot<<5),date=L(h.day)*1000000+h.clock;
            const Seat* a=b.group(i,n);
            for(U j=0;j<n;j++){
                Seat s=a[j];
                if(pcap){require(s.pn<players.size(),"player range");players[s.pn].add(s,h.bb/100.,date);}
                if(keepPositions){
                    U pos=s.bits&15;require(pos<9,"seat position");
                    positions[s.pn][pos].add(s,h.bb/100.);
                }
                if(cap){
                    L key=((group|(s.bits&31))<<32)|s.stack;
                    levels[key].add(s,h.bb/100.);
                    if(levels.size()>cap){cap=0;decltype(levels)().swap(levels);}
                }
            }
        }
    }
    void finish(){
        std::vector<Level> ordered;ordered.reserve(levels.size());
        for(auto& item:levels)ordered.push_back({item.first,item.second});
        decltype(levels)().swap(levels);
        std::sort(ordered.begin(),ordered.end(),[](const Level& a,const Level& b){return a.key<b.key;});
        auto bands=intervals(ordered);
        put(out,Footer{magic,U(ordered.size()),U(players.size()),U(bands.size())});
        write(out,ordered);write(out,players);write(out,bands);
        out+=order;S().swap(order);
        if(includeOrder)appendPositions(out,positions);
    }
};
API Rollup* eq_roll(U cap,U pcap) noexcept{
    try{return new Rollup(cap,pcap);}RECOVER(nullptr)
}
API void eq_roll_close(Rollup* v) noexcept{delete v;}
API int eq_roll_add(Rollup* roll,const char* data,U n) noexcept{
    try{Block b(data,n,0);roll->add(b);return 1;}RECOVER(0)
}
API const char* eq_roll_end(Rollup* roll,U* size) noexcept{
    try{roll->finish();*size=U(roll->out.size());return roll->out.data();}RECOVER(nullptr)
}

struct File {
    const Level* levels;const Profile* players;U groups,np,batch;
    const ByPosition* positions=nullptr;
    const Band* bands=nullptr;U nb=0;
};
struct Span {U block,first,end;};
struct Date {U day;std::vector<Span> spans;};
struct Sparse;
struct Reverse;
struct View {
    bool byId=true;
    std::vector<Locator> indexes;
    std::vector<std::shared_ptr<Reverse>> reverse;
    std::vector<Block> blocks;
    std::vector<File> files;
    std::map<U,std::vector<Span>> calendar;
    std::vector<Date> days;
    U maxpn=0; L count=0,seatCount=0;
    void attach(const char* p,size_t len,size_t footer,U bid,U hands,U seatTotal){
        require(footer<len && !(footer%8) && len-footer>=sizeof(Footer),"bad index");
        size_t start=blocks.size(),at=0;L rows=0,seats=0;
        while(at<footer){
            U k=U(blocks.size());blocks.emplace_back(p+at,footer-at,bid);
            auto& b=blocks.back();
            for(U j=0;j<b.hdr.ns;j++){
                auto d=b.days[j];calendar[d.day].push_back(Span{k,d.first,d.end});
            }
            rows+=b.hdr.n;seats+=b.hdr.m;maxpn=std::max(maxpn,b.hdr.maxpn);
            at+=b.hdr.bytes;
        }
        require(at==footer && rows==hands && seats==seatTotal,"incomplete index");
        Footer h=read<Footer>(p+at);at+=sizeof(Footer);
        require(h.version==magic && h.n<=6000000 && h.players<=3000000,"rollup version");
        Cursor c{p+at,len-at};
        File f{c.array<Level>(h.n),c.array<Profile>(h.players),h.n,h.players,bid};
        require(h.reserved<=h.n && h.reserved<=131072,"interval count");
        if(h.reserved){f.nb=h.reserved;f.bands=c.array<Band>(f.nb);}
        indexes.resize(blocks.size());
        if(c.left)for(size_t i=start;i<blocks.size();i++)attachOrder(indexes[i],blocks[i],c);
        if(c.left){
            auto info=c.array<U>(2);
            require(info[0]==posMagic && info[1]==h.players && h.players<=1000000,"position file");
            f.positions=c.array<ByPosition>(h.players);
        }
        require(!c.left,"incomplete rollup");files.push_back(f);
        count+=rows;seatCount+=seats;
    }
};
API View* eq_open() noexcept{try{return new View();}RECOVER(nullptr)}
API void eq_close(View* q) noexcept{delete q;}
API int eq_attach(View* q,const char* data,L len,L footer,U batch,U hands,U seats) noexcept{
    try{q->attach(data,len,footer,batch,hands,seats);return 1;}RECOVER(0)
}
API int eq_seal(View* q) noexcept{
    try{
        for(auto& item:q->calendar)q->days.push_back(Date{item.first,std::move(item.second)});
        q->calendar.clear();
        q->reverse.resize(q->blocks.size());
        U prev=0;
        for(auto& b:q->blocks){
            if(b.hdr.minId<=prev||b.hdr.minId>b.hdr.maxId)q->byId=false;
            prev=b.hdr.maxId;
        }
        return 1;
    }RECOVER(0)
}
API int eq_has_positions(View* view) noexcept{
    for(const auto& file:view->files)if(!file.positions)return 0;
    return 1;
}
// Generate the optional density-independent position summary for an already
// validated batch. The caller writes to a private prototype only.
struct Plan {
    U start,end,bb,low,high,pot,mask,sd;
    double minStack,maxStack;
    U players,rivals,vpip,usd,nthreads,lo,hi,nmask;
    U batches,nbatch;
    const B* flags;const B* source;
    const int* cancel;
    const Sparse* sparse;
    bool stopped()const{return cancel && *static_cast<volatile const int*>(cancel);}
    void check()const{if(stopped())throw std::runtime_error("cancelled");}
    inline bool accept(U batch)const{return !batches || (batch<nbatch && source && source[batch]);}
    inline bool member(U pn,int bit)const{return pn<nmask && flags && (flags[pn]&bit);}
    inline bool day(U d)const{return (!start||d>=start)&&(!end||d<end);}
    inline bool hand(U blind,U n,U potType)const{
        return (!bb||blind==bb) && (low<=n&&n<=high) && (!pot||potType==pot);
    }
    inline bool seat(U bits,U stack,U blind)const{
        if(!(mask&(1u<<(bits&15))) || (sd!=2 && ((bits>>4)&1)!=sd))return false;
        if(minStack>=0||maxStack>=0){
            if(stack==none || !blind)return false;
            double depth=double(stack)/blind;
            if((minStack>=0 && depth<minStack)||(maxStack>=0 && depth>maxStack))return false;
        }
        return true;
    }
    inline U match(const Block& b,U i,U n,const Seat* s)const{
        U pair=0,selected=0;
        for(U j=0;j<n;j++){
            auto a=s[j];
            bool enters=!rivals || !vpip || ((a.bits>>5)&3)==1;
            if(!enters)continue;
            if(rivals && member(a.pn,2))pair|=1<<j;
            if(players && !member(a.pn,1))continue;
            if(seat(a.bits,a.stack,b.hands[i].bb))selected|=1<<j;
        }
        if(rivals){
            if(!pair)return 0;
            if(!(pair&(pair-1)))selected&=~pair;
        }
        return selected;
    }
    bool simple()const{return !(players||rivals||lo||hi);}
};
template<class Fn>void parallel(size_t n,U requested,Fn work){
    if(!n)return;
    U threads=U(std::max<size_t>(1,std::min<size_t>(std::min(32u,requested),n)));
    if(threads<2){for(U i=0;i<n;i++)work(i,0);return;}
    std::atomic<U> next{0};std::array<std::exception_ptr,32> errors{};
    auto execute=[&](U worker){
        try{
            while(true){U i=next.fetch_add(1,std::memory_order_relaxed);if(i>=n)break;work(i,worker);}
        }catch(...){errors[worker]=std::current_exception();next.store(U(n));}
    };
    std::vector<std::thread> workers;workers.reserve(threads);
    try{for(U k=1;k<threads;k++)workers.emplace_back(execute,k);}
    catch(...){/* Under load the initiating thread drains all remaining blocks. */}
    execute(0);for(auto& t:workers)t.join();
    for(auto& e:errors)if(e)std::rethrow_exception(e);
}
// A short roster can use the existing compact player postings instead of
// visiting every seat. Build inverse permutations only for touched blocks.
struct Sparse {
    std::vector<std::vector<U>> blocks;
    const View* owner=nullptr;
    U rows=0;
};
struct Reverse {
    S buffer;Locator loc;
    explicit Reverse(const Block& b){
        emitOrder(buffer,b);Cursor cursor{buffer.data(),buffer.size()};attachOrder(loc,b,cursor);
    }
};
// Import-time upgrade of a prebuilt v5 prototype. Does not write to disk.
API void eq_drop_sparse(Sparse* p) noexcept{delete p;}
API Sparse* eq_sparse(View* view,const char* data,U len,U count,U nt,const int* cancel) noexcept {
    try{
        auto& q=*view;
        require(count<=2000000 && len<=64000000 && q.byId,"roster cap");
        auto result=std::make_unique<Sparse>();result->owner=view;
        auto& sets=result->blocks;sets.resize(q.blocks.size());
        const char* p=data;const char* end=data+len;
        U total=0;
        while(p!=end){
            require(end-p>=12,"short segment");
            U first=read<U>(p),n=read<U>(p+4),width=read<U>(p+8);p+=12;
            require(n && n<=count-total && L(width)<=L(end-p),"posting capacity");
            auto limit=p+width;U id=0,k=U(q.blocks.size());
            for(U t=0;t<n;t++){
                L diff=0;
                for(U shift=0;;shift+=7){
                    require(shift<=28 && p<limit,"posting value");
                    U part=B(*p++);diff|=L(part&127)<<shift;
                    if(!(part&128))break;
                }
                require(diff>0 && diff<=UINT32_MAX-id,"posting order");
                id+=U(diff);
                require(t || first==id,"posting start");
                if(k>=q.blocks.size()||id>q.blocks[k].hdr.maxId){
                    auto pos=std::lower_bound(q.blocks.begin(),q.blocks.end(),id,[](const Block& b,U key){return b.hdr.maxId<key;});
                    require(pos!=q.blocks.end() && id>=pos->hdr.minId,"unmapped posting");
                    k=U(pos-q.blocks.begin());
                }
                sets[k].push_back(id);
            }
            require(p==limit,"extra ids");total+=n;
        }
        require(total==count,"roster count");result->rows=count;
        parallel(sets.size(),nt,[&](U k,U){
            auto& hits=sets[k];if(hits.empty())return;
            if(cancel && *static_cast<const volatile int*>(cancel))throw std::runtime_error("cancelled");
            auto& b=q.blocks[k];
            if(q.indexes[k].width){
                for(U& id:hits)id=lookup(q.indexes[k],b,id);
            }else{
            auto index=std::atomic_load(&q.reverse[k]);
            if(!index){
                index=std::make_shared<Reverse>(b);
                std::atomic_store(&q.reverse[k],index);
            }
            for(U& id:hits)id=lookup(index->loc,b,id);
            }
            std::sort(hits.begin(),hits.end());
            hits.erase(std::unique(hits.begin(),hits.end()),hits.end());
        });
        return result.release();
    }RECOVER(nullptr)
}

using Totals=std::array<Count,9>;
struct Result {L n,k,v,vn,p,pn;double bb,usd;};
Result output(const Count& a){return Result{a.n,a.k,a.v,a.vn,a.p,a.pn,a.bb.total(),a.usd.total()};}
template<class F>void readDay(const View& q,const Date& d,const Plan& f,F onRow){
    for(const auto& span:d.spans){
        const auto& b=q.blocks[span.block];
        if(!f.accept(b.batch)|| (f.bb && (f.bb<b.hdr.bblo||f.bb>b.hdr.bbhi)))continue;
        auto emit=[&](U i){
            U n=b.count(i);const auto& h=b.hands[i];
            if(!f.hand(h.bb,n,U(b.marks[i]&32767)/324%7))return;
            auto s=b.group(i,n);U selected=f.match(b,i,n,s);
            if(selected)onRow(b,i,n,s,selected,span.block);
        };
        if(f.sparse){
            require(f.sparse->owner==&q,"roster owner");
            const auto& a=f.sparse->blocks[span.block];
            for(auto p=std::lower_bound(a.begin(),a.end(),span.first);p!=a.end()&&*p<span.end;++p)emit(*p);
        }else for(U i=span.first;i<span.end;i++)emit(i);
    }
}
void validate(const Plan& f){
    require(f.mask<=511&&f.sd<=2&&f.high<=9&&f.nthreads<=32&&f.nthreads>0&&
            (!f.nmask||f.flags)&&(!f.nbatch||f.source),"filter plan");
}
API int eq_positions(View* q,Plan* plan,Result* result) noexcept{
    try{
        const Plan& f=*plan;validate(f);
        bool rolls=f.simple()&&!f.start&&!f.end;
        for(const auto& file:q->files)if(f.accept(file.batch) && !file.groups)rolls=false;
        std::vector<Totals> sets;
        const bool playerPositions=f.players && !f.rivals && !f.start && !f.end && !f.bb && !f.pot &&
            !f.lo && !f.hi && f.low==2 && f.high==9 && f.sd==2 && f.minStack<0 && f.maxStack<0 && eq_has_positions(q);
        if(playerPositions){
            U groups=(std::min(f.nmask,q->maxpn+1)+4095)/4096;
            sets.resize(groups);
            parallel(groups,groups>=4?f.nthreads:1,[&](U i,U){
                f.check();auto& dst=sets[i];
                for(U pn=i*4096;pn<std::min(f.nmask,(i+1)*4096);pn++)if(f.member(pn,1)){
                    for(const auto& file:q->files)if(f.accept(file.batch)&&pn<file.np){
                        const auto& positions=file.positions[pn];
                        for(U j=0;j<9;j++)if(f.mask&(1u<<j))dst[j].merge(positions[j]);
                    }
                }
            });
        }else if(rolls){
            struct Task{const File* file;U first,end;};std::vector<Task> tasks;
            for(const auto& file:q->files)if(f.accept(file.batch)){
                U size=file.nb?file.nb:file.groups,step=file.nb?1024:32768;
                for(U i=0;i<size;i+=step)tasks.push_back(Task{&file,i,std::min(i+step,size)});
            }
            sets.resize(tasks.size());
            U requested=std::min(f.nthreads,std::max(1u,U(tasks.size()/2)));
            parallel(tasks.size(),requested,[&](U i,U){
                f.check();auto& dest=sets[i];auto t=tasks[i];const auto& file=*t.file;
                for(U j=t.first;j<t.end;j++){
                    L key=file.nb?file.bands[j].key:file.levels[j].key;
                    U a=U(key>>32),bb=a>>16,n=(a>>8)&15,pot=(a>>5)&7,bits=a&31,position=bits&15;
                    require(position<9,"position level");
                    if(!f.hand(bb,n,pot) || !(f.mask&(1u<<position)) || (f.sd!=2 && (bits>>4)!=f.sd))continue;
                    if(!file.nb){
                        if(f.seat(bits,U(key),bb))dest[position].merge(file.levels[j].c);
                        continue;
                    }
                    const auto& b=file.bands[j];
                    require(b.begin<b.end && b.end<=file.groups && b.end-b.begin<=192 && U(key)<=b.high,"level bounds");
                    if(f.minStack<0 && f.maxStack<0){dest[position].merge(b.total);continue;}
                    if(U(key)==none || bb==0)continue;
                    double lo=double(U(key))/bb,hi=double(b.high)/bb;
                    if((f.minStack>=0 && hi<f.minStack)||(f.maxStack>=0 && lo>f.maxStack))continue;
                    if((f.minStack<0 || lo>=f.minStack)&&(f.maxStack<0 || hi<=f.maxStack)){
                        dest[position].merge(b.total);continue;
                    }
                    for(U k=b.begin;k<b.end;k++)if(f.seat(bits,U(file.levels[k].key),bb))
                        dest[position].merge(file.levels[k].c);
                }
            });
        }else{
            sets.resize(q->days.size());
            parallel(q->days.size(),f.nthreads,[&](U i,U){
                f.check();const auto& d=q->days[i];if(!f.day(d.day))return;
                auto& dest=sets[i];
                readDay(*q,d,f,[&](const Block& b,U j,U n,const Seat* s,U selected,U){
                    double bb=b.hands[j].bb/100.;
                    for(U a=0;a<n;a++)if(selected&(1u<<a))dest[s[a].bits&15].add(s[a],bb);
                });
            });
        }
        Totals all{};
        for(auto& t:sets)for(int k=0;k<9;k++)all[k].merge(t[k]);
        for(int i=0;i<9;i++)result[i]=output(all[i]);
        return playerPositions?3:rolls?2:1;
    }RECOVER(0)
}
API int eq_bounds(View* q,U* result) noexcept{
    try{
        require(!q->days.empty(),"empty days");
        result[0]=q->days.front().day;result[1]=q->days.back().day;
        return 1;
    }RECOVER(0)
}
struct PlayerOut {U n,k,v,vn,p,pn;double bb;L first,last;};
API int eq_profiles(View* q,Plan* plan,PlayerOut* dst,U size) noexcept{
    try{
        const Plan& f=*plan;validate(f);require(size>q->maxpn && size<=3000001,"profile capacity");
        const bool limited=f.start||f.end;
        std::vector<std::vector<Profile>> partials;
        if(limited){
            // Allocate counters by worker, not by day. Reduce in interval order
            // so scheduling cannot change sums or player ranking.
            std::vector<Span> spans;L rows=0;
            for(auto& d:q->days)if(f.day(d.day))for(auto& s:d.spans){
                spans.push_back(s);rows+=s.end-s.first;
            }
            U nt=std::max(1u,std::min({f.nthreads,32u,U(1+rows/120000),U(spans.size())}));
            partials.resize(nt);
            parallel(nt,nt,[&](U k,U){
                auto& dst=partials[k];dst.resize(size);
                size_t start=spans.size()*k/nt,end=spans.size()*(k+1)/nt;
                for(size_t it=start;it<end;it++){
                    f.check();
                    auto s=spans[it];
                    auto& b=q->blocks[s.block];
                    for(U j=s.first;j<s.end;j++){
                        auto& h=b.hands[j];
                        U n=b.count(j);auto a=b.group(j,n);
                        const L date=L(h.day)*1000000+h.clock;
                        for(U i=0;i<n;i++){
                            require(a[i].pn<size,"bad player number");
                            dst[a[i].pn].add(a[i],h.bb/100.,date);
                        }
                    }
                }
            });
        }else for(const auto& file:q->files)require(file.np && file.np<=size,"profile unavailable");
        parallel((size+8191)/8192,f.nthreads,[&](U k,U){
            f.check();for(U i=k*8192;i<std::min(size,(k+1)*8192);i++){
                Profile p;
                if(limited){for(auto& a:partials)p.merge(a[i]);}
                else for(const auto& file:q->files)if(i<file.np)p.merge(file.players[i]);
                const auto& r=p.c;
                dst[i]={r.n,r.k,r.v,r.vn,r.p,r.pn,r.bb.total(),p.first,p.last};
            }
        });
        return 1;
    }RECOVER(0)
}



// A query selects seat masks, then merges the already sorted intervals for
// the calendar day. All counts are hands. Position totals stay seat-weighted.
struct Row {U tick,block,index,mask;};
inline bool before(const View& q,const Row& a,const Row& b){
    if(a.tick!=b.tick)return a.tick<b.tick;
    const auto& x=q.blocks[a.block];const auto& y=q.blocks[b.block];
    int cmp=std::memcmp(x.extra[a.index].site,y.extra[b.index].site,32);
    if(cmp)return cmp<0;
    return x.hands[a.index].id<y.hands[b.index].id;
}
inline bool unfiltered(const Plan& f){
    return !f.bb && !f.pot && f.low==2 && f.high==9 && f.mask==511 && f.sd==2 &&
        f.minStack<0 && f.maxStack<0 && !f.players && !f.rivals;
}
inline U daySize(const View& q,const Date& d,const Plan& f){
    if(!f.day(d.day))return 0;
    U n=0;
    for(const auto& s:d.spans)if(f.accept(q.blocks[s.block].batch))n+=s.end-s.first;
    return n;
}
std::vector<U> ranks(const View& q,const Plan& f){
    std::vector<U> prefix(q.days.size()+1);
    bool simple=unfiltered(f);
    parallel(q.days.size(),simple?1:f.nthreads,[&](U i,U){
        f.check();const auto& d=q.days[i];if(!f.day(d.day))return;
        U n=0;
        if(simple)n=daySize(q,d,f);
        else readDay(q,d,f,[&](const Block&,U,U,const Seat*,U,U){n++;});
        prefix[i+1]=n;
    });
    std::partial_sum(prefix.begin(),prefix.end(),prefix.begin());
    return prefix;
}
void ordered(const View& q,const Date& d,const Plan& f,std::vector<Row>& out){
    out.clear();out.reserve(daySize(q,d,f));
    std::vector<size_t> starts;
    U prev=none;
    auto push=[&](U block,U i,U mask){
        if(prev!=block){prev=block;starts.push_back(out.size());}
        const auto& h=q.blocks[block].hands[i];
        out.push_back({h.clock,block,i,mask});
    };
    if(unfiltered(f)){
        for(auto& s:d.spans)if(f.accept(q.blocks[s.block].batch)){
            auto& b=q.blocks[s.block];
            for(U i=s.first;i<s.end;i++)push(s.block,i,(1u<<b.count(i))-1);
        }
    }else readDay(q,d,f,[&](const Block&,U i,U,const Seat*,U mask,U block){push(block,i,mask);});
    auto less=[&](Row a,Row b){return before(q,a,b);};
    size_t runs=starts.size();starts.push_back(out.size());
    for(size_t step=1;step<runs;step*=2){
        for(size_t k=0;k+step<runs;k+=step*2){
            size_t m=starts[k+step];
            if(less(out[m],out[m-1]))std::inplace_merge(out.begin()+starts[k],out.begin()+m,
                out.begin()+starts[std::min(runs,k+step*2)],less);
        }
    }
}
struct Delta {
    U id,day,tick;B n,k,sn,nn,ek;
    double net,bb,show,non,ev,matched;
};
inline void project(const View& q,Row row,bool dollars,bool both,Delta& d,Delta* other){
    auto& b=q.blocks[row.block];
    U i=row.index,n=b.count(i);
    const auto& h=b.hands[i];
    const auto* s=b.group(i,n);
    double blind=h.bb/100.;
    Sum a[6]{},c[5]{};
    d.id=h.id;d.day=h.day;d.tick=h.clock;
    for(U j=0;j<n;j++)if(row.mask&(1u<<j)){
        ++d.n;
        if(s[j].net==missing)continue;
        bool shown=(s[j].bits&16)!=0;
        double net=s[j].net/100.,x=net/blind,y=dollars?net:x;
        d.k++;if(shown)d.sn++;else d.nn++;
        a[0].add(y);a[1].add(x);a[shown?2:3].add(y);
        if(both){c[0].add(net);c[shown?1:2].add(net);}
        double ev=b.adjusted(i,j,net);
        if(std::isfinite(ev)){
            ++d.ek;a[4].add(dollars?ev:ev/blind);a[5].add(y);
            if(both){c[3].add(ev);c[4].add(net);}
        }
    }
    d.net=a[0].total();d.bb=a[1].total();d.show=a[2].total();d.non=a[3].total();d.ev=a[4].total();d.matched=a[5].total();
    if(both){
        *other=d;other->net=c[0].total();other->show=c[1].total();other->non=c[2].total();
        other->ev=c[3].total();other->matched=c[4].total();
    }
}
struct Point {U i,id,day,tick;double x[4];};
struct Graph {
    L hands,total,seats,known,evknown,sd,ns,num,from,to;
    double net,bb,show,non,ev,matched,draw;
};
static_assert(sizeof(Point)==48 && sizeof(Graph)==136);
inline double rounded(double x){
    if(std::abs(x)>=1048576.||x==0)return x;
    char buf[80];
    auto p=std::to_chars(buf,buf+80,x,std::chars_format::fixed,10);
    double y=0;auto z=std::from_chars(buf,p.ptr,y,std::chars_format::fixed);
    return z.ec==std::errc()?y:x;
}
inline bool lower(double x,double y){
    return x<y && (y-x>1.01e-10 || rounded(x)<rounded(y));
}
struct GraphBuilder{
    Graph g{};
    double peak=0;
    U peakAt=0,stride,used=0;
    Point first{},last{},minima[4]{},maxima[4]{};
    Point *out;
    GraphBuilder(U all,U width,U selected,Point* points):out(points){
        g.total=all;stride=std::max(1u,(selected+width-1)/width);
    }
    void feed(const Delta& d){
        U ix=U(++g.hands);
        g.seats+=d.n;g.known+=d.k;g.evknown+=d.ek;g.sd+=d.sn;g.ns+=d.nn;
        g.net+=d.net;g.bb+=d.bb;g.show+=d.show;g.non+=d.non;g.ev+=d.ev;g.matched+=d.matched;
        if(g.net>=peak){peak=g.net;peakAt=ix;}
        double drop=g.net-peak;
        if(drop<g.draw-2.0e-10 || (drop<g.draw && drop<rounded(g.draw)-1.e-10)){
            g.draw=drop;g.from=peakAt;g.to=ix;
        }
        Point p{ix,d.id,d.day,d.tick,{g.known?g.net:NAN,g.known?g.show:NAN,g.known?g.non:NAN,g.evknown?g.ev:NAN}};
        if(!used)first=p;
        last=p;
        for(U j=0;j<4;j++){
            double x=p.x[j];if(std::isnan(x))continue;
            if(!minima[j].i||lower(x,minima[j].x[j]))minima[j]=p;
            if(!maxima[j].i||lower(maxima[j].x[j],x))maxima[j]=p;
        }
        if(++used==stride)flush();
    }
    void flush(){
        if(!used)return;
        Point a[10];int n=0;
        a[n++]=first;
        if(used>1)a[n++]=last;
        for(int j=0;j<4;j++){
            if(minima[j].i)a[n++]=minima[j];
            if(maxima[j].i)a[n++]=maxima[j];
            minima[j].i=maxima[j].i=0;
        }
        std::sort(a,a+n,[](const Point& x,const Point& y){return x.i<y.i;});
        for(int j=0;j<n;j++)if(!j||a[j-1].i!=a[j].i)out[g.num++]=a[j];
        used=0;
    }
};
// Accumulate the selected, chronological hands before any chart downsampling.
// At most one session clock runs, including simultaneous hands at several tables.
struct Pace {
    L elapsed=0,timed=0,sessions=0,first=0,last=0,count=0,midnight=0;
    U day=0;
    static L dayNumber(U date){
        const U month=date/100%100;
        const L year=date/10000-(month<=2);
        const U march=month>2?month-3:month+9;
        return 365*year+year/4-year/100+year/400+(153*march+2)/5+date%100;
    }
    void close(){
        if(last>first){elapsed+=last-first;timed+=count;++sessions;}
        count=0;
    }
    void add(U date,U tick){
        if(day!=date){day=date;midnight=dayNumber(day)*86400;}
        const L now=midnight+(tick/10000)*3600+(tick/100%100)*60+tick%100;
        if(count && now-last>900)close();
        if(!count)first=now;
        last=now;++count;
    }
};
API int eq_chart_timed(View* view,Plan* plan,U width,U both,Graph* totals,Point* out,Point* second,U window,L* timing) noexcept{
    try{
        auto& q=*view;auto f=*plan;validate(f);
        require(width>=1 && width<=4096 && window>0 && totals && out && (!both||second),"chart request");
        if(both)f.usd=0;
        auto prefix=ranks(q,f);
        U total=prefix.back(),start=f.lo?f.lo-1:0,end=f.hi?std::min(f.hi,total):total;
        if(total && start>=end)return -1;
        GraphBuilder g(total,width,start<end?end-start:0,out),usd(total,width,start<end?end-start:0,second);
        // Double buffering overlaps the day merge with the exact sequential
        // accumulation. Do not change addition order within either currency.
        struct Chunk {U a,b,lo,hi;std::vector<Delta> ag,ag2;};
        auto fill=[&](Chunk& c){
            U a=c.a,b=c.b,lo=c.lo,hi=c.hi;
            c.ag.clear();c.ag.resize(hi-lo);
            if(both){c.ag2.clear();c.ag2.resize(hi-lo);}
            parallel(b-a,f.nthreads,[&](U off,U){
                U k=a+off;if(prefix[k]==prefix[k+1])return;
                f.check();std::vector<Row> orderedRows;
                ordered(q,q.days[k],f,orderedRows);
                require(orderedRows.size()==prefix[k+1]-prefix[k],"chronology count");
                for(U j=std::max(prefix[k],lo);j<std::min(prefix[k+1],hi);j++)
                    project(q,orderedRows[j-prefix[k]],f.usd!=0,both!=0,c.ag[j-lo],both?&c.ag2[j-lo]:nullptr);
            });
        };
        auto advance=[&](Chunk& c,U a){
            while(a<q.days.size() && prefix[a+1]<=start)a++;
            if(a>=q.days.size() || prefix[a]>=end)return false;
            U b=a+1;
            while(b<q.days.size() && prefix[b]<end && prefix[b+1]-prefix[a]<=window)b++;
            c.a=a;c.b=b;c.lo=std::max(prefix[a],start);c.hi=std::min(prefix[b],end);
            require(c.hi>=c.lo,"rank span");return true;
        };
        Pace pace;
        auto feed=[&](GraphBuilder& builder,const std::vector<Delta>& rows){
            for(size_t k=0;k<rows.size();k++){
                if(!(k&65535))f.check();
                if(timing && &builder==&g)pace.add(rows[k].day,rows[k].tick);
                builder.feed(rows[k]);
            }
        };
        Chunk chunks[2];U slot=0;
        bool ready=advance(chunks[0],0);
        if(ready)fill(chunks[0]);
        const bool overlap=f.nthreads>3 && total>=300000 && window>=150000;
        if(overlap)f.nthreads-=both?2:1;
        while(ready){
            f.check();
            auto& current=chunks[slot];auto& next=chunks[1-slot];
            bool more=advance(next,current.b);
            const auto policy=std::launch::async|std::launch::deferred;
            std::future<void> projectNext,feedUsd;
            if(more && overlap)projectNext=std::async(policy,fill,std::ref(next));
            if(both && overlap)feedUsd=std::async(policy,feed,std::ref(usd),std::cref(current.ag2));
            feed(g,current.ag);
            if(both){if(overlap)feedUsd.get();else feed(usd,current.ag2);}
            if(more){if(overlap)projectNext.get();else fill(next);}
            ready=more;slot=1-slot;
        }
        if(timing){
            pace.close();
            timing[0]=pace.elapsed;timing[1]=pace.timed;timing[2]=pace.sessions;
        }
        g.flush();totals[0]=g.g;
        if(both){usd.flush();totals[1]=usd.g;}
        return 1;
    }RECOVER(0)
}
API int eq_chart(View* view,Plan* plan,U width,U both,Graph* totals,Point* out,Point* second,U window) noexcept{
    return eq_chart_timed(view,plan,width,both,totals,out,second,window,nullptr);
}



inline U pop(U mask){
    U k=0;while(mask){mask&=mask-1;++k;}return k;
}
struct PageKey {
    double amount;Row row;U day,seat;
};
struct PageOrder {
    const View& view;bool desc;
    bool operator()(const PageKey& a,const PageKey& b)const{
        bool x=std::isnan(a.amount),y=std::isnan(b.amount);
        if(x!=y)return !x;
        if(!x&&a.amount!=b.amount)return desc?a.amount>b.amount:a.amount<b.amount;
        if(a.day!=b.day)return desc?a.day>b.day:a.day<b.day;
        if(a.row.block==b.row.block&&a.row.index==b.row.index)return a.seat<b.seat;
        return desc?before(view,b.row,a.row):before(view,a.row,b.row);
    }
};
struct Stat {L hands=0,seats=0;std::vector<PageKey> list;};
inline void top(std::vector<PageKey>& dst,const PageKey& v,PageOrder& order,U limit){
    if(dst.size()<limit){
        dst.push_back(v);std::push_heap(dst.begin(),dst.end(),order);
    }else if(order(v,dst.front())){
        std::pop_heap(dst.begin(),dst.end(),order);
        dst.back()=v;std::push_heap(dst.begin(),dst.end(),order);
    }
}
API int eq_page(View* view,Plan* plan,U mode,U desc,U limit,L* totals,U* keys) noexcept{
    try{
        require(mode<=2&&limit>=1&&limit<=10000&&keys&&totals,"list request");
        auto& q=*view;const auto& f=*plan;validate(f);
        totals[0]=totals[1]=totals[2]=0;
        if(mode==0){
            auto prefix=ranks(q,f);
            U start=f.lo?f.lo-1:0,end=f.hi?std::min(f.hi,prefix.back()):prefix.back();
            if(start>=end)return 1;
            totals[1]=end-start;
            if(unfiltered(f)&&!f.start&&!f.end&&!f.batches&&!start&&end==q.count)totals[0]=q.seatCount;
            else{
                std::vector<U> counts(q.days.size());
                parallel(q.days.size(),f.nthreads,[&](U i,U){
                    f.check();if(prefix[i]==prefix[i+1]||prefix[i]>=end||prefix[i+1]<=start)return;
                    if(prefix[i]>=start&&prefix[i+1]<=end){
                        readDay(q,q.days[i],f,[&](const Block&,U,U,const Seat*,U mask,U){counts[i]+=pop(mask);});
                    }else{
                        std::vector<Row> entries;ordered(q,q.days[i],f,entries);
                        for(U k=std::max(start,prefix[i]);k<std::min(end,prefix[i+1]);k++)
                            counts[i]+=pop(entries.at(k-prefix[i]).mask);
                    }
                });
                for(auto n:counts)totals[0]+=n;
            }
            std::vector<Row> rows;
            U people=0;
            for(U h=0;h<q.days.size() && people<limit;h++){
                U i=desc?U(q.days.size()-1-h):h;
                if(prefix[i]==prefix[i+1]||prefix[i]>=end||prefix[i+1]<=start)continue;
                f.check();ordered(q,q.days[i],f,rows);
                U a=std::max(start,prefix[i]),b=std::min(end,prefix[i+1]);
                for(U j=0;j<b-a && people<limit;j++){
                    U rank=desc?b-1-j:a+j;
                    const auto& x=rows.at(rank-prefix[i]);
                    U id=q.blocks[x.block].hands[x.index].id;
                    keys[totals[2]*2]=id;keys[totals[2]*2+1]=rank+1;
                    totals[2]++;people+=pop(x.mask);
                }
            }
        }else{
            require(!f.lo&&!f.hi,"sorted range");
            std::vector<Stat> groups(f.nthreads);
            PageOrder cmp{q,desc!=0};
            parallel(q.days.size(),f.nthreads,[&](U i,U w){
                f.check();const auto& d=q.days[i];if(!f.day(d.day))return;
                auto& stat=groups[w];
                readDay(q,d,f,[&](const Block& b,U j,U n,const Seat* s,U matched,U k){
                    const auto& h=b.hands[j];Row r{h.clock,k,j,matched};
                    stat.hands++;stat.seats+=pop(matched);
                    if(mode==1){
                        top(stat.list,{h.pot==none?NAN:double(h.pot),r,h.day,0},cmp,limit);
                    }else{
                        for(U a=0;a<n;a++)if(matched&(1u<<a)){
                            double net=s[a].net==missing?NAN:s[a].net/100.;
                            top(stat.list,{f.usd?net:net/(h.bb/100.),r,h.day,U(s[a].bits>>9)},cmp,limit);
                        }
                    }
                });
            });
            std::vector<PageKey> list;
            for(auto& stat:groups){
                totals[0]+=stat.seats;totals[1]+=stat.hands;
                for(auto& key:stat.list)top(list,key,cmp,limit);
            }
            for(auto& key:list){
                keys[totals[2]*2]=q.blocks[key.row.block].hands[key.row.index].id;
                keys[totals[2]*2+1]=0;totals[2]++;
            }
        }
        return 1;
    }RECOVER(0)
}
API int eq_interval(View* view,Plan* plan,Result* dest) noexcept{
    try{
        const auto& q=*view;const auto& f=*plan;validate(f);auto prefix=ranks(q,f);
        U start=f.lo?f.lo-1:0,end=f.hi?std::min(f.hi,prefix.back()):prefix.back();
        std::vector<Totals> all(q.days.size());
        parallel(q.days.size(),f.nthreads,[&](U k,U){
            f.check();
            if(prefix[k]>=end||prefix[k+1]<=start||prefix[k]==prefix[k+1])return;
            auto add=[&](const Block& b,U j,U n,const Seat* s,U selected,U){
                double bb=b.hands[j].bb/100.;
                for(U i=0;i<n;i++)if(selected&(1u<<i))all[k][s[i].bits&15].add(s[i],bb);
            };
            if(start<=prefix[k]&&end>=prefix[k+1])readDay(q,q.days[k],f,add);
            else{
                std::vector<Row> rows;ordered(q,q.days[k],f,rows);
                for(U j=std::max(start,prefix[k]);j<std::min(end,prefix[k+1]);j++){
                    auto r=rows.at(j-prefix[k]);auto& b=q.blocks[r.block];U n=b.count(r.index);
                    add(b,r.index,n,b.group(r.index,n),r.mask,0);
                }
            }
        });
        Totals out{};
        for(auto& set:all)for(int i=0;i<9;i++)out[i].merge(set[i]);
        for(int i=0;i<9;i++)dest[i]=output(out[i]);
        return 3;
    }RECOVER(0)
}


// Keep every possible opportunity, including target misses. The original
// decision evaluator rechecks exact percentages and computes action profit.
struct LineFilter {
    U opens,calls,street,mask,prefix,lower,upper,shift,min,max;
    bool ok(L mark)const{
        U layout=U(mark&32767),pair=layout%81;
        if(layout/81%4<street)return false;
        U flags=U(mark>>15)&mask;
        if(flags && flags!=prefix)return false;
        if(!opens)return true;
        if(!pair || pair>72)return false;
        U o=(pair-1)/8,c=(pair-1)%8;if(c>=o)++c;
        if(!(opens&(1u<<o))||!(calls&(1u<<c)))return false;
        U depth=U(mark>>shift)&255,bet=U(mark>>33)&16383;
        return (!depth||(depth>=min&&depth<=max)) && (!bet||(bet>=lower&&bet<=upper));
    }
};
struct Hit {U id,block,row;};
struct Matches {std::vector<Hit> rows;U eligible=0,examined=0;};
struct Stream {
    std::vector<Matches> sets;
    size_t block=0,offset=0;
    S data;
    bool advance(){
        while(block<sets.size() && offset>=sets[block].rows.size()){block++;offset=0;}
        return block<sets.size();
    }
};
API Stream* eq_candidates(View* view,Plan* plan,const LineFilter* request,L* totals) noexcept{
    try{
        auto& q=*view;const auto& f=*plan;validate(f);auto filter=*request;
        require(filter.shift==47||filter.shift==55,"invalid role");
        auto result=std::make_unique<Stream>();auto& sets=result->sets;sets.resize(q.blocks.size());
        std::atomic<L> rows{0};
        const bool simple=!f.players && !f.bb && !f.start && !f.end;
        parallel(q.blocks.size(),f.nthreads,[&](U k,U){
            f.check();const auto& b=q.blocks[k];if(!f.accept(b.batch))return;
            auto& z=sets[k];
            if(f.bb && (f.bb<b.hdr.bblo || f.bb>b.hdr.bbhi))return;
            const bool sparse=f.players && f.sparse && f.sparse->owner==&q &&
                !f.start && !f.end && !f.pot && !f.bb && f.low==2 && f.high==9;
            if(sparse)z.eligible=b.hdr.n;
            const U scans=sparse?U(f.sparse->blocks[k].size()):b.hdr.n;
            for(U row=0;row<scans;row++){
                U i=sparse?f.sparse->blocks[k][row]:row;
                L x=b.marks[i];U n=U(x&32767)/2268+2;
                if(!f.hand(simple?0:b.hands[i].bb,n,U(x&32767)/324%7))continue;
                if(!simple&&!f.day(b.hands[i].day))continue;
                if(!sparse)z.eligible++;
                if(f.players){
                    const Seat* s=b.group(i,n);U j=0;
                    while(j<n && !f.member(s[j].pn,1))j++;
                    if(j==n)continue;
                }
                z.examined++;
                if(filter.ok(x))z.rows.push_back({b.hands[i].id,k,i});
            }
            require(rows.fetch_add(z.rows.size())+z.rows.size()<=30000000,"candidate memory cap");
            std::sort(z.rows.begin(),z.rows.end(),[](Hit a,Hit b){return a.id<b.id;});
        });
        U last=0;totals[0]=totals[1]=totals[2]=0;
        for(auto& s:sets){
            totals[0]+=s.eligible;totals[1]+=s.examined;totals[2]+=s.rows.size();
            if(!s.rows.empty()){
                require(last<s.rows.front().id,"hand order");
                last=s.rows.back().id;
            }
        }
        return result.release();
    }RECOVER(nullptr)
}
API const char* eq_fetch_report(View* q,Stream* z,U* bytes) noexcept{
    try{
        auto& data=z->data;data.clear();U emitted=0;
        while(emitted++<2048 && data.size()<(2<<20) && z->advance()){
            auto row=z->sets[z->block].rows[z->offset++];
            const auto& b=q->blocks[row.block];U i=row.row;
            const auto& h=b.hands[i];auto& ex=b.extra[i];
            U n=b.count(i);auto s=b.group(i,n);
            require(ex.pos<=b.hdr.na && ex.len<=b.hdr.na-ex.pos,"event range");
            put(data,h.id);put(data,h.day);put(data,h.clock);put(data,h.bb);put(data,h.ref);put(data,n);
            put(data,ex.len);data.append(ex.site,32);data.append(ex.board,16);
            for(U j=0;j<n;j++){
                put(data,s[j]);
                put(data,b.adjusted(i,j,s[j].net/100.));
            }
            data.append(b.events+ex.pos,ex.len);
        }
        *bytes=U(data.size());return data.c_str();
    }RECOVER(nullptr)
}
API void eq_fetch_close(Stream* s) noexcept{delete s;}


// Generic postflop opener/caller automaton. Unknown formats and ambiguous
// decisions are sent back in input order for the reference evaluator.
using Code=uint16_t;
using Key=std::array<Code,10>;
struct Step {U street,role,verb,check,lo,hi;};
struct Request {
    U count,target,requireEnd,retrospective,group,roles,branch,filter,keep,dimension,code;
    Step steps[64];
};
struct Dims {
    Key value{};
    U board=0,draw=0;
    bool visible=false;
};
struct Decision {
    int status=-1; // -1 reference, 0 excluded, 1 miss/miss, 2 hit/miss, 3 hit/hit
    Dims dims;
    int64_t net=0,profit=0;
    double pot=0,ev=0;
    bool show=false;
    U bb=0;
    bool known=false;
};
inline int howMany(U x){int n=0;while(x){n++;x&=x-1;}return n;}
inline U window(int top){return top==3?0x100f:31u<<(top-4);}
inline U bit(U code){return 1u<<code;}
// Label dictionaries live next to the Python adapter in fast_view.py.
// A zero code is an unavailable category, never an inference from showdown.
inline bool dimensions(Dims& d,const Request& req,Seat s,const Extra& extra,U street,U ip){
    d.value[3]=Code((s.bits&15)+1);d.value[6]=3;d.value[7]=Code(ip);
    U rankCount[13]{},suitCount[4]{},suited[4]{},ranks=0;
    L seen=0;bool unique=true;
    const auto add=[&](U x){
        U r=(x-1)/4,c=(x-1)%4;L mask=1ULL<<(x-1);
        if(seen&mask)unique=false;
        seen|=mask;
        rankCount[r]++;suitCount[c]++;suited[c]|=bit(r);ranks|=bit(r);
    };
    U n=0;
    for(U i=0;i<street+2;i++){
        const char* p=extra.board+3*i;
        if(!*p)break;
        if(i && p[-1]!=' ')return false;
        add(card(*p,p[1]));n++;
    }
    if(!n)d.board=1;
    else if(req.group&1){
        U pairs=0,trips=0,colors=0,flush=0;
        for(auto x:rankCount){pairs+=(x>=2);trips|=(x>=3);}
        for(auto x:suitCount){colors+=(x!=0);flush=std::max(flush,x);}
        if(pairs)d.board|=bit(1);
        if(pairs>1)d.board|=bit(2);
        if(trips)d.board|=bit(3);
        if(n==3)d.board|=bit(3+colors);
        int longest=0;
        for(int hi=3;hi<=12;hi++)longest=std::max(longest,howMany(ranks&window(hi)));
        d.board|=bit(longest<2?7:longest==2?8:9);
        if(longest>=3)d.board|=bit(10);
        if(flush>=3)d.board|=bit(11);
    }
    d.draw=1u;
    if(!req.retrospective || !s.hole)return true;
    U a=s.hole&255,b=s.hole>>8;
    if(a<1||b<1||a>52||b>52)return false;
    if(a<b)std::swap(a,b);
    add(a);add(b);
    if(!unique)return true;
    d.visible=true;
    U ar=(a-1)/4,br=(b-1)/4;
    d.value[4]=Code(1+(ar*13+br)*3+(ar==br?0:(a-1)%4==(b-1)%4?1:2));
    d.value[5]=Code(a*256+b);
    if(n<3 || !(req.group&6))return true;
    U pairs=0,trips=0,quads=0,flush=0,flushed=0;
    for(auto c:rankCount){pairs+=(c>=2);trips|=c==3;quads|=c==4;}
    for(int j=0;j<4;j++)if(suitCount[j]>flush){flush=suitCount[j];flushed=suited[j];}
    U gap=5,inside=0,ends[10]={},ne=0;bool sf=false,open=false;
    for(int hi=3;hi<=12;hi++){
        U w=window(hi),miss=w&~ranks;int left=howMany(miss);
        gap=std::min(gap,U(left));if((flushed&w)==w)sf=true;
        if(left==1){
            if(miss&(bit(hi)|bit(hi==3?12:hi-4))){
                U made=w&~miss;
                for(U k=0;k<ne;k++)if(ends[k]==made)open=true;
                ends[ne++]=made;
            }else inside|=miss;
        }
    }
    d.value[1]=sf?9:quads?8:trips&&pairs>=2?7:flush>=5?6:!gap?5:trips?4:pairs>=2?3:pairs?2:1;
    if(n==5)return true;
    U draw=0;
    if(flush==4)draw|=bit(2);
    if(gap==1){
        draw|=bit(open?3:howMany(inside)>1?4:inside?5:6);
        if(flush==4)draw|=bit(7);
    }
    if(n==3){
        if(gap==2)draw|=bit(8);
        if(flush==3)draw|=bit(9);
    }
    d.draw=draw?draw:bit(1);return true;
}
inline int seat_order(U pos,U count){
    if(count>2)return pos>=7?int(pos)-7:!pos?2:pos>=4?int(pos)-1:-1;
    return pos==8?0:pos==7?1:pos==6?2:-1;
}
struct Play {
    long long committed=0,paid=0;
    bool folded=false,allin=false;
};
inline int decide(const Block& b,U row,const Plan& f,const Request& req,Decision& out){
    auto& h=b.hands[row];auto& ex=b.extra[row];U n=b.count(row);
    auto s=b.group(row,n);
    if(!ex.len || ex.len<4 || ex.pos>b.hdr.na || ex.len>b.hdr.na-ex.pos || (ex.len-4)%10 || ex.len>16384)return -1;
    int index[128];std::fill(std::begin(index),std::end(index),-1);
    for(U i=0;i<n;i++)index[s[i].bits>>9]=int(i);
    int roles[2]{-1,-1};U step=0,street=0;
    Play played[9]{};
    int64_t high=0,increment=h.bb,acted=-1;
    U role=req.steps[req.target].role;
    const char* p=b.events+ex.pos;
    int64_t pot=read<U>(p);
    bool anchored=false;
    int last=0;
    for(U off=4;off<ex.len;off+=10){
        const auto* e=p+off;
        U tag=B(e[0]),verb=tag&15,st=tag>>4&3,id=B(e[1]),amt=read<U>(e+2),total=read<U>(e+6);
        if(id>=128||index[id]<0||verb>9||st<street||tag&128)return -1;
        int who=index[id];auto& x=played[who];
        if(verb==3)return -1;
        if(st!=street){
            street=st;high=0;increment=h.bb;acted=-1;
            for(auto& m:played)m.paid=0;
        }
        const bool action=verb>=4&&verb<=8;
        if(!st && action){
            if(verb==4&&roles[0]!=who&&roles[1]!=who){}
            else if(verb==8 && roles[0]<0 && L(total)>=2ULL*h.bb)roles[0]=who;
            else if(verb==6 && roles[0]>=0 && roles[1]<0 && who!=roles[0])roles[1]=who;
            else return 0;
        }
        if(st&&action){
            if(roles[0]<0||roles[1]<0)return 0;
            if(!step){
                for(U r=0;r<2;r++)if((req.roles&bit(r)) && !f.member(s[roles[r]].pn,4<<r))return 0;
            }
            if(step==req.count)return req.requireEnd?2:3;
            auto& node=req.steps[step];
            if(st!=node.street || roles[node.role]!=who)return anchored?2:0;
            if(step==req.target){
                auto actor=s[who];int other=roles[1-role];
                if(!f.seat(actor.bits,actor.stack,h.bb)||(f.players&&!f.member(actor.pn,1)))return 0;
                if(played[other].folded || x.folded || x.allin || actor.stack==none)return -1;
                for(U j=0;j<n;j++)if(!played[j].folded && int(j)!=who && int(j)!=other)return -1;
                int64_t remain=int64_t(actor.stack)-x.committed;
                if(remain<=0)return -1;
                int64_t face=high-x.paid;
                bool responds=!played[other].allin;
                bool legal=node.verb==4||node.verb==6?face>0:node.verb==5?face==0:
                    node.verb==7?high==0&&responds:node.verb==8&&high>0&&remain>face&&(acted<0||high-acted>=increment)&&responds;
                if(!legal)return 0;
                int a=seat_order(actor.bits&15,n),z=seat_order(s[other].bits&15,n);
                U ip=a<0||z<0?0:a>=z?1:2;
                if(!dimensions(out.dims,req,actor,ex,st,ip))return -1;
                out.ev=b.adjusted(row,who,actor.net/100.)*100/h.bb;
                out.pot=double(pot)/h.bb;out.show=bool(actor.bits&16);
                out.dims.value[8]=Code((h.day/10000)*12+(h.day/100)%100);
                out.dims.value[9]=1; // end, or first decision after the target
                for(U j=off+10;j<ex.len;j+=10){
                    U t=B(p[j]),v=t&15;
                    if(v>=4 && v<=8){out.dims.value[9]=Code(2+5*((t>>4)&3)+v-4);break;}
                }
                out.bb=h.bb;out.known=actor.net!=missing;out.net=actor.net;
                out.profit=out.net+x.committed;anchored=true;
            }
            if(verb!=node.verb)return !anchored?0:step==req.target?1:2;
            if(node.check){
                if(pot<=0||!amt||pot>UINT32_MAX)return -1;
                if(L(node.lo)*pot>100ULL*amt || L(node.hi)*pot<100ULL*amt)return !anchored?0:step==req.target?1:2;
            }
            last=++step==req.count?3:anchored?2:0;
        }
        int64_t delta=verb==9?-int64_t(amt):int64_t(amt);
        x.committed+=delta;pot+=delta;
        if(verb==4)x.folded=true;
        if(tag&64)x.allin=true;
        if(verb!=2&&verb!=4&&verb!=5)x.paid+=delta;
        if(x.paid>high){
            if(x.paid-high>=increment)increment=x.paid-high;
            high=x.paid;
        }
        if(roles[role]==who && action)acted=high;
    }
    return last;
}

struct Aggregate {
    L n=0,hits=0,known=0,visible=0;
    int64_t money=0;
    double profit=0,net=0,pot=0,squares=0;
    L shown=0,won=0,shownKnown=0,shownWon=0,evKnown=0;
    double ev=0,matchedNet=0;
    void add(const Decision& d,bool hit){
        n++;visible+=d.dims.visible;
        if(hit){
            hits++;pot+=d.pot;shown+=d.show;
            if(!d.known)return;
            double result=double(d.net)/d.bb;
            if(std::isfinite(d.ev)){evKnown++;ev+=d.ev;matchedNet+=result;}
            squares+=result*result;won+=d.net>0;shownKnown+=d.show;shownWon+=d.show&&d.net>0;
            known++;money+=d.profit;profit+=double(d.profit)/d.bb;net+=double(d.net)/d.bb;
        }
    }
};
struct Pair {
    Aggregate target,line;
    void add(const Decision& d){target.add(d,d.status>=2);line.add(d,d.status==3);}
};
struct KeyHash {
    size_t operator()(const Key& k)const noexcept{return Hash{}(read<L>((const char*)k.data()) ^ (read<L>((const char*)k.data()+8)*0x9e3779b97f4a7c15ULL));}
};
struct Reduced {
    Pair all;
    std::unordered_map<Key,Pair,KeyHash> groups;
    L matched=0,left=0;
    void count(const Decision& d,const Request& req){
        all.add(d);
        if(!req.group)return;
        Key k{};
        for(U i=0;i<10;i++)if(req.group&bit(i))k[i]=d.dims.value[i];
        U boards=req.group&1?d.dims.board:1,draws=req.group&4?d.dims.draw:1;
        for(Code b=0;boards;b++,boards>>=1)if(boards&1){
            k[0]=b;
            U ds=draws;
            for(Code j=0;ds;j++,ds>>=1)if(ds&1){
                k[2]=j;groups[k].add(d);
            }
        }
    }
};
API const char* eq_reduce_report(View* view,Plan* plan,Stream* stream,const Request* request,U* bytes) noexcept{
    try{
        const View& q=*view;const Plan& f=*plan;validate(f);const auto& req=*request;
        require(req.count&&req.count<=64 && req.target<req.count && req.group<1024 && req.dimension<=10 && !f.rivals,"line plan");
        for(U i=0;i<req.count;i++){
            auto& step=req.steps[i];
            require(step.role<2 && step.street>=1 && step.street<=3 && step.verb>=4 && step.verb<=8,"line syntax");
        }
        auto& sets=stream->sets;
        std::vector<std::vector<Decision>> partial(sets.size());
        Reduced out;
        U keep=req.keep;
        for(U at=0;at<sets.size();){
            U end=at,n=0;
            while(end<sets.size() && n<300000)n+=U(sets[end++].rows.size());
            parallel(end-at,f.nthreads,[&](U z,U){
                f.check();U k=z+at;
                auto& rows=sets[k].rows;auto& temp=partial[k];
                temp.resize(rows.size());
                for(U i=0;i<rows.size();i++){
                    auto& row=rows[i];auto& d=temp[i];
                    d.status=decide(q.blocks[row.block],row.row,f,req,d);
                }
            });
            for(U k=at;k<end;k++){
                auto& rows=sets[k].rows;U next=0;
                for(U i=0;i<rows.size();i++){
                    const auto& d=partial[k][i];
                    if(d.status<0){rows[next++]=rows[i];continue;}
                    if(!d.status)continue;
                    bool hit=req.branch?d.status==3:d.status>=2;
                    bool match=req.filter==0||(req.filter==1&&hit)||(req.filter==2&&!hit);
                    if(match && req.dimension){
                        U g=req.dimension-1;
                        if(g==0 || g==2){
                            U tags=g==0?d.dims.board:d.dims.draw;
                            match=req.code<32 && (tags&bit(req.code));
                        }else match=d.dims.value[g]==req.code;
                    }
                    if(match){
                        if(keep){keep--;rows[next++]=rows[i];continue;}
                        out.matched++;
                    }
                    out.count(d,req);
                }
                rows.resize(next);out.left+=next;
                std::vector<Decision>().swap(partial[k]);
            }
            at=end;
        }
        S& data=stream->data;data.clear();
        put(data,out.matched);put(data,out.left);put(data,out.all);
        for(auto& group:out.groups){put(data,group.first);put(data,group.second);}
        require(data.size()<=UINT32_MAX,"line groups");
        *bytes=U(data.size());return data.data();
    }RECOVER(nullptr)
}

}
