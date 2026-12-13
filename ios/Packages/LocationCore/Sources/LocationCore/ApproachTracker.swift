import Foundation

/// Pragurile de distanță pe drumul spre locație, de exemplu 50, 15 și 3 km. Fiecare se anunță o singură dată
/// pe seară, iar cine pornește de aproape îl anunță doar pe cel mai mic în care se află deja.
///
/// Pragurile sunt doar pentru drumul spre locație: niciunul după ce telefonul a fost înăuntru în seara aceea
/// și niciunul cât distanța crește.
public struct ApproachTracker: Hashable, Sendable, Codable {
    /// Sub atât, o schimbare de distanță este zgomot și nu spune încotro merge telefonul.
    static let trend = 25.0

    private var evening: String?
    private var closest: Double?
    // Opționale, ca starea salvată de o versiune mai veche să se mai poată citi.
    private var hasArrived: Bool?
    private var reference: Double?
    private var isReceding: Bool?

    public init() {}

    /// Telefonul a fost văzut în incintă: în seara aceasta nu mai este pe drum.
    public mutating func arrive(evening: String) {
        begin(evening)
        hasArrived = true
    }

    /// Seara a fost luată de la capăt pe server. Sensul de mers rămâne: cine pleca nu anunță praguri.
    public mutating func restart() {
        closest = nil
        hasArrived = nil
    }

    /// Telefonul ar trimite praguri acum: nu a fost înăuntru în seara aceasta și nu se depărtează.
    public var isOnTheWay: Bool { hasArrived != true && isReceding != true }

    /// Distanța până la locație, în metri, dacă telefonul tocmai a trecut un prag venind spre ea; altfel nil.
    public mutating func observe(
        _ point: GeoPoint, destination: GeoPoint, thresholds: [Double], evening: String
    ) -> Double? {
        begin(evening)
        let distance = point.distance(to: destination)
        if let reference {
            if abs(distance - reference) >= Self.trend {
                isReceding = distance > reference
                self.reference = distance
            }
        } else {
            reference = distance
        }
        guard hasArrived != true, isReceding != true,
            let threshold = thresholds.filter({ distance <= $0 }).min(), threshold < closest ?? .infinity
        else { return nil }
        closest = threshold
        return distance
    }

    private mutating func begin(_ evening: String) {
        guard self.evening != evening else { return }
        self = ApproachTracker()
        self.evening = evening
    }
}
