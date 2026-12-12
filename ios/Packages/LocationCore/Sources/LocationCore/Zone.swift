import Foundation

public struct Zone: Identifiable, Hashable, Sendable, Codable {
    public let id: String
    public let name: String
    public let polygon: GeoPolygon

    public init(id: String, name: String, polygon: GeoPolygon) {
        self.id = id
        self.name = name
        self.polygon = polygon
    }
}

/// O citire de poziție, cu precizia raportată de telefon.
public struct LocationFix: Hashable, Sendable, Codable {
    /// Peste acest prag punctul nu spune în ce zonă ești (docs/05).
    public static let maximumAccuracy = 50.0

    public let point: GeoPoint
    /// Raza de eroare, în metri. Negativă înseamnă poziție invalidă, ca în Core Location.
    public let horizontalAccuracy: Double
    public let timestamp: Date

    public init(point: GeoPoint, horizontalAccuracy: Double, timestamp: Date) {
        self.point = point
        self.horizontalAccuracy = horizontalAccuracy
        self.timestamp = timestamp
    }

    public var isUsable: Bool {
        horizontalAccuracy >= 0 && horizontalAccuracy <= Self.maximumAccuracy
    }
}

/// Zonele unei incinte. Regulile de vizită (2 minute, ieșire confirmată) vin peste el, în taskul 13.
public struct ZoneMap: Sendable {
    public let zones: [Zone]

    public init(zones: [Zone]) {
        self.zones = zones
    }

    /// Prima zonă, în ordinea dată, care conține punctul.
    public func zone(containing point: GeoPoint) -> Zone? {
        zones.first { $0.polygon.contains(point) }
    }

    /// Ca mai sus, dar `nil` și când citirea e prea imprecisă ca să conteze.
    public func zone(for fix: LocationFix) -> Zone? {
        fix.isUsable ? zone(containing: fix.point) : nil
    }
}
