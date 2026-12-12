/// Un poligon simplu, fără găuri. Inelul se închide singur: ultimul vârf poate repeta primul sau nu.
public struct GeoPolygon: Hashable, Sendable, Codable {
    public let vertices: [GeoPoint]

    public init(vertices: [GeoPoint]) {
        if vertices.count > 1, vertices.first == vertices.last {
            self.vertices = Array(vertices.dropLast())
        } else {
            self.vertices = vertices
        }
    }

    /// Testul par-impar. Corect la scara unei incinte; nu tratează poligoane peste antimeridian.
    public func contains(_ point: GeoPoint) -> Bool {
        guard vertices.count >= 3 else { return false }
        var inside = false
        var previous = vertices[vertices.count - 1]
        for current in vertices {
            if (current.latitude > point.latitude) != (previous.latitude > point.latitude) {
                let t = (point.latitude - current.latitude) / (previous.latitude - current.latitude)
                let crossing = current.longitude + t * (previous.longitude - current.longitude)
                if point.longitude < crossing { inside.toggle() }
            }
            previous = current
        }
        return inside
    }

    /// Media vârfurilor: un loc bun pentru etichetă la poligoane convexe.
    public var labelPoint: GeoPoint? {
        guard !vertices.isEmpty else { return nil }
        let count = Double(vertices.count)
        return GeoPoint(
            latitude: vertices.reduce(0) { $0 + $1.latitude } / count,
            longitude: vertices.reduce(0) { $0 + $1.longitude } / count
        )
    }
}
