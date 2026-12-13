import Foundation

/// O zonă de apropiere din hartă (`kind = "approach_zone"`): un poligon din afara incintei, pe un drum spre o
/// singură poartă publică (`gateID`). Telefonul își potrivește singur poziția cu ea; poziția nu pleacă de pe el.
public struct ApproachZone: Hashable, Sendable, Codable, Identifiable {
    public let id: String
    public let gateID: String
    public let polygon: GeoPolygon

    public init(id: String, gateID: String, polygon: GeoPolygon) {
        self.id = id
        self.gateID = gateID
        self.polygon = polygon
    }
}

/// Zonele de apropiere anunțate în seara aceasta. Fiecare se anunță o singură dată pe seară, pe evenimentul
/// `approach`, ca pragurile de distanță. Ieșirea dintr-o zonă nu trimite nimic.
public struct ApproachZoneTracker: Hashable, Sendable, Codable {
    // Opționale, ca starea salvată de o versiune mai veche să se mai poată citi.
    private var evening: String?
    private var announced: Set<String>?

    public init() {}

    /// Prima zonă, în ordinea din hartă, care conține punctul; nil în afara tuturor.
    public func zone(at point: GeoPoint, zones: [ApproachZone]) -> String? {
        zones.first { $0.polygon.contains(point) }?.id
    }

    /// Id-ul zonei în care este punctul, dacă nu a fost anunțată în seara aceasta; o marchează anunțată.
    public mutating func observe(_ point: GeoPoint, zones: [ApproachZone], evening: String) -> String? {
        begin(evening)
        guard let id = zone(at: point, zones: zones), announced?.contains(id) != true else { return nil }
        announced = (announced ?? []).union([id])
        return id
    }

    /// Zona a plecat deja, pe un eveniment de prag.
    public mutating func announce(_ id: String, evening: String) {
        begin(evening)
        announced = (announced ?? []).union([id])
    }

    /// Seara a fost luată de la capăt pe server: zonele se pot anunța din nou.
    public mutating func restart() {
        announced = nil
    }

    /// Zona pe care o poartă un `approach` acum, sau nil. Se caută doar pe ultima parte a drumului: cu poziție
    /// precisă, cât telefonul trimite praguri (`isOnTheWay`) și la cel mult ultimul inel, cel mai mic prag.
    /// Mai departe nu se schimbă nimic.
    ///
    /// Cu un prag tocmai trecut (`crossedThreshold`), evenimentul pragului poartă zona în care este telefonul,
    /// chiar dacă a mai fost anunțată. Fără prag, doar o zonă încă neanunțată în seara aceasta cere un eveniment.
    public mutating func zone(
        forApproachAt point: GeoPoint, accuracy: Double, distance: Double, thresholds: [Double],
        crossedThreshold: Bool, isOnTheWay: Bool, zones: [ApproachZone], evening: String
    ) -> String? {
        guard !zones.isEmpty, isOnTheWay, accuracy >= 0, accuracy <= LocationFix.maximumAccuracy,
            let lastRing = thresholds.min(), distance <= lastRing
        else { return nil }
        guard crossedThreshold else { return observe(point, zones: zones, evening: evening) }
        guard let id = zone(at: point, zones: zones) else { return nil }
        announce(id, evening: evening)
        return id
    }

    private mutating func begin(_ evening: String) {
        guard self.evening != evening else { return }
        self = ApproachZoneTracker()
        self.evening = evening
    }
}
