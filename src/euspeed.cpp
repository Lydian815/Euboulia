// Speed R2 optional parser. No SQLite handles, persistent accounts or file I/O.
// Each job owns its input, compression context and output. Unsupported grammar
// is returned to the Python reference parser at its original place in the file.
#include <cstdint>
#include <cstring>
#include <string>
#include <string_view>
#include <vector>
#include <array>
#include <unordered_map>
#include <algorithm>
#include <limits>
#include <utility>
#include <stdexcept>
#include <memory>
#include <zstd.h>
#ifdef _WIN32
#define NOMINMAX
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
#elif defined(__APPLE__)
#include <CommonCrypto/CommonDigest.h>
#else
#include <openssl/sha.h>
#endif
#include "exports.h"
#include "hand_parser.h"
namespace {
using namespace ggparser;
struct Hash {
    S normalized;
#ifdef _WIN32
    BCRYPT_ALG_HANDLE alg=nullptr;
    BCRYPT_HASH_HANDLE h=nullptr;
    Hash(){
        if(BCryptOpenAlgorithmProvider(&alg,BCRYPT_SHA256_ALGORITHM,nullptr,BCRYPT_HASH_REUSABLE_FLAG)<0)
            throw std::runtime_error("SHA-256 provider");
        if(BCryptCreateHash(alg,&h,nullptr,0,nullptr,0,BCRYPT_HASH_REUSABLE_FLAG)<0){
            BCryptCloseAlgorithmProvider(alg,0);throw std::runtime_error("SHA-256 handle");
        }
    }
    ~Hash(){BCryptDestroyHash(h);BCryptCloseAlgorithmProvider(alg,0);}
#endif
    void append(S& out,V body){
        normalized.clear();
        bool gap=false;
        for(char c:body){
            if(space(c)){gap=true;continue;}
            if(gap && !normalized.empty())normalized+=' ';
            gap=false;normalized+=c;
        }
        unsigned char digest[32];
        auto* p=reinterpret_cast<unsigned char*>(normalized.data());
#ifdef _WIN32
        if(BCryptHashData(h,p,static_cast<ULONG>(normalized.size()),0)<0 || BCryptFinishHash(h,digest,32,0)<0)
            throw std::runtime_error("SHA-256 failed");
#elif defined(__APPLE__)
        if(normalized.size()>std::numeric_limits<CC_LONG>::max() ||
           !CC_SHA256(p,static_cast<CC_LONG>(normalized.size()),digest))
            throw std::runtime_error("SHA-256 failed");
#else
        if(!SHA256(p,normalized.size(),digest))throw std::runtime_error("SHA-256 failed");
#endif
        out.append(reinterpret_cast<char*>(digest),32);
    }
};
struct Offsets {
    S loc,bytes;
    Offsets(){le(loc,0);}
    void append(V s){bytes.append(s);le(loc,U(bytes.size()));}
    void fill(S& out) const{out.append(loc);out.append(bytes);}
};
struct Codec {
    ZSTD_CCtx* ctx;
    explicit Codec(int level):ctx(ZSTD_createCCtx()){
        if(!ctx)throw std::bad_alloc();
        if(ZSTD_isError(ZSTD_CCtx_setParameter(ctx,ZSTD_c_compressionLevel,level)) ||
           ZSTD_isError(ZSTD_CCtx_setParameter(ctx,ZSTD_c_checksumFlag,1))){
            ZSTD_freeCCtx(ctx);throw std::runtime_error("zstd options");
        }
    }
    ~Codec(){ZSTD_freeCCtx(ctx);}
    S compress(V raw){
        if(raw.size()>(16u<<20))throw std::length_error("oversized block");
        S dst(ZSTD_compressBound(raw.size()),'\0');
        size_t n=ZSTD_compress2(ctx,dst.data(),dst.size(),raw.data(),raw.size());
        if(ZSTD_isError(n))throw std::runtime_error("zstd");
        dst.resize(n);return dst;
    }
};
struct Page {
    int width=0;
    V prefix;
    S col[16],names,meta;
    std::unordered_map<V,U> labels;
    Offsets cards,tables,tape,events;
    U n=0,seats=0,unbalanced=0;
    Page(){
        for(int i:{1,4,5,6,13,14,15})col[i]+='I';
        le(col[8],0);
    }
    void append(const Hand& h,Hash& hash){
        if(!n){width=h.width;prefix=h.prefix;}
        ++n;
        tape.append(h.raw);
        if(h.has_dealt)events.append({});
        else{le(events.bytes,U(h.drop));events.append(h.events);}
        put(meta,h.key);put(meta,h.mark);hash.append(meta,h.body);
        const size_t before=col[0].size();
        col[0].append(h.date);col[0][before+4]=col[0][before+7]='-';
        put(col[1],h.bb);cards.append(h.cards);tables.append(h.table);
        put(col[4],h.pot);put(col[5],h.rake);put(col[6],h.fees);
        byte(col[7],int(h.balanced));unbalanced+=!h.balanced;
        seats+=h.n;le(col[8],seats);
        for(int i=0;i<h.n;++i){
            auto& p=h.s[i];
            auto found=labels.try_emplace(p.name,U(labels.size()));
            if(found.second){names.append(p.name);names+='\0';}
            le(col[9],found.first->second);
            put(col[10],I(p.id));
            int flags=p.pos|(int(h.showdown && !p.fold)<<4)|
                      ((p.acted?int(p.vol):2)<<5)|((p.acted?int(p.raise):2)<<7);
            put(col[11],uint16_t(flags));
            if(p.cards.empty())col[12].append(5,'\0');
            else col[12].append(p.cards);
            put(col[13],h.balanced?p.win-p.amt:miss);put(col[14],miss);put(col[15],p.stack);
        }
    }
    void emit(S& out,Codec& codec){
        if(!n)return;
        cards.fill(col[2]);tables.fill(col[3]);
        S fact="EUF1";le(fact,n);le(fact,seats);
        U offset=0;le(fact,0);
        for(auto& c:col){offset+=U(c.size());le(fact,offset);}
        for(auto& c:col)fact+=c;
        S text="EUT1";le(text,n);tape.fill(text);
        S actions="EUA1";le(actions,n);events.fill(actions);
        S tapez=codec.compress(text),actz=codec.compress(actions);
        byte(out,1);le(out,U(prefix.size()));le(out,U(width));le(out,U(meta.size()));le(out,U(names.size()));
        le(out,U(fact.size()));le(out,U(tapez.size()));le(out,unbalanced);le(out,U(actz.size()));
        out.append(prefix);out+=meta;out+=names;out+=fact;out+=tapez;out+=actz;
    }
};
S parse_all(V data,int level,int capacity){
    S clean;
    for(unsigned char c:data)
        if(c<32 && c!='\t' && c!='\n' && c!='\r')throw std::runtime_error("nonstandard whitespace");
    if(data.find('\r')!=none){
        clean.reserve(data.size());
        size_t pos=0;
        for(;;){
            const size_t i=data.find('\r',pos);
            if(i==none){clean.append(data.substr(pos));break;}
            if(i+1>=data.size() || data[i+1]!='\n')throw std::runtime_error("line ending");
            clean.append(data.substr(pos,i-pos));pos=i+1;
        }
        data=clean;
    }
    Hash hash;Codec codec(level);
    S result="EUP2";result.reserve(data.size()/2);
    Page page;
    const auto flush=[&](){if(page.n){page.emit(result,codec);page=Page();}};
    while(!data.empty()){
        const size_t end=data.find("\nPoker Hand #");
        V raw=data.substr(0,end);
        data=end==none?V():data.substr(end+1);
        if(raw.size()>1000000)throw std::length_error("use original size check");
        trim(raw);
        if(raw.empty())continue;
        Hand h;
        if(!h.parse(raw)){
            flush();
            byte(result,0);le(result,U(raw.size()));result.append(raw);continue;
        }
        if(page.n && (page.width!=h.width || page.prefix!=h.prefix || page.n>=U(capacity) ||
                     page.tape.bytes.size()+raw.size()>(2u<<20)))flush();
        page.append(h,hash);
        if(result.size()>64u<<20)throw std::length_error("job too large");
    }
    flush();return result;
}
}
API void* eu_parse_buffer(const char* src,U size,int level,int capacity,U* length) noexcept{
    const U endian=1;
    if(!src || !length || size>(16u<<20) || capacity<1 || capacity>512 ||
       level<1 || level>19 || *reinterpret_cast<const unsigned char*>(&endian)!=1)return nullptr;
    try{
        S result=parse_all(V(src,size),level,capacity);
        if(result.size()>UINT32_MAX)return nullptr;
        auto out=std::make_unique<char[]>(result.size());
        std::memcpy(out.get(),result.data(),result.size());
        *length=U(result.size());return out.release();
    }catch(...){return nullptr;}
}
API void eu_free_buffer(void* data) noexcept{delete[] static_cast<char*>(data);}


namespace {
// One transient index per importing connection. It is never exposed to SQL.
struct Posting {L first=0,last=0;U count=0;S bytes;};
struct Index {
    Codec codec;
    std::unordered_map<U,Posting> data;
    bool defer=false;
    std::vector<std::pair<U,Posting>> filled;
    S output;
    explicit Index(int level):codec(level){}
    void append(U player,L id){
        Posting& dest=data[player];
        if(!player || id<=dest.last)throw std::runtime_error("unordered key");
        // Keep every varint segment readable by v3 compact_copy, even when
        // a heads-up player is present at every table in a multi-million batch.
        if(dest.count>=400000){
            filled.emplace_back(player,std::move(dest));
            dest=Posting{};
        }
        L delta=id-dest.last;
        if(dest.count==0)dest.first=id;
        ++dest.count;dest.last=id;
        while(delta>127){byte(dest.bytes,int(delta&127)|128);delta>>=7;}
        byte(dest.bytes,int(delta));
    }
};
U word(const char* p){U v;std::memcpy(&v,p,4);return v;}
}
API void* eu_index_open(int level) noexcept{
    try{return new Index(level);}catch(...){return nullptr;}
}
API void eu_index_close(void* ptr) noexcept{delete static_cast<Index*>(ptr);}
API void eu_defer(void* ptr) noexcept{if(ptr)static_cast<Index*>(ptr)->defer=true;}
API const char* eu_remap(void* ptr,const char* data,U size,const char* names,U bytes,
                        L first,const char* keep,U keepBytes,U* len) noexcept{
    if(!ptr || !data || !names || !len || size<80 || size>16777216 || !bytes || bytes%4 ||
       std::memcmp(data,"EUF1",4) || (keepBytes && !keep))return nullptr;
    try{
        Index& index=*static_cast<Index*>(ptr);
        U n=word(data+4),m=word(data+8);
        if(!n || n>512 || m<2*n || m>9*n || (keepBytes && keepBytes!=4*n))return nullptr;
        U begin=word(data+44),mid=word(data+48),end=word(data+52);
        if(end>size-80 || mid>end || begin>mid || mid-begin!=4*(n+1) || end-mid!=4*m)return nullptr;
        const char* starts=data+80+begin;
        if(word(starts)!=0 || word(starts+4*n)!=m)return nullptr;
        S fact(data,size);
        char* local=fact.data()+80+mid;
        for(U i=0;i<n;i++){
            const U lo=word(starts+4*i),hi=word(starts+4*i+4);
            if(hi>m || hi<lo || hi-lo<2 || hi-lo>9)return nullptr;
            L id=first+(keepBytes?word(keep+4*i):i);
            for(U j=lo;j<hi;j++){
                U k=word(local+4*j);
                if(k>=bytes/4)return nullptr;
                U pn=word(names+4*k);
                index.append(pn,id);
                std::memcpy(local+4*j,&pn,4);
            }
        }
        if(index.defer)index.output=std::move(fact);else index.output=index.codec.compress(fact);
        *len=U(index.output.size());return index.output.data();
    }catch(...){return nullptr;}
}
// Feed the same monotonically ordered accumulator from the reference parser.
API int eu_index_row(void* ptr,const char* ids,U bytes,L hid) noexcept{
    if(!ptr || !ids || bytes<8 || bytes>36 || bytes%4 || !hid)return 0;
    try{
        auto& index=*static_cast<Index*>(ptr);
        for(U at=0;at<bytes;at+=4)index.append(word(ids+at),hid);
        return 1;
    }catch(...){return 0;}
}
API const char* eu_index_flush(void* ptr,U* len) noexcept{
    if(!ptr || !len)return nullptr;
    try{
        Index& index=*static_cast<Index*>(ptr);
        S& out=index.output;out.clear();
        for(const auto& item:index.filled){
            const auto& v=item.second;
            le(out,item.first);put(out,v.first);le(out,v.count);le(out,U(v.bytes.size()));out+=v.bytes;
        }
        index.filled.clear();
        std::vector<U> pns;
        pns.reserve(index.data.size());
        for(auto& item:index.data)pns.push_back(item.first);
        std::sort(pns.begin(),pns.end());
        for(U pn:pns){
            const auto& v=index.data.at(pn);
            le(out,pn);put(out,v.first);le(out,v.count);le(out,U(v.bytes.size()));out+=v.bytes;
        }
        index.data.clear();
        *len=U(out.size());return out.data();
    }catch(...){return nullptr;}
}


namespace {
// Optional, exact safety gate for delaying the *construction* of by_body on
// a new library. The gate never decides whether a hand should be discarded.
// Repeated prefixes with different site keys synchronously request the full
// unique index before this page. Equal site keys already have a UNIQUE index.
// A full table also switches back to SQLite. No deletion, no false negatives.
struct Cell {L tag=0,site=0;U room=0;};
struct Gate {
    std::vector<Cell> slots;
    size_t used=0;
    explicit Gate(U bits):slots(size_t(1)<<bits){}
    bool feed(const char* data,U bytes,U room){
        if(!room || bytes%48)return false;
        const size_t mask=slots.size()-1;
        for(U i=0;i<bytes;i+=48){
            L site,tag;
            std::memcpy(&site,data+i,8);std::memcpy(&tag,data+i+16,8);
            size_t slot=size_t(tag)&mask;
            for(int probes=0;;probes++){
                Cell& c=slots[slot];
                if(!c.room){
                    if(used>=slots.size()*3/4)return false;
                    c={tag,site,room};++used;break;
                }
                if(c.tag==tag){
                    if(c.site!=site || c.room!=room)return false;
                    break;
                }
                if(probes>=256)return false;
                slot=(slot+1)&mask;
            }
        }
        return true;
    }
};
}
API void* eu_gate_open(U bits) noexcept{
    if(bits<10 || bits>24)return nullptr;
    try{return new Gate(bits);}catch(...){return nullptr;}
}
API void eu_gate_close(void* ptr) noexcept{delete static_cast<Gate*>(ptr);}
API int eu_gate_check(void* ptr,const char* data,U bytes,U room) noexcept{
    if(!ptr || !data || !bytes || bytes>512u*48u)return 0;
    return static_cast<Gate*>(ptr)->feed(data,bytes,room)?1:0;
}
