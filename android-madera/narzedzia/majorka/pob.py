import json,subprocess,os,math,concurrent.futures as cf
def g(u,p):
    for _ in range(3):
        if os.path.exists(p) and os.path.getsize(p)>=20:
            try: json.load(open(p)); return
            except ValueError: pass
        subprocess.run(['curl','-s','-m','40','-A','MojaMajorka-narzedzia/1','-f','-o',p,u])
os.makedirs('dane/r',exist_ok=True)
X=lambda lo: lo*111319.4908
Y=lambda la: math.log(math.tan(math.pi/4+math.radians(la)/2))*6378137
los=[2.3,2.5,2.65,2.75,2.85,2.95,3.1,3.3,3.5]; las=[39.24,39.55,39.68,39.76,39.84,39.98]
z=[(f'https://hiking.waymarkedtrails.org/api/v1/list/by_area?bbox={X(a)},{Y(c)},{X(b)},{Y(d)}&limit=100',f'dane/b_{a}_{c}.json') for a,b in zip(los,los[1:]) for c,d in zip(las,las[1:])]
with cf.ThreadPoolExecutor(4) as e: list(e.map(lambda q:g(*q),z))
ids={}
for u,p in z:
    if os.path.exists(p):
        r=json.load(open(p))['results']
        if len(r)>=100: print('PELNE',p)
        for x in r:
            if x['type']=='relation': ids[x['id']]=x
json.dump(ids,open('dane/ids.json','w'),ensure_ascii=False)
def f(k):
    B=f'https://hiking.waymarkedtrails.org/api/v1/details/relation/{k}'; g(B,f'dane/r/{k}.json'); g(B+'/way-elevation',f'dane/r/{k}.ele.json')
with cf.ThreadPoolExecutor(5) as e: list(e.map(f,ids))
print(len(ids))
for k,x in sorted(ids.items(),key=lambda q:(q[1].get('group',''),q[1].get('ref',''),q[1].get('name',''))):
    try: d=json.load(open(f'dane/r/{k}.json')); m=round((d.get('mapped_length') or d.get('official_length') or 0)/1000,1); t=d.get('tags',{})
    except Exception: m='?'; t={}
    print(k,x.get('group'),x.get('ref'),'|',x.get('name'),'|',m,'km','|',t.get('operator',''),t.get('network',''),t.get('website','')[:50])
