# Senzori de prezență la intrări

Senzorii intră în sistem pe o cale proprie, direct în backend, și apar în panoul de staff ca numărătoare reală la porți. Aplicația de iPhone nu se schimbă deloc și nu depinde de ei.

1. Senzorul trimite ce știe el (un impuls, un contor, un mesaj) către un mic serviciu-punte.
2. Puntea traduce în formatul comun: senzor, moment, număr de treceri și direcție, dacă senzorul o distinge. Trimite citirile la API, la `https://api.andreinita.com`; adresa vine din configurare.
3. Backend-ul primește citirile la un endpoint separat de cel al telefoanelor și le scrie în `sensor_readings`.
4. Agregarea le adună pe aceleași intervale de 5 minute ca restul datelor.
5. Panoul de staff și serverul MCP le arată lângă estimările venite din aplicație.

| Ce aduc senzorii | Efect |
| --- | --- |
| Numărătoare reală la intrări | Îi prinde și pe cei fără aplicație sau fără localizare pornită |
| Factor de scalare pe promenadă | Rezolvă lipsa scanării de bilete: știm câți au intrat, iar aplicația arată cum se împart pe zone |
| Verificare încrucișată | Dacă aplicația și senzorul diverg mult, panoul ridică o alertă de calitate a datelor |
| Măsurarea predicțiilor | Sosirile estimate din ETA se compară cu trecerile reale de la poartă |

## Hardware-ul

Senzorul real este un Raspberry Pi 4 cu un radar HLK-LD2450 și, opțional, un laser ToF VL53L0X. Unitatea de demo nu are laserul, deci la poartă numără doar radarul. Pi-ul găzduiește senzorii și rulează codul Python din `sensors/`; cifrele se văd într-o aplicație de iPhone separată, din `sensors/ios/`. Montajul, cablajul și pornirea sunt în `sensors/README.md`. Are două moduri:

- **Poartă.** Unitatea privește de-a curmezișul trecerii. Cu laser, laserul vede că trece cineva, iar radarul spune câți și încotro. Fără laser, radarul urmărește fiecare om, până la trei deodată, și numără o trecere când omul ajunge de pe o parte a liniei pe cealaltă. Citirile ajung la API.
- **Coadă la bar.** Unitatea stă pe tejghea și privește în lungul cozii: radarul urmărește coada, laserul vede omul care comandă. Cifrele rămân în aplicația senzorului, pentru că nu au loc în contracte.

Accelerometrul și giroscopul nu sunt necesare pentru numărare. Ar putea semnala doar că unitatea a fost lovită și nu mai e îndreptată corect.

Pi-ul dă datele și primește reglajele pe portul 8080, doar în rețeaua locală; dinspre internet nu intră nimic. Adresa API-ului și tokenul vin din configurarea de pe Pi, nu din repo.

## Limite de știut

- **Direcția.** Un senzor de prezență simplu numără treceri, nu spune dacă omul intră sau iese. Pentru ocupare e nevoie fie de culoare separate de intrare și ieșire, fie de doi senzori în serie, la care ordinea declanșării dă direcția.
- **Grupurile.** Laserul vede o singură întrerupere când trec doi oameni alăturați; radarul îi desparte dacă îi vede ca ținte diferite, și atunci sunt două treceri, fiecare cu sensul ei. La fel numără radarul singur, fără laser: câte o trecere pentru fiecare om urmărit. Doi oameni lipiți, văzuți ca o singură țintă, rămân o trecere, iar cu trei ținte în trecere cifra este un minim. Eroarea se măsoară numărând manual câteva minute, pe treceri singure și câte doi, și se corectează cu un coeficient per senzor.
- **Căderile.** Un senzor care tace apare în panou ca „fără date”, nu ca zero treceri.

## La demo

Senzorul real stă la o intrare și numără live. Celelalte porți primesc senzori virtuali, generați de simulator în același format și marcați ca atare. Astfel panoul arată complet, iar partea reală se vede când cineva trece prin fața senzorului.
