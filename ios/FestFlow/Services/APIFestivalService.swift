import APIClient
import Foundation
import LocationCore
import OpenAPIRuntime

/// Datele de la server, prin clientul generat din contract. Traduce răspunsurile în modelele ecranelor
/// și erorile în mesaje pe care le înțelege vizitatorul.
final class APIFestivalService: FestivalService {
    let isSampleData = false

    /// Biletele emise pe server pentru demo: `FF-DEMO-0001` … `FF-DEMO-0100`.
    static let demoTicketNumbers = 1...100

    let client: any APIProtocol
    let deviceID: String
    private let catalog: FestivalCatalog
    private var registration: Task<Void, any Error>?

    init(client: any APIProtocol, defaults: UserDefaults = .standard, catalog: FestivalCatalog = .bundled) {
        self.client = client
        self.catalog = catalog
        deviceID = Self.deviceID(in: defaults)
    }

    // MARK: Catalog și cumpărare

    /// Evenimentele de pe server; în demo este unul singur. Textul, ilustrația și biletele vin din catalogul aplicației,
    /// pentru că în contract nu există încă.
    func festivals() async throws -> [Festival] {
        let response = try await call { try await self.client.listEvents() }
        let events: [Components.Schemas.Event]
        switch response {
        case .ok(let ok): events = try ok.body.json.events
        case .unauthorized: throw FestivalServiceError.notAuthorized
        case .undocumented: throw FestivalServiceError.serverProblem
        }
        return events.compactMap { event in
            let nights = event.evenings.compactMap { Calendar.festival.date(fromDay: $0.evening) }
            guard let first = nights.first, let last = nights.last else { return nil }
            let presentation = catalog.presentation(for: event.eventId)
            return Festival(
                id: event.eventId,
                name: event.name,
                venue: event.venue.name,
                firstNight: first,
                lastNight: last,
                tagline: presentation.tagline,
                artwork: presentation.artwork,
                headliners: presentation.headliners,
                offers: presentation.offers,
                isSimulated: event.simulated
            )
        }
    }

    /// Serverul nu vinde bilete. În demo, „cumpărarea” ia unul liber dintre cele emise dinainte și îl leagă de telefon,
    /// exact ca la scanare; plata este simulată în aplicație.
    func purchaseTicket(offerID: TicketOffer.ID, eventID: FestivalEvent.ID) async throws -> Ticket {
        guard let offer = catalog.presentation(for: eventID).offers.first(where: { $0.id == offerID }) else {
            throw FestivalServiceError.soldOut
        }
        // Câteva încercări la întâmplare ajung: alt telefon poate lua același bilet între timp.
        for number in Self.demoTicketNumbers.shuffled().prefix(12) {
            do {
                var ticket = try await registerTicket(code: String(format: "FF-DEMO-%04d", number))
                guard ticket.eventID == eventID else { throw FestivalServiceError.soldOut }
                ticket.offerName = offer.name
                return ticket
            } catch let error as FestivalServiceError where error == .ticketInUse || error == .unknownTicket {
                // Luat de alt telefon sau neemis pe acest server: următorul.
                continue
            }
        }
        throw FestivalServiceError.soldOut
    }

    // MARK: Telefonul și biletul

    func registerTicket(code: String) async throws -> Ticket {
        // Fără telefon înregistrat, serverul răspunde tot cu 404, ca la un cod greșit. Îl înregistrăm din nou de
        // fiecare dată, ca o bază de date refăcută între timp să nu pară un bilet inexistent.
        registration = nil
        try await registerDevice()
        // Codurile de pe bilete sunt cu majuscule, iar serverul le compară exact.
        let response = try await call {
            try await self.client.registerTicket(
                path: .init(deviceId: self.deviceID), body: .json(.init(code: code.uppercased()))
            )
        }
        let ticket: Components.Schemas.Ticket
        switch response {
        case .ok(let ok): ticket = try ok.body.json
        case .notFound, .unprocessableContent: throw FestivalServiceError.unknownTicket
        case .conflict: throw FestivalServiceError.ticketInUse
        case .unauthorized: throw FestivalServiceError.notAuthorized
        case .undocumented: throw FestivalServiceError.serverProblem
        }
        let event = try await fetchEvent(ticket.eventId)
        return Ticket(code: ticket.code, eventID: event.eventId, eventName: event.name)
    }

    func saveFavourites(_ artistIDs: [Artist.ID], eventID: FestivalEvent.ID) async throws {
        try await registerDevice()
        let response = try await call {
            try await self.client.setPreferences(
                path: .init(deviceId: self.deviceID, eventId: eventID),
                body: .json(.init(favoriteArtistIds: artistIDs))
            )
        }
        switch response {
        case .ok: return
        case .unauthorized: throw FestivalServiceError.notAuthorized
        case .notFound, .unprocessableContent, .undocumented: throw FestivalServiceError.serverProblem
        }
    }

    /// Serverul primește date doar de la telefoane înregistrate. Cererea e idempotentă și pleacă o dată pe pornire;
    /// dacă nu reușește, următoarea acțiune o încearcă din nou.
    func registerDevice() async throws {
        let task = registration ?? Task { [client, deviceID] in
            let response = try await self.call {
                try await client.registerDevice(path: .init(deviceId: deviceID), body: .json(.init(virtual: false)))
            }
            switch response {
            case .ok: return
            case .unauthorized: throw FestivalServiceError.notAuthorized
            case .unprocessableContent, .undocumented: throw FestivalServiceError.serverProblem
            }
        }
        registration = task
        do {
            try await task.value
        } catch {
            registration = nil
            throw error
        }
    }

    func forgetRegistration() { registration = nil }

    /// Identificator aleatoriu, fără legătură cu numele sau cu telefonul; dispare odată cu aplicația.
    private static func deviceID(in defaults: UserDefaults) -> String {
        let key = "deviceID"
        if let saved = defaults.string(forKey: key) { return saved }
        let id = UUID().uuidString.lowercased()
        defaults.set(id, forKey: key)
        return id
    }

    // MARK: Evenimentul

    func event(id: FestivalEvent.ID) async throws -> FestivalEvent {
        let event = try await fetchEvent(id)
        return try await festivalEvent(event)
    }

    func currentEvent() async throws -> FestivalEvent {
        try await festivalEvent(try await fetchCurrentEvent())
    }

    private func fetchEvent(_ id: String) async throws -> Components.Schemas.Event {
        let response = try await call { try await self.client.getEvent(path: .init(eventId: id)) }
        switch response {
        case .ok(let ok): return try ok.body.json
        case .notFound: throw FestivalServiceError.unknownEvent
        case .unauthorized: throw FestivalServiceError.notAuthorized
        case .undocumented: throw FestivalServiceError.serverProblem
        }
    }

    /// În demo este un singur eveniment, deci primul din listă.
    func fetchCurrentEvent() async throws -> Components.Schemas.Event {
        let response = try await call { try await self.client.listEvents() }
        switch response {
        case .ok(let ok):
            guard let event = try ok.body.json.events.first else { throw FestivalServiceError.unknownEvent }
            return event
        case .unauthorized: throw FestivalServiceError.notAuthorized
        case .undocumented: throw FestivalServiceError.serverProblem
        }
    }

    private func festivalEvent(_ event: Components.Schemas.Event) async throws -> FestivalEvent {
        let response = try await call { try await self.client.getLineup(path: .init(eventId: event.eventId)) }
        let performances: [Components.Schemas.Performance]
        switch response {
        case .ok(let ok): performances = try ok.body.json.performances
        case .notFound: throw FestivalServiceError.unknownEvent
        case .unauthorized: throw FestivalServiceError.notAuthorized
        case .undocumented: throw FestivalServiceError.serverProblem
        }
        let byEvening = Dictionary(grouping: performances, by: \.evening)
        return FestivalEvent(
            id: event.eventId,
            name: event.name,
            venue: event.venue.name,
            nights: event.evenings.compactMap { evening in
                guard let date = Calendar.festival.date(fromDay: evening.evening) else { return nil }
                return FestivalNight(
                    id: evening.evening,
                    date: date,
                    performances: (byEvening[evening.evening] ?? [])
                        .sorted { $0.startsAt < $1.startsAt }
                        .map(Self.performance)
                )
            },
            isSimulated: event.simulated
        )
    }

    private static func performance(_ performance: Components.Schemas.Performance) -> Performance {
        Performance(
            id: performance.performanceId,
            artist: Artist(id: performance.artist.artistId, name: performance.artist.name),
            stage: performance.stageName ?? "scenă",
            stageZoneID: performance.stageZoneId,
            start: performance.startsAt,
            end: performance.endsAt
        )
    }

    // MARK: Harta

    func fetchZones(eventID: String) async throws -> [Components.Schemas.ZoneFeature] {
        let response = try await call { try await self.client.getZones(path: .init(eventId: eventID)) }
        switch response {
        case .ok(let ok): return try ok.body.json.features
        case .notFound: throw FestivalServiceError.unknownEvent
        case .unauthorized: throw FestivalServiceError.notAuthorized
        case .undocumented: throw FestivalServiceError.serverProblem
        }
    }

    func venueLayout() async throws -> VenueLayout {
        let features = try await fetchZones(eventID: try await fetchCurrentEvent().eventId)
        return VenueLayout(
            perimeter: features.first { $0.properties.kind == .perimeter }.map(Self.polygon),
            zones: features.filter { $0.properties.kind == .zone }.compactMap { feature in
                let properties = feature.properties
                guard let kind = (properties.zoneType?.rawValue).flatMap(VenueZone.Kind.init(rawValue:)) else { return nil }
                return VenueZone(
                    zone: Zone(id: properties.id, name: properties.name, polygon: Self.polygon(feature)),
                    kind: kind,
                    requiresTicket: properties.requiresTicket ?? false
                )
            }
        )
    }

    static func polygon(_ feature: Components.Schemas.ZoneFeature) -> GeoPolygon {
        // GeoJSON scrie [lon, lat]; primul inel este conturul.
        GeoPolygon(vertices: (feature.geometry.coordinates.first ?? []).compactMap {
            $0.count >= 2 ? GeoPoint(latitude: $0[1], longitude: $0[0]) : nil
        })
    }

    // MARK: Aglomerația

    /// Ocuparea de acum, pe zone. Doar ce arată serverul: o cifră ascunsă rămâne ascunsă.
    func crowding() async throws -> Crowding? {
        let eventID = try await fetchCurrentEvent().eventId
        let response = try await call { try await self.client.getOccupancy(path: .init(eventId: eventID)) }
        let occupancy: Components.Schemas.Occupancy
        switch response {
        case .ok(let ok): occupancy = try ok.body.json
        case .notFound: throw FestivalServiceError.unknownEvent
        case .unauthorized: throw FestivalServiceError.notAuthorized
        case .undocumented: throw FestivalServiceError.serverProblem
        }
        return Crowding(
            asOf: occupancy.asOf,
            isSimulated: occupancy.simulated,
            zones: Dictionary(
                occupancy.zones.map { zone in
                    let total = zone.people.total
                    return (zone.zoneId, Crowding.ZoneState(
                        load: total.hidden ? nil : zone.load, people: total.hidden ? nil : total.people,
                        isHidden: total.hidden
                    ))
                },
                uniquingKeysWith: { first, _ in first }
            )
        )
    }

    /// Cozile de la standuri (`getQueues`), pentru toate punctele de interes care au senzor de coadă.
    /// Un server care nu are încă ruta răspunde 404: asta înseamnă „fără date despre cozi”, nu o eroare.
    /// `status: no_data` devine o citire care nu e proaspătă, deci nu se folosește și nu se arată ca liberă.
    func activationQueues() async throws -> [QueueReading] {
        let eventID = try await fetchCurrentEvent().eventId
        let response = try await call { try await self.client.getQueues(path: .init(eventId: eventID)) }
        switch response {
        case .ok(let ok):
            return try ok.body.json.queues.compactMap { queue in
                guard let level = QueueReading.Level(rawValue: queue.level.rawValue),
                      let trend = QueueReading.Trend(rawValue: queue.trend.rawValue) else { return nil }
                return QueueReading(
                    poiID: queue.poiId, waiting: queue.waiting, waitSeconds: queue.waitSeconds, level: level,
                    trend: trend, isFresh: queue.status == .ok)
            }
        case .unauthorized: throw FestivalServiceError.notAuthorized
        case .notFound, .undocumented: return []
        }
    }

    // MARK: Statistici

    /// Serverul răspunde pe câte o seară. Serile în care vizitatorul nu a fost lipsesc din poveste.
    /// Vizitele și șederea vin tot de acolo, din evenimentele trimise de acest telefon: din ele iese
    /// povestea (artiștii prinși, favoriții, noaptea). Un server mai vechi dă doar totalurile.
    func statistics() async throws -> VisitorStatistics {
        // Un telefon uitat de server ar primi 404 pe fiecare seară, adică „nu ai fost”.
        registration = nil
        try await registerDevice()
        let event = try await fetchCurrentEvent()
        var days: [VisitorStatistics.Day] = []
        var asOf: Date?
        for evening in event.evenings {
            guard let date = Calendar.festival.date(fromDay: evening.evening),
                  let stats = try await fetchStatistics(eventID: event.eventId, evening: evening.evening) else { continue }
            asOf = max(asOf ?? stats.asOf, stats.asOf)
            guard stats.totalSeconds > 0 else { continue }
            days.append(.init(
                id: evening.evening,
                date: date,
                timeInVenue: TimeInterval(stats.totalSeconds),
                zones: stats.zones.filter { $0.seconds > 0 }.map {
                    .init(zoneID: $0.zoneId, duration: TimeInterval($0.seconds))
                },
                stay: stats.stay.map {
                    // Cât telefonul este înăuntru, serverul pune ora cifrelor în locul plecării.
                    .init(arrival: $0.arrival, departure: $0.departure, isOngoing: stats.inVenue && $0.departure >= stats.asOf)
                },
                visits: (stats.visits ?? []).map { .init(zoneID: $0.zoneId, start: $0.start, end: $0.end) }
            ))
        }
        return VisitorStatistics(days: days, asOf: asOf ?? event.startsAt)
    }

    func fetchStatistics(eventID: String, evening: String) async throws -> Components.Schemas.VisitorStats? {
        let response = try await call {
            try await self.client.getVisitorStats(
                path: .init(deviceId: self.deviceID, eventId: eventID), query: .init(evening: evening)
            )
        }
        switch response {
        case .ok(let ok): return try ok.body.json
        case .notFound: return nil
        case .unauthorized: throw FestivalServiceError.notAuthorized
        case .undocumented: throw FestivalServiceError.serverProblem
        }
    }

    // MARK: Erori

    /// Clientul generat împachetează eroarea reală; ecranele au nevoie de cauză, nu de detaliile cererii.
    func call<Output>(_ operation: () async throws -> Output) async throws -> Output {
        do {
            return try await operation()
        } catch let error as ClientError {
            switch error.underlyingError {
            case is CancellationError: throw CancellationError()
            case let error as URLError where error.code == .cancelled: throw CancellationError()
            case is URLError: throw FestivalServiceError.offline
            default: throw FestivalServiceError.serverProblem
            }
        }
    }
}
