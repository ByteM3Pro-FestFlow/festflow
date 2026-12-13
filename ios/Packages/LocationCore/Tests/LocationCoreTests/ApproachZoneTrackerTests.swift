import Foundation
import Testing

@testable import LocationCore

private let venue = GeoPoint(latitude: 43.95, longitude: 28.63)
private let evening = "2025-07-12"
private let thresholds: [Double] = [50_000, 15_000, 3_000]

/// Un pătrat de 200 m, cu centrul la `north` metri nord de incintă și `east` metri est.
private func square(_ id: String, gate: String = "poarta-vest", east: Double = 0, north: Double) -> ApproachZone {
    let half = 100.0
    return ApproachZone(
        id: id, gateID: gate,
        polygon: GeoPolygon(vertices: [
            venue.offset(east: east - half, north: north - half), venue.offset(east: east + half, north: north - half),
            venue.offset(east: east + half, north: north + half), venue.offset(east: east - half, north: north + half),
        ]))
}

private let gara = square("apropiere-gara", north: 1_500)
private let parcare = square("apropiere-parcare", gate: "poarta-est", east: 1_000, north: 1_500)
private let zones = [gara, parcare]

private func at(east: Double = 0, north: Double) -> GeoPoint { venue.offset(east: east, north: north) }

@Test func aZoneIsAnnouncedOncePerEvening() {
    var tracker = ApproachZoneTracker()
    #expect(tracker.observe(at(north: 1_500), zones: zones, evening: evening) == "apropiere-gara")
    #expect(tracker.observe(at(north: 1_520), zones: zones, evening: evening) == nil)
    // Ieșirea și întoarcerea nu anunță din nou.
    #expect(tracker.observe(at(north: 1_800), zones: zones, evening: evening) == nil)
    #expect(tracker.observe(at(north: 1_500), zones: zones, evening: evening) == nil)
}

@Test func aSecondZoneIsAnnouncedToo() {
    var tracker = ApproachZoneTracker()
    #expect(tracker.observe(at(north: 1_500), zones: zones, evening: evening) == "apropiere-gara")
    #expect(tracker.observe(at(east: 1_000, north: 1_500), zones: zones, evening: evening) == "apropiere-parcare")
}

@Test func aPointOutsideEveryZoneGivesNothing() {
    var tracker = ApproachZoneTracker()
    #expect(tracker.zone(at: at(north: 500), zones: zones) == nil)
    #expect(tracker.observe(at(north: 500), zones: zones, evening: evening) == nil)
    #expect(tracker.observe(at(north: 1_500), zones: [], evening: evening) == nil)
}

@Test func aNewEveningAnnouncesAgain() {
    var tracker = ApproachZoneTracker()
    #expect(tracker.observe(at(north: 1_500), zones: zones, evening: evening) != nil)
    #expect(tracker.observe(at(north: 1_500), zones: zones, evening: "2025-07-13") == "apropiere-gara")
}

@Test func aRestartedEveningAnnouncesAgain() {
    var tracker = ApproachZoneTracker()
    #expect(tracker.observe(at(north: 1_500), zones: zones, evening: evening) != nil)
    tracker.restart()
    #expect(tracker.observe(at(north: 1_500), zones: zones, evening: evening) == "apropiere-gara")
}

@Test func overlappingZonesGiveTheFirstInMapOrder() {
    let wide = square("apropiere-larga", gate: "poarta-est", north: 1_550)
    var tracker = ApproachZoneTracker()
    #expect(tracker.zone(at: at(north: 1_550), zones: [gara, wide]) == "apropiere-gara")
    #expect(tracker.zone(at: at(north: 1_550), zones: [wide, gara]) == "apropiere-larga")
    #expect(tracker.observe(at(north: 1_550), zones: [wide, gara], evening: evening) == "apropiere-larga")
}

@Test func zoneStateFromAnOlderVersionStillLoads() throws {
    // Starea motorului de dinainte nu are deloc zonele, iar una de aici poate pierde câmpuri.
    var empty = try JSONDecoder().decode(ApproachZoneTracker.self, from: Data("{}".utf8))
    #expect(empty.observe(at(north: 1_500), zones: zones, evening: evening) == "apropiere-gara")
    var partial = try JSONDecoder().decode(ApproachZoneTracker.self, from: Data(#"{"evening":"2025-07-12"}"#.utf8))
    #expect(partial.observe(at(north: 1_500), zones: zones, evening: evening) == "apropiere-gara")
    let saved = try JSONEncoder().encode(partial)
    var again = try JSONDecoder().decode(ApproachZoneTracker.self, from: saved)
    #expect(again.observe(at(north: 1_500), zones: zones, evening: evening) == nil)
}

// MARK: - Când poartă un `approach` o zonă

private func approachZone(
    _ tracker: inout ApproachZoneTracker, north: Double, east: Double = 0, accuracy: Double = 10,
    crossed: Bool = false, onTheWay: Bool = true, zones: [ApproachZone] = zones
) -> String? {
    let point = at(east: east, north: north)
    return tracker.zone(
        forApproachAt: point, accuracy: accuracy, distance: point.distance(to: venue), thresholds: thresholds,
        crossedThreshold: crossed, isOnTheWay: onTheWay, zones: zones, evening: evening)
}

@Test func beyondTheLastRingNoZoneIsMatched() {
    // O zonă care s-ar întinde dincolo de ultimul inel, de 3 km.
    let far = square("apropiere-departe", north: 3_500)
    var tracker = ApproachZoneTracker()
    #expect(approachZone(&tracker, north: 3_500, zones: [far]) == nil)
    #expect(approachZone(&tracker, north: 3_500, crossed: true, zones: [far]) == nil)
    #expect(approachZone(&tracker, north: 1_500) == "apropiere-gara")
}

@Test func noZoneWhenThePhoneWouldNotSendApproach() {
    var tracker = ApproachZoneTracker()
    // A fost înăuntru sau se depărtează.
    #expect(approachZone(&tracker, north: 1_500, onTheWay: false) == nil)
    // Precizie slabă sau necunoscută.
    #expect(approachZone(&tracker, north: 1_500, accuracy: 80) == nil)
    #expect(approachZone(&tracker, north: 1_500, accuracy: -1) == nil)
    // Nimic din cele de mai sus nu a consumat zona.
    #expect(approachZone(&tracker, north: 1_500) == "apropiere-gara")
}

@Test func thePhoneIsOnTheWayUntilItArrivesOrRecedes() {
    var approach = ApproachTracker()
    #expect(approach.isOnTheWay)
    _ = approach.observe(at(north: 1_000), destination: venue, thresholds: thresholds, evening: evening)
    _ = approach.observe(at(north: 2_000), destination: venue, thresholds: thresholds, evening: evening)
    #expect(!approach.isOnTheWay)
    var arrived = ApproachTracker()
    arrived.arrive(evening: evening)
    #expect(!arrived.isOnTheWay)
}

@Test func withTheSettingOffThereAreNoZonesAndNoZoneID() {
    // Setarea oprită înseamnă că motorul nu primește nicio zonă.
    var tracker = ApproachZoneTracker()
    #expect(approachZone(&tracker, north: 1_500, zones: []) == nil)
    #expect(approachZone(&tracker, north: 1_500, crossed: true, zones: []) == nil)
}

@Test func aThresholdEventCarriesTheZoneEvenIfAlreadyAnnounced() {
    var tracker = ApproachZoneTracker()
    #expect(approachZone(&tracker, north: 1_500, crossed: true) == "apropiere-gara")
    // Anunțată odată cu pragul: fără prag nu mai pleacă un eveniment pentru ea.
    #expect(approachZone(&tracker, north: 1_510) == nil)
    #expect(approachZone(&tracker, north: 1_510, crossed: true) == "apropiere-gara")
    // Un prag trecut în afara zonelor nu poartă nimic.
    #expect(approachZone(&tracker, north: 500, crossed: true) == nil)
}
