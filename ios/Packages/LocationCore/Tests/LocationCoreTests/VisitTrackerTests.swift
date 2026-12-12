import Foundation
import Testing
@testable import LocationCore

private let anchor = GeoPoint(latitude: 43.95, longitude: 28.63)
private let start = Date(timeIntervalSince1970: 1_752_000_000)

private func square(_ x: Double, _ y: Double, _ side: Double) -> GeoPolygon {
    GeoPolygon(vertices: [(x, y), (x + side, y), (x + side, y + side), (x, y + side)].map {
        anchor.offset(east: $0.0, north: $0.1)
    })
}

/// Perimetru de 400 m; barul și scena, câte 60 m, la 100 m una de alta.
private let venue = Venue(
    perimeter: Zone(id: "perimetru", name: "Perimetru", polygon: square(0, 0, 400)),
    circle: .init(center: anchor.offset(east: 200, north: 200), radius: 300),
    zones: [
        Zone(id: "bar", name: "Bar", polygon: square(50, 50, 60)),
        Zone(id: "scena", name: "Scena", polygon: square(210, 50, 60)),
    ]
)
private let bar = anchor.offset(east: 80, north: 80)
private let stage = anchor.offset(east: 240, north: 80)
private let promenade = anchor.offset(east: 160, north: 300)
private let away = anchor.offset(east: 900, north: 80)

/// Un telefon care primește poziții la secunde date și scrie evenimentele pe scurt, de exemplu „+bar 0”.
private struct Phone {
    var tracker = VisitTracker()
    var clock = EventClock.real

    mutating func at(_ seconds: Double, _ point: GeoPoint, accuracy: Double = 10) -> [String] {
        let fix = LocationFix(
            point: point, horizontalAccuracy: accuracy, timestamp: start.addingTimeInterval(seconds))
        return describe(tracker.observe(fix, in: venue, clock: clock))
    }

    mutating func tick(_ seconds: Double) -> [String] {
        describe(tracker.tick(at: start.addingTimeInterval(seconds), in: venue, clock: clock))
    }

    private func describe(_ events: [TrackedEvent]) -> [String] {
        events.map { event in
            switch event {
            case .enter(let zone, let at, _): "+\(zone) \(Int(at.timeIntervalSince(start)))"
            case .exit(let zone, let at, _): "-\(zone) \(Int(at.timeIntervalSince(start)))"
            case .point(let at, _): "punct \(Int(at.timeIntervalSince(start)))"
            case .approach: "prag"
            }
        }
    }
}

@Test func entryWaitsTwoMinutesAndKeepsTheFirstMoment() {
    var phone = Phone()
    #expect(phone.at(0, bar).isEmpty)
    #expect(phone.at(119, bar).isEmpty)
    #expect(phone.at(120, bar) == ["+perimetru 0", "+bar 0", "punct 120"])
    #expect(phone.tracker.isInside(venue))
    #expect(phone.tracker.currentZone(in: venue)?.id == "bar")
}

@Test func timePassesWhileThePhoneStandsStill() {
    var phone = Phone()
    #expect(phone.tick(0).isEmpty)
    #expect(phone.at(0, bar).isEmpty)
    #expect(phone.tick(60).isEmpty)
    #expect(phone.tick(120) == ["+perimetru 0", "+bar 0", "punct 120"])
}

@Test func leavingTheZoneRestartsTheTwoMinutes() {
    var phone = Phone()
    _ = phone.at(0, bar)
    _ = phone.at(100, promenade)
    _ = phone.at(110, bar)
    // Perimetrul a fost continuu, barul nu.
    #expect(phone.at(130, bar) == ["+perimetru 0", "punct 130"])
    #expect(phone.at(230, bar) == ["+bar 110", "punct 230"])
}

@Test func exitNeedsTwoConsecutivePointsOutside() {
    var phone = Phone()
    _ = phone.at(0, bar)
    _ = phone.at(120, bar)
    #expect(phone.at(130, promenade).filter { $0.hasPrefix("-") }.isEmpty)
    #expect(phone.at(140, bar).filter { $0.hasPrefix("-") }.isEmpty)
    #expect(phone.at(150, promenade).filter { $0.hasPrefix("-") }.isEmpty)
    #expect(phone.at(160, promenade).first == "-bar 150")
    #expect(phone.tracker.currentZone(in: venue) == nil)
    #expect(phone.tracker.isInside(venue))
}

@Test func movingToAnotherZoneIsContinuous() {
    var phone = Phone()
    _ = phone.at(0, bar)
    _ = phone.at(120, bar)
    // Un salt de 160 m într-o secundă: telefonul a fost mutat, deci punctul pleacă pe loc.
    #expect(phone.at(121, stage) == ["punct 121"])
    #expect(phone.tick(126) == ["-bar 121"])
    #expect(phone.tick(241) == ["+scena 121", "punct 241"])
}

@Test func leavingTheVenueClosesTheZoneFirst() {
    var phone = Phone()
    _ = phone.at(0, bar)
    _ = phone.at(120, bar)
    #expect(phone.at(200, away).isEmpty)
    #expect(phone.at(210, away) == ["-bar 200", "-perimetru 200"])
    #expect(phone.at(900, away).isEmpty)
    #expect(!phone.tracker.isInside(venue))
}

@Test func nothingIsReportedOutsideTheVenue() {
    var phone = Phone()
    for second in stride(from: 0.0, through: 3600, by: 60) { #expect(phone.at(second, away).isEmpty) }
}

@Test func impreciseAndOldFixesChangeNothing() {
    var phone = Phone()
    _ = phone.at(0, bar)
    _ = phone.at(120, bar)
    #expect(phone.at(130, away, accuracy: 51).isEmpty)
    #expect(phone.at(140, away, accuracy: -1).isEmpty)
    #expect(phone.at(100, away).isEmpty)
    #expect(phone.at(150, bar).isEmpty)
}

@Test func rulesFollowTheEventClock() {
    var phone = Phone()
    phone.clock = EventClock(anchorEvent: start, anchorWall: start, speed: 10, isRunning: true)
    _ = phone.at(0, bar)
    #expect(phone.tick(11).isEmpty)
    #expect(phone.tick(12) == ["+perimetru 0", "+bar 0", "punct 12"])
    // Un minut al serii trece în 6 secunde reale.
    #expect(phone.tick(17).isEmpty)
    #expect(phone.tick(18) == ["punct 18"])
    // La 72× minutul trece sub o secundă, dar punctele rămân la cel puțin 5 secunde reale.
    phone.clock = EventClock(anchorEvent: start, anchorWall: start, speed: 72, isRunning: true)
    #expect(phone.tick(22).isEmpty)
    #expect(phone.tick(23) == ["punct 23"])
}

@Test func pausedEveningConfirmsNothing() {
    var phone = Phone()
    phone.clock = EventClock(anchorEvent: start, anchorWall: start, speed: 72, isRunning: false)
    _ = phone.at(0, bar)
    #expect(phone.tick(200).isEmpty)
}

@Test func aLongGapIsNotAContinuousStay() {
    var phone = Phone()
    _ = phone.at(0, bar)
    #expect(phone.at(301, bar).isEmpty)
    #expect(phone.at(421, bar) == ["+perimetru 301", "+bar 301", "punct 421"])
}

@Test func placeIsKnownBeforeItIsConfirmed() {
    #expect(venue.place(containing: bar)?.id == "bar")
    #expect(venue.place(containing: promenade)?.id == "perimetru")
    #expect(venue.place(containing: away) == nil)
}

@Test func restartedEveningAnnouncesThePlaceAgain() {
    var phone = Phone()
    _ = phone.at(0, bar)
    _ = phone.at(120, bar)
    phone.tracker.restart()
    #expect(!phone.tracker.isInside(venue))
    // Telefonul stă pe loc, deci trece doar timpul.
    #expect(phone.tick(130).isEmpty)
    #expect(phone.tick(250) == ["+perimetru 130", "+bar 130", "punct 250"])
}

@Test func savedStateContinuesTheVisit() throws {
    var phone = Phone()
    _ = phone.at(0, bar)
    _ = phone.at(120, bar)
    let saved = try JSONEncoder().encode(phone.tracker)
    var restarted = Phone(tracker: try JSONDecoder().decode(VisitTracker.self, from: saved))
    #expect(restarted.at(1000, bar) == ["punct 1000"])
    _ = restarted.at(1010, promenade)
    #expect(restarted.at(1020, promenade).first == "-bar 1010")
}

// MARK: - Ceasul și pragurile

@Test func eventClockFollowsTheContract() {
    let wall = Date(timeIntervalSince1970: 2_000_000_000)
    let running = EventClock(anchorEvent: start, anchorWall: wall, speed: 72, isRunning: true)
    #expect(running.eventTime(at: wall.addingTimeInterval(10)) == start.addingTimeInterval(720))
    let paused = EventClock(anchorEvent: start, anchorWall: wall, speed: 72, isRunning: false)
    #expect(paused.eventTime(at: wall.addingTimeInterval(10)) == start)
    #expect(EventClock.real.eventTime(at: wall) == wall)
}

@Test func eachThresholdIsAnnouncedOncePerEvening() {
    var tracker = ApproachTracker()
    func distance(_ kilometres: Double, _ evening: String = "2025-07-12") -> Double? {
        tracker.observe(
            anchor.offset(east: 0, north: kilometres * 1000), destination: anchor,
            thresholds: [50_000, 15_000, 3_000], evening: evening)
    }
    #expect(distance(60) == nil)
    #expect(distance(49).map { abs($0 - 49_000) < 10 } == true)
    #expect(distance(30) == nil)
    #expect(distance(55) == nil)
    #expect(distance(40) == nil)
    // Între două citiri rare a trecut de 15 și de 3 km: contează doar ultimul.
    #expect(distance(2) != nil)
    #expect(distance(10) == nil)
    #expect(distance(2, "2025-07-13") != nil)
}
