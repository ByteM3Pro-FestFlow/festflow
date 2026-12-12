import Foundation

/// Ce a observat telefonul, gata de trimis. Momentele sunt pe ceasul telefonului.
public enum TrackedEvent: Hashable, Sendable {
    case enter(zoneID: Zone.ID, at: Date, fix: LocationFix)
    case exit(zoneID: Zone.ID, at: Date, fix: LocationFix)
    case point(at: Date, fix: LocationFix)
    case approach(at: Date, distance: Double, eta: TimeInterval?)
}

/// Regulile din docs/05: o intrare se confirmă după 2 minute continue, cu ora primului punct; o ieșire, la al
/// doilea punct consecutiv din afară, cu ora celui dintâi. Cele 2 minute se măsoară pe ceasul evenimentului.
///
/// Starea se poate salva, ca o vizită să nu se piardă când sistemul oprește aplicația.
public struct VisitTracker: Hashable, Sendable, Codable {
    public static let confirmation: TimeInterval = 120
    /// Un punct pe minut al serii, dar nu mai des de atât în timp real, oricât de repede ar curge seara.
    public static let pointInterval: TimeInterval = 60
    public static let minimumWallInterval: TimeInterval = 5
    /// Cât poate lipsi telefonul din urmărire fără ca prezența să înceteze să fie „continuă”.
    static let maximumGap: TimeInterval = 300
    /// Nimeni nu merge atât de repede prin incintă: telefonul a fost mutat, ca în demo, și harta trebuie să arate asta.
    static let jumpSpeed = 15.0

    private struct Candidate: Hashable, Codable {
        let since: Date
        /// Secunde de eveniment petrecute continuu înăuntru.
        var elapsed: TimeInterval = 0
    }

    private struct Observation: Hashable, Codable {
        let at: Date
        let fix: LocationFix
    }

    public private(set) var confirmed: Set<Zone.ID> = []
    private var candidates: [Zone.ID: Candidate] = [:]
    private var leaving: [Zone.ID: Date] = [:]
    private var last: Observation?
    private var lastPoint: Date?
    private var elapsedSincePoint: TimeInterval = 0

    public init() {}

    /// Uită vizitele, dar nu și locul: un telefon care nu se mișcă nu mai primește altă poziție.
    public mutating func restart() {
        let last = last
        self = VisitTracker()
        self.last = last
    }

    /// Telefonul este în perimetru, confirmat.
    public func isInside(_ venue: Venue) -> Bool { confirmed.contains(venue.perimeter.id) }

    /// Zona confirmată în care se află telefonul; nil pe promenadă și în afara incintei.
    public func currentZone(in venue: Venue) -> Zone? { venue.zones.first { confirmed.contains($0.id) } }

    /// O poziție nouă de la telefon. Cele prea imprecise nu spun în ce zonă ești, deci nu schimbă nimic.
    public mutating func observe(_ fix: LocationFix, in venue: Venue, clock: EventClock) -> [TrackedEvent] {
        guard fix.isUsable else { return [] }
        return advance(to: fix.timestamp, fix: fix, in: venue, clock: clock)
    }

    /// Timpul trece și când telefonul stă pe loc, iar sistemul nu mai trimite poziții.
    public mutating func tick(at now: Date, in venue: Venue, clock: EventClock) -> [TrackedEvent] {
        guard let last else { return [] }
        return advance(to: now, fix: last.fix, in: venue, clock: clock)
    }

    private mutating func advance(
        to now: Date, fix: LocationFix, in venue: Venue, clock: EventClock
    ) -> [TrackedEvent] {
        // Sistemul poate livra și poziții mai vechi decât ultima văzută.
        if let last, now <= last.at { return [] }
        let wall = last.map { now.timeIntervalSince($0.at) } ?? 0
        let passed = clock.elapsed(wall)
        let jumped = last.map { $0.fix.point.distance(to: fix.point) > Self.jumpSpeed * max(wall, 1) } ?? false
        if wall > Self.maximumGap { candidates = [:] }
        last = Observation(at: now, fix: fix)
        elapsedSincePoint += passed

        let perimeter = venue.perimeter.id
        let places = venue.places(containing: fix.point)
        var events: [TrackedEvent] = []

        for place in confirmed.intersection(places) { leaving[place] = nil }
        // Zona se părăsește înaintea perimetrului.
        for place in Self.ordered(confirmed.subtracting(places), perimeterFirst: false, perimeter) {
            if let first = leaving[place] {
                leaving[place] = nil
                confirmed.remove(place)
                events.append(.exit(zoneID: place, at: first, fix: fix))
            } else {
                leaving[place] = now
            }
        }

        candidates = candidates.filter { places.contains($0.key) }
        for place in Self.ordered(places.subtracting(confirmed), perimeterFirst: true, perimeter) {
            guard var candidate = candidates[place] else {
                candidates[place] = Candidate(since: now)
                continue
            }
            candidate.elapsed += passed
            candidates[place] = candidate
            // Zonele nu se suprapun: cât ieșirea din cea veche nu e confirmată, omul nu e încă în alta.
            let isBlocked = place != perimeter && confirmed.contains { $0 != perimeter }
            if candidate.elapsed >= Self.confirmation, !isBlocked {
                candidates[place] = nil
                confirmed.insert(place)
                events.append(.enter(zoneID: place, at: candidate.since, fix: fix))
            }
        }

        if confirmed.contains(perimeter), places.contains(perimeter), isPointDue(at: now, jumped: jumped) {
            lastPoint = now
            elapsedSincePoint = 0
            events.append(.point(at: now, fix: fix))
        }
        return events
    }

    private func isPointDue(at now: Date, jumped: Bool) -> Bool {
        guard let lastPoint, !jumped else { return true }
        return elapsedSincePoint >= Self.pointInterval
            && now.timeIntervalSince(lastPoint) >= Self.minimumWallInterval
    }

    private static func ordered(_ places: Set<Zone.ID>, perimeterFirst: Bool, _ perimeter: Zone.ID) -> [Zone.ID] {
        places.sorted { ($0 == perimeter) == ($1 == perimeter) ? $0 < $1 : ($0 == perimeter) == perimeterFirst }
    }
}
