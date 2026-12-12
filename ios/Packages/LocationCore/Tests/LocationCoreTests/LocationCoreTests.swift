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

// MARK: - Aglomerația comparată între zone

/// Începutul serii pe harta demo: opt zone din nouă au cifra ascunsă, iar arena e la 1 % din capacitate.
@Test func relativeCrowdingAtTheStartOfTheEveningIsAllFree() {
    var loads: [String: ZoneLoad] = ["arena": .known(0.01)]
    for zone in ["muzeu", "food-corner", "beraria", "loc-joaca", "merch", "bar-nord", "bar-sud", "lounge"] {
        loads[zone] = .hidden
    }
    let levels = RelativeCrowdLevel.levels(of: loads)
    #expect(levels.count == 9)
    #expect(levels["arena"] == .free)
    let others = levels.filter { $0.key != "arena" }.values
    #expect(others.count == 8)
    #expect(Set(others) == [.nearlyEmpty])
    #expect(Set(levels.values.map(\.isFree)) == [true])
}

/// Mijlocul serii. Părțile: 0,04 / 0,66 = 0,06; 0,12 / 0,66 = 0,18; 0,25 / 0,66 = 0,38; 0,66 / 0,66 = 1.
@Test func relativeCrowdingComparesWithTheBusiestZone() {
    let levels = RelativeCrowdLevel.levels(of: [
        "muzeu": .known(0.04), "beraria": .known(0.12), "food-corner": .known(0.25), "arena": .known(0.66),
        "lounge": .hidden, "promenada": .unknown,
    ])
    #expect(levels["muzeu"] == .free)
    #expect(levels["beraria"] == .free)
    #expect(levels["food-corner"] == .moderate)
    #expect(levels["arena"] == .busiest)
    #expect(levels["lounge"] == .nearlyEmpty)
    // Fără capacitate sau fără date: nicio treaptă.
    #expect(levels["promenada"] == nil)
    #expect(levels.count == 5)
}

/// Pragurile, cu cea mai aglomerată zonă la 0,60: o treime este 0,20, două treimi sunt 0,40.
@Test func relativeCrowdingThresholdsAreOneAndTwoThirds() {
    let levels = RelativeCrowdLevel.levels(of: [
        "a": .known(0.60), "b": .known(0.45), "c": .known(0.39), "d": .known(0.21), "e": .known(0.19), "f": .known(0),
    ])
    #expect(levels == ["a": .busiest, "b": .busy, "c": .moderate, "d": .moderate, "e": .free, "f": .free])
}

@Test func relativeCrowdingMarksEveryZoneTiedForBusiest() {
    let levels = RelativeCrowdLevel.levels(of: ["a": .known(0.3), "b": .known(0.3), "c": .known(0.05)])
    // 0,05 / 0,3 = 0,17, sub o treime.
    #expect(levels == ["a": .busiest, "b": .busiest, "c": .free])
}

/// Avertismentele absolute câștigă: 0,85 este „aproape plin”, deși 0,85 / 1,05 = 0,81 ar fi doar „aglomerat”.
@Test func relativeCrowdingKeepsTheAbsoluteWarnings() {
    let levels = RelativeCrowdLevel.levels(of: [
        "a": .known(0.85), "b": .known(1.05), "c": .known(0.75), "d": .known(0.5), "e": .known(0.2), "f": .known(0.8),
        "g": .known(1),
    ])
    // 0,75 / 1,05 = 0,71; 0,5 / 1,05 = 0,48; 0,2 / 1,05 = 0,19.
    #expect(levels == [
        "a": .nearlyFull, "b": .full, "c": .busy, "d": .moderate, "e": .free, "f": .nearlyFull, "g": .full,
    ])
}

@Test func relativeCrowdingWithNothingKnownIsFreeOrMissing() {
    #expect(RelativeCrowdLevel.levels(of: ["a": .hidden, "b": .hidden]) == ["a": .nearlyEmpty, "b": .nearlyEmpty])
    #expect(RelativeCrowdLevel.levels(of: ["a": ZoneLoad.unknown, "b": .unknown]).isEmpty)
    #expect(RelativeCrowdLevel.levels(of: [String: ZoneLoad]()).isEmpty)
}

@Test func relativeCrowdingWithASingleZone() {
    // Singura zonă cu cifră este și cea mai aglomerată, de la 5 % în sus.
    #expect(RelativeCrowdLevel.levels(of: ["a": .known(0.3), "b": .hidden]) == ["a": .busiest, "b": .nearlyEmpty])
    #expect(RelativeCrowdLevel.levels(of: ["a": .known(0.05)]) == ["a": .busiest])
    #expect(RelativeCrowdLevel.levels(of: ["a": .known(0.049)]) == ["a": .free])
    #expect(RelativeCrowdLevel.levels(of: ["a": .known(0.9)]) == ["a": .nearlyFull])
}
