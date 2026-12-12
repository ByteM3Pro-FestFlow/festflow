import Foundation
import LocationCore

/// Datele demo, pentru când aplicația nu are un server configurat. Festivalurile sunt cele din catalogul aplicației
/// (`Resources/festivals.json`): primul este evenimentul demo, cu programul anunțat pentru Main Stage la
/// Beach, Please! 2025 și cu harta din `map/demo-map.geojson`, comună tuturor componentelor; celelalte sunt inventate.
/// Biletele, prețurile și vizitele sunt inventate.
struct SampleFestivalService: FestivalService {
    /// Codul biletului pentru evenimentul demo. Fiecare festival din catalog are codul lui.
    static let ticketCode = "FF-DEMO-2026"
    /// Favoriții cu care pornește aplicația demo, în ordinea preferinței. Se potrivesc cu vizitele de mai jos:
    /// la primii cinci a fost, iar Puya a început la nouă minute după ce vizitatorul a plecat.
    static let favouriteIDs = ["asap-rocky", "yeat", "ken-carson", "21-savage", "inna", "puya"]
    private static let stageZoneID = "arena"

    let isSampleData = true
    private let catalog: FestivalCatalog
    /// Programele, în ordinea catalogului.
    private let lineUps: [LineUpFile]
    private let map: ZonesFile

    init(catalog: FestivalCatalog = .bundled) {
        self.catalog = catalog
        lineUps = catalog.entries.map { BundledResource.decode($0.lineUp, "json") }
        map = BundledResource.decode("demo-map", "geojson")
    }

    // MARK: Catalog și bilete

    func festivals() async throws -> [Festival] {
        zip(catalog.entries, lineUps).compactMap { entry, lineUp in
            let nights = lineUp.evenings.compactMap { Calendar.festival.date(fromDay: $0.evening) }
            guard let first = nights.first, let last = nights.last else { return nil }
            return Festival(
                id: lineUp.eventId,
                name: lineUp.name,
                venue: lineUp.venue,
                firstNight: first,
                lastNight: last,
                tagline: entry.presentation.tagline,
                artwork: entry.presentation.artwork,
                headliners: entry.presentation.headliners,
                offers: entry.presentation.offers,
                isSimulated: true
            )
        }
    }

    /// Biletul evenimentului demo, cu care pornește aplicația „FestFlow Demo”.
    var ticket: Ticket {
        Ticket(code: Self.ticketCode, eventID: lineUps.first?.eventId ?? "", eventName: lineUps.first?.name ?? "")
    }

    func registerTicket(code: String) async throws -> Ticket {
        try await Task.sleep(for: .milliseconds(350))
        guard let (entry, lineUp) = zip(catalog.entries, lineUps).first(where: { $0.0.ticketCode == code.uppercased() }) else {
            throw FestivalServiceError.unknownTicket
        }
        return Ticket(code: entry.ticketCode, eventID: lineUp.eventId, eventName: lineUp.name)
    }

    /// Nu se plătește nimic: după o scurtă așteptare, vizitatorul primește biletul demo al festivalului.
    func purchaseTicket(offerID: TicketOffer.ID, eventID: FestivalEvent.ID) async throws -> Ticket {
        try await Task.sleep(for: .milliseconds(900))
        guard let (entry, lineUp) = zip(catalog.entries, lineUps).first(where: { $0.1.eventId == eventID }) else {
            throw FestivalServiceError.unknownEvent
        }
        guard let offer = entry.presentation.offers.first(where: { $0.id == offerID }) else {
            throw FestivalServiceError.soldOut
        }
        return Ticket(code: entry.ticketCode, eventID: lineUp.eventId, eventName: lineUp.name, offerName: offer.name)
    }

    func event(id: FestivalEvent.ID) async throws -> FestivalEvent {
        guard let lineUp = lineUps.first(where: { $0.eventId == id }) else { throw FestivalServiceError.unknownEvent }
        return event(from: lineUp)
    }

    /// Evenimentul demo, cel cu harta și vizitele: primul din catalog.
    func currentEvent() async throws -> FestivalEvent {
        guard let lineUp = lineUps.first else { throw FestivalServiceError.unknownEvent }
        return event(from: lineUp)
    }

    func saveFavourites(_ artistIDs: [Artist.ID], eventID: FestivalEvent.ID) async throws {}

    func venueLayout() async throws -> VenueLayout {
        // Fișierul ține și porți, senzori și alei; pe harta vizitatorului intră doar perimetrul și zonele.
        let shapes = map.features.filter { ["perimeter", "zone"].contains($0.properties.kind) }.map { feature in
            // GeoJSON scrie [lon, lat].
            (feature.properties, GeoPolygon(vertices: (feature.geometry.coordinates.first ?? []).map {
                GeoPoint(latitude: $0[1], longitude: $0[0])
            }))
        }
        return VenueLayout(
            perimeter: shapes.first { $0.0.kind == "perimeter" }?.1,
            zones: shapes.compactMap { properties, polygon in
                guard let kind = properties.zoneType.flatMap(VenueZone.Kind.init(rawValue:)) else { return nil }
                return VenueZone(
                    zone: Zone(id: properties.id, name: properties.name ?? properties.id, polygon: polygon),
                    kind: kind,
                    requiresTicket: properties.requiresTicket ?? false
                )
            }
        )
    }

    // MARK: Program

    private func event(from lineUp: LineUpFile) -> FestivalEvent {
        FestivalEvent(
            id: lineUp.eventId,
            name: lineUp.name,
            venue: lineUp.venue,
            nights: lineUp.evenings.compactMap { evening in
                guard let date = Calendar.festival.date(fromDay: evening.evening) else { return nil }
                return FestivalNight(
                    id: evening.evening, date: date, performances: performances(evening, of: lineUp, on: date)
                )
            }
        )
    }

    /// Se anunță doar orele de început: un concert ține până la următorul moment din program,
    /// iar ultimul până la ora 06:00, când se închide seara.
    private func performances(_ evening: LineUpFile.Evening, of lineUp: LineUpFile, on date: Date) -> [Performance] {
        let starts = evening.slots.map { Self.time(Self.minutes($0.start), after: date) }
        let ends = starts.dropFirst() + [Self.time(30 * 60, after: date)]
        return zip(evening.slots, zip(starts, ends)).compactMap { slot, times in
            guard let artistID = slot.artistId, let name = slot.artist else { return nil }
            return Performance(
                id: "\(evening.evening)-\(artistID)",
                artist: Artist(id: artistID, name: name),
                stage: lineUp.stage,
                stageZoneID: Self.stageZoneID,
                start: times.0,
                end: times.1
            )
        }
    }

    // MARK: Vizite inventate

    func statistics() async throws -> VisitorStatistics {
        let plan: [(evening: String, arrival: String, departure: String, visits: [(String, String, String)])] = [
            ("2025-07-10", "20:46", "02:58", [
                ("parc-distractii", "20:53", "21:10"), ("arena", "21:13", "22:05"), ("beraria", "22:11", "22:27"),
                ("arena", "22:32", "01:41"), ("food-corner", "01:46", "02:21"),
            ]),
            ("2025-07-11", "20:58", "03:31", [
                ("arena", "21:16", "22:03"), ("beraria", "22:09", "22:30"), ("arena", "22:36", "01:16"),
                ("food-corner", "01:21", "01:49"), ("arena", "02:18", "03:24"),
            ]),
            ("2025-07-12", "18:44", "05:37", [
                ("muzeul-planetelor", "18:52", "19:41"), ("food-corner", "19:48", "20:23"), ("arena", "21:06", "22:21"),
                ("beraria", "22:27", "22:49"), ("arena", "22:54", "02:43"), ("loc-joaca", "02:48", "03:12"),
                ("arena", "03:17", "05:29"),
            ]),
            ("2025-07-13", "20:21", "03:14", [
                ("arena", "20:36", "21:48"), ("scena-centrala", "21:55", "22:58"), ("beraria", "23:05", "23:31"),
                ("arena", "23:56", "03:02"),
            ]),
        ]
        let days = plan.compactMap { entry -> VisitorStatistics.Day? in
            guard let date = Calendar.festival.date(fromDay: entry.evening) else { return nil }
            let at = { (clock: String) in Self.time(Self.minutes(clock), after: date) }
            return VisitorStatistics.Day(
                id: entry.evening,
                date: date,
                stay: .init(arrival: at(entry.arrival), departure: at(entry.departure)),
                visits: entry.visits.map { .init(zoneID: $0.0, start: at($0.1), end: at($0.2)) }
            )
        }
        // Povestea se spune după festival, deci toți artiștii au cântat deja.
        return VisitorStatistics(days: days, asOf: try await currentEvent().nights.last?.performances.last?.end ?? .now)
    }

    // MARK: Timp

    /// Minutele de la ora 00:00 a serii. Seara ține de la 18:00 la 06:00, deci o oră de dinainte de prânz
    /// este din ziua următoare.
    private static func minutes(_ clock: String) -> Int {
        let parts = clock.split(separator: ":").compactMap { Int($0) }
        guard parts.count == 2 else { return 0 }
        return (parts[0] < 12 ? parts[0] + 24 : parts[0]) * 60 + parts[1]
    }

    /// Ora de pe ceas, nu secunde adunate la miezul nopții: altfel programul s-ar muta la schimbarea orei.
    private static func time(_ minutes: Int, after midnight: Date) -> Date {
        let calendar = Calendar.festival
        let day = calendar.date(byAdding: .day, value: minutes / 1440, to: midnight) ?? midnight
        return calendar.date(bySettingHour: minutes % 1440 / 60, minute: minutes % 60, second: 0, of: day) ?? day
    }
}

private struct LineUpFile: Decodable {
    struct Evening: Decodable {
        let evening: String
        let slots: [Slot]
    }

    struct Slot: Decodable {
        let start: String
        let artistId: String?
        let artist: String?
    }

    let eventId: String
    let name: String
    let venue: String
    let stage: String
    let evenings: [Evening]
}

private struct ZonesFile: Decodable {
    struct Feature: Decodable {
        struct Properties: Decodable {
            let kind: String
            let id: String
            let name: String?
            let zoneType: String?
            let requiresTicket: Bool?
        }

        struct Geometry: Decodable {
            /// Inelele unui poligon; gol pentru puncte și linii, care au altă formă.
            let coordinates: [[[Double]]]

            private enum CodingKeys: CodingKey { case coordinates }

            init(from decoder: any Decoder) throws {
                let container = try decoder.container(keyedBy: CodingKeys.self)
                coordinates = (try? container.decode([[[Double]]].self, forKey: .coordinates)) ?? []
            }
        }

        let properties: Properties
        let geometry: Geometry
    }

    let features: [Feature]
}
