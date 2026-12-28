import re,sys
src=open('trasy.py').read().replace("gzip.open(n","gzip.open('mapy/'+n").replace("graf.pkl","graf_r.pkl")
exec(src)
R=[('rower-formentor','Przylądek Formentor',[(39.9060,3.0810),(39.9617,3.2125)],1),
('rower-sa-calobra','Sa Calobra z klasztoru Lluc',[(39.8213,2.8846),(39.8500,2.7990)],1),
('rower-puig-major','Puig Major z Port de Sóller',[(39.7950,2.6950),(39.7663,2.7153),(39.7870,2.7960)],1),
('rower-randa','Klasztor Cura na górze Randa',[(39.4905,2.8910),(39.5262,2.9128),(39.5269,2.9262)],1),
('rower-sant-salvador','Sant Salvador z Felanitx',[(39.4690,3.1480),(39.4555,3.1860)],1),
('rower-coll-soller','Coll de Sóller z Bunyoli',[(39.6965,2.6990),(39.7663,2.7153)],1),
('rower-orient','Pętla przez Orient i Alaró',[(39.6965,2.6990),(39.7330,2.7730),(39.7046,2.7911),(39.6506,2.7740),(39.6965,2.6990)],2),
('rower-tramuntana','Wybrzeże Tramuntany z Magaluf',[(39.5112,2.5374),(39.5750,2.4200),(39.6530,2.4820),(39.6870,2.5140),(39.6690,2.5790),(39.6230,2.6060),(39.5650,2.5060),(39.5112,2.5374)],2),
('rower-andratx','Port d’Andratx z Magaluf',[(39.5112,2.5374),(39.5380,2.4500),(39.5430,2.4290),(39.5440,2.3900),(39.5750,2.4200),(39.5650,2.5060),(39.5112,2.5374)],2),
('rower-zatoka','Promenadą wzdłuż zatoki Palmy',[(39.5665,2.6480),(39.5600,2.6680),(39.5030,2.7520)],1)]
