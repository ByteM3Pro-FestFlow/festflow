# Aplicația iOS pentru festivalieri

Aplicația are șapte ecrane principale, plus notificările, și trebuie să fie utilă vizitatorului chiar dacă refuză localizarea. Altfel nu trece de App Review și nici nu o instalează nimeni.

| Ecran | Ce face | Note tehnice |
| --- | --- | --- |
| Cont și onboarding | Creare cont, apoi explicația localizării cu beneficiul pentru vizitator | Sign in with Apple și e-mail. Permisiunea se cere în doi pași: „În timpul utilizării”, apoi „Întotdeauna”. |
| Înregistrare bilet | Scanează codul QR și leagă biletul de cont și de eveniment | VisionKit `DataScannerViewController`. Codul e un token semnat, verificat pe server. |
| Preferințe | După scanare, arată line-up-ul acelui eveniment: alege și ordonează artiștii favoriți, bifează atracțiile de interes | Întrebările se generează din datele evenimentului, nu sunt scrise în cod. |
| Acasă | Evenimentul de azi, programul, harta cu zonele | Harta din panou, desenată la fel în SwiftUI din `map/demo-map.geojson`, fără MapKit: merge și fără internet. Arată zonele cu bilet și cele cu acces liber, aleile, intrările și punctele de interes. Gradul de aglomerație și telefoanele celorlalți nu apar pe ea |
| Atracții | Listă cu mini-galerie și descriere scurtă; la apăsare, pagina de detaliu cu program, locație și „mă interesează” | Imaginile vin din backend și se păstrează în cache pentru offline. |
| Statisticile mele | Timp total în Nibiru, timp pe zone (bar, stand, scenă), pe zile | Calculate local din coada de evenimente, apoi confirmate de server |
| Notificări despre activări | Invită participantul la o activare cu loc liber din apropiere; la apăsare, deschide pagina ei | Notificare la distanță, prin serviciul Apple (APNs). Permisiunea se cere separat de localizare, cu explicația beneficiului; aplicația merge complet și fără ea. Regulile de trimitere sunt în `docs/07-panouri-web-design.md`. |
| Setări și confidențialitate | Pauză la localizare, oprirea notificărilor despre activări, export și ștergere date, retragerea acordului | Trebuie să fie la fel de ușor de oprit ca de pornit. |

Un vizitator fără bilet își face cont la fel și este marcat „promenadă”. Dacă scanează un bilet mai târziu, trece în categoria „cu bilet” doar pentru zilele acelui eveniment.

Date locale: SwiftData pentru bilete, conținut și coada de evenimente. Arhitectură: un modul separat `LocationEngine`, fără dependențe de interfață, ca să poată fi testat cu trasee GPX în simulator.
