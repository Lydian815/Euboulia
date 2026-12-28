/* Optional proof for deferring by_body during an ordered bulk append.
   Never decides which row to keep. The room/site UNIQUE stays live. Any
   unresolved candidate forces a full SQLite index BEFORE processing its page.
   All calls happen under the writer's original transaction on one connection. */
typedef struct { uint64_t *slots; size_t size,used; } Stage;
static void stage_drop(Stage* g) {
    free(g->slots);g->slots=NULL;g->size=0;g->used=0;
}
static void stage_destroy(void *p){stage_drop((Stage*)p);free(p);}
static uint64_t stage_tag(const Byte* digest,sqlite3_int64 probe){
    uint64_t tag=(uint64_t)i64(digest) ^ ((uint64_t)probe * UINT64_C(0xd6e8feb86659fd93));
    tag^=tag>>31;
    return tag?tag:UINT64_MAX;
}
/* 1 = first occurrence, 0 = candidate, -1 = too crowded. */
static int stage_add(Stage *g,uint64_t v){
    if(!g->slots || g->used*10>=g->size*8)return -1;
    size_t at=(size_t)(v%g->size);
    for(int i=0;i<1024;i++){
        if(!g->slots[at]){g->slots[at]=v;g->used++;return 1;}
        if(g->slots[at]==v)return 0;
        if(++at==g->size)at=0;
    }
    return -1;
}
static int stage_init(sqlite3* db,Stage* g,sqlite3_value* source,sqlite3_int64 slots){
    stage_drop(g);
    if(slots<4096||slots>268435456||sqlite3_value_type(source)!=SQLITE_TEXT)return 0;
    g->slots=(uint64_t*)calloc((size_t)slots,sizeof(uint64_t));if(!g->slots)return 0;
    g->size=(size_t)slots;
    sqlite3_stmt *s=NULL;
    int rc=sqlite3_prepare_v2(db,"SELECT digest,probe FROM main.deals INDEXED BY by_body WHERE origin=?",-1,&s,NULL);
    if(rc==SQLITE_OK)rc=sqlite3_bind_value(s,1,source);
    if(rc==SQLITE_OK){
        while((rc=sqlite3_step(s))==SQLITE_ROW){
            const Byte* d=sqlite3_column_blob(s,0);
            if(!d||sqlite3_column_bytes(s,0)!=32||sqlite3_column_type(s,1)!=SQLITE_INTEGER||
               stage_add(g,stage_tag(d,sqlite3_column_int64(s,1)))<0)break;
        }
    }
    sqlite3_finalize(s);
    if(rc!=SQLITE_DONE){stage_drop(g);return 0;}
    return 1;
}
static int stage_check(sqlite3 *db,Stage *g,sqlite3_value* blob,sqlite3_int64 room,sqlite3_value* custom){
    if(!g->slots||room<=0||sqlite3_value_type(blob)!=SQLITE_BLOB)return 0;
    int bytes=sqlite3_value_bytes(blob);const Byte *p=sqlite3_value_blob(blob);
    int special=sqlite3_value_type(custom)!=SQLITE_NULL;
    if(!p||bytes<=0||bytes>512*48||bytes%48||(special&&bytes!=48))return 0;
    sqlite3_stmt* site=NULL;
    int passed=1;
    for(int at=0;at<bytes;at+=48){
        const Byte* d=p+at+16;
        sqlite3_int64 probe=0;
        for(int j=0;j<6;j++)probe=(probe<<8)+d[j];
        probe=special?sqlite3_value_int64(custom):probe-((sqlite3_int64)1<<47);
        int fresh=stage_add(g,stage_tag(d,probe));
        if(fresh==1)continue;
        if(fresh<0){passed=0;break;}
        /* Do not dismiss a matching tag on its own. A pre-existing identical
           site key, or a preceding attempt in this proven page, means SQLite
           already must refuse this key regardless of its body. */
        sqlite3_int64 key=i64(p+at);
        int prior=0;
        for(int j=0;j<at;j+=48)if(i64(p+j)==key){prior=1;break;}
        if(prior)continue;
        if(!site && sqlite3_prepare_v2(db,"SELECT 1 FROM main.deals WHERE room=? AND site_key=?",-1,&site,NULL)!=SQLITE_OK){passed=0;break;}
        if(sqlite3_bind_int64(site,1,room)!=SQLITE_OK||sqlite3_bind_int64(site,2,key)!=SQLITE_OK||
           sqlite3_step(site)!=SQLITE_ROW){passed=0;break;}
        sqlite3_reset(site);
    }
    sqlite3_finalize(site);
    return passed;
}
static void stage_call(sqlite3_context* ctx,int argc,sqlite3_value** v){
    (void)argc;
    sqlite3* db=sqlite3_context_db_handle(ctx);
    Stage *g=(Stage*)sqlite3_user_data(ctx);
    int op=sqlite3_value_int(v[0]),ok=0;
    if(op==0){stage_drop(g);ok=1;}
    else if(!sqlite3_get_autocommit(db)){
        if(op==1)ok=stage_init(db,g,v[1],sqlite3_value_int64(v[2]));
        if(op==2)ok=stage_check(db,g,v[1],sqlite3_value_int64(v[2]),v[3]);
    }
    sqlite3_result_int(ctx,ok);
}
static int register_stage(sqlite3 *db){
    Stage *s=(Stage*)calloc(1,sizeof(Stage));
    if(!s)return SQLITE_NOMEM;
    return sqlite3_create_function_v2(db,"eu_stage",4,SQLITE_UTF8|SQLITE_DIRECTONLY,s,stage_call,NULL,NULL,stage_destroy);
}
