/* Take one row per pack, or one reference per hand for selective predicates.
   Both aggregate shapes use the very same checked decoder as eu_seat(). */
typedef struct { double sum,err; } Sum;
typedef struct {
    sqlite3_int64 n,known,v,vn,p,pn;
    Sum net,bb;
    char first[20],last[20];
} Totals;
typedef struct { Totals *rows; unsigned limit; int failed; } Acc;
static void add_real(Sum* s,double x){
    volatile double s0=s->sum;
    volatile double y=s0+x;
    if(fabs(s0)>fabs(x))s->err+=(s0-y)+x;else s->err+=(x-y)+s0;
    s->sum=y;
}
static double number_at(const Byte* base,unsigned i){
    int64_t val=i64(base+1+8*i);
    if(base[0]=='I')return val==INT64_MIN?NAN:(double)val/100.0;
    double d;memcpy(&d,&val,8);return d;
}
static int valid_time(const char* time){
    for(int i=0;i<19;i++){
        char c=time[i];
        if(i==4 || i==7){if(c!='-')return 0;}
        else if(i==10){if(c!=' ')return 0;}
        else if(i==13 || i==16){if(c!=':')return 0;}
        else if(c<'0' || c>'9')return 0;
    }
    return 1;
}
static int accumulate(Totals* rows,unsigned limit,const Frame* f,unsigned a,unsigned b,
                      int profiles,int mask,int sd,double low,double high){
    const Byte* const *v=f->col;
    if(b>f->nh || b<=a)return 0;
    for(unsigned j=a;j<b;j++){
        unsigned lo=u32(v[8]+j*4),hi=u32(v[8]+j*4+4);
        const char* ts=(const char*)v[0]+j*19;
        double bb=number_at(v[1],j);
        if(!isfinite(bb) || bb<=0 || (profiles && !valid_time(ts)))return 0;
        double bbc=round(bb*100.0);
        for(unsigned i=lo;i<hi;i++){
            unsigned flags=(unsigned)v[11][i*2]+((unsigned)v[11][i*2+1]<<8);
            unsigned pos=flags&15;
            if(pos>8)return 0;
            unsigned k=profiles?u32(v[9]+4*i):pos;
            if(k>=limit)return 0;
            if(!profiles){
                if(!(mask&(1<<pos)) || (sd>=0 && (int)((flags>>4)&1)!=sd))continue;
                if(low>=0 || high>=0){
                    double stack=number_at(v[15],i);
                    if(isnan(stack) || bbc<=0)continue;
                    double depth=round(stack*100.0)/bbc;
                    if((low>=0 && depth<low)||(high>=0 && depth>high))continue;
                }
            }
            Totals* r=rows+k;
            if(profiles){
                if(!r->n || memcmp(ts,r->first,19)<0)memcpy(r->first,ts,19);
                if(!r->n || memcmp(ts,r->last,19)>0)memcpy(r->last,ts,19);
            }
            r->n++;
            unsigned vp=(flags>>5)&3,pr=(flags>>7)&3;
            if(vp<2){r->vn++;r->v+=vp;}
            if(pr<2){r->pn++;r->p+=pr;}
            double money=number_at(v[13],i);
            if(!isnan(money)){
                r->known++;add_real(&r->bb,money/bb);
                if(!profiles)add_real(&r->net,money);
            }
        }
    }
    return 1;
}
static void aggregate_step(sqlite3_context* ctx,int argc,sqlite3_value** argv){
    const int profiles=argc==2;
    Acc* acc=(Acc*)sqlite3_aggregate_context(ctx,sizeof(Acc));
    if(!acc){sqlite3_result_error_nomem(ctx);return;}
    if(acc->failed)return;
    if(!acc->rows){
        int n=profiles?sqlite3_value_int(argv[1]):9;
        if(n<1 || n>524288){acc->failed=1;bad(ctx);return;}
        acc->limit=(unsigned)n;
        acc->rows=(Totals*)calloc((size_t)n,sizeof(Totals));
        if(!acc->rows){acc->failed=1;sqlite3_result_error_nomem(ctx);return;}
    }
    Frame temp={0},*f=NULL;
    unsigned first=0,end=0;
    if(sqlite3_value_type(argv[0])==SQLITE_BLOB){
        const Byte* data=(const Byte*)sqlite3_value_blob(argv[0]);
        int n=sqlite3_value_bytes(argv[0]);
        if(data && n>0 && unpack(&temp,data,n)){f=&temp;end=f->nh;}
    }else{
        sqlite3_int64 ref=sqlite3_value_int64(argv[0]);
        if(ref>=512)f=block(ctx,ref>>9);
        first=(unsigned)ref&511;end=first+1;
    }
    int mask=profiles?0:sqlite3_value_int(argv[1]),sd=profiles?-1:sqlite3_value_int(argv[2]);
    double low=profiles?-1:sqlite3_value_double(argv[3]),high=profiles?-1:sqlite3_value_double(argv[4]);
    int ok=f && accumulate(acc->rows,acc->limit,f,first,end,profiles,mask,sd,low,high);
    free(temp.allocated);
    if(!ok){acc->failed=1;bad(ctx);}
}
static void aggregate_end(sqlite3_context* ctx){
    Acc* acc=(Acc*)sqlite3_aggregate_context(ctx,0);
    if(!acc){sqlite3_result_text(ctx,"[]",-1,SQLITE_STATIC);return;}
    if(acc->failed){free(acc->rows);acc->rows=NULL;return;}
    sqlite3_str* s=sqlite3_str_new(sqlite3_context_db_handle(ctx));
    sqlite3_str_appendall(s,"[");
    int emitted=0;
    for(unsigned i=0;i<acc->limit;i++){
        Totals* r=acc->rows+i;
        if(!r->n)continue;
        if(emitted++)sqlite3_str_appendall(s,",");
        sqlite3_str_appendf(s,"[%u,%lld,%lld,%lld,%lld,%lld,%lld,",i,r->n,r->v,r->vn,r->p,r->pn,r->known);
        if(r->known)sqlite3_str_appendf(s,"%!.17g,%!.17g,",r->bb.sum+r->bb.err,r->net.sum+r->net.err);
        else sqlite3_str_appendall(s,"null,null,");
        sqlite3_str_appendf(s,"\"%s\",\"%s\"]",r->first,r->last);
    }
    free(acc->rows);acc->rows=NULL;
    sqlite3_str_appendall(s,"]");
    char* data=sqlite3_str_finish(s);
    if(!data){sqlite3_result_error_nomem(ctx);return;}
    sqlite3_result_text(ctx,data,-1,sqlite3_free);
}

/* Project one hand instead of materializing a seat table, then grouping it
   back into hands. This ephemeral value is consumed on the same CPU. */
static void hand_summary(sqlite3_context *ctx,int argc,sqlite3_value** v){
    (void)argc;
    sqlite3_int64 ref=sqlite3_value_int64(v[0]);
    Frame* f=ref>=512?block(ctx,ref>>9):NULL;
    unsigned j=(unsigned)ref&511;
    if(!f || j>=f->nh){bad(ctx);return;}
    const Byte* const *a=f->col;
    int mask=sqlite3_value_int(v[1]),sd=sqlite3_value_int(v[2]),mode=sqlite3_value_int(v[5]);
    if(mode && !ensure_ev(ctx,f)){bad(ctx);return;}
    double low=sqlite3_value_double(v[3]),high=sqlite3_value_double(v[4]);
    unsigned lo=u32(a[8]+j*4),hi=u32(a[8]+j*4+4);
    if(!mode && mask==511 && sd<0 && low<0 && high<0){
        sqlite3_result_int(ctx,hi-lo);return;
    }
    double bb=number_at(a[1],j),bbc=round(bb*100.0);
    if(!isfinite(bb) || bb<=0){bad(ctx);return;}
    Sum sums[6]={{0}};
    Byte result[53]={0};
    for(unsigned i=lo;i<hi;i++){
        unsigned flags=(unsigned)a[11][i*2]+((unsigned)a[11][i*2+1]<<8);
        int pos=flags&15,shown=(flags>>4)&1;
        if(pos>8){bad(ctx);return;}
        if(!(mask&(1<<pos)) || (sd>=0 && shown!=sd))continue;
        if(low>=0 || high>=0){
            double stack=number_at(a[15],i);
            if(isnan(stack) || bbc<=0)continue;
            double depth=round(stack*100.0)/bbc;
            if((low>=0 && depth<low)||(high>=0 && depth>high))continue;
        }
        result[0]++;
        if(!mode)continue;
        double net=number_at(a[13],i),ev=number_at(a[14],i);
        if(!isnan(net)){
            double delta=mode==2?net:net/bb;
            result[1]++;result[shown?2:3]++;
            add_real(sums,delta);add_real(sums+1,net/bb);add_real(sums+(shown?2:3),delta);
        }
        if(!isnan(ev) && !isnan(net)){
            result[4]++;add_real(sums+4,mode==2?ev:ev/bb);
            add_real(sums+5,mode==2?net:net/bb);
        }
    }
    if(!mode){sqlite3_result_int(ctx,result[0]);return;}
    if(!result[0]){sqlite3_result_null(ctx);return;}
    for(int k=0;k<6;k++){
        double value=sums[k].sum+sums[k].err;
        memcpy(result+5+8*k,&value,8);
    }
    sqlite3_result_blob(ctx,result,53,SQLITE_TRANSIENT);
}
