import Foundation
import Testing
@testable import LocationCore

private let anchor = GeoPoint(latitude: 43.95, longitude: 28.63)

private func rectangle(_ x: Double, _ y: Double, _ width: Double, _ height: Double) -> GeoPolygon {
    GeoPolygon(vertices: [
        anchor.offset(east: x, north: y),
        anchor.offset(east: x + width, north: y),
        anchor.offset(east: x + width, north: y + height),
        anchor.offset(east: x, north: y + height),
    ])
}

@Test func distanceMatchesKnownValue() {
    // Un grad de latitudine pe o sferă cu raza medie a Pământului.
    let d = GeoPoint(latitude: 0, longitude: 0).distance(to: GeoPoint(latitude: 1, longitude: 0))
    #expect(abs(d - 111_195) < 1)
}

@Test func offsetAndDistanceAgree() {
    let moved = anchor.offset(east: 300, north: 400)
    #expect(abs(anchor.distance(to: moved) - 500) < 0.1)
}

@Test func polygonContainsOnlyInnerPoints() {
    let polygon = rectangle(0, 0, 100, 40)
    #expect(polygon.contains(anchor.offset(east: 50, north: 20)))
    #expect(!polygon.contains(anchor.offset(east: 101, north: 20)))
    #expect(!polygon.contains(anchor.offset(east: 50, north: -1)))
}

@Test func concavePolygonExcludesTheNotch() {
    // Un L: lipsește pătratul din dreapta sus.
    let polygon = GeoPolygon(vertices: [(0, 0), (100, 0), (100, 50), (50, 50), (50, 100), (0, 100)].map {
        anchor.offset(east: $0.0, north: $0.1)
    })
    #expect(polygon.contains(anchor.offset(east: 25, north: 75)))
    #expect(!polygon.contains(anchor.offset(east: 75, north: 75)))
}

@Test func closedRingIsNormalised() {
    let open = rectangle(0, 0, 10, 10)
    let closed = GeoPolygon(vertices: open.vertices + [open.vertices[0]])
    #expect(open == closed)
    #expect(closed.labelPoint == open.labelPoint)
}

@Test func degeneratePolygonContainsNothing() {
    #expect(!GeoPolygon(vertices: [anchor]).contains(anchor))
    #expect(GeoPolygon(vertices: []).labelPoint == nil)
}

@Test func zoneMapIgnoresImpreciseFixes() {
    let map = ZoneMap(zones: [
        Zone(id: "bar", name: "Bar", polygon: rectangle(0, 0, 100, 40)),
        Zone(id: "scena", name: "Scena", polygon: rectangle(0, 50, 100, 40)),
    ])
    let point = anchor.offset(east: 50, north: 70)
    func fix(_ accuracy: Double) -> LocationFix {
        LocationFix(point: point, horizontalAccuracy: accuracy, timestamp: .now)
    }
    #expect(map.zone(for: fix(50))?.id == "scena")
    #expect(map.zone(for: fix(51)) == nil)
    #expect(map.zone(for: fix(-1)) == nil)
    #expect(map.zone(containing: anchor.offset(east: 500, north: 0)) == nil)
}

@Test func crowdLevelFollowsThePanelThresholds() {
    #expect(CrowdLevel(load: 0) == .free)
    #expect(CrowdLevel(load: 0.49) == .free)
    #expect(CrowdLevel(load: 0.5) == .filling)
    #expect(CrowdLevel(load: 0.79) == .filling)
    #expect(CrowdLevel(load: 0.8) == .nearlyFull)
    #expect(CrowdLevel(load: 0.99) == .nearlyFull)
    #expect(CrowdLevel(load: 1) == .full)
    #expect(CrowdLevel(load: 1.4) == .full)
}
