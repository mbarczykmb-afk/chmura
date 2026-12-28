import sys,io,contextlib
b=open('buduj.py').read(); exec(b[:b.index('lista=[]')])          # parkingi, przystanki, kodowanie
exec(open('rower.py').read().split("if __name__")[0])
OP={'rower-formentor':(2,'Port de Pollença','Latarnia Formentor',"Klasyk wyspy: serpentyny do Mirador es Colomer, sosnowe lasy nad Cala Pi de la Posada i tunel tuż przed latarnią. Droga stale faluje, więc powrót też ma sporo podjazdów.","Latem wjazd aut na przylądek jest ograniczony, a zasady zmieniają się co roku. Rano jest pusto i bez wiatru. Weź światło do tunelu i wodę."),
'rower-sa-calobra':(3,'Klasztor Lluc','Port de sa Calobra',"Najsłynniejszy podjazd Majorki. Z przełęczy Coll dels Reis droga spada 26 zakrętami do morza, a jeden z nich przechodzi pod sobą samym (węzeł „krawat”). Jedynym powrotem jest wspinaczka z powrotem: niecałe 10 km i około 670 m w pionie.","Zjedź wcześnie, zanim ruszą autokary, czyli przed 10:00. Na dole uzupełnij wodę."),
'rower-puig-major':(3,'Port de Sóller','Zbiornik Cúber',"Najdłuższy podjazd wyspy: od poziomu morza przez Sóller i punkt widokowy Ses Barques do tunelu Monnàber pod Puig Major, ponad 850 m w górę. Za tunelem czekają jeziora Cúber i Gorg Blau.","Tunel ma kilkaset metrów, potrzebne jest światło z przodu i z tyłu. Na zjazd weź kurtkę, na górze bywa o 10°C chłodniej."),
'rower-randa':(2,'Llucmajor','Santuari de Cura',"Samotna góra na środku równiny z trzema klasztorami. Z miasteczka Randa około 5 km równego podjazdu, a z tarasu przy Cura widać prawie całą wyspę.","Dobry pierwszy podjazd, bo nachylenie jest równe. Na górze działa kawiarnia."),
'rower-sant-salvador':(2,'Felanitx','Santuari de Sant Salvador',"Krótki i widokowy podjazd serpentynami na 509 m. Na szczycie klasztor z XIV wieku, wielki kamienny krzyż i widok na wschodnie wybrzeże.","Ostatnie 5 km ma kilkanaście zakrętów, uważaj na zjeździe na mokrej nawierzchni."),
'rower-coll-soller':(2,'Bunyola','Sóller',"Stara droga nad tunelem: ponad 50 zakrętów w każdą stronę i prawie zero aut, bo wszyscy jadą tunelem. Po drugiej stronie dolina pomarańczy.","Z Sóller można wrócić drewnianym pociągiem do Bunyoli. Zapytaj wcześniej, czy przyjmie rower."),
'rower-orient':(2,'Bunyola','Bunyola',"Spokojna pętla przez Coll d'Honor, wioskę Orient z trzydziestoma mieszkańcami i dolinę pod zamkiem Alaró. Powrót równiną wśród winnic Santa Maria.","Droga między Bunyolą a Orient jest wąska. W Alaró i Santa Maria jest po drodze sporo kawiarni."),
'rower-tramuntana':(3,'Magaluf','Magaluf',"Duża pętla z Magaluf: Andratx, a potem najładniejszy odcinek drogi Ma-10 zawieszonej nad morzem przez Estellencs i Banyalbufar. Powrót przez Esporles i Calvię.","Cały dzień w siodle. Między Andratx a Banyalbufar jest mało sklepów, więc zatankuj wodę w Andratx i Estellencs."),
'rower-andratx':(2,'Magaluf','Magaluf',"Pętla prosto spod hotelu: promenady Santa Ponça i Peguery, Camp de Mar, port jachtowy w Andratx i powrót przez wzgórza Calvii.","Podjazd za Camp de Mar jest krótki, ale stromy. Dobra trasa na pierwszy dzień z wypożyczonym rowerem."),
'rower-zatoka':(1,'Katedra w Palmie','s’Arenal',"Płaska trasa rowerowa nad samym morzem: katedra, port Portixol, molo Cala Gamba i cała plaża Platja de Palma. Dobra także z dziećmi.","Na promenadzie jedź wolno i ustępuj pieszym. W upał ruszaj rano, bo cienia jest mało.")}
wyn=[]
for id_,n,p,t in R:
    if id_=='rower-zatoka':      # ostatnia: trzyma się drogi rowerowej nad morzem
        for u in G: G[u]=[(v,(e[0],.4 if e[2]=='cycleway' else e[1])+e[2:],o) for v,e,o in G[u]]
    w,o=trasa(p,petla=t==2); g=w['g']; pr,up,dn,L=profil(g); tam=t==1; tr,s,m,op,rady=OP[id_]
    u2=up+dn if tam else up; km=L/1000*(2 if tam else 1); cz=round((km/21+u2/750)*60/10)*10       # spokojne tempo: 21 km/h i 750 m w pionie na godzinę
    if len(pr)>90: kr=(len(pr)-1)/89; pr=[pr[round(i*kr)] for i in range(90)]
    z={'id':id_,'ref':'','rodzaj':'rower','nazwa':n,'km':round(L/1000,1),'tamIzPowrotem':tam,'petla':not tam,'czasMin':cz,'przewyzszenie':round(u2/10)*10,'trudnosc':tr,'start':s,'meta':m,'opis':op,'rady':rady,'otwarty':True,'slad':[koduj(upros(g,6))],'profil':pr,'osm':0}
    a=parkingi(g[0]); 
    if a: z['parkingi']=a
    wyn.append(z); print(id_,km,z['przewyzszenie'],cz,max(x[1] for x in pr),len(z['slad'][0]),dict((k,round(v/1000,1)) for k,v in w['naw'].most_common(3)),len(a))
import json
for f in ('/home/user/chmura/android-madera/wyspy/src/main/assets/majorka/szlaki.json','/home/user/chmura/katalogator/dane/wyspy/majorka-szlaki.json'):
    d=json.load(open(f)); d['inne']=[x for x in d['inne'] if x.get('rodzaj')!='rower']+wyn; json.dump(d,open(f,'w'),ensure_ascii=False,separators=(',',':'))
