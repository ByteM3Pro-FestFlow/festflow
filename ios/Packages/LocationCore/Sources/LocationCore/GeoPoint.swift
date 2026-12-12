import Foundation

/// Un punct WGS 84, în grade. Nu depinde de Core Location, ca pachetul să compileze și pe Linux.
public struct GeoPoint: Hashable, Sendable, Codable {
    public var latitude: Double
    public var longitude: Double

    public init(latitude: Double, longitude: Double) {
        self.latitude = latitude
        self.longitude = longitude
    }

    static let earthRadius = 6_371_008.8

    /// Distanța pe sferă, în metri (haversine).
    public func distance(to other: GeoPoint) -> Double {
        let lat1 = latitude * .pi / 180
        let lat2 = other.latitude * .pi / 180
        let dLat = lat2 - lat1
        let dLon = (other.longitude - longitude) * .pi / 180
        let a = sin(dLat / 2) * sin(dLat / 2) + cos(lat1) * cos(lat2) * sin(dLon / 2) * sin(dLon / 2)
        return 2 * Self.earthRadius * asin(min(1, sqrt(a)))
    }

    /// Punctul aflat la `east` metri spre est și `north` metri spre nord. Precis pe câțiva kilometri.
    public func offset(east: Double, north: Double) -> GeoPoint {
        let dLat = north / Self.earthRadius
        let dLon = east / (Self.earthRadius * cos(latitude * .pi / 180))
        return GeoPoint(
            latitude: latitude + dLat * 180 / .pi,
            longitude: longitude + dLon * 180 / .pi
        )
    }
}
