// Keel's market-file reader: one line per symbol (last regular-hours sale, closing quote, volume) from an exchange's
// TOPS 1.6 capture on stdin (pcapng or pcap). Used by recentpx.py; compiled on the build machine.
//   gzip -dc file.pcap.gz | ./tops <open, unix seconds> <close, unix seconds>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
static uint16_t u16(const uint8_t*p){uint16_t v;memcpy(&v,p,2);return v;} static uint32_t u32(const uint8_t*p){uint32_t v;memcpy(&v,p,4);return v;} static int64_t i64(const uint8_t*p){int64_t v;memcpy(&v,p,8);return v;}
typedef struct{char s[9];int64_t firstt,lastt,lastp,anyt,anyp,vol,n,bid,ask,qt;}R; enum{H=1<<16}; static R t[H]; static int64_t CLOSE,OPEN; static long cnt[256],brk,pk,bad,msgs,gaps; static int64_t nextseq=-1;
static R*get(const uint8_t*p){char s[9];memcpy(s,p,8);s[8]=0;for(int i=7;i>=0&&s[i]==' ';i--)s[i]=0;uint32_t h=2166136261u;for(char*c=s;*c;c++)h=(h^(uint8_t)*c)*16777619u;h&=H-1;while(t[h].s[0]&&strcmp(t[h].s,s))h=(h+1)&(H-1);if(!t[h].s[0])strcpy(t[h].s,s);return t+h;}
static void msg(const uint8_t*m,int l){ if(l<1)return; cnt[m[0]]++;
 if((m[0]=='T'||m[0]=='B')&&l>=38){int f=m[1];int64_t ts=i64(m+2);R*r=get(m+10);uint32_t sz=u32(m+18);int64_t px=i64(m+22); if(m[0]=='B'){brk++;r->vol-=sz;fprintf(stderr,"break %s %.4f\n",r->s,px/1e4);return;}
  r->vol+=sz;r->n++; if(ts>=OPEN&&ts<=CLOSE+1000000000LL){r->anyt=ts;r->anyp=px; if(!(f&0x60)){if(!r->firstt)r->firstt=ts;r->lastt=ts;r->lastp=px;}}}
 else if(m[0]=='Q'&&l>=42){int64_t ts=i64(m+2);if(ts<=CLOSE&&ts>=OPEN){R*r=get(m+10);int64_t b=i64(m+22),a=i64(m+30);r->bid=b;r->ask=a;r->qt=ts;}}}
static void frame(const uint8_t*p,uint32_t n){pk++;uint32_t o=12;if(n<42){bad++;return;}while(p[o]==0x81&&p[o+1]==0)o+=4;if(p[o]!=8||p[o+1]){bad++;return;}o+=2;uint32_t ihl=(p[o]&15)*4;if(p[o+9]!=17){bad++;return;}o+=ihl+8;if(o+40>n){bad++;return;}
 const uint8_t*h=p+o;if(u16(h+2)!=0x8003){bad++;return;}uint16_t pl=u16(h+12),mc=u16(h+14);int64_t sq=i64(h+24);if(mc){if(nextseq>=0&&sq!=nextseq)gaps++;nextseq=sq+mc;}uint32_t q=o+40,e=q+pl;if(e>n)e=n;for(int i=0;i<mc&&q+2<=e;i++){int l=u16(p+q);q+=2;if(q+l>e){bad++;break;}msg(p+q,l);msgs++;q+=l;}}
static uint8_t buf[1<<22]; static int rd(void*b,size_t n){return fread(b,1,n,stdin)==n;}
int main(int c,char**v){OPEN=atoll(v[1])*1000000000LL;CLOSE=atoll(v[2])*1000000000LL;setvbuf(stdin,0,_IOFBF,1<<22);uint8_t h[24];if(!rd(h,8))return 2;uint32_t mg=u32(h);
 if(mg==0x0A0D0D0A){uint32_t L=u32(h+4);if(!rd(buf,L-8))return 2;while(rd(h,8)){uint32_t ty=u32(h);L=u32(h+4);if(L<12||L>sizeof buf){fprintf(stderr,"bad block\n");break;}if(!rd(buf,L-8))break;if(ty==6){uint32_t cl=u32(buf+12);if(cl<=L-32)frame(buf+20,cl);}}}
 else if(mg==0xa1b2c3d4||mg==0xa1b23c4d){rd(h,16);while(rd(h,16)){uint32_t n=u32(h+8);if(n>sizeof buf)break;if(!rd(buf,n))break;frame(buf,n);}}
 else{fprintf(stderr,"unknown format %08x\n",mg);return 2;}
 fprintf(stderr,"packets %ld messages %ld trades %ld quotes %ld breaks %ld unreadable %ld sequence gaps %ld\n",pk,msgs,cnt['T'],cnt['Q'],brk,bad,gaps);
 puts("sym,last,last_ts,any,any_ts,bid,ask,quote_ts,volume,trades");for(int i=0;i<H;i++)if(t[i].s[0])printf("%s,%.4f,%lld,%.4f,%lld,%.4f,%.4f,%lld,%lld,%lld\n",t[i].s,t[i].lastp/1e4,(long long)t[i].lastt/1000000000,t[i].anyp/1e4,(long long)t[i].anyt/1000000000,t[i].bid/1e4,t[i].ask/1e4,(long long)t[i].qt/1000000000,(long long)t[i].vol,(long long)t[i].n);}
