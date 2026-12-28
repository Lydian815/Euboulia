/* Optional block-level admission for selective role-based MDA lines.
   Only facts known before the anchor can reject a candidate. */
static void layouts(sqlite3_context* ctx,int argc,sqlite3_value** vals){
    (void)argc;
    const Byte* rows=sqlite3_value_blob(vals[0]);
    int bytes=sqlite3_value_bytes(vals[0]);
    if(!rows || bytes<48 || bytes>48*512 || bytes%48){bad(ctx);return;}
    Byte data[512*8];
    int n=bytes/48;
    for(int i=0;i<n;i++)memcpy(data+8*i,rows+48*i+8,8);
    sqlite3_result_blob(ctx,data,n*8,SQLITE_TRANSIENT);
}
static void filter_ids(sqlite3_context* ctx,int argc,sqlite3_value** vals){
    (void)argc;
    const Byte* marks=(const Byte*)sqlite3_value_blob(vals[0]);
    int size=sqlite3_value_bytes(vals[0]);
    sqlite3_int64 base=sqlite3_value_int64(vals[1]);
    int explicit_ids=sqlite3_value_type(vals[2])!=SQLITE_NULL;
    const Byte* ids=explicit_ids?(const Byte*)sqlite3_value_blob(vals[2]):NULL;
    if(!marks || size<=0 || size>4096 || size%8 || base<1 || (!explicit_ids && base>INT64_MAX-size/8+1)
       || (explicit_ids && (!ids || sqlite3_value_bytes(vals[2])!=size))){bad(ctx);return;}
    unsigned opens=sqlite3_value_int(vals[3]),calls=sqlite3_value_int(vals[4]);
    unsigned street=sqlite3_value_int(vals[5]),mask=sqlite3_value_int(vals[6]),prefix=sqlite3_value_int(vals[7]);
    unsigned low=sqlite3_value_int(vals[8]),high=sqlite3_value_int(vals[9]);
    unsigned shift=sqlite3_value_int(vals[10]),min=sqlite3_value_int(vals[11]),max=sqlite3_value_int(vals[12]);
    if(shift!=47 && shift!=55){bad(ctx);return;}
    sqlite3_str* json=NULL;
    for(int off=0;off<size;off+=8){
        uint64_t mark=(uint64_t)i64(marks+off);
        unsigned layout=(unsigned)mark&32767u;
        unsigned pair=layout%81;
        if(!pair || pair>72 || layout/81%4<street)continue;
        unsigned code=(unsigned)(mark>>15)&mask;
        if(code && code!=prefix)continue;
        unsigned open=(pair-1)/8,call=(pair-1)%8;
        if(call>=open)call++;
        if(!(opens&(1u<<open)) || !(calls&(1u<<call)))continue;
        unsigned stake=(unsigned)(mark>>shift)&255;
        if(stake && (stake<min || stake>max))continue;
        unsigned bet=(unsigned)(mark>>33)&16383;
        if(bet && (bet<low || bet>high))continue;
        sqlite3_int64 id=ids?i64(ids+off):base+off/8;
        if(!json){json=sqlite3_str_new(sqlite3_context_db_handle(ctx));sqlite3_str_appendall(json,"[");}
        else sqlite3_str_appendall(json,",");
        sqlite3_str_appendf(json,"%lld",id);
    }
    if(!json){sqlite3_result_text(ctx,"[]",2,SQLITE_STATIC);return;}
    sqlite3_str_appendall(json,"]");
    char* result=sqlite3_str_finish(json);
    if(result)sqlite3_result_text(ctx,result,-1,sqlite3_free);else sqlite3_result_error_nomem(ctx);
}
