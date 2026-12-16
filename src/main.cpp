// Flow DAW EXE v2 - offline render + verify. No WASAPI in this container build.
// Build on Windows: build_windows.bat. Output FlowDAW.exe. Then FlowDAW.exe --verify, --render out.wav
#include <iostream>
#include <fstream>
#include <vector>
#include <cmath>
#include <string>
#include <limits>
#include "dsp_contract.h"
#include "engine.h"
static void help(){ std::cout<<"FlowDAW EXE v2 - Tier 0..7 - --help --verify --render FILE --freq F --freq2 F --amp A --gain-db DB --seconds S\nClassic DSP, AI OFF. Merge BLOCKED until Verify 0 FAIL in C++ on Windows.\n"; }
static bool write_wav(const std::string& path, const std::vector<double>& s, int sr){
  std::ofstream f(path, std::ios::binary); if(!f) return false;
  int n=(int)s.size(); int data=n*2; int chunk=36+data; f.write("RIFF",4); f.write((char*)&chunk,4); f.write("WAVE",4); f.write("fmt ",4); int s1=16; f.write((char*)&s1,4); short fmt=1; f.write((char*)&fmt,2); short ch=1; f.write((char*)&ch,2); f.write((char*)&sr,4); int br=sr*2; f.write((char*)&br,4); short ba=2; f.write((char*)&ba,2); short bits=16; f.write((char*)&bits,2); f.write("data",4); f.write((char*)&data,4);
  flow::SeededRNG rng; for(double v: s){ double d=v+(rng.uniform()+rng.uniform())*(1.0/32768.0); double c=std::clamp(d,-1.0,1.0); short iv=(short)std::lrint(c*32767.0); f.write((char*)&iv,2); } return true; // TPDF dither seeded, once, last, 16-bit reduction
}
int main(int argc,char** argv){
  std::string mode="help"; std::string out="flow_render.wav"; double f1=997,f2=4013,amp=0.73,gain_db=-0.25,sec=2;
  auto num=[&](const char* v,double& dst){ try{ size_t pos=0; dst=std::stod(v,&pos); return pos==std::string(v).size()&&std::isfinite(dst); }catch(...){ return false; } };
  for(int i=1;i<argc;i++){ std::string a=argv[i];
    if(a=="--help") mode="help"; else if(a=="--verify") mode="verify";
    else if(a=="--render"&&i+1<argc){ mode="render"; out=argv[++i]; }
    else if(a=="--freq"&&i+1<argc){ if(!num(argv[++i],f1)){ std::cout<<"FAIL bad --freq\n"; return 2; } }
    else if(a=="--freq2"&&i+1<argc){ if(!num(argv[++i],f2)){ std::cout<<"FAIL bad --freq2\n"; return 2; } }
    else if(a=="--amp"&&i+1<argc){ if(!num(argv[++i],amp)){ std::cout<<"FAIL bad --amp\n"; return 2; } }
    else if(a=="--gain-db"&&i+1<argc){ if(!num(argv[++i],gain_db)){ std::cout<<"FAIL bad --gain-db\n"; return 2; } }
    else if(a=="--seconds"&&i+1<argc){ if(!num(argv[++i],sec)){ std::cout<<"FAIL bad --seconds\n"; return 2; } }
    else { std::cout<<"FAIL unknown arg "<<a<<"\n"; help(); return 2; } }
  if(mode=="render"&&(f1<0||f1>=24000||f2<0||f2>=24000||sec<=0||sec>3600||std::fabs(gain_db)>60)){ std::cout<<"FAIL parameter out of range\n"; return 2; }
  if(mode=="help"){ help(); return 0; }
  if(mode=="verify"){
    int fails=0; auto check=[&](const char* n,bool ok){ std::cout<<n<<": "<<(ok?"PASS":"FAIL")<<"\n"; if(!ok) fails++; };
    flow::DCBlocker dc; dc.init(20,48000); double y=0; for(int i=0;i<48000;i++) y=dc.process(i<100?0.8:0.0);
    check("DC blocker tail", std::fabs(y)<1e-3);
    flow::RBJBiquad lp; lp.init_lowpass(1000,0.7071,48000); check("RBJ stable", lp.stable);
    flow::ADAATanh sat; sat.init(2.0); bool bounded=true,finite=true; for(int i=0;i<4800;i++){ double v=sat.process(std::sin(2*3.141592653589793*997*i/48000.0)); bounded=bounded&&std::fabs(v)<=1.0; finite=finite&&std::isfinite(v); }
    check("ADAA1 bounded finite", bounded&&finite);
    check("ADAA NaN guard", flow::ADAATanh{}.process(std::numeric_limits<double>::quiet_NaN())==0.0);
    flow::Loudness loud; double ms=0; int N=96000; for(int i=0;i<N;i++){ double v=loud.process(std::sin(2*3.141592653589793*997*i/48000.0)); if(i>=48000) ms+=v*v; }
    double lk=-0.691+10*std::log10(ms/(N-48000)); std::cout<<"Loudness 997Hz LKFS="<<lk<<"\n";
    check("Loudness -3.01", std::fabs(lk-(-3.01))<0.05);
    flow::Engine e1,e2; e1.init(48000); e2.init(48000); bool det=true; for(int i=0;i<4800;i++){ double x=std::sin(2*3.141592653589793*997*i/48000.0)*0.73,l1=0,l2=0; det=det&&(e1.process(x,l1)==e2.process(x,l2)); }
    check("Engine deterministic finite", det);
    std::cout<<"C++ VERIFY: "<<(fails?"FAIL":"PASS")<<" ("<<fails<<" fails; offline engine only, WASAPI/MMCSS/minidump UNVERIFIED)\n";
    return fails?1:0;
  }
  flow::Engine eng; eng.init(48000); eng.export_gain=std::pow(10.0,gain_db/20.0); eng.gain_smooth.y=eng.export_gain;
  int N=(int)(sec*48000); std::vector<double> outv; outv.reserve(N);
  for(int i=0;i<N;i++){ double t=i/48000.0; double x=std::sin(2*3.141592653589793*f1*t)*amp+std::sin(2*3.141592653589793*f2*t)*amp*0.3; double loud=0; double y=eng.process(x,loud); if(i<240) y=y*(i/239.0); outv.push_back(y); }
  if(!write_wav(out,outv,48000)){ std::cout<<"FAIL WAV write\n"; return 1; }
  double peak=0; for(double v: outv) peak=std::max(peak,std::fabs(v));
  std::cout<<"RENDER OK File="<<out<<" Samples="<<N<<" Peak="<<peak<<" Gain ONCE "<<gain_db<<" dB Merge BLOCKED until Verify 0 FAIL in C++ on Windows\n"; return 0;
}
