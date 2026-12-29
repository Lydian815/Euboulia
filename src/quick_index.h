#pragma once
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#endif
// One independently compressed decision stream for each original pack.
// Preserve the parser's move bytes and seat references, never store hand text.
namespace view { namespace quick {
struct Encoder {
    Decoder decoder;
    S moves,text,raw,compressed;
    ZSTD_CCtx* ctx=ZSTD_createCCtx();
    Encoder(){if(!ctx)throw std::bad_alloc();}
    ~Encoder(){ZSTD_freeCCtx(ctx);}
    void encode(U n,V tape,V actions,U* retry,V patch){
        require(n&&n<=512,"quick pack size");
        if(!actions.empty())decoder.decode(actions,moves);
        bool expanded=false;
        raw.assign(n*2,0);
        Reader fixes{patch};
        U failed=0;
        for(U j=0;j<n;j++){
            V a=actions.empty()?V():field(moves,8,j,n);
            V seq;U drop=0;
            ggparser::Hand hand;
            if(a.size()>=4){
                drop=get<U>(a,0);seq=a.substr(4);
            }else{
                if(!expanded){decoder.decode(tape,text);expanded=true;}
                if(hand.parse(field(text,8,j,n))){
                    seq=hand.events;drop=U(hand.drop);
                }else if(!patch.empty()){
                    auto v=fixes.take(fixes.val<U>());
                    if(v.size()<4){drop=2;}
                    else{drop=get<U>(v,0);seq=v.substr(4);}
                }else{retry[++failed]=j;continue;}
            }
            require(seq.size()%10==0&&seq.size()<65534,"bad quick sequence");
            uint16_t size=drop?(seq.empty()&&drop==2?65534:65535):uint16_t(seq.size());
            std::memcpy(raw.data()+j*2,&size,2);
            if(!drop)raw.append(seq);
        }
        retry[0]=failed;
        if(failed)return;
        require(fixes.in.empty()&&raw.size()<=(16u<<20),"quick corrections");
        compressed.resize(ZSTD_compressBound(raw.size()));
        ZSTD_CCtx_setParameter(ctx,ZSTD_c_compressionLevel,1);
        ZSTD_CCtx_setParameter(ctx,ZSTD_c_checksumFlag,1);
        size_t len=ZSTD_compress2(ctx,compressed.data(),compressed.size(),raw.data(),raw.size());
        require(!ZSTD_isError(len),"quick compression failed");
        compressed.resize(len);
    }
};
API Encoder* quick_encoder(){try{return new Encoder();}RECOVER(nullptr)}
API void quick_free(Encoder* e){delete e;}
API const char* quick_encode(Encoder* e,U n,const char* t,U nt,const char* a,U na,U* retry,const char* patch,U np,U* bytes){
 try{
    e->encode(n,V(t,nt),V(a,na),retry,V(patch,np));
    *bytes=retry[0]?0:U(e->compressed.size());
    return e->compressed.data();
 }RECOVER(nullptr)
}
struct Index {
    const char* data; L size;
    U batch,first,last,reserved;
    V pack(U id,U& n)const{
        require(id>=first&&id<=last,"quick pack number");
        size_t slot=64+size_t(id-first)*12;
        V bytes(data,size);
        L start=get<L>(bytes,slot),end=get<L>(bytes,slot+12);
        n=get<U>(bytes,slot+8);
        require(start>=64&&end>start&&n&&n<=512&&end<=size,"quick directory");
        return bytes.substr(size_t(start),size_t(end-start));
    }
};
struct Packet {
    S content;
    U number=0,n=0,offsets[513]{};
    void load(U id,const Index& ix,Decoder& d){
        V c=ix.pack(id,n);
        d.decode(c,content);
        U pos=n*2;
        for(U i=0;i<n;i++){
            offsets[i]=pos;
            U len=get<uint16_t>(content,i*2);
            if(len<65534)pos+=len;
        }
        require(pos==content.size(),"quick record length");
        offsets[n]=pos;number=id;
    }
};
}}
