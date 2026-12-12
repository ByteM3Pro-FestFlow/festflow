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

Senzorul real este un Raspberry Pi cu doi senzori la aceeași poartă: unul ToF (timp de zbor) și unul radar. Puntea este un serviciu Python care rulează pe Pi și stă în `sensors/`: citește ambii senzori, produce citiri în formatul comun și le trimite la API.

- Cu doi senzori pe aceeași trecere, direcția poate veni din ordinea declanșării, iar cei doi se pot verifica unul pe altul.
- Pi-ul face doar conexiuni de ieșire. Adresa API-ului și tokenul de acces vin din configurarea de pe Pi, nu din repo.
- Modelele exacte și rolul fiecărui senzor (numărare, direcție, confirmare) se fixează odată cu puntea.

## Limite de știut

- **Direcția.** Un senzor de prezență simplu numără treceri, nu spune dacă omul intră sau iese. Pentru ocupare e nevoie fie de culoare separate de intrare și ieșire, fie de doi senzori în serie, la care ordinea declanșării dă direcția.
- **Grupurile.** Doi oameni lipiți pot fi numărați ca unul. Eroarea se măsoară numărând manual câteva minute și se corectează cu un coeficient per senzor.
- **Căderile.** Un senzor care tace apare în panou ca „fără date”, nu ca zero treceri.

## La demo

Senzorul real stă la o intrare și numără live. Celelalte porți primesc senzori virtuali, generați de simulator în același format și marcați ca atare. Astfel panoul arată complet, iar partea reală se vede când cineva trece prin fața senzorului.
