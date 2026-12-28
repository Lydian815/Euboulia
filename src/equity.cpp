// Euboulia. Exact hold'em runouts. Cards 13*suit+rank, deuce=0, ace=12.
#include <stdint.h>
#include <algorithm>
#include <cstring>
#include <cmath>
namespace {
using U=uint32_t;
struct Masks {
    U top[8192]{},five[8192]{},straight[8192]{};
    Masks(){
        for(U m=1;m<8192;m++){
            U t=0,x=m;
            for(int r=12;r>=0;r--) if(m&(1u<<r)){
                if(!top[m]) top[m]=1u<<r;
                if(++t==5){five[m]=x&~((1u<<r)-1);break;}
            }
            U runs=m&(m>>1)&(m>>2)&(m>>3)&(m>>4);
            straight[m]=runs?(top[runs]<<4):((m&4111)==4111?8:0);
        }
    }
} const lut;
struct Hand {
    U one=0,two=0,three=0,four=0,suit[4]{};
    inline void add(int c) {
        U b=1u<<(c%13);
        four|=three&b;three|=two&b;two|=one&b;one|=b;
        suit[c/13]|=b;
    }
    inline U value() const {
        U flush=lut.five[suit[0]]|lut.five[suit[1]]|lut.five[suit[2]]|lut.five[suit[3]];
        if(flush){
            U sf=lut.straight[suit[0]]|lut.straight[suit[1]]|lut.straight[suit[2]]|lut.straight[suit[3]];
            if(sf)return (8u<<26)|sf;
        }
        if(four)return (7u<<26)|(four<<13)|lut.top[one^four];
        if(three){
            U a=lut.top[three],rest=two^a;
            if(rest)return (6u<<26)|(a<<13)|lut.top[rest];
        }
        if(flush)return (5u<<26)|flush;
        if(lut.straight[one])return (4u<<26)|lut.straight[one];
        if(!two)return lut.five[one];
        U k=one^two,t=lut.top[k];
        if(three)return (3u<<26)|(three<<13)|t|lut.top[k^t];
        U a=lut.top[two],b=lut.top[two^a];
        if(b)return (2u<<26)|((a|b)<<13)|lut.top[one^a^b];
        U x=lut.top[k^t];
        return (1u<<26)|(a<<13)|t|x|lut.top[k^t^x];
    }
};
template<int N>
struct Trial{
    unsigned long long points[9]{};
    int n; int deck[52];int size=0;
    int hole[18]{};
    inline void showdown(const Hand& board) {
        U score[9],best=0;
        int count=0;
        const int m=N?N:n;
        for(int i=0;i<m;++i){
            Hand h=board;h.add(hole[2*i]);h.add(hole[2*i+1]);
            U v=score[i]=h.value();
            if(v>best){best=v;count=1;}
            else if(v==best)count++;
        }
        for(int i=0;i<m;i++)if(score[i]==best)points[i]+=2520/count;
    }
    template<int K>
    inline void run(int start,const Hand& board){
        for(int i=start;i<=size-K;i++){
            Hand h=board;h.add(deck[i]);
            if constexpr(K==1)showdown(h);
            else run<K-1>(i+1,h);
        }
    }
    int solve(int players,int board_n,const uint8_t *in,double* out,int dead=0){
        n=players;Hand board; bool used[52]{};
        for(int i=0;i<2*n+board_n+dead;i++){
            int c=in[i];
            if(c>=52||used[c])return 0;
            used[c]=true;
            if(i<2*n)hole[i]=c;else if(i<2*n+board_n)board.add(c);
        }
        for(int i=0;i<52;i++)if(!used[i])deck[size++]=i;
        switch(board_n){
          case 0:run<5>(0,board);break;
          case 3:run<2>(0,board);break;
          case 4:run<1>(0,board);break;
          case 5:showdown(board);break;
          default:return 0;
        }
        unsigned long long total=0;
        for(int i=0;i<n;i++)total+=points[i];
        if(!total)return 0;
        for(int i=0;i<n;i++)out[i]=double(points[i])/double(total);
        return int(total/2520);
    }
};
}
extern "C" __declspec(dllexport) int eu_equity(int n,int board_n,const uint8_t* in,double* out){
    if(!in||!out||n<2||n>9||board_n<0||board_n>5)return 0;
    if(n==2)return Trial<2>{}.solve(n,board_n,in,out);
    return Trial<0>{}.solve(n,board_n,in,out);
}
extern "C" __declspec(dllexport) int eu_dead(int n,int board_n,const uint8_t* in,double* out,int dead){
    if(!in||!out||n<2||n>9||board_n<0||board_n>5||dead<0||dead+2*n>18)return 0;
    if(n==2)return Trial<2>{}.solve(n,board_n,in,out,dead);
    return Trial<0>{}.solve(n,board_n,in,out,dead);
}
