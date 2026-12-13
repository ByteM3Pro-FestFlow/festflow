# Confidențialitate, GDPR și App Store

Urmărirea locației este partea care poate bloca proiectul, atât legal, cât și la Apple, așa că regulile de mai jos intră în arhitectură de la început. Nu sunt consultanță juridică; înainte de un pilot real e nevoie de un jurist sau un DPO.

## GDPR

- **Acord explicit și separat.** Localizarea este opțională, cerută distinct de crearea contului, și poate fi retrasă oricând. Accesul la eveniment nu poate depinde de ea.
- **Minimizare.** Urmărire doar în zilele de eveniment și doar în jurul locației, nu toată vara. Puncte rare, nu traseu continuu.
- **Pseudonimizare.** Analiza lucrează cu un identificator separat de cont. Panourile arată doar agregate și ascund orice grup mai mic de 10 persoane.
- **Sosirile din panou.** Panoul arată că a venit cineva într-o zonă, niciodată cine. Între 1 și 9 sosiri nu au cifră, iar două momente nu se leagă între ele, ca să nu se poată reface traseul unui om. Doar telefoanele echipei, controlate în demo, au etichetă. Regulile sunt în `docs/07-panouri-web-design.md`.
- **Angajații.** Cererile folosesc numele, zona și răspunsul lor, nu locația telefonului. Numele le vede doar adminul, iar răspunsul „Nu pot” nu cere explicații.
- **Notificări despre activări.** Au acord propriu, separat de cont și de localizare, și se opresc din setări. Alegerea destinatarilor după zona în care se află folosește localizarea în alt scop decât statisticile, deci acordul trebuie să spună asta clar. Adminul vede doar câți au primit notificarea, niciodată cine.
- **Retenție.** Evenimentele brute se șterg după un termen fix, de exemplu 30 de zile; rămân doar agregatele.
- **Evaluare de impact.** Monitorizarea locației la scară mare cere foarte probabil o evaluare de impact (DPIA) înainte de lansare.
- **Minori.** În România, vârsta de la care un minor își poate da singur acordul pentru servicii online este 16 ani ([White & Case](https://www.whitecase.com/insight-our-thinking/gdpr-guide-national-implementation-romania)), iar unele evenimente Nibiru primesc public de la 14 ani ([program](https://zilesinopti.ro/nibiru/embed/)). Pentru demo, cea mai simplă variantă e localizarea doar pentru conturi de 16+. Există și un proiect de lege privind „majoratul online”, votat de Senat în octombrie 2025 ([CMS](https://cms.law/en/rou/legal-updates/romania-approves-draft-law-creating-stricter-rules-for-protecting-children-online)); stadiul lui trebuie verificat.

## Ce schimbă pivotul spre agentul de operațiuni

Verificat pe 13 decembrie 2026, față de pivotul din `docs/00-rezumat-decizii.md`. Regulile de mai sus rămân toate; se adaugă cele de mai jos.

- **Agentul lucrează doar cu agregate.** Tot ce citește și spune agentul despre vizitatori respectă pragul de 10 persoane. La model nu ajung niciodată evenimente brute, identificatori de dispozitiv sau poziții. Regula va fi verificată în cod și în teste (taskurile A6 și A8), nu lăsată pe seama promptului (`docs/13-mcp.md`).
- **Nicio decizie despre un vizitator anume.** Agentul hotărăște despre posturi, porți, standuri și zone. O notificare hotărâtă de el pleacă spre toți cei aflați într-un loc care au acceptat notificări, niciodată spre o persoană aleasă, și doar după ce un om o acceptă.
- **Angajații.** Agentul vede câți angajați sunt la fiecare post și pe ce rol. În contractul C1, niciun mesaj nu numește un angajat, nici măcar printr-un identificator: o mutare se anulează numind comanda care a făcut-o. Numele și locația telefonului unui angajat nu ajung la model. Mutările sunt date operaționale.
- **Zona de apropiere este o dată nouă.** Până acum, de pe drum plecau doar distanța și timpul până la sosire, deci serverul nu știa din ce direcție vine cineva. Identificatorul zonei de apropiere spune prin ce loc trece omul (de exemplu gara sau o parcare). Rămâne pseudonimizat, pleacă doar de la cei cu bilet activ, în ziua evenimentului, se potrivește pe telefon și nu este însoțit de coordonate (`docs/05-localizare-geofencing.md`). În panouri și la agent ajunge doar ca total pe intrare, cu pragul de 10.

Schimbat în aplicație, în același PR cu zona de apropiere de pe telefon (R11, #104):

- Textul permisiunii „Întotdeauna” (`NSLocationAlwaysAndWhenInUseUsageDescription`, în `ios/project.yml`) spunea: „Cu bilet activ, aplicația trimite și cât de aproape ești și ora estimată a sosirii.” Spune acum: „Cu bilet activ, aplicația trimite și cât de aproape ești, prin ce loc de pe drum treci (de exemplu gara sau o parcare) și ora estimată a sosirii.” Restul textului a rămas.
- Ecranul de acord din aplicație (`ios/FestFlow/Location/LocationPermissionView.swift`, punctul „Ce se trimite în plus”) spunea: „Cu bilet activ, în ziua evenimentului: cât de aproape ești și ora estimată a sosirii. Tot fără numele tău.” Spune acum: „Cu bilet activ, în ziua evenimentului: cât de aproape ești, prin ce loc de pe drum treci și ora estimată a sosirii. Tot fără numele tău.”

În textele pentru vizitator scrie „loc de pe drum”, nu „zonă de apropiere”, care este termenul nostru intern.

Textul permisiunii „Când folosești aplicația” și cel al camerei nu s-au schimbat. Trimiterea zonei stă în spatele setării `APPROACH_ZONES_ENABLED`, oprită implicit: cât este oprită, aplicația nu trimite nicio zonă, iar textele spun deja ce va trimite când se pornește.

De hotărât de un om, nu de un agent:

1. **Formularea de mai sus** a celor două texte.
2. **Acordul pentru notificările hotărâte de agent.** Acordul de azi este pentru „notificări despre activări”. O notificare operațională („barul de lângă scenă e liber”) are alt scop. Pentru demo pleacă doar la cei care au acceptat notificările; dacă îi trebuie un acord propriu este o decizie a echipei și, la un pilot real, a unui jurist.
3. **Angajații mutați de un sistem automat.** La un pilot real, repartizarea oamenilor de către un agent trebuie discutată cu angajatorul și trecută în evaluarea de impact. În demo, personalul este simulat.
4. **Evaluarea de impact** trebuie să acopere și agentul: ce date primește modelul, cine este furnizorul lui și ce se păstrează în jurnalul deciziilor.
5. **Poziții mai precise pe drum.** R11 nu le cere: zona se potrivește cu pozițiile care sosesc și azi pe drum, deci aplicația nu face nimic nou în afara incintei. Prețul este că un telefon cu poziții grosiere nu anunță nicio zonă. Dacă se vor vreodată poziții mai dese pe ultimul kilometru, ele schimbă regula de minimizare de mai sus, bateria și justificarea accesului „Întotdeauna”, deci hotărârea rămâne a unui om.
6. **Cine a acceptat deja.** Dacă telefoanele care au dat acordul pe textul vechi trebuie întrebate din nou înainte să trimită zona.
7. **Păstrarea zonei pe evenimentul brut.** Zona, ora și identificatorul pseudonim dau împreună un traseu aproximativ în afara incintei. De hotărât dacă zona se păstrează pe eveniment până la termenul de retenție sau doar ca total.
8. **Incidentele medicale.** Chiar fără nume, un incident medical cu loc și oră poate fi o dată despre sănătatea unei persoane. La un pilot real, ce ajunge din el la model și în MCP se hotărăște cu un jurist.

Aflarea prin scădere este închisă din contract (C2): nu există nicio cifră pe zonă, doar pe intrare, iar publicul pe drum spre intrări se ascunde la toate intrările dacă vreuna ar avea între 1 și 9 telefoane sau dacă telefoanele de pe drum care nu au numit nicio zonă ar fi între 1 și 9, în total sau pe un inel. Backendul trebuie să o respecte când începe să întoarcă lista (#103); până atunci nu o întoarce deloc.

## App Store

Apple acceptă localizarea doar când este legată direct de funcțiile pe care aplicația le oferă utilizatorului și cere ca textul de permisiune să descrie clar și complet folosirea datelor ([ghid Apple](https://developer.apple.com/help/app-review/guideline-reference/5-1-1-purpose-strings)). O aplicație care urmărește în fundal doar pentru statisticile organizatorului riscă respingerea. Pentru hackathon nu trecem prin App Review: aplicația se instalează din Xcode sau prin TestFlight, deci regula contează abia la o lansare publică.

Ce rezultă pentru produs:

- Localizarea trebuie să aducă ceva vizitatorului: statisticile personale, gradul de aglomerare la baruri și scene, notificări când începe un artist favorit în apropiere.
- Notificările care promovează ceva cer acord explicit în aplicație și o cale de a le opri tot de acolo, iar aplicația nu poate depinde de ele ([regula 4.5.4](https://developer.apple.com/app-store/review/guidelines/#apple-sites-and-services)).
- Aplicația rămâne complet utilizabilă fără localizare: bilet, program, atracții.
- Textele de permisiune spun explicit și că datele agregate ajută organizatorul la dimensionarea personalului.
- Eticheta de confidențialitate din App Store declară locația precisă ca dată legată de utilizator.
- Notele pentru App Review includ un cont de test, un bilet demo și un traseu GPX care arată funcțiile bazate pe locație.
