import sys,time,os,pyarrow as pa,pyarrow.dataset as ds,pyarrow.fs as fs,pyarrow.compute as pc,pyarrow.parquet as pq
from urllib.parse import urlparse
p=urlparse(os.environ.get('HTTPS_PROXY') or os.environ['https_proxy'])
S=fs.S3FileSystem(anonymous=True,region='us-west-2',proxy_options={'scheme':p.scheme,'host':p.hostname,'port':p.port,**({'username':p.username,'password':p.password} if p.username else {})},tls_ca_file_path='/root/.ccr/ca-bundle.crt') if 'tls_ca_file_path' in fs.S3FileSystem.__init__.__doc__ or True else None
theme,typ=sys.argv[1:3]; B=(2.30,39.24,3.50,39.98); t0=time.time()
d=ds.dataset(f'overturemaps-us-west-2/release/2026-12-16.0/theme={theme}/type={typ}/',filesystem=S,format='parquet')
f=(pc.field('bbox','xmin')<B[2])&(pc.field('bbox','xmax')>B[0])&(pc.field('bbox','ymin')<B[3])&(pc.field('bbox','ymax')>B[1])
t=d.to_table(filter=f); pq.write_table(t,f'{typ}.parquet'); print(typ,t.num_rows,round(time.time()-t0),'s',t.column_names)
