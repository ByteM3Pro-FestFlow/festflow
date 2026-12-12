import Foundation
import LocationCore

struct Ticket: Hashable, Codable, Sendable {
    let code: String
    let eventID: String
    let eventName: String
}

struct Artist: Identifiable, Hashable, Codable, Sendable {
    let id: String
    let name: String
}

struct Performance: Identifiable, Hashable, Codable, Sendable {
    let id: String
    let artist: Artist
    let stage: String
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

struct VisitorStatistics: Hashable, Sendable {
    struct ZoneTime: Hashable, Sendable {
        let zoneID: VenueZone.ID
        let duration: TimeInterval
    }

    struct Day: Identifiable, Hashable, Sendable {
        let id: String
        let date: Date
        /// Timpul în perimetru. Poate depăși suma zonelor: între ele rămân alei care nu sunt zone.
        let timeInVenue: TimeInterval
        let zones: [ZoneTime]
    }

    let days: [Day]

    func timeInVenue(dayID: Day.ID? = nil) -> TimeInterval {
        days.filter { dayID == nil || $0.id == dayID }.reduce(0) { $0 + $1.timeInVenue }
    }

    /// Timpul pe fiecare zonă, de la cel mai lung. `dayID` nil înseamnă toate zilele.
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
