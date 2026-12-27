import pyarrow.parquet as pq, shapely.wkb as W, math, pickle, collections
KL=math.cos(math.radians(39.65))*111320
def odl(a,b): return math.hypot((a[0]-b[0])*111195,(a[1]-b[1])*KL)
# koszt za metr: chętnie ścieżki, niechętnie szosy
W8={'path':1,'footway':1,'steps':1.05,'track':1.05,'bridleway':1,'pedestrian':1,'cycleway':1.1,'living_street':1.3,'service':1.35,'unclassified':1.5,'residential':1.45,'unknown':1.4,'tertiary':1.9,'secondary':2.8,'primary':3.5}
G=collections.defaultdict(list); P={}; n=0; zak=0
for x in pq.read_table('segment.parquet').to_pylist():
    k=x['class']
    if x['subtype']!='road' or k not in W8: continue
    g=[(c[1],c[0]) for c in W.loads(x['geometry']).coords]
    zakaz=pryw=False
    for r in x['access_restrictions'] or []:
        w=r.get('when') or {}; m=w.get('mode') or []; u=w.get('using') or []
        if w.get('heading') and 'foot' not in m: continue
        if r['access_type']=='denied':
            if 'foot' in m or (not m and not u and not (w.get('recognized') or [])): zakaz=True
        if r['access_type']=='allowed' and ('as_private' in u) : pryw=True
    for r in x['access_restrictions'] or []:
        if r['access_type'] in('allowed','designated') and 'foot' in ((r.get('when') or {}).get('mode') or []): zakaz=False
    d=[0]
    for a,b in zip(g,g[1:]): d.append(d[-1]+odl(a,b))
    if d[-1]<=0: continue
    cs=sorted(x['connectors'] or [],key=lambda c:c['at'])
    def pt(at):
        t=at*d[-1]
        for i in range(len(d)-1):
            if d[i+1]>=t: q=(t-d[i])/((d[i+1]-d[i]) or 1); return (g[i][0]+(g[i+1][0]-g[i][0])*q,g[i][1]+(g[i+1][1]-g[i][1])*q)
        return g[-1]
    for a,b in zip(cs,cs[1:]):
        A,B=a['at']*d[-1],b['at']*d[-1]
        if B-A<=0: continue
        pts=[pt(a['at'])]+[g[i] for i in range(len(g)) if A+.01<d[i]<B-.01]+[pt(b['at'])]
        P[a['connector_id']]=pts[0]; P[b['connector_id']]=pts[-1]
        e=(B-A,W8[k],k,x['id'],(x['names'] or {}).get('primary'),zakaz,pryw,pts)
        G[a['connector_id']].append((b['connector_id'],e,0)); G[b['connector_id']].append((a['connector_id'],e,1)); n+=1; zak+=zakaz
pickle.dump((dict(G),P),open('graf.pkl','wb')); print(len(P),n,'zakaz',zak)
