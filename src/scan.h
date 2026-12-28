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
