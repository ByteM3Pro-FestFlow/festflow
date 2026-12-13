import Foundation
import LocationCore

struct Ticket: Hashable, Codable, Sendable {
    let code: String
    let eventID: String
    let eventName: String
    /// Tipul de bilet cumpărat din aplicație; nil pentru un bilet adăugat cu codul.
    var offerName: String? = nil
}

/// Un tip de bilet pus în vânzare.
struct TicketOffer: Identifiable, Hashable, Sendable {
    let id: String
    let name: String
    let detail: String
    /// Prețul în lei, fără bani.
    let priceLei: Int
}

/// Un festival din catalog: ce vede vizitatorul înainte să aibă bilet. Programul lui este un `FestivalEvent`
/// cu același id.
struct Festival: Identifiable, Hashable, Sendable {
    let id: FestivalEvent.ID
    let name: String
    let venue: String
    let firstNight: Date
    let lastNight: Date
    let tagline: String
    /// Numele ilustrației din `Assets.xcassets/Illustrations`.
    let artwork: String
    /// Câteva nume din program, pentru cardul din listă.
    let headliners: [String]
    let offers: [TicketOffer]
    /// Adevărat când festivalul sau datele lui sunt inventate pentru demo.
    let isSimulated: Bool
}

struct Artist: Identifiable, Hashable, Codable, Sendable {
    let id: String
    let name: String
}

struct Performance: Identifiable, Hashable, Codable, Sendable {
    let id: String
    let artist: Artist
    let stage: String
    /// Zona în care se află scena; după ea aflăm ce concerte a prins vizitatorul.
    let stageZoneID: String
    let start: Date
    let end: Date
}

/// O seară de festival. Concertele de după miezul nopții țin de seara în care a început programul.
struct FestivalNight: Identifiable, Hashable, Codable, Sendable {
    let id: String
    let date: Date
    let performances: [Performance]
}

struct FestivalEvent: Identifiable, Hashable, Codable, Sendable {
    let id: String
    let name: String
    let venue: String
    let nights: [FestivalNight]
    /// Serverul marchează evenimentul demo, ale cărui date vin și de la telefoane virtuale.
    var isSimulated = false

    /// Artiștii în ordinea programului, o singură dată fiecare.
    var artists: [Artist] {
        var seen = Set<Artist.ID>()
        return nights.flatMap(\.performances).map(\.artist).filter { seen.insert($0.id).inserted }
    }
}

struct VenueZone: Identifiable, Hashable, Sendable {
    /// Aceleași valori ca `ZoneType` din contract.
    enum Kind: String, Sendable { case promenade, stage, bar, stand, attraction }

    let zone: Zone
    let kind: Kind
    let requiresTicket: Bool

    var id: String { zone.id }
    var name: String { zone.name }
}

/// Harta unui eveniment. Promenada este tot ce se află în perimetru și în afara zonelor.
struct VenueLayout: Hashable, Sendable {
    let perimeter: GeoPolygon?
    let zones: [VenueZone]
}

/// Ce a făcut vizitatorul, seară de seară. Toate cifrele de pe ecrane se calculează din vizite,
/// deci nu se pot contrazice între ele.
struct VisitorStatistics: Hashable, Sendable {
    struct ZoneTime: Hashable, Sendable {
        let zoneID: VenueZone.ID
        let duration: TimeInterval
    }

    struct Visit: Hashable, Sendable {
        let zoneID: VenueZone.ID
        let start: Date
        let end: Date

        var duration: TimeInterval { end.timeIntervalSince(start) }
    }

    /// Intervalul petrecut în perimetru într-o seară.
    struct Stay: Hashable, Sendable {
        let arrival: Date
        let departure: Date
        /// Adevărat cât vizitatorul este încă înăuntru: `departure` este atunci ora cifrelor, nu o plecare.
        var isOngoing = false

        var duration: TimeInterval { departure.timeIntervalSince(arrival) }
    }

    struct Day: Identifiable, Hashable, Sendable {
        /// Același id cu seara din program.
        let id: FestivalNight.ID
        let date: Date
        /// Timpul în perimetru. Poate depăși suma zonelor: între ele rămân alei care nu sunt zone.
        let timeInVenue: TimeInterval
        let zones: [ZoneTime]
        /// Nil când știm doar totalurile, ca în răspunsul unui server mai vechi.
        let stay: Stay?
        /// Vizitele una câte una; goală când știm doar totalurile.
        let visits: [Visit]

        /// Din vizitele ținute minte pe telefon.
        init(id: FestivalNight.ID, date: Date, stay: Stay, visits: [Visit]) {
            self.id = id
            self.date = date
            self.stay = stay
            self.visits = visits
            timeInVenue = stay.duration
            zones = Dictionary(grouping: visits, by: \.zoneID).map { zoneID, visits in
                ZoneTime(zoneID: zoneID, duration: visits.reduce(0) { $0 + $1.duration })
            }
        }

        /// Din răspunsul serverului. Totalurile rămân ale lui: cine a ieșit și a revenit are o ședere
        /// mai lungă decât timpul petrecut înăuntru. Un server mai vechi nu trimite șederea și vizitele.
        init(
            id: FestivalNight.ID, date: Date, timeInVenue: TimeInterval, zones: [ZoneTime],
            stay: Stay? = nil, visits: [Visit] = []
        ) {
            self.id = id
            self.date = date
            self.timeInVenue = timeInVenue
            self.zones = zones
            self.stay = stay
            self.visits = visits
        }
    }

    let days: [Day]
    /// Momentul pentru care sunt valabile cifrele, pe ceasul evenimentului.
    let asOf: Date

    func timeInVenue(dayID: Day.ID? = nil) -> TimeInterval {
        days.filter { dayID == nil || $0.id == dayID }.reduce(0) { $0 + $1.timeInVenue }
    }

    /// Timpul pe fiecare zonă, de la cel mai lung. `dayID` nil înseamnă toate serile.
    func timePerZone(dayID: Day.ID? = nil) -> [ZoneTime] {
        var totals: [VenueZone.ID: TimeInterval] = [:]
        for day in days where dayID == nil || day.id == dayID {
            for entry in day.zones { totals[entry.zoneID, default: 0] += entry.duration }
        }
        return totals
            .map { ZoneTime(zoneID: $0.key, duration: $0.value) }
            .sorted { ($0.duration, $1.zoneID) > ($1.duration, $0.zoneID) }
    }
}
