import Foundation

/// Povestea festivalului pentru un vizitator: cifrele din „Festivalul tău”, calculate din vizite și program.
struct FestivalRecap: Identifiable, Hashable, Sendable {
    struct ArtistTime: Identifiable, Hashable, Sendable {
        let artist: Artist
        let duration: TimeInterval
        var id: Artist.ID { artist.id }
    }

    struct ZoneShare: Identifiable, Hashable, Sendable {
        let zone: VenueZone
        let duration: TimeInterval
        var id: VenueZone.ID { zone.id }
    }

    enum Profile: Hashable, Sendable { case stage, nightOwl, explorer, balanced }

    /// Sub atât, vizitatorul doar a trecut pe lângă scenă.
    static let minimumSetTime: TimeInterval = 10 * 60

    var id: String { eventName }
    let eventName: String
    let nights: [VisitorStatistics.Day]
    let timeInVenue: TimeInterval
    /// Artiștii prinși, de la cel la care a stat cel mai mult.
    let artists: [ArtistTime]
    /// Zonele, de la cea mai lungă ședere.
    let zones: [ZoneShare]
    /// Timpul din perimetru petrecut în afara zonelor, adică pe promenadă și pe alei.
    let promenadeTime: TimeInterval
    /// Favoriții care au cântat deja, în ordinea preferinței. Cei care urmează nu pot fi încă ratați.
    let favourites: [Artist]
    let timeAfterMidnight: TimeInterval
    let stageTime: TimeInterval
    let profile: Profile

    /// Nil când nu există nicio seară de povestit.
    init?(event: FestivalEvent, zones venueZones: [VenueZone], statistics: VisitorStatistics, favourites: [Artist]) {
        guard !statistics.days.isEmpty else { return nil }
        eventName = event.name
        nights = statistics.days.sorted { $0.date < $1.date }
        timeInVenue = statistics.timeInVenue()
        let played = Set(event.nights.flatMap(\.performances).filter { $0.end <= statistics.asOf }.map(\.artist.id))
        self.favourites = favourites.filter { played.contains($0.id) }

        var perArtist: [Artist: TimeInterval] = [:]
        let visits = statistics.days.flatMap(\.visits)
        for set in event.nights.flatMap(\.performances) {
            let seen = visits
                .filter { $0.zoneID == set.stageZoneID }
                .reduce(0) { $0 + Self.overlap($1.start, $1.end, set.start, set.end) }
            if seen >= Self.minimumSetTime { perArtist[set.artist, default: 0] += seen }
        }
        artists = perArtist
            .map { ArtistTime(artist: $0.key, duration: $0.value) }
            .sorted { ($0.duration, $1.artist.id) > ($1.duration, $0.artist.id) }

        let zoneTimes = statistics.timePerZone()
        zones = zoneTimes.compactMap { entry in
            venueZones.first { $0.id == entry.zoneID }.map { ZoneShare(zone: $0, duration: entry.duration) }
        }

        timeAfterMidnight = statistics.days.reduce(0) { total, day in
            guard let stay = day.stay else { return total }
            let calendar = Calendar.festival
            let midnight = calendar.date(byAdding: .day, value: 1, to: calendar.startOfDay(for: day.date)) ?? stay.departure
            return total + max(0, stay.departure.timeIntervalSince(max(midnight, stay.arrival)))
        }

        promenadeTime = max(0, timeInVenue - zones.reduce(0) { $0 + $1.duration })
        stageTime = zones.filter { $0.zone.kind == .stage }.reduce(0) { $0 + $1.duration }
        profile = if timeInVenue > 0, stageTime / timeInVenue >= 0.6 {
            .stage
        } else if timeInVenue > 0, timeAfterMidnight / timeInVenue >= 0.5 {
            .nightOwl
        } else if zones.count >= 6 {
            .explorer
        } else {
            .balanced
        }
    }

    var favouritesSeen: [Artist] {
        let seen = Set(artists.map(\.artist.id))
        return favourites.filter { seen.contains($0.id) }
    }

    /// Fals când un server mai vechi a dat doar totaluri: atunci nu știm ce artiști au fost prinși, deci nici care au fost ratați.
    var knowsVisits: Bool { nights.contains { !$0.visits.isEmpty } }

    var longestNight: VisitorStatistics.Day? { nights.max { $0.timeInVenue < $1.timeInVenue } }

    /// Seara cu plecarea cea mai târzie pe ceas, nu cea mai recentă. Seara din care vizitatorul nu a
    /// plecat încă nu are o plecare.
    var latestDeparture: (night: VisitorStatistics.Day, departure: Date)? {
        nights
            .compactMap { night -> (night: VisitorStatistics.Day, departure: Date)? in
                guard let stay = night.stay, !stay.isOngoing else { return nil }
                return (night, stay.departure)
            }
            .max { $0.departure.timeIntervalSince($0.night.date) < $1.departure.timeIntervalSince($1.night.date) }
    }

    /// Seara din care vizitatorul nu a plecat încă, cu ora la care a sosit.
    var ongoingStay: (night: VisitorStatistics.Day, arrival: Date)? {
        nights.lazy
            .compactMap { night -> (night: VisitorStatistics.Day, arrival: Date)? in
                guard let stay = night.stay, stay.isOngoing else { return nil }
                return (night, stay.arrival)
            }
            .last
    }

    /// Cât din timpul petrecut în Nibiru a fost la o scenă, în procente întregi.
    var stagePercent: Int {
        timeInVenue > 0 ? Int((stageTime / timeInVenue * 100).rounded()) : 0
    }

    var afterMidnightPercent: Int {
        timeInVenue > 0 ? Int((timeAfterMidnight / timeInVenue * 100).rounded()) : 0
    }

    private static func overlap(_ a: Date, _ b: Date, _ c: Date, _ d: Date) -> TimeInterval {
        max(0, min(b, d).timeIntervalSince(max(a, c)))
    }
}
