#pragma once
// Included inside namespace view. See app/line_sizes.py for the wire format.
struct StreetWager {
    int64_t pot;
    U total;
    bool present;
};

struct Step {
    enum Metric : U { PotPct, RaiseX, RaiseBB, Spr, SizeDelta, Metrics };
    static constexpr size_t intervalBytes=2*sizeof(double);
    U street,role,verb,allIn,first,count[Metrics];

    void validateSizes(const char* data,U intervals,U& next)const{
        require(first==next && allIn<=2 && (!allIn || verb>=6),"line size flags");
        require((verb>=7 || (!count[PotPct] && !count[SizeDelta])) &&
                (verb==8 || (!count[RaiseX] && !count[RaiseBB])),"line size action");
        for(U field=0;field<Metrics;++field){
            require(count[field]<=intervals-next,"line interval count");
            for(U i=0;i<count[field];++i,++next){
                auto p=data+intervalBytes*next;
                double lo=read<double>(p),hi=read<double>(p+sizeof(double));
                require(lo>=(field==SizeDelta?-double(UINT32_MAX):0.) &&
                        lo<=hi && hi<=double(UINT32_MAX),"line size range");
            }
        }
    }

    // -1 delegates indeterminate values and large exact ratios to Python.
    int matchesSizes(const char* data,U tag,U amt,U total,U bb,int64_t pot,int64_t high,
                     U stack,int64_t committed,const StreetWager& old)const{
        if(allIn && allIn!=1u+U(bool(tag&64)))return 0;
        const char* p=data+intervalBytes*first;
        const auto inside=[&](Metric field,double value){
            const char* start=p;
            p+=intervalBytes*count[field];
            for(auto at=start;at!=p;at+=intervalBytes)
                if(read<double>(at)<=value && value<=read<double>(at+sizeof(double)))return true;
            return false;
        };
        U wager=verb==8?total:amt;
        if(count[PotPct]){
            if(pot<=0||!wager)return -1;
            if(!inside(PotPct,100.*wager/double(pot)))return 0;
        }
        if(count[RaiseX]){
            if(high<=0||!wager)return -1;
            if(!inside(RaiseX,double(wager)/double(high)))return 0;
        }
        if(count[RaiseBB]){
            if(!bb||!wager)return -1;
            if(!inside(RaiseBB,double(wager)/bb))return 0;
        }
        if(count[Spr]){
            int64_t rest=int64_t(stack)-committed-amt;
            if(stack==none || pot+amt<=0 || rest<0)return -1;
            if(!inside(Spr,double(rest)/double(pot+amt)))return 0;
        }
        if(count[SizeDelta]){
            if(!old.present)return 0;
            if(!wager || !old.total || pot<=0 || old.pot<=0 ||
               pot>UINT32_MAX || old.pot>UINT32_MAX)return -1;
            // Subtract exact products before conversion, even for close percentages.
            L a=L(wager)*L(old.pot),b=L(old.total)*L(pot),den=L(pot)*L(old.pot);
            L diff=a>=b?a-b:b-a;
            constexpr L exact=1ULL<<53;
            if(diff>exact/100 || den>exact)return -1;
            if(!inside(SizeDelta,(a>=b?100.:-100.)*double(diff)/double(den)))return 0;
        }
        return 1;
    }
};
static_assert(sizeof(Step)==10*sizeof(U),"manual line step");
