// Flow DAW EXE v2 - offline render + verify. No WASAPI in this build.
// Build on Windows: build_windows.bat. Then FlowDAW.exe --verify / --render out.wav
#include <iostream>
#include <fstream>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <limits>
#include <memory>
#include <string>
#include "dsp_contract.h"
#include "engine.h"
namespace fs = std::filesystem;
static const char* kMergeGate =
  "Merge BLOCKED (policy, not enforced in repo) until Windows C++ verify 0 FAIL "
  "plus RT-alloc proof, loopback latency, WASAPI/ASIO, MMCSS and minidump are verified.";
static void help(){
  std::cout<<"FlowDAW EXE v2 - Tier 0..7 - --help --verify --render FILE "
             "--freq F --freq2 F --amp A --gain-db DB --seconds S\n"
             "Classic DSP, no ML/AI code present. "<<kMergeGate<<"\n";
}
static void put_u32(std::ofstream& f, uint32_t v){
  char b[4]={char(v&0xff),char((v>>8)&0xff),char((v>>16)&0xff),char((v>>24)&0xff)};
  f.write(b,4);
}
static void put_u16(std::ofstream& f, uint16_t v){
  char b[2]={char(v&0xff),char((v>>8)&0xff)}; f.write(b,2);
}
static int app_main(int argc,char** argv){
  std::string mode; std::string out;
  double f1=997,f2=4013,amp=0.73,gain_db=-0.25,sec=2;
  bool seen_render=false,seen_verify=false,seen_help=false;
  bool seen_f1=false,seen_f2=false,seen_amp=false,seen_gain=false,seen_sec=false;
  auto num=[&](const char* v,double& dst){
    std::string s=v;
    // Decimal only: reject hex, whitespace, inf/nan spellings.
    if(s.empty()||s.find_first_not_of("0123456789+-.eE")!=std::string::npos) return false;
    try{ size_t pos=0; dst=std::stod(s,&pos); return pos==s.size()&&std::isfinite(dst); }
    catch(...){ return false; }
  };
  auto fail=[&](const std::string& m){ std::cerr<<"FAIL "<<m<<"\n"; return 2; };
  for(int i=1;i<argc;i++){
    std::string a=argv[i];
    auto value=[&](const char* name)->const char*{
      if(i+1>=argc) return nullptr;
      const char* v=argv[i+1];
      if(std::strncmp(v,"--",2)==0) return nullptr; // flag-as-value rejected
      (void)name; i++; return v;
    };
    if(a=="--help"){ if(seen_help) return fail("duplicate --help"); seen_help=true; mode="help"; }
    else if(a=="--verify"){ if(seen_verify) return fail("duplicate --verify"); seen_verify=true; mode="verify"; }
    else if(a=="--render"){
      if(seen_render) return fail("duplicate --render");
      const char* v=value("--render"); if(!v) return fail("--render needs a file value");
      seen_render=true; mode="render"; out=v;
    }
    else if(a=="--freq"||a=="--freq2"||a=="--amp"||a=="--gain-db"||a=="--seconds"){
      bool& seen = a=="--freq"?seen_f1 : a=="--freq2"?seen_f2 : a=="--amp"?seen_amp : a=="--gain-db"?seen_gain : seen_sec;
      if(seen) return fail("duplicate "+a);
      const char* v=value(a.c_str()); if(!v) return fail(a+" needs a numeric value");
      double& dst = a=="--freq"?f1 : a=="--freq2"?f2 : a=="--amp"?amp : a=="--gain-db"?gain_db : sec;
      if(!num(v,dst)) return fail("bad "+a+" value");
      seen=true;
    }
    else return fail("unknown arg");
  }
  if((seen_render&&seen_verify)||(seen_help&&(seen_render||seen_verify)))
    return fail("--help/--verify/--render are mutually exclusive");
  if(mode.empty()){ help(); return 0; }
  // Validate render parameters in every mode; no silent ignoring.
  if(f1<0||f1>=24000||f2<0||f2>=24000) return fail("frequencies must be in [0,24000)");
  if(amp<0||amp>1.0) return fail("--amp must be in [0,1]");
  if(gain_db<-60||gain_db>24) return fail("--gain-db must be in [-60,24]");
  if(sec<=0||sec>3600) return fail("--seconds must be in (0,3600]");
  long long Nll=std::llround(sec*48000.0);
  if(Nll<1) return fail("--seconds must produce at least one sample");
  if(mode=="help"){ help(); return 0; }
  if(mode=="verify"){
    if(seen_f1||seen_f2||seen_amp||seen_gain||seen_sec)
      return fail("render parameters cannot be combined with --verify");
    int fails=0;
    auto check=[&](const char* n,bool ok){ std::cout<<n<<": "<<(ok?"PASS":"FAIL")<<"\n"; if(!ok) fails++; };
    flow::DCBlocker dc; check("DC init valid", dc.init(20,48000));
    double y=0; for(int i=0;i<48000;i++) y=dc.process(i<100?0.8:0.0);
    check("DC blocker tail", std::fabs(y)<1e-3);
    flow::DCBlocker bad_dc; check("DC invalid sr rejected", !bad_dc.init(20,0)&&bad_dc.process(0.5)==0.0);
    flow::RBJBiquad lp; lp.init_lowpass(1000,0.7071,48000); check("RBJ stable", lp.stable);
    flow::RBJBiquad bad_lp; bad_lp.init_lowpass(1000,0.7071,-48000);
    check("RBJ invalid sr rejected", !bad_lp.stable&&bad_lp.process(0.5)==0.0);
    flow::ADAATanh sat; sat.init(2.0);
    bool bounded=true,finite=true;
    for(int i=0;i<4800;i++){ double v=sat.process(std::sin(2*3.141592653589793*997*i/48000.0));
      bounded=bounded&&std::fabs(v)<=1.0; finite=finite&&std::isfinite(v); }
    check("ADAA1 bounded finite", bounded&&finite);
    check("ADAA NaN guard", flow::ADAATanh{}.process(std::numeric_limits<double>::quiet_NaN())==0.0);
    flow::Loudness loud; double ms=0; const int N=96000;
    for(int i=0;i<N;i++){ double v=loud.process(std::sin(2*3.141592653589793*997*i/48000.0));
      if(i>=48000) ms+=v*v; }
    double lk=-0.691+10*std::log10(ms/(N-48000));
    std::cout<<"Loudness 997Hz LKFS="<<lk<<"\n";
    check("Loudness -3.01", std::fabs(lk-(-3.01))<0.05);
    auto e1=std::make_unique<flow::Engine>(); auto e2=std::make_unique<flow::Engine>();
    check("Engine init valid", e1->init(48000)&&e2->init(48000));
    bool det=true, fin=true;
    for(int i=0;i<4800;i++){ double x=std::sin(2*3.141592653589793*997*i/48000.0)*0.73,l1=0,l2=0;
      double o1=e1->process(x,l1), o2=e2->process(x,l2);
      det=det&&(o1==o2); fin=fin&&std::isfinite(o1)&&std::isfinite(l1); }
    check("Engine deterministic", det);
    check("Engine finite", fin);
    auto e3=std::make_unique<flow::Engine>(); e3->init(48000); e1->reset();
    bool reset_ok=true;
    for(int i=0;i<4800;i++){ double x=std::sin(2*3.141592653589793*997*i/48000.0)*0.73,l1=0,l3=0;
      reset_ok=reset_ok&&(e1->process(x,l1)==e3->process(x,l3)); }
    check("Engine reset equals fresh", reset_ok);
    flow::SPSCLogRing<4> ring; flow::LogRecord rec{};
    int pushed=0; for(int i=0;i<10;i++) if(ring.push(rec)) pushed++;
    check("Log ring overflow counted", pushed==3&&ring.dropped.load()==7);
    std::cout<<"C++ VERIFY: "<<(fails?"FAIL":"PASS")<<" ("<<fails
             <<" fails; offline engine only, WASAPI/MMCSS/minidump UNVERIFIED)\n";
    return fails?1:0;
  }
  // Render: stream to temp file in target directory, rename on success.
  // Existing non-regular-file/symlink targets are refused; a failed render
  // never truncates an existing file. No whole-file buffer (3600 s max).
  std::error_code ec;
  fs::path target=fs::absolute(fs::path(out),ec);
  if(ec){ std::cerr<<"FAIL bad output path\n"; return 1; }
  if(fs::is_symlink(target,ec)||(fs::exists(target,ec)&&!fs::is_regular_file(target,ec))){
    std::cerr<<"FAIL output exists and is not a regular file\n"; return 1;
  }
  fs::path tmp=target; tmp+= ".flowdaw-tmp";
  if(fs::is_symlink(tmp,ec)||(fs::exists(tmp,ec)&&!fs::is_regular_file(tmp,ec))){
    std::cerr<<"FAIL temp path exists and is not a regular file\n"; return 1;
  }
  auto eng=std::make_unique<flow::Engine>();
  if(!eng->init(48000)){ std::cerr<<"FAIL engine init\n"; return 1; }
  eng->export_gain=std::pow(10.0,gain_db/20.0);
  eng->gain_smooth.reset(eng->export_gain);
  const uint32_t n=uint32_t(Nll);
  const uint32_t data_bytes=n*2u;
  double peak=0;
  {
    std::ofstream f(tmp, std::ios::binary|std::ios::trunc);
    if(!f){ std::cerr<<"FAIL WAV open\n"; return 1; }
    f.write("RIFF",4); put_u32(f,36u+data_bytes); f.write("WAVE",4);
    f.write("fmt ",4); put_u32(f,16); put_u16(f,1); put_u16(f,1);
    put_u32(f,48000); put_u32(f,96000); put_u16(f,2); put_u16(f,16);
    f.write("data",4); put_u32(f,data_bytes);
    flow::SeededRNG rng;
    char buf[16384]; size_t used=0;
    for(uint32_t i=0;i<n;i++){
      double t=double(i)/48000.0;
      double x=std::sin(2*3.141592653589793*f1*t)*amp
              +std::sin(2*3.141592653589793*f2*t)*amp*0.3;
      double loud=0; double y=eng->process(x,loud);
      double fade=std::min({double(i),double(n-1-i),240.0})/240.0;
      y*=fade;
      peak=std::max(peak,std::fabs(y));
      double d=y+(rng.uniform()+rng.uniform())*(1.0/32768.0); // TPDF, seeded, once, last
      double c=std::clamp(d,-1.0,1.0);
      int16_t iv=int16_t(std::lrint(c*32767.0));
      buf[used++]=char(uint16_t(iv)&0xff); buf[used++]=char((uint16_t(iv)>>8)&0xff);
      if(used==sizeof(buf)){ f.write(buf,std::streamsize(used)); used=0; if(!f) break; }
    }
    if(used) f.write(buf,std::streamsize(used));
    f.flush();
    bool ok=f.good();
    f.close();
    ok=ok&&!f.fail();
    if(!ok){
      std::cerr<<"FAIL WAV write\n";
      fs::remove(tmp,ec);
      return 1;
    }
  }
  fs::rename(tmp,target,ec);
  if(ec){
    std::cerr<<"FAIL WAV rename\n";
    fs::remove(tmp,ec);
    return 1;
  }
  std::cout<<"RENDER OK File="<<out<<" Samples="<<n<<" Peak="<<peak
           <<" Clipped="<<eng->clipped_samples<<" Gain ONCE "<<gain_db<<" dB "
           <<kMergeGate<<"\n";
  return 0;
}

// Double-click (no arguments): run verify, render a demo WAV beside the exe,
// show the results and wait for Enter so the console does not flash closed.
// Any argument keeps the exact CLI behaviour above.
int main(int argc,char** argv){
  if(argc>1) return app_main(argc,argv);
  std::cout<<"FlowDAW EXE v2 - Tier 0..7\n"
             "Running self-test (--verify), then rendering a demo WAV.\n\n";
  char verify_arg[]="--verify";
  char* verify_argv[]={argv[0],verify_arg,nullptr};
  int rc=app_main(2,verify_argv);
  std::error_code ec;
  fs::path exe_dir=fs::absolute(fs::path(argv[0]),ec).parent_path();
  if(ec||exe_dir.empty()) exe_dir=fs::current_path(ec);
  fs::path demo=exe_dir/"FlowDAW-demo.wav";
  std::string demo_str=demo.string();
  std::cout<<"\nRendering demo: "<<demo_str<<"\n";
  char render_arg[]="--render";
  char* render_argv[]={argv[0],render_arg,demo_str.data(),nullptr};
  int rc2=app_main(3,render_argv);
  if(rc==0) rc=rc2;
  std::cout<<"\n"<<(rc==0?"All good. Demo WAV is beside this exe: FlowDAW-demo.wav"
                         :"Something failed - see messages above.")
           <<"\nPress Enter to close...";
  std::cout.flush();
  std::cin.get();
  return rc;
}
