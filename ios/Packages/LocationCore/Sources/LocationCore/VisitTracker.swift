import Foundation

/// Ce a observat telefonul, gata de trimis. Momentele sunt pe ceasul telefonului.
public enum TrackedEvent: Hashable, Sendable {
    case enter(zoneID: Zone.ID, at: Date, fix: LocationFix)
    /// Ora și poziția sunt ale ultimului moment în care telefonul a fost văzut înăuntru. Poziția lipsește doar
    /// pentru o vizită începută de o versiune care nu o păstra.
    case exit(zoneID: Zone.ID, at: Date, fix: LocationFix?)
    case point(at: Date, fix: LocationFix)
    /// `zoneID` este zona de apropiere în care se află telefonul, doar id-ul ei, niciodată poziția.
    case approach(at: Date, distance: Double, eta: TimeInterval?, zoneID: String? = nil)
}

/// Regulile din docs/05: o intrare se confirmă după 2 minute continue, cu ora primului punct; o ieșire, la a
/// doua poziție consecutivă din afară, cu ora și locul ultimului moment dinăuntru. Cele 2 minute se măsoară pe
/// ceasul evenimentului. Bătaia de ceas (`tick`) lasă timpul să treacă, dar nu este o poziție: nu confirmă ieșiri.
///
/// Nicio poziție din afara incintei nu pleacă de aici, nici după o pauză în urmărire.
///
/// Starea se poate salva, ca o vizită să nu se piardă când sistemul oprește aplicația.
public struct VisitTracker: Hashable, Sendable, Codable {
    public static let confirmation: TimeInterval = 120
    /// Un punct pe minut al serii, dar cel mult unul pe secundă reală, oricât de repede ar curge seara:
    /// la 72× punctele rămân la mai puțin de 2 minute ale serii, cum cere contractul.
    public static let pointInterval: TimeInterval = 60
    public static let minimumWallInterval: TimeInterval = 0.9
    /// Cât poate lipsi telefonul din urmărire fără ca prezența să înceteze să fie „continuă”.
    static let maximumGap: TimeInterval = 300
    /// Nimeni nu merge atât de repede prin incintă: telefonul a fost mutat, ca în demo, și harta trebuie să arate asta.
    /// Un salt cere și o viteză imposibilă, și o distanță adevărată, peste zgomotul GPS-ului.
    static let jumpSpeed = 15.0
    static let jumpDistance = 30.0
    /// Fără o poziție bună mai nouă de atât, în timp real, telefonul nu mai știe unde este: bătăile de ceas
    /// nu mai trimit puncte și nu mai prelungesc nimic.
    static let staleAfter: TimeInterval = 120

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
    /// Ultimul moment în care telefonul a fost văzut în fiecare loc confirmat. Opțional, ca starea salvată de o
    /// versiune mai veche să se mai poată citi.
    private var seen: [Zone.ID: Observation]?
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

    /// O poziție a căzut în afara unui loc confirmat, iar ieșirea își așteaptă a doua poziție.
    public var isLeaving: Bool { !leaving.isEmpty }

    /// Zona confirmată în care se află telefonul; nil pe promenadă și în afara incintei.
    public func currentZone(in venue: Venue) -> Zone? { venue.zones.first { confirmed.contains($0.id) } }

    /// O poziție nouă de la telefon. Cele prea imprecise nu spun în ce zonă ești, deci nu schimbă nimic.
    public mutating func observe(_ fix: LocationFix, in venue: Venue, clock: EventClock) -> [TrackedEvent] {
        guard fix.isUsable else { return [] }
        return advance(to: fix.timestamp, fix: fix, isPosition: true, in: venue, clock: clock)
    }

    /// Timpul trece și între două poziții: intrările se confirmă și punctele pleacă la timp. O bătaie de ceas
    /// nu spune însă unde este telefonul, deci nu confirmă o ieșire și nu ține loc de poziție la nesfârșit.
    public mutating func tick(at now: Date, in venue: Venue, clock: EventClock) -> [TrackedEvent] {
        guard let last, now.timeIntervalSince(last.fix.timestamp) <= Self.staleAfter else { return [] }
        return advance(to: now, fix: last.fix, isPosition: false, in: venue, clock: clock)
    }

    private mutating func advance(
        to now: Date, fix: LocationFix, isPosition: Bool, in venue: Venue, clock: EventClock
    ) -> [TrackedEvent] {
        // Sistemul poate livra și poziții mai vechi decât ultima văzută.
        if let last, now <= last.at { return [] }
        let wall = last.map { now.timeIntervalSince($0.at) } ?? 0
        let passed = clock.elapsed(wall)
        let jumped = isPosition && last.map { Self.isJump(from: $0.fix, to: fix) } == true
        if wall > Self.maximumGap { candidates = [:] }
        last = Observation(at: now, fix: fix)
        elapsedSincePoint += passed

        let perimeter = venue.perimeter.id
        let places = venue.places(containing: fix.point)
        var events: [TrackedEvent] = []

        for place in confirmed.intersection(places) {
            leaving[place] = nil
            seen = (seen ?? [:]).merging([place: Observation(at: now, fix: fix)]) { $1 }
        }
        // Zona se părăsește înaintea perimetrului. Doar o poziție adevărată poate confirma ieșirea.
        for place in Self.ordered(confirmed.subtracting(places), perimeterFirst: false, perimeter) where isPosition {
            if let first = leaving[place] {
                leaving[place] = nil
                confirmed.remove(place)
                // Vizita se încheie cu ultimul moment dinăuntru: după o pauză în urmărire, prima poziție din
                // afară poate fi cu mult mai târzie și mult mai departe.
                let inside = seen?.removeValue(forKey: place)
                events.append(.exit(zoneID: place, at: inside?.at ?? first, fix: inside?.fix))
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
                seen = (seen ?? [:]).merging([place: Observation(at: now, fix: fix)]) { $1 }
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

    private static func isJump(from old: LocationFix, to new: LocationFix) -> Bool {
        let distance = old.point.distance(to: new.point)
        let wall = new.timestamp.timeIntervalSince(old.timestamp)
        return distance >= max(jumpDistance, old.horizontalAccuracy + new.horizontalAccuracy)
            && distance > jumpSpeed * max(wall, 1)
    }

    private static func ordered(_ places: Set<Zone.ID>, perimeterFirst: Bool, _ perimeter: Zone.ID) -> [Zone.ID] {
        places.sorted { ($0 == perimeter) == ($1 == perimeter) ? $0 < $1 : ($0 == perimeter) == perimeterFirst }
    }
}
