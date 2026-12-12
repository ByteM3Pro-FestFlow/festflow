/// Incinta unui eveniment: perimetrul, cercul care îl cuprinde și zonele dinăuntru.
public struct Venue: Hashable, Sendable, Codable {
    /// Cercul supravegheat de sistem cât telefonul e departe.
    public struct Circle: Hashable, Sendable, Codable {
        public let center: GeoPoint
        public let radius: Double

        public init(center: GeoPoint, radius: Double) {
            self.center = center
            self.radius = radius
        }

        public func contains(_ point: GeoPoint, margin: Double = 0) -> Bool {
            center.distance(to: point) <= radius + margin
        }
    }

    public let perimeter: Zone
    public let circle: Circle
    public let zones: [Zone]

    public init(perimeter: Zone, circle: Circle, zones: [Zone]) {
        self.perimeter = perimeter
        self.circle = circle
        self.zones = zones
    }

    /// Unde cade punctul acum, înainte de orice confirmare: zona, promenada (perimetrul) sau nil în afara incintei.
    public func place(containing point: GeoPoint) -> Zone? {
        guard perimeter.polygon.contains(point) else { return nil }
        return ZoneMap(zones: zones).zone(containing: point) ?? perimeter
    }

    /// Perimetrul și zona în care cade punctul; gol în afara incintei. Zonele nu se suprapun.
    func places(containing point: GeoPoint) -> Set<Zone.ID> {
        guard perimeter.polygon.contains(point) else { return [] }
        var places: Set = [perimeter.id]
        if let zone = ZoneMap(zones: zones).zone(containing: point) { places.insert(zone.id) }
        return places
    }
}
