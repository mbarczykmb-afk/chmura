import json,math,pyarrow.parquet as pq,shapely.wkb as W,unicodedata
from miejsca_def import M
def pr(s): return ''.join(c for c in unicodedata.normalize('NFD',s.lower()) if unicodedata.category(c)!='Mn').replace("’","'").replace("´","'")
def wcz(k):
    o=[]
    for f in ('land','infrastructure','place'):
        for x in pq.read_table(k+f+'.parquet',columns=['names','geometry']+(['class'] if f!='place' else ['basic_category','confidence'])).to_pylist():
            n=(x['names'] or {}).get('primary')
            if n: g=W.loads(x['geometry']); c=g.centroid; o.append((pr(n),n,c.y,c.x,f,x.get('class') or x.get('basic_category'),x.get('confidence') or 1))
    return o
W_={}
for w,k in (('majorka',''),('madera','mad/')):
    N=wcz(k); W_[w]=[]
    for i,(n,kat,(la,lo),q,op) in enumerate(M[w]):
        kl=math.cos(math.radians(la)); best=None
        for j,s in enumerate(q):
            c=[(math.hypot(x[2]-la,(x[3]-lo)*kl)*111195+(0 if x[4]!='place' else 150)+(1-x[6])*600+j*250,x) for x in N if s in x[0]]
            c=[y for y in c if y[0]<3500]
            if c: m=min(c,key=lambda y:y[0]); best=m if not best or m[0]<best[0] else best
        U={'Capocorb Vell':(39.39826,2.82478),'Ogrody Alfàbia':(39.71671,2.69178),'Mercado dos Lavradores':(32.64866,-16.90349),'Curral das Freiras':(32.7200,-16.9700)}
        if n in U: W_[w].append((n,kat,*U[n],op)); continue
        if best: x=best[1]; d=round(math.hypot(x[2]-la,(x[3]-lo)*kl)*111195); W_[w].append((n,kat,round(x[2],5),round(x[3],5),op)); 0
        else: W_[w].append((n,kat,la,lo,op)); print(w[:3],n,'<= BRAK')
for w in W_: W_[w]=[dict(id=f'{w[:3]}-{i+1}',nazwa=a,kategoria=b,lat=c,lon=d,opis=e) for i,(a,b,c,d,e) in enumerate(W_[w])]
print({w:len(v) for w,v in W_.items()})
json.dump(W_,open('miejsca.json','w'),ensure_ascii=False)
