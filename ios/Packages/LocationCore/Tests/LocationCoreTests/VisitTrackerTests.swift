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
    #expect(phone.tracker.isLeaving)
    #expect(phone.at(140, bar).filter { $0.hasPrefix("-") }.isEmpty)
    #expect(!phone.tracker.isLeaving)
    #expect(phone.at(150, promenade).filter { $0.hasPrefix("-") }.isEmpty)
    // Vizita se încheie cu ultimul moment dinăuntru.
    #expect(phone.at(160, promenade).first == "-bar 140")
    #expect(phone.tracker.currentZone(in: venue) == nil)
    #expect(phone.tracker.isInside(venue))
}

@Test func movingToAnotherZoneIsContinuous() {
    var phone = Phone()
    _ = phone.at(0, bar)
    _ = phone.at(120, bar)
    // Un salt de 160 m într-o secundă: telefonul a fost mutat, deci punctul pleacă pe loc.
    #expect(phone.at(121, stage) == ["punct 121"])
    // Ieșirea așteaptă a doua poziție, nu o bătaie de ceas.
    #expect(phone.tick(122).isEmpty)
    #expect(phone.at(123, stage) == ["-bar 120"])
    #expect(phone.tick(241) == ["+scena 121", "punct 241"])
}

@Test func leavingTheVenueClosesTheZoneFirst() {
    var phone = Phone()
    _ = phone.at(0, bar)
    _ = phone.at(120, bar)
    #expect(phone.at(200, away).isEmpty)
    #expect(phone.at(210, away) == ["-bar 120", "-perimetru 120"])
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
    // La 72× minutul trece sub o secundă: punctele rămân la cel mult 2 minute ale serii, dar nu mai des
    // de unul pe secundă reală.
    phone.clock = EventClock(anchorEvent: start, anchorWall: start, speed: 72, isRunning: true)
    #expect(phone.tick(18.5).isEmpty)
    #expect(phone.tick(19) == ["punct 19"])
    #expect(phone.tick(20) == ["punct 20"])
    phone.clock = EventClock(anchorEvent: start, anchorWall: start, speed: 720, isRunning: true)
    #expect((1...20).flatMap { phone.tick(20 + Double($0) / 10) }.count == 2)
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
    // Telefonul stă pe loc: după următoarea poziție trece doar timpul.
    #expect(phone.at(130, bar).isEmpty)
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
    #expect(restarted.at(1020, promenade).first == "-bar 1000")
}

// MARK: - Defectele găsite la verificare

/// Pozițiile din evenimentele trimise, cu locul în care cad.
private func positions(_ events: [TrackedEvent]) -> [GeoPoint] {
    events.compactMap { event in
        switch event {
        case .enter(_, _, let fix), .point(_, let fix): fix.point
        case .exit(_, _, let fix): fix?.point
        case .approach: nil
        }
    }
}

@Test func exitAfterAGapEndsAtTheLastMomentInside() throws {
    var phone = Phone()
    phone.clock = EventClock(anchorEvent: start, anchorWall: start, speed: 72, isRunning: true)
    _ = phone.at(0, bar)
    _ = phone.at(2, bar)
    _ = phone.at(30, bar)
    // Aplicația e oprită, telefonul pleacă la 2 km, aplicația repornește după 51 de secunde.
    let saved = try JSONEncoder().encode(phone.tracker)
    var reopened = Phone(tracker: try JSONDecoder().decode(VisitTracker.self, from: saved), clock: phone.clock)
    let far = anchor.offset(east: 2_400, north: 80)
    let first = LocationFix(point: far, horizontalAccuracy: 10, timestamp: start.addingTimeInterval(81))
    let second = LocationFix(point: far, horizontalAccuracy: 10, timestamp: start.addingTimeInterval(82))
    #expect(reopened.tracker.observe(first, in: venue, clock: phone.clock).isEmpty)
    let events = reopened.tracker.observe(second, in: venue, clock: phone.clock)
    let inside = LocationFix(point: bar, horizontalAccuracy: 10, timestamp: start.addingTimeInterval(30))
    #expect(events == [
        .exit(zoneID: "bar", at: start.addingTimeInterval(30), fix: inside),
        .exit(zoneID: "perimetru", at: start.addingTimeInterval(30), fix: inside),
    ])
}

@Test func aVisitFromAnOlderVersionEndsWithoutAPosition() throws {
    var phone = Phone()
    _ = phone.at(0, bar)
    _ = phone.at(120, bar)
    // Starea salvată înainte ca ultimul moment dinăuntru să fie păstrat.
    var state = try #require(
        JSONSerialization.jsonObject(with: JSONEncoder().encode(phone.tracker)) as? [String: Any])
    state["seen"] = nil
    let old = try JSONDecoder().decode(VisitTracker.self, from: JSONSerialization.data(withJSONObject: state))
    var reopened = Phone(tracker: old)
    _ = reopened.at(500, away)
    let fix = LocationFix(point: away, horizontalAccuracy: 10, timestamp: start.addingTimeInterval(510))
    let events = reopened.tracker.observe(fix, in: venue, clock: .real)
    #expect(events == [
        .exit(zoneID: "bar", at: start.addingTimeInterval(500), fix: nil),
        .exit(zoneID: "perimetru", at: start.addingTimeInterval(500), fix: nil),
    ])
}

@Test func aClockTickNeverConfirmsAnExit() {
    var phone = Phone()
    _ = phone.at(0, bar)
    _ = phone.at(120, bar)
    // O singură poziție rătăcită, apoi doar bătăi de ceas.
    #expect(phone.at(130, away).isEmpty)
    for second in stride(from: 131.0, through: 240, by: 1) {
        #expect(phone.tick(second).filter { $0.hasPrefix("-") }.isEmpty)
    }
    #expect(phone.tracker.currentZone(in: venue)?.id == "bar")
    #expect(phone.at(241, bar).filter { $0.hasPrefix("-") }.isEmpty)
    #expect(phone.tracker.currentZone(in: venue)?.id == "bar")
}

@Test func fourStillHoursWithStrayFixesHaveNoExit() {
    var phone = Phone()
    var events: [String] = []
    var random = SystemRandomNumberGenerator()
    for second in 0..<(4 * 3600) {
        let time = Double(second)
        // Cam o poziție rătăcită la zece minute, niciodată două la rând.
        let isStray = second % 600 == 599
        let noise = anchor.offset(
            east: 80 + .random(in: -8...8, using: &random), north: 80 + .random(in: -8...8, using: &random))
        events += phone.at(time, isStray ? away : noise)
        if second % 10 == 5 { events += phone.tick(time + 0.5) }
    }
    #expect(events.filter { $0.hasPrefix("-") }.isEmpty)
    #expect(events.filter { $0.hasPrefix("+") } == ["+perimetru 0", "+bar 0"])
    // Un punct pe minut, nu unul la fiecare tresărire a GPS-ului.
    let points = events.filter { $0.hasPrefix("punct") }.count
    #expect(points >= 4 * 60 - 30 && points <= 4 * 60)
}

@Test func noPointsFromAStalePosition() {
    var phone = Phone()
    _ = phone.at(0, bar)
    _ = phone.at(120, bar)
    // O jumătate de oră doar cu poziții de nefolosit.
    var points = 0
    for second in stride(from: 130.0, through: 1_930, by: 10) {
        points += phone.at(second, bar, accuracy: 200).count + phone.tick(second + 5).count
    }
    #expect(points == 1)
    // Vizita nu s-a pierdut: la prima poziție bună continuă.
    #expect(phone.at(1_940, bar) == ["punct 1940"])
}

@Test func aJumpNeedsRealDistanceAndImpossibleSpeed() {
    var phone = Phone()
    _ = phone.at(0, promenade)
    #expect(phone.at(120, promenade) == ["+perimetru 0", "punct 120"])
    // 20 m într-o secundă este zgomot; 40 m în zece secunde este mers.
    #expect(phone.at(121, anchor.offset(east: 180, north: 300)).isEmpty)
    #expect(phone.at(131, anchor.offset(east: 180, north: 340)).isEmpty)
    // 35 m între două poziții cu precizie slabă pot fi tot zgomot.
    #expect(phone.at(132, anchor.offset(east: 180, north: 375), accuracy: 30).isEmpty)
    #expect(phone.at(133, anchor.offset(east: 180, north: 340), accuracy: 30).isEmpty)
    // Telefonul mutat în demo: 60 m într-o secundă.
    #expect(phone.at(134, anchor.offset(east: 240, north: 340)) == ["punct 134"])
    // O bătaie de ceas nu este un salt.
    #expect(phone.tick(135).isEmpty)
}

@Test func nothingOutsideTheVenueIsEverSent() {
    // Mers la întâmplare, cu pauze în urmărire, bătăi de ceas și reporniri: nicio poziție din afara incintei
    // nu pleacă, iar o ieșire nu vine niciodată după ultimul moment dinăuntru.
    var random = SystemRandomNumberGenerator()
    for _ in 0..<200 {
        var tracker = VisitTracker()
        let clock = EventClock(
            anchorEvent: start, anchorWall: start, speed: [1, 12, 72].randomElement(using: &random)!,
            isRunning: true)
        var time = 0.0
        var lastInside: [Zone.ID: Date] = [:]
        for _ in 0..<400 {
            time += [0.5, 1, 1, 1, 2, 30, 400].randomElement(using: &random)!
            let now = start.addingTimeInterval(time)
            var events: [TrackedEvent]
            if Int.random(in: 0..<4, using: &random) == 0 {
                events = tracker.tick(at: now, in: venue, clock: clock)
                #expect(!events.contains { if case .exit = $0 { true } else { false } })
            } else {
                let point = [bar, stage, promenade, away, anchor.offset(east: 2_000, north: 0)]
                    .randomElement(using: &random)!
                    .offset(east: .random(in: -15...15, using: &random), north: .random(in: -15...15, using: &random))
                let accuracy = [5.0, 10, 40, 80].randomElement(using: &random)!
                events = tracker.observe(
                    LocationFix(point: point, horizontalAccuracy: accuracy, timestamp: now), in: venue, clock: clock)
                if accuracy <= 50 { for place in venue.places(containing: point) { lastInside[place] = now } }
            }
            for point in positions(events) { #expect(venue.perimeter.polygon.contains(point)) }
            for case .exit(let zone, let at, _) in events {
                // Bătăile de ceas țin loc de prezență doar cât ultima poziție e proaspătă.
                let inside = try? #require(lastInside[zone])
                #expect(at <= (inside ?? .distantPast).addingTimeInterval(VisitTracker.staleAfter))
            }
            if Int.random(in: 0..<50, using: &random) == 0 { tracker.restart() }
        }
    }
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

@Test func noThresholdOnceThePhoneHasBeenInside() {
    var tracker = ApproachTracker()
    func distance(_ kilometres: Double, _ evening: String = "2025-07-12") -> Double? {
        tracker.observe(
            anchor.offset(east: 0, north: kilometres * 1000), destination: anchor,
            thresholds: [50_000, 15_000, 3_000], evening: evening)
    }
    // Aplicația a fost deschisă prima dată în incintă, apoi omul pleacă acasă.
    tracker.arrive(evening: "2025-07-12")
    #expect(distance(1) == nil)
    #expect(distance(2) == nil)
    #expect(distance(20) == nil)
    // Nici dacă se întoarce în aceeași seară.
    #expect(distance(2) == nil)
    // Seara următoare este alt drum.
    #expect(distance(2, "2025-07-13") != nil)
}

@Test func noThresholdWhileTheDistanceGrows() {
    var tracker = ApproachTracker()
    func distance(_ metres: Double) -> Double? {
        tracker.observe(
            anchor.offset(east: 0, north: metres), destination: anchor,
            thresholds: [50_000, 15_000, 3_000], evening: "2025-07-12")
    }
    // Seara a fost luată de la capăt pe server cât telefonul era înăuntru, apoi omul pleacă.
    tracker.arrive(evening: "2025-07-12")
    #expect(distance(500) == nil)
    tracker.restart()
    #expect(distance(900) == nil)
    #expect(distance(2_000) == nil)
    // Zgomotul GPS-ului nu este o întoarcere.
    #expect(distance(1_990) == nil)
    #expect(distance(5_000) == nil)
    // Întors din drum, spre locație: pragul de 3 km se anunță.
    #expect(distance(2_900) != nil)
}

@Test func approachStateFromAnOlderVersionStillLoads() throws {
    let old = Data(#"{"evening":"2025-07-12","closest":15000}"#.utf8)
    var tracker = try JSONDecoder().decode(ApproachTracker.self, from: old)
    let near = anchor.offset(east: 0, north: 2_000)
    #expect(tracker.observe(near, destination: anchor, thresholds: [50_000, 15_000, 3_000], evening: "2025-07-12") != nil)
}
