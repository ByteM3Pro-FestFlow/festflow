# Aplicația iOS pentru festivalieri

Aplicația are șapte ecrane principale, plus notificările, și trebuie să fie utilă vizitatorului chiar dacă refuză localizarea. Altfel nu trece de App Review și nici nu o instalează nimeni.

| Ecran | Ce face | Note tehnice |
| --- | --- | --- |
| Cont și onboarding | Creare cont, apoi explicația localizării cu beneficiul pentru vizitator | Sign in with Apple și e-mail. Permisiunea se cere în doi pași: „În timpul utilizării”, apoi „Întotdeauna”. |
| Înregistrare bilet | Scanează codul QR și leagă biletul de cont și de eveniment | VisionKit `DataScannerViewController`. Codul e un token semnat, verificat pe server. |
| Preferințe | După scanare, arată line-up-ul acelui eveniment: alege și ordonează artiștii favoriți, bifează atracțiile de interes | Întrebările se generează din datele evenimentului, nu sunt scrise în cod. |
| Acasă | Evenimentul de azi, programul, harta cu zonele | MapKit, cu poligoanele zonelor desenate peste hartă |
| Atracții | Listă cu mini-galerie și descriere scurtă; la apăsare, pagina de detaliu cu program, locație și „mă interesează” | Imaginile vin din backend și se păstrează în cache pentru offline. |
| Statisticile mele | Timp total în Nibiru, timp pe zone (bar, stand, scenă), pe zile | Calculate local din coada de evenimente, apoi confirmate de server |
| Notificări despre activări | Invită participantul la o activare cu loc liber din apropiere; la apăsare, deschide pagina ei | Notificare la distanță, prin serviciul Apple (APNs). Permisiunea se cere separat de localizare, cu explicația beneficiului; aplicația merge complet și fără ea. Regulile de trimitere sunt în `docs/07-panouri-web-design.md`. |
| Setări și confidențialitate | Pauză la localizare, oprirea notificărilor despre activări, export și ștergere date, retragerea acordului | Trebuie să fie la fel de ușor de oprit ca de pornit. |

Un vizitator fără bilet își face cont la fel și este marcat „promenadă”. Dacă scanează un bilet mai târziu, trece în categoria „cu bilet” doar pentru zilele acelui eveniment.

Date locale: SwiftData pentru bilete, conținut și coada de evenimente. Arhitectură: un modul separat `LocationEngine`, fără dependențe de interfață, ca să poată fi testat cu trasee GPX în simulator.

## Ce există acum în demo: aglomerația pe hartă

Pe ecranul cu harta, vizitatorul poate trece de la culorile după acces la „Aglomerație”: zonele se colorează comparându-se între ele, față de cea mai aglomerată zonă de acum („Liber”, „Moderat”, „Aglomerat”, „Cea mai aglomerată acum”), iar de la 80 % și 100 % din capacitate apar avertismentele „Aproape plin” și „Plin”; fiecare treaptă are simbol și cuvânt lângă culoare, ca vizitatorul să știe unde poate merge mai repede. Cifrele sunt orientative, vin din ocuparea agregată a serverului și sunt marcate ca simulate; o zonă cu mai puțin de 10 telefoane apare ca liberă („Liber, aproape nimeni”), fără nicio cifră, și doar o zonă fără date rămâne gri. Detaliile sunt în `ios/README.md`, „Aglomerația pe hartă”.

Tot de pe hartă se deschide lista activărilor partenerilor: vizitatorul marchează „Mă interesează” și, opțional, un interval din seara aceasta. Alegerile rămân doar pe telefon. Când o activare aleasă e liberă, nu se umple și e la cel mult 6 minute de mers, telefonul arată o notificare locală, după o întârziere proprie lui, ca să nu ajungă toți deodată. Aglomerația vine din coada de la stand, când serverul are o citire proaspătă (`getQueues`), altfel din încărcarea zonei; fără niciuna, cum sunt activările de pe promenadă fără coadă măsurată, nu se anunță nimic. Detaliile sunt în `ios/README.md`, „Activările care te interesează”.

Nu sunt construite: recomandările după vârstă sau gen (ar cere date personale noi, cu acord separat) și coordonarea de pe server a vizitatorilor trimiși spre aceeași zonă.
