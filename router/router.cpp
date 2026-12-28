/*
  Grid router for design exploration. All input and output dimensions are mm.
  The two-dimensional board starts at (0,0). No global state outside this process.
  See README.md for limitations. Validate the result in the destination EDA tool.
*/
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <numeric>
#include <queue>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <tuple>
#include <utility>
#include <vector>
using namespace std;
using Owner = int16_t;
constexpr double EPS=1e-8, INF=1e30;
constexpr int DX[8]={1,1,0,-1,-1,-1,0,1}, DY[8]={0,1,1,1,0,-1,-1,-1};
double sq(double a){return a*a;}
double gap(double v,double lo,double hi){return max(0.,max(lo-v,v-hi));}
double dist2seg(double x,double y,double x0,double y0,double x1,double y1){
    double vx=x1-x0,vy=y1-y0,den=vx*vx+vy*vy;
    double k=den?clamp(((x-x0)*vx+(y-y0)*vy)/den,0.,1.):0.;
    return sq(x-x0-k*vx)+sq(y-y0-k*vy);
}
struct Options {
    double grid=.1,clearance=.16,edge=-1,drill=.3,diam=.6,viaCost=3.0,bend=.22,weight=1.25,inset=.065;
    vector<int> layers={1,2,15,16};
    int passes=3, maxExpand=500000;
    bool strict=false,verbose=false;
};
struct XY { double x,y; };
struct Shape {
    int owner=0, layer=0; // zero = all layers
    double x0=0,y0=0,x1=0,y1=0,r=0;
    bool segment=false,pad=false,via=false;
    double dist2(double x,double y) const {
        if(segment) return dist2seg(x,y,x0,y0,x1,y1);
        return sq(gap(x,x0,x1))+sq(gap(y,y0,y1));
    }
};
struct Terminal {
    int layer;
    double x0,y0,x1,y1;
    bool point;
    XY center()const { return {(x0+x1)/2,(y0+y1)/2}; }
};
struct Net {
    string name;
    double width=0;
    vector<Terminal> pins;
    double priority=0;
};
struct Case {
    Options o;
    double w=0,h=0;
    map<string,int> lookup;
    vector<Net> nets={Net{}};
    vector<Shape> fixed;
    int id(const string& name) {
        if(name=="-") return -1;
        auto p=lookup.find(name);
        if(p!=lookup.end())return p->second;
        if(nets.size()>=32000)throw runtime_error("Too many nets");
        int k=int(nets.size());lookup[name]=k;nets.push_back({name,0,{},0});return k;
    }
    void read(istream& in) {
        string row;int n=0;
        while(getline(in,row)){
            ++n;
            if(n==1&&row.rfind("\xef\xbb\xbf",0)==0)row.erase(0,3);
            istringstream s(row); string op,name;
            if(!(s>>op)||op[0]=='#')continue;
            auto error=[&](){throw runtime_error("Invalid input line "+to_string(n)+": "+row);};
            if(op=="board"){if(!(s>>w>>h)||w<=0||h<=0)error();continue;}
            if(!(s>>name))error();
            int k=id(name);
            if(k<0&&op!="block")error();
            if(op=="link"){
                if(!(s>>nets[k].width)||nets[k].width<=0)error();
                continue;
            }
            int l;double x0,y0,x1,y1;
            if(!(s>>l>>x0>>y0)||l<0)error();
            if(op=="node"){nets[k].pins.push_back({l,x0,y0,x0,y0,true});continue;}
            if((op!="pad"&&op!="block")||!(s>>x1>>y1))error();
            if(x0>x1)swap(x0,x1);
            if(y0>y1)swap(y0,y1);
            fixed.push_back({k,l,x0,y0,x1,y1,0,false,op=="pad",false});
            if(op=="pad")nets[k].pins.push_back({l,x0,y0,x1,y1,false});
        }
        if(!(w>0&&h>0))throw runtime_error("Missing board W H");
        if(o.edge<0)o.edge=o.clearance;
        if(o.inset<0||o.grid<.01||o.grid>.5||o.clearance<0||o.edge<0||o.drill<=0||o.diam<=o.drill||
           o.passes<=0||o.maxExpand<=0||o.weight<1||o.viaCost<.01||o.bend<0||
           o.layers.empty()||o.layers.size()>16||set<int>(o.layers.begin(),o.layers.end()).size()!=o.layers.size()||
           *min_element(o.layers.begin(),o.layers.end())<=0)
            throw runtime_error("Invalid routing options");
        if((w/o.grid+1)*(h/o.grid+1)*o.layers.size()>35000000)
            throw runtime_error("Board is too large for selected grid. Increase --grid or reduce --layers.");
    }
};
struct Failure {int net,index;string why;};
struct Result {
    vector<Shape> wires;
    vector<Failure> failures;
    int broken=0,vias=0;
    double length=0;
    auto score(double viaCost)const { return make_tuple(failures.size(),broken,length+viaCost*vias+wires.size()*.05); }
};
struct Mask {double width=0;vector<Owner> cell;};
struct Grid {
    Case& c; Options& o; double g;int nx,ny,nz,area,total;
    vector<Mask> masks;
    vector<Owner> barrel;
    vector<int> layerCost;
    vector<Shape> geometry;
    int layerIndex(int layer)const{
        auto it=find(o.layers.begin(),o.layers.end(),layer);
        return it==o.layers.end()?-1:int(it-o.layers.begin());
    }
    explicit Grid(Case& input):c(input),o(input.o),g(o.grid),nx(int(floor(c.w/g+EPS))+1),
        ny(int(floor(c.h/g+EPS))+1),nz(int(o.layers.size())),area(nx*ny),total(area*nz),barrel(area){
        for(int l:o.layers)layerCost.push_back(l==1?1000:l==2?1100:1160);
    }
    int encode(int x,int y,int z)const{return z*area+y*nx+x;}
    int X(int i)const{return i%nx;}
    int Y(int i)const{return (i%area)/nx;}
    int Z(int i)const{return i/area;}
    XY xy(int i)const{return {X(i)*g,Y(i)*g};}
    // Owner-specific obstacles merge into one map. A conflict between two owners
    // blocks everyone. A foreign trace can never use a cell reserved by a pad.
    static void mark(Owner& q,int value){if(q==0)q=Owner(value);else if(q!=value)q=-1;}
    void boundary(vector<Owner>& b,double radius,int layers){
        double d=radius+o.edge;
        for(int y=0;y<ny;y++)for(int x=0;x<nx;x++)
            if(x*g<d-EPS||y*g<d-EPS||x*g>c.w-d+EPS||y*g>c.h-d+EPS)b[y*nx+x]=-1;
        for(int z=1;z<layers;z++)copy_n(b.begin(),area,b.begin()+z*area);
    }
    void draw(const Shape& s,vector<Owner>& b,double radius,bool viaMask){
        int first=0,last=viaMask?1:nz;
        if(!viaMask&&s.layer!=0){first=layerIndex(s.layer);if(first<0)return;last=first+1;}
        // For trace rasterization use the half-step diagonal sagitta bound.
        // A closest point in the interior of a grid segment is no farther
        // than g/sqrt(2) along that segment from an endpoint.
        double need=s.r+radius+o.clearance;
        double bound2=need*need+(viaMask?0.:.5*g*g);
        double bound=sqrt(bound2);
        int lowY=max(0,int(ceil((min(s.y0,s.y1)-bound)/g-EPS)));
        int highY=min(ny-1,int(floor((max(s.y0,s.y1)+bound)/g+EPS)));
        double xlo=min(s.x0,s.x1)-bound,xhi=max(s.x0,s.x1)+bound;
        for(int y=lowY;y<=highY;y++){
            double xl=xlo,xh=xhi;
            if(s.segment&&abs(s.y1-s.y0)>EPS){
                double p=(s.x1-s.x0)/(s.y1-s.y0);
                double mid=s.x0+(y*g-s.y0)*p;
                double span=bound*(1+abs(p));
                xl=max(xl,mid-span);xh=min(xh,mid+span);
            }
            int lowX=max(0,int(ceil(xl/g-EPS))),highX=min(nx-1,int(floor(xh/g+EPS)));
            for(int x=lowX;x<=highX;x++){
                double d2=s.dist2(x*g,y*g);
                if(d2>bound2+1e-12)continue;
                int owner=s.owner;
                if(viaMask&&(s.via||(s.pad&&d2<=sq(radius+.13))))owner=-1;
                for(int z=first;z<last;z++)mark(b[encode(x,y,z)],owner);
            }
        }
    }
    void reset(){
        masks.clear();geometry=c.fixed;
        fill(barrel.begin(),barrel.end(),0);
        boundary(barrel,o.diam/2,1);
        for(auto& s:geometry)draw(s,barrel,o.diam/2,true);
    }
    void append(const Shape& s){
        geometry.push_back(s);
        draw(s,barrel,o.diam/2,true);
        for(auto& m:masks)draw(s,m.cell,m.width/2,false);
    }
    vector<Owner>& mask(double width){
        for(auto& m:masks)if(abs(m.width-width)<EPS)return m.cell;
        if(masks.size()>=3)masks.erase(masks.begin());
        masks.push_back({width,vector<Owner>(total)});
        auto& b=masks.back().cell;
        boundary(b,width/2,nz);
        for(auto& s:geometry)draw(s,b,width/2,false);
        return b;
    }
};
struct Access {
    vector<int> cells;
    bool stub=false;
    string why;
};
struct Box {
    int x0=10000000,y0=10000000,x1=-1,y1=-1;
    void add(int x,int y){
        x0=min(x0,x);y0=min(y0,y);x1=max(x1,x);y1=max(y1,y);
    }
    int metric(int x,int y)const{
        int dx=max(0,max(x0-x,x-x1)),dy=max(0,max(y0-y,y-y1));
        return max(dx,dy)*1000+min(dx,dy)*414;
    }
};
struct State {
    int i,f,g;
    bool operator<(const State& b)const{
        if(f!=b.f)return f>b.f;
        if(g!=b.g)return g<b.g;
        return i>b.i;
    }
};
struct Router:Grid {
    vector<int> cost,touched,tree;
    vector<uint8_t> parent,inTree;
    vector<Owner>* occ=nullptr;
    array<Box,9> boxes;
    vector<Box> target;
    vector<int> layersUsed;
    int k=0,viaPenalty=0,bendPenalty=0;
    double width=0;
    long long expanded=0;
    Result run;
    explicit Router(Case& input):Grid(input),cost(total,INT32_MAX),parent(total),inTree(total),layersUsed(nz){
        viaPenalty=int(round(o.viaCost*1000));bendPenalty=int(round(o.bend*1000));
    }
    bool freeCell(int i)const {Owner a=(*occ)[i];return a==0||a==k;}
    bool freeVia(int j)const {Owner a=barrel[j];return a==0||a==k;}
    bool stubOK(XY a,XY b,int z)const{
        double r=o.edge+width/2;
        if(a.x<r-EPS||a.y<r-EPS||a.x>c.w-r+EPS||a.y>c.h-r+EPS)return false;
        double cx=(a.x+b.x)/2,cy=(a.y+b.y)/2,delta=.5*hypot(a.x-b.x,a.y-b.y);
        for(auto& s:geometry){
            if(s.owner==k||(s.layer!=0&&s.layer!=o.layers[z]))continue;
            // Length of off-grid connector is bounded by one grid diagonal.
            if(s.dist2(cx,cy)<sq(s.r+o.clearance+width/2+delta)-EPS)return false;
        }
        return true;
    }
    Access access(const Terminal& t)const{
        Access a;int z0=0,z1=nz;
        if(t.layer!=0){z0=layerIndex(t.layer);if(z0<0){a.why="layer_disabled";return a;}z1=z0+1;}
        int lx=max(0,int(ceil(t.x0/g-EPS))),ly=max(0,int(ceil(t.y0/g-EPS)));
        int rx=min(nx-1,int(floor(t.x1/g+EPS))),ry=min(ny-1,int(floor(t.y1/g+EPS)));
        if(lx<=rx&&ly<=ry){
            // Prefer actual overlap inside the copper, avoiding corner-only contacts.
            // If an inset eliminates every candidate, retry the full pad.
            for(int trial=0;trial<2 && a.cells.empty();trial++){
                double inset=trial?0.:o.inset;
                for(int z=z0;z<z1;z++)for(int y=ly;y<=ry;y++)for(int x=lx;x<=rx;x++){
                    if(x*g<t.x0+inset-EPS||x*g>t.x1-inset+EPS||
                       y*g<t.y0+inset-EPS||y*g>t.y1-inset+EPS)continue;
                    int i=encode(x,y,z);
                    if(freeCell(i))a.cells.push_back(i);
                }
            }
        }else{
            XY p=t.center();a.stub=true;
            int x0=int(floor(p.x/g)),y0=int(floor(p.y/g));
            double best=INF;
            for(int z=z0;z<z1;z++)for(int x=x0;x<=x0+1;x++)for(int y=y0;y<=y0+1;y++){
                if(x<0||x>=nx||y<0||y>=ny)continue;
                int i=encode(x,y,z);XY q=xy(i);
                double d=sq(p.x-q.x)+sq(p.y-q.y);
                if(d+EPS<best&&freeCell(i)&&stubOK(p,q,z)){
                    a.cells.assign(1,i);best=d;
                }
            }
        }
        if(a.cells.empty())a.why="no_safe_pad_access";
        return a;
    }
    void newTree(){
        for(int i:tree)inTree[i]=0;
        tree.clear();target.clear();boxes.fill(Box{});
        fill(layersUsed.begin(),layersUsed.end(),0);
    }
    void attach(int i){
        if(inTree[i])return;
        int x=X(i),y=Y(i);
        inTree[i]=1;tree.push_back(i);layersUsed[Z(i)]=1;
        boxes[(3*x/nx)+3*(3*y/ny)].add(x,y);
    }
    void refresh(){
        target.clear();for(auto& b:boxes)if(b.x1>=0)target.push_back(b);
    }
    int estimate(int i)const{
        int x=X(i),y=Y(i),d=INT32_MAX;
        for(auto& b:target)d=min(d,b.metric(x,y));
        return int(o.weight*g*d)+(layersUsed[Z(i)]?0:viaPenalty);
    }
    int search(const vector<int>& roots,vector<int>& path,string& why){
        for(int i:touched)cost[i]=INT32_MAX;
        touched.clear();path.clear();
        priority_queue<State> q;
        for(int i:roots){
            if(!freeCell(i))continue;
            if(inTree[i]){path.push_back(i);return 0;}
            if(cost[i]==0)continue;
            cost[i]=0;parent[i]=64;touched.push_back(i);q.push({i,estimate(i),0});
        }
        int count=0;
        auto relax=[&](int next,int d,int back){
            if(cost[next]<=d)return;
            if(cost[next]==INT32_MAX)touched.push_back(next);
            cost[next]=d;parent[next]=uint8_t(back);
            q.push({next,d+estimate(next),d});
        };
        while(!q.empty()){
            State cur=q.top();q.pop();
            int i=cur.i,ret=parent[i];
            if(cur.g!=cost[i]||ret>=128)continue;
            if(inTree[i]){
                for(;;){
                    path.push_back(i);int d=parent[i]&127;
                    if(d==64)break;
                    if(d<8)i-=DX[d]+DY[d]*nx;
                    else i=(d-8)*area+i%area;
                    if(path.size()>touched.size())throw runtime_error("Invalid predecessor chain");
                }
                expanded+=count;return cur.g;
            }
            if(++count>o.maxExpand){why="search_limit";expanded+=count;return -1;}
            parent[i]|=128;
            int x=X(i),y=Y(i),z=Z(i);
            for(int v=0;v<8;v++){
                if(x+DX[v]<0||x+DX[v]>=nx||y+DY[v]<0||y+DY[v]>=ny)continue;
                int next=i+DX[v]+DY[v]*nx;
                if(!freeCell(next))continue;
                int bend=0;
                if(ret<8&&ret!=v){
                    int angle=abs(ret-v);angle=min(angle,8-angle);
                    bend=bendPenalty*(angle==1?1:angle==2?3:7);
                }
                int d=cur.g+int(round(layerCost[z]*g*((v&1)?1.41421356237:1.)))+bend;
                relax(next,d,v);
            }
            int at=i%area;
            if(nz>1&&(ret<8||ret==64)&&freeVia(at)){
                for(int zz=0;zz<nz;zz++)if(zz!=z){
                    int next=at+area*zz;
                    if(freeCell(next))relax(next,cur.g+viaPenalty,8+z);
                }
            }
        }
        expanded+=count;why="no_path";return -1;
    }
    bool routeTo(const Access& a,vector<int>& path,string& why){
        // A new via may not overlap another via on the same trial branch.
        vector<pair<int,Owner>> restore;
        bool success=false;
        for(int attempt=0;attempt<8;attempt++){
            if(search(a.cells,path,why)<0)break;
            vector<int> vias;
            int conflict=-1;
            for(size_t n=1;n<path.size();n++)if(Z(path[n])!=Z(path[n-1])){
                int p=path[n]%area;
                for(int other:vias)if(sq((X(p)-X(other))*g)+sq((Y(p)-Y(other))*g)<sq(o.diam+o.clearance)-EPS){
                    conflict=p;break;
                }
                if(conflict>=0)break;
                vias.push_back(p);
            }
            if(conflict<0){success=true;break;}
            why="via_spacing";
            restore.emplace_back(conflict,barrel[conflict]);barrel[conflict]=-1;
        }
        for(auto& item:restore)barrel[item.first]=item.second;
        return success;
    }
    void segment(int z,XY a,XY b){
        double len=hypot(a.x-b.x,a.y-b.y);
        if(len<EPS)return;
        Shape s{k,o.layers[z],a.x,a.y,b.x,b.y,width/2,true,false,false};
        run.length+=len;run.wires.push_back(s);append(s);
    }
    void drill(int i){
        XY p=xy(i);Shape s{k,0,p.x,p.y,p.x,p.y,o.diam/2,true,false,true};
        run.vias++;run.wires.push_back(s);append(s);
        for(int z=0;z<nz;z++)attach(z*area+i%area);
    }
    void commit(const vector<int>& path){
        for(int p:path)attach(p);
        for(size_t i=1;i<path.size();){
            int a=path[i-1],b=path[i];
            if(Z(a)!=Z(b)){drill(a);i++;continue;}
            int delta=b-a;
            while(i+1<path.size()&&path[i+1]-path[i]==delta)i++;
            segment(Z(a),xy(a),xy(path[i]));i++;
        }
    }
    void connect(int id,int pass){
        k=id;auto& net=c.nets[k];width=net.width;occ=&mask(width);newTree();
        int n=int(net.pins.size());
        if(n==0){run.failures.push_back({k,-1,"missing_endpoints"});return;}
        vector<Access> ports;
        vector<uint8_t> done(n);int start=-1;
        for(int j=0;j<n;j++){
            ports.push_back(access(net.pins[j]));
            if(ports[j].cells.empty()){
                run.failures.push_back({k,j,ports[j].why});done[j]=1;continue;
            }
            if(start<0||ports[j].cells.size()>ports[start].cells.size())start=j;
        }
        if(start<0)return;
        if(pass%3!=0){
            int v=(pass*13+k*7)%n;
            while(done[v])v=(v+1)%n;
            start=v;
        }
        auto addPort=[&](int j){
            auto& a=ports[j];
            if(a.stub&&n>=2){
                int i=a.cells.front();segment(Z(i),net.pins[j].center(),xy(i));
            }
            for(int i:a.cells)attach(i);
            done[j]=1;
        };
        addPort(start);
        vector<int> path;
        for(;;){
            refresh();int best=-1,bestD=INT32_MAX;
            for(int j=0;j<n;j++)if(!done[j]){
                auto& a=ports[j].cells;
                int d=INT32_MAX;
                int stride=max(1,int(a.size())/48);
                for(int m=0;m<int(a.size());m+=stride)d=min(d,estimate(a[m]));
                if(d<bestD){bestD=d;best=j;}
            }
            if(best<0)break;
            string why;
            if(!routeTo(ports[best],path,why)){
                run.failures.push_back({k,best,why});done[best]=1;continue;
            }
            commit(path);addPort(best);
        }
    }
    Result solve(){
        vector<int> order;
        for(int j=1;j<int(c.nets.size());j++){
            auto& net=c.nets[j];
            if(net.width<=0)continue;
            order.push_back(j);
            double lx=INF,ly=INF,hx=-INF,hy=-INF;
            for(auto& pin:net.pins){
                XY p=pin.center();lx=min(lx,p.x);hx=max(hx,p.x);ly=min(ly,p.y);hy=max(hy,p.y);
            }
            net.priority=(hx-lx+hy-ly)/sqrt(max(1.,double(net.pins.size())-1));
            if(net.pins.size()>8)net.priority+=20;
        }
        vector<int> bias(c.nets.size());
        Result best;
        for(int pass=0;pass<o.passes;pass++){
            stable_sort(order.begin(),order.end(),[&](int a,int b){
                if(bias[a]!=bias[b])return bias[a]>bias[b];
                return c.nets[a].priority<c.nets[b].priority;
            });
            reset();run=Result{};expanded=0;
            for(int j:order){
                size_t before=run.failures.size();
                connect(j,pass);
                if(run.failures.size()>before){run.broken++;bias[j]+=pass+1;}
                if(o.verbose)cerr<<"  "<<c.nets[j].name<<" failures="<<run.failures.size()-before<<" expanded="<<expanded<<"\n";
            }
            if(o.verbose)cerr<<"Pass "<<pass+1<<": "<<run.failures.size()<<" failures, "<<run.vias<<" vias, "<<run.length<<" mm\n";
            if(!pass||run.score(o.viaCost)<best.score(o.viaCost))best=move(run);
            if(best.failures.empty())break;
        }
        return best;
    }
};
void output(const Case& c,const Result& r){
    cout<<fixed<<setprecision(6);
    for(auto& s:r.wires){
        string name=c.nets[s.owner].name;
        if(s.via)cout<<"via "<<name<<" "<<s.x0<<" "<<s.y0<<" "<<c.o.drill<<" "<<s.r*2<<"\n";
        else cout<<"line "<<name<<" "<<s.layer<<" "<<s.x0<<" "<<s.y0<<" "<<s.x1<<" "<<s.y1<<" "<<s.r*2<<"\n";
    }
    for(auto& f:r.failures){
        auto& net=c.nets[f.net];
        cout<<"fail "<<net.name<<" "<<f.why;
        if(f.index>=0){auto& t=net.pins[f.index];auto p=t.center();
            cout<<" pin="<<f.index+1<<" layer="<<t.layer<<" x="<<p.x<<" y="<<p.y;}
        cout<<"\n";
    }
}
int main(int argc,char** argv){
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    try{
        Case c;auto& o=c.o;
        for(int i=1;i<argc;i++){
            string flag=argv[i];
            auto val=[&](){if(++i>=argc)throw runtime_error("Missing value: "+flag);return string(argv[i]);};
            if(flag=="--grid")o.grid=stod(val());
            else if(flag=="--clearance")o.clearance=stod(val());
            else if(flag=="--edge")o.edge=stod(val());
            else if(flag=="--drill")o.drill=stod(val());
            else if(flag=="--diameter")o.diam=stod(val());
            else if(flag=="--inset")o.inset=stod(val());
            else if(flag=="--via-cost")o.viaCost=stod(val());
            else if(flag=="--bend")o.bend=stod(val());
            else if(flag=="--weight")o.weight=stod(val());
            else if(flag=="--passes")o.passes=stoi(val());
            else if(flag=="--max-expand")o.maxExpand=stoi(val());
            else if(flag=="--strict")o.strict=true;
            else if(flag=="--verbose")o.verbose=true;
            else if(flag=="--layers"){
                string t=val();replace(t.begin(),t.end(),',',' ');istringstream s(t);int l;
                o.layers.clear();while(s>>l)o.layers.push_back(l);
            }else if(flag=="--help"){
                cout<<"router [--grid .1] [--clearance .16] [--edge .16] [--layers 1,2,15,16] "
                    <<"[--passes 3] [--max-expand 500000] [--drill .3] [--diameter .6] "
                    <<"[--inset .065] [--via-cost 3] [--bend .22] [--weight 1.25] [--strict] [--verbose]\n";
                return 0;
            }else throw runtime_error("Unknown option: "+flag);
        }
        c.read(cin);
        Router router(c);
        Result r=router.solve();output(c,r);
        return o.strict&&!r.failures.empty()?1:0;
    }catch(exception& e){cerr<<"Router error: "<<e.what()<<"\n";return 2;}
}

