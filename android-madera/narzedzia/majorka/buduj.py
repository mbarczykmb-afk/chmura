import json,math,datetime,pyarrow.parquet as pq,shapely.wkb as W,re,sys,collections
from trasy import *; from def_ import R; from opisy import O
sys.path.insert(0,'/home/user/chmura/android-madera/narzedzia')
src=open('/home/user/chmura/android-madera/narzedzia/zbuduj_szlaki.py').read()
ns={}; a=src.index('def geo'); b=src.index('def ifcn'); exec("import html,json,math,re\nfrom pathlib import Path\nD=Path('.')\n"+src[a:b],ns)
koduj,upros,geotr=ns['koduj'],ns['upros'],ns['trasa']
PK=[];BUS=[]
for x in pq.read_table('infrastructure.parquet',columns=['class','names','geometry','source_tags']).to_pylist():
    if x['class'] not in('parking','bus_stop'): continue
    t=dict(x['source_tags'] or []); c=W.loads(x['geometry']).centroid; n=(x['names'] or {}).get('primary') or ''
    if x['class']=='bus_stop': BUS.append((c.y,c.x,n)); continue
    if t.get('access') in('private','no','permit','customers','employees','delivery') : continue
    PK.append((c.y,c.x,n,t))
DR=[]
for v in G.values():
    for _,e,o in v:
        if o==0 and e[4] and e[2] in('primary','secondary','tertiary','unclassified','residential','service','track','living_street','pedestrian'): DR.append((e[7][len(e[7])//2],e[4],e[7]))
sD=collections.defaultdict(list)
for d in DR:
    for q in d[2]: sD[(int(q[0]*300),int(q[1]*300))].append((q,d[1]))
MJ=[(n[4],n[5],n[0]) for n in json.load(open('nazwy.json')) if n[3]=='bus_stop']
def droga_przy(p):
    x,y=int(p[0]*300),int(p[1]*300); k=[(odl(q,p),n) for a in(-1,0,1) for b in(-1,0,1) for q,n in sD[(x+a,y+b)] if not re.match(r'(?i)(GR|T[úu]nel|Pont)',n)]
    m=min(k,default=(999,'')); return m[1][:1].upper()+m[1][1:] if m[0]<130 else ''
def wies(p):
    m=min(((odl(p,(a,b)),re.search(r'\(([^)]*)\)',n)) for a,b,n in MJ if '(' in n),key=lambda z:z[0]); return m[1][1] if m[0]<1500 else ''
OP={'surface':'Parking','street_side':'Miejsca przy drodze','lane':'Miejsca przy drodze','layby':'Zatoka przy drodze','underground':'Parking podziemny','multi-storey':'Parking piętrowy'}
def parkingi(p):
    w=[]
    for d,(la,lo,n,t) in sorted((odl(p,(x[0],x[1])),x) for x in PK if abs(x[0]-p[0])<.01 and abs(x[1]-p[1])<.012) if True else []:
        if d>700 or any(odl((la,lo),(y['lat'],y['lon']))<60 for y in w): continue
        w.append({'nazwa':n or OP.get(t.get('parking'),'Parking'),'droga':droga_przy((la,lo)),'miejscowosc':wies((la,lo)),'lat':round(la,5),'lon':round(lo,5),'m':round(d/10)*10,**({'platny':True} if t.get('fee') not in(None,'no') else {}),**({'miejsc':int(t['capacity'])} if (t.get('capacity') or '').isdigit() else {})})
        if len(w)==3: break
    return w
def przyst(p):
    m=min((odl(p,(a,b)),n,a,b) for a,b,n in BUS); return {'nazwa':m[1] or 'Przystanek','lat':round(m[2],5),'lon':round(m[3],5),'m':round(m[0]/10)*10} if m[0]<1200 else None
def czas(km,up,dn,trail):
    if trail: return round((km+up/100)/8*60/5)*5
    h=km/4; v=up/400+dn/600; return round((max(h,v)+min(h,v)/2)*60/10)*10
lista=[]
for k,(n,s,m,pkt,typ) in R.items():
    if k=='S23': continue
    if k=='S16':
        odc,prof,L=geotr(16358016); g=[q for o in odc for q in o]
        if odl(g[0],(39.8222,2.8845))>odl(g[-1],(39.8222,2.8845)): odc=[o[::-1] for o in odc[::-1]]; g=g[::-1]
        L=sum(odl(a,b) for o in odc for a,b in zip(o,o[1:])); pr,up,dn,_=profil(g); typ='raz'
    else:
        r,_=trasa(pkt,typ=='petla',k=='S3'); g=r['g']; odc=[g]; pr,up,dn,L=profil(g)
    tam=typ=='tam'; up2,dn2=(up+dn,up+dn) if tam else (up,dn); km=L/1000; trail=k[0]=='T'; tr,op,rady,opl=O[k]
    if k=='S15': up2=60; pr=[]
    if len(pr)>90: kr=(len(pr)-1)/89; pr=[pr[round(i*kr)] for i in range(90)]
    st=(g[0]); en=g[-1]
    z={'id':'maj-'+k.lower(),'ref':k[0]+' '+k[1:],'rodzaj':'trail' if trail else 'pieszy','nazwa':n,'km':round(km,1),'tamIzPowrotem':tam,'petla':typ=='petla','czasMin':czas(km*(2 if tam else 1),up2,dn2,trail),'przewyzszenie':round(up2/10)*10,'trudnosc':tr,'start':s,'meta':m,'opis':op,'rady':rady,'oplata':opl,'otwarty':True,'slad':[koduj(upros(o,3)) for o in odc],'profil':pr,'osm':0}
    a=parkingi(st) if k!='S3' else parkingi((39.5811,2.3500))
    if k=='S3': z['dojscie']='Trasa zaczyna się na wyspie. Dopłyniesz tam łodzią z przystani w Sant Elm; niżej są parkingi w Sant Elm.'
    b=parkingi(en) if not tam and typ!='petla' else []; bs=przyst(st)
    if a: z['parkingi']=a
    if b: z['parkingiMeta']=b
    if bs: z['przystanek']=bs
    lista.append(z); print(z['ref'],n,z['km'],'km',typ,z['czasMin'],'min +',z['przewyzszenie'],'| P',[(q['droga'],q['miejscowosc'],q['m']) for q in a][:2],'| bus',bs and (bs['nazwa'],bs['m']))
inne=[]; ids=json.load(open('dane/ids.json')); d=json.load(open('dane/r/16358020.json')); byly=set()
for i,x in list(ids.items())+list(d['subroutes'].items()):
    if not x.get('name') or int(i) in(16358020,18662661,18694881,7259660,22790117,16358016,443612,20078892,13673146): continue
    try: odc,prof,m=geotr(int(i))
    except Exception as e: print('pomijam',i,e); continue
    if m<600: continue
    n=x['name'].replace('Ruta de Pedra en Sec: ','GR 221: ').replace('Ruta de Pedra en sec: ','GR 221: ').replace('Stage','etap').replace('Variant','wariant').replace('stretch ','').replace('pass to','przełęcz')
    if n in byly: continue
    byly.add(n); g=[q for o in odc for q in o]; pr,up,dn,L=profil(g); 
    if len(pr)>90: kr=(len(pr)-1)/89; pr=[pr[round(q*kr)] for q in range(90)]
    z={'id':f'osm-{i}','ref':'','nazwa':n,'km':round(m/1000,1),'slad':[koduj(o) for o in odc],'profil':pr,'osm':int(i)}
    a=parkingi(odc[0][0]); 
    if a: z['parkingi']=a
    inne.append(z)
inne.sort(key=lambda t:(not t['nazwa'].startswith('GR 221'),t['nazwa']))
json.dump({'stan':datetime.date.today().isoformat(),'pr':lista,'inne':inne},open('szlaki.json','w'),ensure_ascii=False,separators=(',',':'))
import os; print(len(lista),len(inne),os.path.getsize('szlaki.json')//1024,'KB')
