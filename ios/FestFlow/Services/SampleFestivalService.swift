import Foundation
import LocationCore

/// Date demo: artiști, program, hartă și statistici inventate, până când aplicația vorbește cu serverul.
struct SampleFestivalService: FestivalService {
    static let ticketCode = "FF-DEMO-2026"
    private static let eventID = "demo-festival"

    let isSampleData = true
    /// Prima seară a programului. Implicit ieri, ca demo-ul să aibă și o seară trecută, și una care urmează.
    let firstNight: Date

    init(now: Date = .now) {
        let today = Calendar.festival.startOfDay(for: now)
        firstNight = Calendar.festival.date(byAdding: .day, value: -1, to: today) ?? today
    }

    func registerTicket(code: String) async throws -> Ticket {
        try await Task.sleep(for: .milliseconds(350))
        guard code.uppercased() == Self.ticketCode else { throw FestivalServiceError.unknownTicket }
        return Ticket(code: Self.ticketCode, eventID: Self.eventID, eventName: "Festival demo")
    }

    func event(id: FestivalEvent.ID) async throws -> FestivalEvent {
        guard id == Self.eventID else { throw FestivalServiceError.unknownEvent }
        return FestivalEvent(id: id, name: "Festival demo", venue: "Arena", nights: nights)
    }

    func saveFavourites(_ artistIDs: [Artist.ID], eventID: FestivalEvent.ID) async throws {}

    // MARK: Program

    private var nights: [FestivalNight] {
        // Minute de la ora 00:00 a serii; peste 1440 înseamnă după miezul nopții.
        let program: [[(name: String, start: Int, length: Int)]] = [
            [
                ("Vera Nord", 1110, 50),
                ("Karst", 1180, 60),
                ("Mihnea Val", 1260, 60),
                ("Nopți Albe", 1340, 70),
                ("DJ Sirena", 1430, 90),
            ],
            [
                ("Trei Faruri", 1110, 50),
                ("Ozana Rei", 1180, 60),
                ("Semnal Slab", 1260, 60),
                ("Kilometrul Zero", 1340, 70),
                ("Delta Lentă", 1430, 90),
            ],
            [
                ("Căpșuni Reci", 1110, 50),
                ("Ilinca Marin", 1180, 60),
                ("Bloc 17", 1260, 60),
                ("Fata Morgana", 1340, 70),
                ("Ultimul Val", 1430, 90),
            ],
        ]
        return program.enumerated().map { index, sets in
            let midnight = day(index)
            return FestivalNight(
                id: "seara-\(index + 1)",
                date: midnight,
                performances: sets.enumerated().map { slot, set in
                    let id = "s\(index + 1)-\(slot + 1)"
                    return Performance(
                        id: id,
                        artist: Artist(id: "artist-\(id)", name: set.name),
                        stage: "Main Stage",
                        start: time(set.start, after: midnight),
                        end: time(set.start + set.length, after: midnight)
                    )
                }
            )
        }
    }

    /// Ora de pe ceas, nu secunde adunate la miezul nopții: altfel programul s-ar muta la schimbarea orei.
    private func time(_ minutes: Int, after midnight: Date) -> Date {
        let calendar = Calendar.festival
        let day = calendar.date(byAdding: .day, value: minutes / 1440, to: midnight) ?? midnight
        return calendar.date(bySettingHour: minutes % 1440 / 60, minute: minutes % 60, second: 0, of: day) ?? day
    }

    private func day(_ offset: Int) -> Date {
        Calendar.festival.date(byAdding: .day, value: offset, to: firstNight) ?? firstNight
    }

    // MARK: Hartă

    /// Aceeași schemă ca în docs/09: promenada pe mijloc, zonele de o parte și de alta, cam 650 pe 300 m.
    func venueZones() async throws -> [VenueZone] {
        let anchor = GeoPoint(latitude: 43.9490, longitude: 28.6250)

        func zone(
            _ id: String, _ name: String, _ kind: VenueZone.Kind, requiresTicket: Bool = false,
            x: Double, y: Double, width: Double, height: Double
        ) -> VenueZone {
            let corners = [(x, y), (x + width, y), (x + width, y + height), (x, y + height)]
            let polygon = GeoPolygon(vertices: corners.map { anchor.offset(east: $0.0, north: $0.1) })
            return VenueZone(zone: Zone(id: id, name: name, polygon: polygon), kind: kind, requiresTicket: requiresTicket)
        }

        return [
            zone("promenada", "Promenada", .promenade, x: 0, y: -22, width: 650, height: 44),
            zone("bar-nord", "Bar Nord", .bar, x: 0, y: 32, width: 100, height: 100),
            zone("arena", "Arena", .stage, requiresTicket: true, x: 115, y: 32, width: 220, height: 118),
            zone("comedie", "Sala de comedie", .stage, requiresTicket: true, x: 350, y: 32, width: 120, height: 100),
            zone("roata", "Roata mare", .attraction, x: 485, y: 32, width: 165, height: 100),
            zone("standuri", "Standuri", .stand, x: 0, y: -132, width: 150, height: 100),
            zone("scena", "Scena centrală", .stage, x: 165, y: -150, width: 190, height: 118),
            zone("bar-sud", "Bar Sud", .bar, x: 370, y: -132, width: 100, height: 100),
            zone("mancare", "Zona de mâncare", .stand, x: 485, y: -132, width: 165, height: 100),
        ]
    }

    // MARK: Statistici

    func statistics() async throws -> VisitorStatistics {
        func entry(_ zoneID: String, _ minutes: Int) -> VisitorStatistics.ZoneTime {
            .init(zoneID: zoneID, duration: TimeInterval(minutes * 60))
        }
        return VisitorStatistics(days: [
            .init(id: "ziua-1", date: day(0), timeInVenue: 248 * 60, zones: [
                entry("arena", 142), entry("promenada", 38), entry("bar-nord", 31), entry("mancare", 24),
            ]),
            .init(id: "ziua-2", date: day(1), timeInVenue: 241 * 60, zones: [
                entry("arena", 96), entry("scena", 57), entry("promenada", 45), entry("bar-sud", 22), entry("roata", 12),
            ]),
        ])
    }
}
