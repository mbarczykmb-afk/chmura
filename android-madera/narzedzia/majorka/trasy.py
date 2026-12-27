import pickle,heapq,math,sys,json,gzip,struct,collections
from graf_f import odl
G,P=pickle.load(open('graf.pkl','rb'))
KOMP={}
def _komp():
    r=0
    for i in P:
        if i in KOMP: continue
        st=[i]; KOMP[i]=r; n=0
        while st:
            u=st.pop(); n+=1
            for v,e,_ in G.get(u,[]):
                if not e[5] and v not in KOMP: KOMP[v]=r; st.append(v)
        ROZ[r]=n; r+=1
ROZ={}; _komp()
siat=collections.defaultdict(list)
for i,p in P.items(): siat[(int(p[0]*200),int(p[1]*200))].append(i)
GL=max(ROZ,key=ROZ.get)
def blisko(p,wyspa=False):
    x,y=int(p[0]*200),int(p[1]*200); k=[i for a in range(-3,4) for b in range(-3,4) for i in siat[(x+a,y+b)] if (KOMP[i]!=GL and ROZ[KOMP[i]]>=6 if wyspa else KOMP[i]==GL)]
    return min(k,key=lambda i:odl(P[i],p)) if k else None
def droga(a,b,kara=None):
    D={a:0}; Q=[(0,a)]; S={}; cel=P[b]
    while Q:
        f,u=heapq.heappop(Q)
        if u==b: break
        if f-odl(P[u],cel)>D[u]+1: continue
        for v,e,o in G[u]:
            if e[5]: continue
            c=D[u]+e[0]*e[1]*(kara.get(e[3],1) if kara else 1)
            if c<D.get(v,1e18): D[v]=c; S[v]=(u,e,o); heapq.heappush(Q,(c+odl(P[v],cel),v))
    if b not in D: return None
    w=[]; u=b
    while u!=a: p,e,o=S[u]; w.append((e,o)); u=p
    return w[::-1]
H={}
for n in ('N39E002','N39E003'):
    d=gzip.open(n+'.hgt.gz').read(); N=int(math.sqrt(len(d)/2)); H[n]=(N,struct.unpack('>%dh'%(N*N),d))
def wys(p):
    n='N39E%03d'%int(p[1]); N,h=H[n]; r=(1-(p[0]-39))*(N-1); c=(p[1]-int(p[1]))*(N-1); i,j=min(int(r),N-2),min(int(c),N-2); a,b=r-i,c-j
    q=[max(0,h[i*N+j]),max(0,h[i*N+j+1]),max(0,h[(i+1)*N+j]),max(0,h[(i+1)*N+j+1])]
    return q[0]*(1-a)*(1-b)+q[1]*(1-a)*b+q[2]*a*(1-b)+q[3]*a*b
def trasa(pkt,petla=False,wyspa=False):
    ids=[blisko(p,wyspa) for p in pkt]; odst=[round(odl(P[i],p)) for i,p in zip(ids,pkt)]; g=[]; uz={}; naw=collections.Counter(); pr=0; naz=collections.Counter()
    for a,b in zip(ids,ids[1:]):
        w=droga(a,b,uz)
        if w is None: return None,odst
        for e,o in w:
            t=e[7][::-1] if o else e[7]; g+= t if not g else t[1:]; naw[e[2]]+=e[0]; pr+=e[0] if e[6] else 0; naz[e[4]]+=e[0]
            if petla: uz[e[3]]=2.2
    return dict(g=g,naw=naw,pryw=pr,nazwy=naz),odst
def profil(g):
    d=[0]
    for a,b in zip(g,g[1:]): d.append(d[-1]+odl(a,b))
    L=d[-1]; n=max(2,int(L/30)); pr=[]; i=0
    for k in range(n+1):
        t=L*k/n
        while i<len(d)-2 and d[i+1]<t: i+=1
        q=(t-d[i])/((d[i+1]-d[i]) or 1); p=(g[i][0]+(g[i+1][0]-g[i][0])*q,g[i][1]+(g[i+1][1]-g[i][1])*q); pr.append([t,wys(p)])
    s=[sum(x[1] for x in pr[max(0,k-3):k+4])/len(pr[max(0,k-3):k+4]) for k in range(len(pr))]
    up=dn=0; ref=s[0]
    for v in s:
        if v-ref>6: up+=v-ref; ref=v
        elif ref-v>6: dn+=ref-v; ref=v
    return [[round(a[0]),round(b)] for a,b in zip(pr,s)],round(up),round(dn),L
