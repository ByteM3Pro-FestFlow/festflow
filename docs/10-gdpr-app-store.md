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

## App Store

Apple acceptă localizarea doar când este legată direct de funcțiile pe care aplicația le oferă utilizatorului și cere ca textul de permisiune să descrie clar și complet folosirea datelor ([ghid Apple](https://developer.apple.com/help/app-review/guideline-reference/5-1-1-purpose-strings)). O aplicație care urmărește în fundal doar pentru statisticile organizatorului riscă respingerea. Pentru hackathon nu trecem prin App Review: aplicația se instalează din Xcode sau prin TestFlight, deci regula contează abia la o lansare publică.

Ce rezultă pentru produs:

- Localizarea trebuie să aducă ceva vizitatorului: statisticile personale, gradul de aglomerare la baruri și scene, notificări când începe un artist favorit în apropiere.
- Notificările care promovează ceva cer acord explicit în aplicație și o cale de a le opri tot de acolo, iar aplicația nu poate depinde de ele ([regula 4.5.4](https://developer.apple.com/app-store/review/guidelines/#apple-sites-and-services)).
- Aplicația rămâne complet utilizabilă fără localizare: bilet, program, atracții.
- Textele de permisiune spun explicit și că datele agregate ajută organizatorul la dimensionarea personalului.
- Eticheta de confidențialitate din App Store declară locația precisă ca dată legată de utilizator.
- Notele pentru App Review includ un cont de test, un bilet demo și un traseu GPX care arată funcțiile bazate pe locație.
