/* CPU-neutral optional EUF1 reader. The reference reader is frames.py. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <sqlite3ext.h>
#include <zstd.h>
SQLITE_EXTENSION_INIT1
typedef unsigned char Byte;
typedef struct {
    sqlite3_int64 id;
    Byte *allocated;
    const Byte *col[17];
    uint32_t nh;
    int has_ev;
    uint64_t tick;
} Frame;
typedef struct { int refs; Frame slots[4]; uint64_t tick; } Cache;
static const char *positions[]={"UTG","UTG+1","UTG+2","LJ","HJ","CO","BTN","SB","BB"};
static uint32_t u32(const Byte *p){
    return (uint32_t)p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);
}
static int64_t i64(const Byte *p){
    uint64_t u=(uint64_t)u32(p) | ((uint64_t)u32(p+4)<<32);
    int64_t v; memcpy(&v,&u,sizeof(v)); return v;
}
#include "input_rows.h"
#include "stage.h"
static int offsets(const Byte *p,size_t len,unsigned count,int seats){
    unsigned prev=0;
    size_t head=((size_t)count+1)*4;
    if(len<head || u32(p)!=0)return 0;
    for(unsigned i=1;i<=count;i++){
        unsigned x=u32(p+4*i);
        if(x<prev || (seats && (x-prev<2 || x-prev>9)))return 0;
        prev=x;
    }
    return seats?head==len:prev==len-head;
}
static int unpack(Frame *f,const Byte *src,int n){
    unsigned long long size=ZSTD_getFrameContentSize(src,(size_t)n);
    if(size<80 || size>16777216 || ZSTD_findFrameCompressedSize(src,n)!=(size_t)n)return 0;
    Byte *mem=(Byte*)malloc((size_t)size);
    if(!mem)return 0;
    f->allocated=mem;
    if(ZSTD_decompress(mem,(size_t)size,src,n)!=size || memcmp(mem,"EUF1",4))return 0;
    uint32_t h=f->nh=u32(mem+4),s=u32(mem+8);
    if(!h || h>512 || s<2*h || s>9*h || !offsets(mem+12,(size_t)size-12,16,0))return 0;
    for(int i=0;i<17;i++)f->col[i]=mem+80+u32(mem+12+4*i);
    const Byte **a=f->col;
    for(int i=0;i<16;i++){
        size_t len=(size_t)(a[i+1]-a[i]);
        switch(i){
        case 0:if(len!=19*h)return 0;break;
        case 2:case 3:if(!offsets(a[i],len,h,0))return 0;break;
        case 7:if(len!=h)return 0;break;
        case 8:if(!offsets(a[i],len,h,1) || u32(a[i]+h*4)!=s)return 0;break;
        case 9:if(len!=4*s)return 0;break;
        case 10:if(len!=8*s)return 0;break;
        case 11:if(len!=2*s)return 0;break;
        case 12:if(len!=5*s)return 0;break;
        default:if(len!=1+8*(i>8?s:h) || (a[i][0]!='I' && a[i][0]!='F'))return 0;break;
        }
    }
    return 1;
}
static Frame *block(sqlite3_context *ctx,sqlite3_int64 key){
    Cache *c=(Cache*)sqlite3_user_data(ctx);
    if(key<1)return NULL;
    Frame *f=c->slots;
    for(int i=0;i<4;i++){
        Frame *b=c->slots+i;
        if(b->id==key){b->tick=++c->tick;return b;}
        if(b->tick<f->tick)f=b;
    }
    sqlite3 *db=sqlite3_context_db_handle(ctx);
    sqlite3_stmt *st=NULL;
    int rc=sqlite3_prepare_v2(db,"SELECT fact FROM main.packs WHERE id=?1",-1,&st,NULL);
    if(rc!=SQLITE_OK)return NULL;
    sqlite3_bind_int64(st,1,key);
    Frame fresh={0};
    int ok=0;
    if(sqlite3_step(st)==SQLITE_ROW && sqlite3_column_type(st,0)==SQLITE_BLOB){
        const Byte *p=(const Byte*)sqlite3_column_blob(st,0);
        int n=sqlite3_column_bytes(st,0);
        if(p && n>0)ok=unpack(&fresh,p,n);
    }
    sqlite3_finalize(st);
    if(!ok){free(fresh.allocated);return NULL;}
    free(f->allocated);
    *f=fresh;f->tick=++c->tick;f->id=key;
    return f;
}
static void amount(sqlite3_context *ctx,const Byte *base,unsigned idx){
    int64_t n=i64(base+1+8*idx);
    if(base[0]=='I'){
        if(n==INT64_MIN)sqlite3_result_null(ctx);
        else sqlite3_result_double(ctx,(double)n/100.0);
    }else{
        double d;memcpy(&d,&n,8);
        if(isnan(d))sqlite3_result_null(ctx);else sqlite3_result_double(ctx,d);
    }
}
static void bad(sqlite3_context *ctx){
    sqlite3_result_error(ctx,"Euboulia: invalid or missing compressed record",-1);
}
static double number_at(const Byte*,unsigned);
/* Load adjusted net lazily, only for EV/overview requests. The underlying
   bytes are a private, validated, decompressed frame, never the DB file. */
static int ensure_ev(sqlite3_context *ctx, Frame *f){
    if(f->has_ev)return 1;
    sqlite3 *db=sqlite3_context_db_handle(ctx);
    sqlite3_stmt *st=NULL;
    int rc=sqlite3_prepare_v2(db,"SELECT eu_evpack(?1)",-1,&st,NULL);
    if(rc!=SQLITE_OK)return 0;
    sqlite3_bind_int64(st,1,f->id);
    if(sqlite3_step(st)!=SQLITE_ROW || sqlite3_column_type(st,0)!=SQLITE_BLOB){
        sqlite3_finalize(st);return 0;
    }
    int n=sqlite3_column_bytes(st,0);
    const Byte *p=(const Byte*)sqlite3_column_blob(st,0);
    const Byte **a=f->col;
    unsigned seats=u32(a[8]+4*f->nh);
    if(n<0 || n%10 || (unsigned)n>seats*10 || (n && !p)){sqlite3_finalize(st);return 0;}
    for(int j=0;j<n;j+=10){
        if(((unsigned)p[j]+((unsigned)p[j+1]<<8))>=seats){sqlite3_finalize(st);return 0;}
    }
    Byte *out=(Byte*)a[14];
    for(unsigned i=0;i<seats;i++){
        double v=number_at(a[14],i);
        if(isnan(v))v=number_at(a[13],i);
        memcpy(out+1+8*i,&v,8);
    }
    out[0]='F';
    for(int j=0;j<n;j+=10){
        unsigned i=(unsigned)p[j]+((unsigned)p[j+1]<<8);
        memcpy(out+1+8*i,p+j+2,8);
    }
    sqlite3_finalize(st);
    f->has_ev=1;
    return 1;
}
static void field(sqlite3_context *ctx,int argc,sqlite3_value **argv){
    sqlite3_int64 ref=sqlite3_value_int64(argv[0]);
    if(ref<512){bad(ctx);return;}
    Frame *f=block(ctx,ref>>9);
    unsigned at=(unsigned)ref&511;
    if(!f || at>=f->nh){bad(ctx);return;}
    const Byte **v=f->col;
    int col=sqlite3_value_int(argv[argc-1]);
    if(argc==2){
        switch(col){
        case 0:sqlite3_result_text(ctx,(const char*)v[0]+at*19,19,SQLITE_TRANSIENT);break;
        case 1:case 4:case 5:case 6:amount(ctx,v[col],at);break;
        case 2:case 3:{
            const Byte *data=v[col]+4*(f->nh+1);
            unsigned lo=u32(v[col]+4*at),hi=u32(v[col]+4*at+4);
            sqlite3_result_text(ctx,(const char*)data+lo,(int)(hi-lo),SQLITE_TRANSIENT);break;
        }
        case 7:sqlite3_result_int(ctx,v[7][at]);break;
        case 8:sqlite3_result_int(ctx,(int)(u32(v[8]+4*at+4)-u32(v[8]+4*at)));break;
        default:bad(ctx);
        }
        return;
    }
    unsigned lo=u32(v[8]+4*at),hi=u32(v[8]+4*at+4),ord=(unsigned)sqlite3_value_int(argv[1]);
    if(ord>=hi-lo){bad(ctx);return;}
    unsigned i=lo+ord;
    unsigned bits=v[11][i*2]+((unsigned)v[11][i*2+1]<<8);
    switch(col){
    case 0:sqlite3_result_int64(ctx,u32(v[9]+4*i));break;
    case 1:sqlite3_result_int64(ctx,i64(v[10]+8*i));break;
    case 2:
        if((bits&15)>8){bad(ctx);break;}
        sqlite3_result_text(ctx,positions[bits&15],-1,SQLITE_STATIC);break;
    case 3:
        if(!v[12][5*i])sqlite3_result_null(ctx);
        else sqlite3_result_text(ctx,(const char*)v[12]+5*i,5,SQLITE_TRANSIENT);
        break;
    case 4:amount(ctx,v[13],i);break;
    case 5:sqlite3_result_int(ctx,(bits>>4)&1);break;
    case 6:if(!ensure_ev(ctx,f)){bad(ctx);return;}amount(ctx,v[14],i);break;
    case 7:case 8:{
        unsigned value=(bits>>(col==7?5:7))&3;
        if(value>1)sqlite3_result_null(ctx);else sqlite3_result_int(ctx,value);
        break;
    }
    case 9:amount(ctx,v[15],i);break;
    default:bad(ctx);
    }
}
#include "auxiliary.h"
#include "aggregate.h"
#include "scan.h"
static void reset(Cache *c){
    for(int i=0;i<4;i++)free(c->slots[i].allocated);
    memset(c->slots,0,sizeof(c->slots));c->tick=0;
}
static void invalidate(sqlite3_context *ctx,int argc,sqlite3_value **argv){
    (void)argc;(void)argv;reset((Cache*)sqlite3_user_data(ctx));sqlite3_result_null(ctx);
}
static void release(void *arg){
    Cache *c=(Cache*)arg;
    if(--c->refs==0){reset(c);free(c);}
}
#ifdef _WIN32
__declspec(dllexport)
#endif
int sqlite3_euframe_init(sqlite3 *db,char **err,const sqlite3_api_routines *api){
    SQLITE_EXTENSION_INIT2(api);
    (void)err;
    if(sqlite3_libversion_number()<3031000)return SQLITE_ERROR;
    int ax=register_aux(db);if(ax!=SQLITE_OK)return ax;
    int sr=register_stage(db);if(sr!=SQLITE_OK)return sr;
    int vr=sqlite3_create_module_v2(db,"eu_input",&input_module,NULL,NULL);
    if(vr!=SQLITE_OK)return vr;
    vr=sqlite3_create_function_v2(db,"eu_layouts",1,SQLITE_UTF8|SQLITE_DIRECTONLY,NULL,layouts,NULL,NULL,NULL);
    if(vr!=SQLITE_OK)return vr;
    vr=sqlite3_create_function_v2(db,"eu_filter_ids",13,SQLITE_UTF8|SQLITE_DIRECTONLY,NULL,filter_ids,NULL,NULL,NULL);
    if(vr!=SQLITE_OK)return vr;
    Cache *c=(Cache*)calloc(1,sizeof(Cache));
    if(!c)return SQLITE_NOMEM;
    c->refs=1;
    int rc=sqlite3_create_function_v2(db,"eu_hand",2,SQLITE_UTF8,c,field,NULL,NULL,release);
    if(rc!=SQLITE_OK)return rc;
    c->refs++;
    rc=sqlite3_create_function_v2(db,"eu_seat",3,SQLITE_UTF8,c,field,NULL,NULL,release);
    if(rc!=SQLITE_OK)return rc;
    c->refs++;
    rc=sqlite3_create_function_v2(db,"eu_reset",0,SQLITE_UTF8|SQLITE_DIRECTONLY,c,invalidate,NULL,NULL,release);
    if(rc!=SQLITE_OK)return rc;
    c->refs++;
    rc=sqlite3_create_function_v2(db,"eu_positions",5,SQLITE_UTF8|SQLITE_DIRECTONLY,c,NULL,aggregate_step,aggregate_end,release);
    if(rc!=SQLITE_OK)return rc;
    c->refs++;
    rc=sqlite3_create_function_v2(db,"eu_players",2,SQLITE_UTF8|SQLITE_DIRECTONLY,c,NULL,aggregate_step,aggregate_end,release);
    if(rc!=SQLITE_OK)return rc;
    c->refs++;
    return sqlite3_create_function_v2(db,"eu_summary",6,SQLITE_UTF8|SQLITE_DIRECTONLY,c,hand_summary,NULL,NULL,release);
}
