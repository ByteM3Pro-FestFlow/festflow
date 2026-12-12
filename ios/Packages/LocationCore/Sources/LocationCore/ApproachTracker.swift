import Foundation

/// Pragurile de distanță pe drumul spre locație, de exemplu 50, 15 și 3 km. Fiecare se anunță o singură dată
/// pe seară, iar cine pornește de aproape îl anunță doar pe cel mai mic în care se află deja.
public struct ApproachTracker: Hashable, Sendable, Codable {
    private var evening: String?
    private var closest: Double?

    public init() {}

    /// Distanța până la locație, în metri, dacă telefonul tocmai a trecut un prag; altfel nil.
    public mutating func observe(
        _ point: GeoPoint, destination: GeoPoint, thresholds: [Double], evening: String
    ) -> Double? {
        if self.evening != evening {
            self.evening = evening
            closest = nil
        }
        let distance = point.distance(to: destination)
        guard let threshold = thresholds.filter({ distance <= $0 }).min(), threshold < closest ?? .infinity else {
            return nil
        }
        closest = threshold
        return distance
    }
}
