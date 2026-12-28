/* Read-only, eponymous table over a bounded array of <site,mark,SHA-256>.
   Use a single INSERT ... SELECT statement without Python per-hand bindings. */
typedef struct { sqlite3_vtab_cursor base; sqlite3_value *owner; const Byte *buf; int pos,n; } InputCursor;
static int input_connect(sqlite3* db,void* aux,int argc,const char*const* argv,sqlite3_vtab** result,char** err){
    (void)aux;(void)argc;(void)argv;(void)err;
    int rc=sqlite3_declare_vtab(db,"CREATE TABLE x(site_key INTEGER,mark INTEGER,probe INTEGER,digest BLOB,data BLOB HIDDEN)");
    if(rc!=SQLITE_OK)return rc;
    rc=sqlite3_vtab_config(db,SQLITE_VTAB_DIRECTONLY);
    if(rc!=SQLITE_OK)return rc;
    *result=(sqlite3_vtab*)sqlite3_malloc(sizeof(sqlite3_vtab));
    if(!*result)return SQLITE_NOMEM;
    memset(*result,0,sizeof(sqlite3_vtab));return SQLITE_OK;
}
static int input_best(sqlite3_vtab* tab,sqlite3_index_info* plan){
    (void)tab;
    for(int i=0;i<plan->nConstraint;i++){
        const struct sqlite3_index_constraint *term=plan->aConstraint+i;
        if(term->iColumn==4 && term->usable && term->op==SQLITE_INDEX_CONSTRAINT_EQ){
            plan->aConstraintUsage[i].argvIndex=1;plan->aConstraintUsage[i].omit=1;
            plan->estimatedRows=512;plan->estimatedCost=512;return SQLITE_OK;
        }
    }
    return SQLITE_CONSTRAINT;
}
static int input_disconnect(sqlite3_vtab* v){sqlite3_free(v);return SQLITE_OK;}
static int input_open(sqlite3_vtab* v,sqlite3_vtab_cursor** dest){
    (void)v;
    InputCursor *c=(InputCursor*)sqlite3_malloc(sizeof(InputCursor));
    if(!c)return SQLITE_NOMEM;
    memset(c,0,sizeof(*c));*dest=&c->base;return SQLITE_OK;
}
static int input_close(sqlite3_vtab_cursor* cur){
    sqlite3_value_free(((InputCursor*)cur)->owner);sqlite3_free(cur);return SQLITE_OK;
}
static int input_filter(sqlite3_vtab_cursor* cur,int idx,const char* code,int argc,sqlite3_value** argv){
    (void)idx;(void)code;
    InputCursor *c=(InputCursor*)cur;
    sqlite3_value_free(c->owner);c->owner=NULL;c->buf=NULL;c->n=c->pos=0;
    if(argc!=1 || sqlite3_value_type(argv[0])!=SQLITE_BLOB)return SQLITE_MISMATCH;
    int len=sqlite3_value_bytes(argv[0]);
    if(len<=0 || len>512*48 || (len%48))return SQLITE_CORRUPT;
    c->owner=sqlite3_value_dup(argv[0]);
    if(!c->owner)return SQLITE_NOMEM;
    c->buf=(const Byte*)sqlite3_value_blob(c->owner);
    if(!c->buf)return SQLITE_NOMEM;
    c->n=len/48;return SQLITE_OK;
}
static int input_next(sqlite3_vtab_cursor* cur){((InputCursor*)cur)->pos++;return SQLITE_OK;}
static int input_eof(sqlite3_vtab_cursor* cur){InputCursor* c=(InputCursor*)cur;return c->pos>=c->n;}
static int input_rowid(sqlite3_vtab_cursor* cur,sqlite3_int64* v){*v=((InputCursor*)cur)->pos;return SQLITE_OK;}
static int input_column(sqlite3_vtab_cursor* cur,sqlite3_context* ctx,int i){
    InputCursor *c=(InputCursor*)cur;
    if(c->pos<0 || c->pos>=c->n)return SQLITE_CORRUPT;
    const Byte* row=c->buf+48*c->pos;
    if(i<2 && i>=0)sqlite3_result_int64(ctx,i64(row+8*i));
    else if(i==2){
        sqlite3_int64 v=0;
        for(int j=16;j<22;j++)v=(v<<8)+row[j];
        sqlite3_result_int64(ctx,v-((sqlite3_int64)1<<47));
    }else if(i==3)sqlite3_result_blob(ctx,row+16,32,SQLITE_TRANSIENT);
    else if(i==4)sqlite3_result_value(ctx,c->owner);
    else return SQLITE_RANGE;
    return SQLITE_OK;
}
static const sqlite3_module input_module={
    .iVersion=1,.xConnect=input_connect,.xBestIndex=input_best,.xDisconnect=input_disconnect,
    .xOpen=input_open,.xClose=input_close,.xFilter=input_filter,.xNext=input_next,
    .xEof=input_eof,.xColumn=input_column,.xRowid=input_rowid
};
