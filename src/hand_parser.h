#pragma once
// Shared GG text grammar. A failed match always returns to the original parser.
namespace ggparser {
using S=std::string;
using V=std::string_view;
using U=uint32_t;
using I=int64_t;
using L=uint64_t;
constexpr I miss=INT64_MIN;
constexpr size_t none=V::npos;
template<class T> void put(S& out,T v){out.append(reinterpret_cast<const char*>(&v),sizeof(T));}
void le(S& out,U x){put(out,x);}
void byte(S& out,int x){out.push_back(static_cast<char>(x));}
bool begins(V s,V p){return s.size()>=p.size() && s.substr(0,p.size())==p;}
bool remove(V& s,V p){if(!begins(s,p))return false;s.remove_prefix(p.size());return true;}
bool ends(V s,V p){return s.size()>=p.size() && s.substr(s.size()-p.size())==p;}
bool tail(V& s,V p){if(!ends(s,p))return false;s.remove_suffix(p.size());return true;}
V take(V& s,V sep){
    const size_t n=s.find(sep);
    if(n==none){V f=s;s={};return f;}
    V f=s.substr(0,n);s.remove_prefix(n+sep.size());return f;
}
V line(V& s){return take(s,"\n");}
bool space(char x){return x==' '||x=='\n'||x=='\t'||x=='\r';}
void trim(V& s){while(!s.empty() && space(s.front()))s.remove_prefix(1);while(!s.empty() && space(s.back()))s.remove_suffix(1);}
bool digit(char c){return c>='0'&&c<='9';}
int number(V x){
    if(x.empty() || x.size()>8)return -1;
    int k=0;
    for(char c:x){if(!digit(c))return -1;k=k*10+c-'0';}
    return k;
}
I cents(V s){
    I a=0;int frac=-1,count=0;
    if(s.empty()||s.size()>16)return -1;
    for(char c:s){
        if(c==',')continue;
        if(c=='.' && frac<0 && count>0){frac=0;continue;}
        if(!digit(c) || frac==2)return -1;
        a=10*a+c-'0';
        if(a>INT32_MAX)return -1;
        if(frac>=0)++frac;
        ++count;
    }
    if(!count)return -1;
    a*=frac<1?100:frac==1?10:1;
    return a<=INT32_MAX?a:-1;
}
bool timestamp(V t){
    if(t.size()!=19 || t[4]!='/' || t[7]!='/' || t[10]!=' ' || t[13]!=':' || t[16]!=':')return false;
    const int y=number(t.substr(0,4)),m=number(t.substr(5,2)),d=number(t.substr(8,2));
    const int hour=number(t.substr(11,2)),minute=number(t.substr(14,2)),sec=number(t.substr(17,2));
    static const int month[]={0,31,28,31,30,31,30,31,31,30,31,30,31};
    return y>0 && m>=1 && m<=12 && d>=1 && d<=month[m]+(m==2 && y%4==0 && (y%100!=0 || y%400==0))
           && hour>=0 && hour<=23 && minute>=0 && minute<=59 && sec>=0 && sec<=59;
}
bool card(char a,char b){return V("23456789TJQKA").find(a)!=none && V("cdhs").find(b)!=none;}
V two(V text){
    for(size_t i=0;i+6<text.size();i++)
        if(text[i]=='[' && text[i+3]==' ' && text[i+6]==']' && card(text[i+1],text[i+2]) && card(text[i+4],text[i+5]))
            return text.substr(i+1,5);
    return {};
}
S board(V l){
    S result;
    for(size_t i=0;i+1<l.size();++i)
        if(card(l[i],l[i+1])){if(result.size())result+=' ';result.append(l.substr(i,2));++i;}
    return result;
}
struct Seat {
    V name,cards;
    I stack=0,amt=0,total=0,win=0;
    int id=0,pos=0;
    bool fold=false,acted=false,vol=false,raise=false;
};
enum Act { SB,BB,ANTE,STRADDLE,FOLD,CHECK,CALL,BET,RAISE,RETURN };
struct Hand {
    V raw,body,prefix,table,date;
    S cards,events;
    L key=0,mark=0;
    I bb=0,pot=miss,rake=miss,fees=0,drop=0;
    int width=0,n=0,street=0,last=0;
    Seat s[9];
    bool balanced=false,showdown=false,has_dealt=false;
    int opener=-1,caller=-1,full=0,shift=0;
    I high=0,required=0,paid=0,betpot=0,contrib=0;
    U decisions=0;
    bool called=false,acted=false,straddled=false,pair=true,firstbet=false,uncertain=false;
    int seat(V name) const{
        for(int i=0;i<n;i++)if(s[i].name==name)return i;
        return -1;
    }
    int find(int id) const{for(int i=0;i<n;i++)if(s[i].id==id)return i;return -1;}
    bool header(V& text,int& button){
        V l=line(text);body=text;
        if(!remove(l,"Poker Hand #"))return false;
        const V id=take(l,": Hold'em No Limit ($");
        const size_t d=id.find_first_of("0123456789");
        if(d==none || d>8 || id.size()-d<6 || id.size()-d>18)return false;
        prefix=id.substr(0,d);width=int(id.size()-d);
        for(char c:prefix)if(space(c)||c==':'||static_cast<unsigned char>(c)>127)return false;
        for(char c:id.substr(d)){if(!digit(c))return false;key=key*10+c-'0';}
        V small=take(l,"/$");
        if(cents(small)<0 || (bb=cents(take(l,") - ")))<=0 || !timestamp(l))return false;
        date=l;required=bb;
        V t=line(text);
        if(!remove(t,"Table '"))return false;
        table=take(t,"' ");
        if(number(take(t,"-max Seat #"))<0 || !tail(t," is the button"))return false;
        button=number(t);
        return button>=1;
    }
    bool seats(V& text,int button){
        while(begins(text,"Seat ")){
            if(n>=9)return false;
            V l=line(text);
            l.remove_prefix(5);
            const int id=number(take(l,": "));
            V name=take(l," ($");
            if(id<1 || id>255 || find(id)>=0 || name.empty() || seat(name)>=0 ||
               name.find("*** SUMMARY ***")!=none || name.find("sitting out")!=none ||
               name.find(": ")!=none || name.find(" collected $")!=none || name.find(" ($")!=none ||
               name.find("showed [")!=none || name.find("Dealt to ")!=none ||
               begins(name,"***") || begins(name,"Seat ") || !tail(l," in chips)"))return false;
            I stack=cents(l);
            if(stack<0)return false;
            auto& p=s[n++];p.stack=stack;p.name=name;p.id=id;
        }
        if(n<2 || find(button)<0)return false;
        int seq[9];
        for(int i=0;i<n;i++){
            int j=i;
            const int k=s[i].id+(s[i].id<button?256:0);
            while(j>0){
                const int prev=s[seq[j-1]].id;
                if(k>=prev+(prev<button?256:0))break;
                seq[j]=seq[j-1];--j;
            }
            seq[j]=i;
        }
        for(int j=0;j<n;j++){
            int pos;
            if(j==0)pos=6;
            else if(j==1)pos=n==2?8:7;
            else if(j==2)pos=8;
            else if(n>=6 && j==3)pos=0;
            else if(n==8 && j==4)pos=1;
            else pos=6-n+j;
            s[seq[j]].pos=pos;
        }
        return true;
    }
    bool step(int i,Act a,I value,bool allin){
        Seat& p=s[i];
        const I delta=a==RAISE?value-p.total:a==RETURN?-value:value;
        if(value<0 || (delta<0 && a!=RETURN))return false;
        if(a!=ANTE)p.total+=delta;
        if(p.total<0 || p.total>UINT32_MAX)return false;
        p.amt+=delta;
        if(a==FOLD)p.fold=true;
        const bool decision=a>=FOLD && a<=RAISE;
        if(decision){
            last=std::max(last,street);
            if(street && shift<18){
                static const U codes[]={1,2,5,3,4};
                decisions|=codes[a-FOLD]<<shift;shift+=3;
            }
        }
        if(a==BET){
            if(delta<=0 || contrib<=0)uncertain=true;
            if(street && !firstbet){betpot=contrib;paid=delta;firstbet=true;}
        }
        contrib+=delta;
        if(a==STRADDLE)pair=false;
        if(!street){
            if(a==STRADDLE)straddled=true;
            if(decision){
                acted=p.acted=true;
                if(a==CALL)called=true;
                if(a==CALL || a==RAISE || a==BET)p.vol=true;
                if(a==RAISE)p.raise=true;
                if(pair){
                    if(a==FOLD && i!=opener && i!=caller){}
                    else if(a==RAISE && opener<0 && p.total>=2*bb)opener=i;
                    else if(a==CALL && opener>=0 && caller<0 && i!=opener)caller=i;
                    else pair=false;
                }
            }
            if(p.total>high){
                I size=p.total-high;
                if(size>=required){required=size;if(a==RAISE)++full;}
                high=p.total;
            }
        }
        byte(events,(street<<4)|a|(allin?64:0));byte(events,p.id);
        le(events,U(delta<0?-delta:delta));le(events,U(p.total));
        return true;
    }
    bool move(V l){
        if(remove(l,"Dealt to ")){
            const size_t a=l.rfind(" [");
            if(a==none)return l.find(": ")==none;
            // Only an actual dealt hand needs decision-time card recovery.
            // "Dealt to <name>" placeholders do not carry a private card.
            has_dealt=true;
            int i=seat(l.substr(0,a));
            V hole=two(l.substr(a+1,7));
            if(i<0 || hole.size()!=5 || l.substr(a+2,5)!=hole)return false;
            s[i].cards=hole;return true;
        }
        if(remove(l,"Uncalled bet ($")){
            const I value=cents(take(l,") returned to "));
            int i=seat(l);
            return i>=0 && step(i,RETURN,value,false);
        }
        if(remove(l,"Cash Drop to Pot : total $")){
            I x=cents(l);
            if(x<0 || drop+x>UINT32_MAX)return false;
            drop+=x;return true;
        }
        const size_t j=l.find(": ");
        if(j==none){
            V who=take(l," collected $");
            int i=seat(who);
            I x=cents(take(l," from "));
            if(i<0 || x<0 || l.find("pot")==none)return false;
            s[i].win+=x;return true;
        }
        const int i=seat(l.substr(0,j));
        if(i<0)return false;
        l.remove_prefix(j+2);
        if(begins(l,"shows [")){
            const V hole=two(l.substr(6,7));
            if(hole.size()!=5 || l.substr(7,5)!=hole)return false;
            s[i].cards=hole;return true;
        }
        if(l=="Chooses to EV Cashout" || begins(l,"Pays Cashout Risk ($"))return true;
        while(!l.empty() && space(l.back()))l.remove_suffix(1);
        bool allin=tail(l," and is all-in");
        if(l=="folds")return step(i,FOLD,0,allin);
        if(l=="checks")return step(i,CHECK,0,allin);
        Act act;
        if(remove(l,"calls $"))act=CALL;
        else if(remove(l,"bets $"))act=BET;
        else if(l=="Bet & Muck folds")return true; // post-call muck
        else if(remove(l,"Bet & Muck $")){
            act=BET;
            if(l.find(" to $")!=none){
                if(cents(take(l," to $"))<0)return false;
                act=RAISE;
            }
        }
        else if(remove(l,"raises $")){act=RAISE;if(cents(take(l," to $"))<0)return false;}
        else if(remove(l,"posts small blind $"))act=SB;
        else if(remove(l,"posts big blind $"))act=BB;
        else if(remove(l,"posts the ante $")||remove(l,"posts ante $"))act=ANTE;
        else if(remove(l,"posts straddle $"))act=STRADDLE;
        else return false;
        return step(i,act,cents(l),allin);
    }
    bool summary(V text){
        if(!begins(text,"Total pot $"))return false;
        V feesline=line(text);
        unsigned seen=0,shown=0;
        while(!feesline.empty()){
            V field=take(feesline," | ");
            V type=take(field," $");
            const I x=cents(field);
            if(x<0)return false;
            if(type=="Total pot"){if(pot!=miss)return false;pot=x;continue;}
            if(type=="Rake"){if(rake!=miss)return false;rake=x;}
            else {
                unsigned bit=type=="Jackpot"?1:type=="Bingo"?2:type=="Fortune"?4:type=="Tax"?8:0;
                if(!bit || (seen&bit))return false;
                seen|=bit;
            }
            fees+=x;
        }
        if(pot==miss || rake==miss)return false;
        for(V term:{"Total pot $","Rake $","Jackpot $","Bingo $","Fortune $","Tax $"})
            if(text.find(term)!=none)return false;
        while(!text.empty()){
            V l=line(text);
            if(!remove(l,"Seat "))continue;
            const int id=number(take(l,": "));
            const auto pos=l.rfind("showed [");
            if(pos!=none){
                const int i=find(id);
                if(i<0 || (shown&(1u<<i)))return false;
                shown|=1u<<i;
                if(s[i].cards.empty())s[i].cards=two(l.substr(pos));
            }
        }
        return true;
    }
    bool parse(V in){
        raw=in;int button;
        const size_t summary_at=in.find("*** SUMMARY ***");
        if(!summary_at || summary_at==none || in[summary_at-1]!='\n')return false;
        if(!header(in,button) || !seats(in,button))return false;
        bool hole=false,second=false,finished=false;
        events.reserve(160);
        while(!in.empty()){
            V l=line(in);
            if(l.empty())continue;
            if(begins(l,"***")){
                if(l=="*** SUMMARY ***"){finished=true;break;}
                if(l=="*** HOLE CARDS ***"){hole=true;continue;}
                if(l.find("SUMMARY")!=none)return false;
                if(begins(l,"*** SECOND "))second=true;
                int next=l.find("RIVER")!=none?3:l.find("TURN")!=none?2:l.find("FLOP")!=none?1:0;
                if(next){
                    street=next;
                    for(int i=0;i<n;i++)s[i].total=0;
                }
                if(!second && begins(l,"*** ") && l.find('[')!=none)cards=board(l);
                continue;
            }
            if(!move(l))return false;
        }
        if(!hole || !finished || !summary(in))return false;
        I won=0;int live=0;
        for(int i=0;i<n;i++){won+=s[i].win;live+=!s[i].fold;}
        showdown=live>1;
        balanced=pot && (pot==contrib || pot==contrib+drop) && contrib+drop==won+fees;
        int kind=straddled?6:!acted?0:full?2+std::min(full,3):called?2:1;
        int both=0;
        if(pair && opener>=0 && caller>=0){
            const auto& a=s[opener];const auto& b=s[caller];
            both=1+a.pos*8+b.pos-(b.pos>a.pos);
            mark|=L(1+std::min<I>(254,a.stack/bb))<<47;
            mark|=L(1+std::min<I>(254,b.stack/bb))<<55;
            if(paid>0 && betpot+drop>0 && std::max(betpot+drop,paid)<1000000000000LL)
                mark|=L(1+std::min<I>(16382,100*paid/(betpot+drop)))<<33;
        }
        // A malformed prior bet can make eligibility indeterminate before
        // the target is reached. Avoid rejecting it on a later action/stack.
        if(uncertain){mark=0;last=3;decisions=0;}
        mark|=L((n-2)*2268+kind*324+last*81+both) | (L(decisions)<<15);
        return true;
    }
};


}
