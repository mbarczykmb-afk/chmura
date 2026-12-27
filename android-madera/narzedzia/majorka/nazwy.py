import pyarrow.parquet as pq, shapely.wkb as W, json, unicodedata
def pr(s): return ''.join(c for c in unicodedata.normalize('NFD',s.lower()) if unicodedata.category(c)!='Mn').replace("’","'")
out=[]
for f in ('land','infrastructure','place','segment'):
    cols=['subtype','class','names','geometry'] if f!='place' else ['names','geometry','basic_category','confidence']
    if f=='land': cols.append('elevation')
    for x in pq.read_table(f+'.parquet',columns=cols).to_pylist():
        if not x['names'] or not x['names'].get('primary'): continue
        g=W.loads(x['geometry']); c=g.centroid if g.geom_type!='LineString' else g.interpolate(.5,normalized=True)
        out.append((x['names']['primary'],pr(x['names']['primary']),f,x.get('class') or x.get('basic_category'),round(c.y,5),round(c.x,5),x.get('elevation')))
json.dump(out,open('nazwy.json','w'),ensure_ascii=False); print(len(out))
