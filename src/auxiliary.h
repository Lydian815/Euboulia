/* Per-connection diagnostic counters and an exact chronological tie breaker.
   Emits 32-byte literal site IDs in rowid order. No data is written by SQL. */
static void eu_page_stats(sqlite3_context* ctx,int argc,sqlite3_value** v){
    (void)argc;(void)v;
    sqlite3* db=sqlite3_context_db_handle(ctx);int out[5],high=0;
    const int items[]={SQLITE_DBSTATUS_CACHE_HIT,SQLITE_DBSTATUS_CACHE_MISS,SQLITE_DBSTATUS_CACHE_WRITE,
                       SQLITE_DBSTATUS_CACHE_SPILL,SQLITE_DBSTATUS_CACHE_USED};
    for(int i=0;i<5;i++)if(sqlite3_db_status(db,items[i],&out[i],&high,0)!=SQLITE_OK)return;
    sqlite3_result_blob(ctx,out,sizeof(out),SQLITE_TRANSIENT);
}
typedef struct {sqlite3_str *str;int bad;} SiteKeys;
static void eu_key_step(sqlite3_context* c,int argc,sqlite3_value** v){
    (void)argc;
    SiteKeys* s=(SiteKeys*)sqlite3_aggregate_context(c,sizeof(SiteKeys));
    if(!s){sqlite3_result_error_nomem(c);return;}
    if(s->bad)return;
    if(!s->str)s->str=sqlite3_str_new(sqlite3_context_db_handle(c));
    if(!s->str){s->bad=1;return;}
    char field[36]={0};
    sqlite3_int64 hid=sqlite3_value_int64(v[0]);
    if(hid<=0 || hid>UINT32_MAX){s->bad=1;return;}
    uint32_t u=(uint32_t)hid;memcpy(field,&u,4);
    if(sqlite3_value_type(v[1])==SQLITE_INTEGER){
        sqlite3_int64 key=sqlite3_value_int64(v[1]);
        const Byte* prefix=sqlite3_value_text(v[2]);
        int bytes=sqlite3_value_bytes(v[2]),digits=sqlite3_value_int(v[3]);
        if(!prefix || bytes>31 || digits<1 || digits>18 || bytes+digits>31 || key<0 || memchr(prefix,0,bytes)){
            s->bad=1;return;
        }
        memcpy(field+4,prefix,bytes);
        for(int j=bytes+digits-1;j>=bytes;j--){field[4+j]=(char)('0'+key%10);key/=10;}
        if(key){s->bad=1;return;}
    }else{
        const Byte* p=sqlite3_value_text(v[1]);int n=sqlite3_value_bytes(v[1]);
        if(!p || n<1 || n>31 || memchr(p,0,n)){s->bad=1;return;}
        memcpy(field+4,p,n);
    }
    sqlite3_str_append(s->str,field,36);
}
static void eu_key_end(sqlite3_context* ctx){
    SiteKeys* s=(SiteKeys*)sqlite3_aggregate_context(ctx,0);
    if(!s){sqlite3_result_zeroblob(ctx,0);return;}
    int n=s->str?sqlite3_str_length(s->str):0;
    char *p=s->str?sqlite3_str_finish(s->str):NULL;s->str=NULL;
    if(s->bad||!p||n<=0||n%36){sqlite3_free(p);sqlite3_result_error(ctx,"unsupported hand number",-1);return;}
    sqlite3_result_blob(ctx,p,n,sqlite3_free);
}
static int register_aux(sqlite3 *db){
    int rc=sqlite3_create_function_v2(db,"eu_keyset",4,SQLITE_UTF8|SQLITE_DIRECTONLY,NULL,NULL,eu_key_step,eu_key_end,NULL);
    if(rc!=SQLITE_OK)return rc;
    return sqlite3_create_function_v2(db,"eu_pager",0,SQLITE_UTF8|SQLITE_DIRECTONLY,NULL,eu_page_stats,NULL,NULL,NULL);
}
