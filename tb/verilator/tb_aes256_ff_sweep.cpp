// tb_aes256_ff_sweep.cpp
// Exhaustive single-bit upset of every aes256_axi flip-flop at every cycle of one key-load/encrypt/read transaction; one CSV row per register.
#include <cstdio>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <vector>
#include "Vaes256_axi.h"
#include "Vaes256_axi___024root.h"
#include "verilated.h"
struct Reg{const char*n;uint8_t*p;int bits;int stride;bool inFI;};   // stride: bits per element, 32-bit packed otherwise
static const uint32_t K[8]={0x00010203,0x04050607,0x08090a0b,0x0c0d0e0f,0x10111213,0x14151617,0x18191a1b,0x1c1d1e1f};
static const uint32_t P[4]={0x00112233,0x44556677,0x8899aabb,0xccddeeff};
static const uint32_t C[4]={0x8ea2b7ca,0x516745bf,0xeafc4990,0x4b496089};
struct TB{Vaes256_axi*d;long cyc=0,inj=-1;uint8_t*ip=nullptr;uint8_t im=0;bool everalert=false;uint8_t*al=nullptr;bool to=false,buserr=false,irq=false;int mode;
 void tick(){d->aclk=0;d->eval();d->aclk=1;d->eval();if(cyc==inj){*ip^=im;d->eval();}cyc++;if(d->irq)irq=true;if(al&&*al)everalert=true;}
 void wr(uint32_t a,uint32_t v){if(to)return;bool aw=false,w=false;int g=0;d->s_axi_awaddr=a;d->s_axi_wdata=v;d->s_axi_wstrb=15;d->s_axi_bready=1;
  d->s_axi_wvalid=(mode!=2);d->s_axi_awvalid=(mode!=1);int n=0;d->eval();
  while(!(aw&&w)){bool af=d->s_axi_awvalid&&d->s_axi_awready,wf=d->s_axi_wvalid&&d->s_axi_wready;tick();if(af){aw=true;d->s_axi_awvalid=0;if(mode==2)d->s_axi_awaddr=0;}if(wf){w=true;d->s_axi_wvalid=0;}
   if(mode==1&&!aw&&++n>=2)d->s_axi_awvalid=1; if(mode==2&&!w&&++n>=2)d->s_axi_wvalid=1; d->eval(); if(++g>60){to=true;return;}}
  if(mode==1){d->s_axi_wdata=0;d->eval();}
  g=0;while(!d->s_axi_bvalid){tick();if(++g>60){to=true;return;}}if(d->s_axi_bresp)buserr=true;tick();d->s_axi_bready=0;}
 uint32_t rd(uint32_t a){if(to)return 0;int g=0;d->s_axi_araddr=a;d->s_axi_arvalid=1;d->s_axi_rready=1;d->eval();while(!d->s_axi_arready){tick();if(++g>60){to=true;return 0;}}tick();d->s_axi_arvalid=0;d->eval();
  g=0;while(!d->s_axi_rvalid){tick();if(++g>60){to=true;return 0;}}uint32_t v=d->s_axi_rdata;if(d->s_axi_rresp)buserr=true;tick();d->s_axi_rready=0;return v;}
};
int main(int c,char**v){if(c<3){printf("usage: %s <cfg> <out.csv>\n",v[0]);return 2;}int cfg=atoi(v[1]);
 FILE*csv=fopen(v[2],"w");if(!csv)return 2;fprintf(csv,"cfg,mode,register,bits,gate5_target,trials,correct_silent,correct_flagged,wrong_flagged,hang,sdc,zero_silent,sdc_alert_cleared,wrong_retry_only,retry_during_read\n");VerilatedContext ctx;Vaes256_axi*d=new Vaes256_axi(&ctx);auto*r=d->rootp;std::vector<Reg>R;
#define A(x) (uint8_t*)&r->aes256_axi__DOT__##x
#define U(x) (uint8_t*)&r->aes256_axi__DOT__u_aes_core__DOT__##x
 for(auto&e:std::vector<Reg>{
 {"axi.key_regs",A(key_regs),256,32,true},{"axi.din_regs",A(din_regs),128,32,true},{"axi.dout_regs",A(dout_regs),128,32,false},
 {"axi.key_parity_regs",A(key_parity_regs),32,4,false},{"axi.din_parity_regs",A(din_parity_regs),16,4,false},{"axi.dout_parity_regs",A(dout_parity_regs),16,4,false},
 {"axi.awaddr_q",A(awaddr_q),32,32,false},{"axi.wdata_q",A(wdata_q),32,32,false},{"axi.wstrb_q",A(wstrb_q),4,4,false},{"axi.rdata_q",A(rdata_q),32,32,false},
 {"axi.aw_latched_q",A(aw_latched_q),1,1,false},{"axi.w_latched_q",A(w_latched_q),1,1,false},{"axi.bvalid_q",A(bvalid_q),1,1,false},{"axi.bresp_q",A(bresp_q),2,2,false},
 {"axi.rvalid_q",A(rvalid_q),1,1,false},{"axi.rresp_q",A(rresp_q),2,2,false},{"axi.start_pulse_q",A(start_pulse_q),1,1,false},{"axi.self_test_pulse_q",A(self_test_pulse_q),1,1,false},
 {"axi.sw_zeroize_pulse_q",A(sw_zeroize_pulse_q),1,1,false},{"axi.irq_en_q",A(irq_en_q),1,1,false},{"axi.retry_en_q",A(retry_en_q),1,1,false},
 {"axi.key_written_mask_q",A(key_written_mask_q),8,8,false},{"axi.key_reloaded_q",A(key_reloaded_q),1,1,false},{"axi.dout_valid_buf_q",A(dout_valid_buf_q),1,1,false},
 {"core.state_reg",U(state_reg),128,32,true},{"core.ks_reg",U(ks_reg),256,32,true},{"core.dout_reg",U(dout_reg),128,32,true},
 {"core.fsm_state_q",U(fsm_state_q),4,4,true},{"core.round_cnt_q",U(round_cnt_q),4,4,true},
 {"core.busy_q",U(busy_q),1,1,false},{"core.done_q",U(done_q),1,1,false},{"core.retry_active_q",U(retry_active_q),1,1,false},{"core.retry_occurred_q",U(retry_occurred_q),1,1,false},
 {"core.session_retry_used_q",U(session_retry_used_q),1,1,false},{"core.fault_alert_q",U(fault_alert_q),1,1,false},{"core.zeroized_q",U(zeroized_q),1,1,false},
 {"core.self_test_pass_q",U(self_test_pass_q),1,1,false},{"core.self_test_fail_q",U(self_test_fail_q),1,1,false},{"core.fault_count_q",U(fault_count_q),4,4,false},
 {"core.parity_fault_flag_q",U(parity_fault_flag_q),1,1,false},{"core.fsm_fault_flag_q",U(fsm_fault_flag_q),1,1,false},{"core.dmr_fault_flag_q",U(dmr_fault_flag_q),1,1,false},
 {"core.st_active_q",U(st_active_q),1,1,false},{"core.st_par1_ok_q",U(st_par1_ok_q),1,1,false},{"core.st_par2_ok_q",U(st_par2_ok_q),1,1,false},{"core.st_fsm_ok_q",U(st_fsm_ok_q),1,1,false},{"core.st_rcnt_ok_q",U(st_rcnt_ok_q),1,1,false}})R.push_back(e);
 if(cfg){R.push_back({"core.fsm_state_n_q",U(fsm_state_n_q),4,4,false});R.push_back({"core.round_cnt_n_q",U(round_cnt_n_q),4,4,false});}
 if(cfg==1){R.push_back({"core.state_p_reg",U(state_p_reg),16,16,false});R.push_back({"core.ks_p_reg",U(ks_p_reg),32,32,false});R.push_back({"core.dout_p_reg",U(dout_p_reg),16,16,false});}
 if(cfg==2){R.push_back({"axi.key_parity_odd_regs",A(key_parity_odd_regs),32,4,false});R.push_back({"axi.din_parity_odd_regs",A(din_parity_odd_regs),16,4,false});
  R.push_back({"core.state_b_reg",U(state_b_reg),128,32,false});R.push_back({"core.ks_b_reg",U(ks_b_reg),256,32,false});R.push_back({"core.dout_b_reg",U(dout_b_reg),128,32,false});}
 auto run=[&](int mode,long inj,uint8_t*p,uint8_t m,long&len)->int{TB t;t.d=d;t.mode=mode;d->aresetn=0;d->s_axi_awvalid=d->s_axi_wvalid=d->s_axi_arvalid=d->s_axi_bready=d->s_axi_rready=0;for(int i=0;i<3;i++)t.tick();d->aresetn=1;t.tick();
  t.irq=false;t.inj=t.cyc+inj;if(inj<0)t.inj=-1;t.ip=p;t.im=m;t.al=(uint8_t*)&r->aes256_axi__DOT__u_aes_core__DOT__fault_alert_q;long s=t.cyc;const uint32_t B=0x80000000u;
  for(int i=0;i<8;i++)t.wr(B+4*i,K[i]);for(int i=0;i<4;i++)t.wr(B+0x20+4*i,P[i]);t.wr(B+0x40,0x19);
  uint32_t st=0;int g=0;for(;!t.to;){st=t.rd(B+0x44);if(st&(2|8))break;if(++g>40){t.to=true;}}
  bool ok=true;uint32_t nz=0;for(int i=0;i<4;i++){uint32_t q=t.rd(B+0x30+4*i);nz|=q;if(q!=C[i])ok=false;}uint32_t s2=t.to?0:t.rd(B+0x44);len=t.cyc-s;
  bool alert=((st|s2)&8)||t.irq&&((st|s2)&8);bool flagged=alert||t.buserr,retry=((st|s2)&4)!=0;
  if(t.to)return 3;if(ok)return flagged||retry?1:0;if(flagged)return 2;if(retry)return (st&4)?7:8;return (nz==0?5:(t.everalert?6:4));};
 const char*N[]={"correct_silent","correct_flagged","wrong_flagged","hang","SDC","zero_silent","sdc_alert_cleared","wrong_retry_only","retry_during_read"};const char*M[]={"AW_with_W","W_before_AW","AW_before_W"};long tot[3][2][9]={},ffs[2]={};
 for(auto&x:R)ffs[x.inFI]+=x.bits;printf("cfg=%d modelled_ff=%ld in_gate5=%ld not_in_gate5=%ld\n",cfg,ffs[0]+ffs[1],ffs[1],ffs[0]);
 for(int mode=0;mode<3;mode++){long L,l;int g=run(mode,-1,(uint8_t*)&L,0,L);printf("mode=%s fault_free=%s cycles=%ld\n",M[mode],N[g],L);if(g)return 1;
  for(auto&x:R){long n[9]={};int sdcbits=0;for(int b=0;b<x.bits;b++){int el=b/x.stride,bi=b%x.stride,by=x.stride<8?el:el*(x.stride/8)+bi/8;bool any=false;for(long cy=0;cy<L;cy++){int o=run(mode,cy,x.p+by,1<<(bi%8),l);n[o]++;tot[mode][x.inFI][o]++;if(o==4)any=true;}sdcbits+=any;}
   if(n[3]+n[4]+n[5]+n[6]+n[7]+n[8])printf("  %-26s bits=%-4d SDC=%ld (bits=%d) ALERT_CLEARED_SDC=%ld RETRY_ONLY_SDC=%ld RETRY_DURING_READ=%ld ZERO=%ld HANG=%ld of %ld\n",x.n,x.bits,n[4],sdcbits,n[6],n[7],n[8],n[5],n[3],(long)x.bits*L);
   fprintf(csv,"%d,%s,%s,%d,%d,%ld",cfg,M[mode],x.n,x.bits,(int)x.inFI,(long)x.bits*L);for(int o=0;o<9;o++)fprintf(csv,",%ld",n[o]);fprintf(csv,"\n");}
  for(int f=0;f<2;f++){printf("  TOTAL %s:",f?"in_gate5":"not_in_gate5");for(int o=0;o<9;o++)printf(" %s=%ld",N[o],tot[mode][f][o]);printf("\n");}}
 fclose(csv);printf("FF_SWEEP_DONE cfg=%d\n",cfg);return 0;}
