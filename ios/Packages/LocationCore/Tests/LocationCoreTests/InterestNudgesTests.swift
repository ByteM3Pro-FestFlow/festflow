import Foundation
import Testing
@testable import LocationCore

private let spot = GeoPoint(latitude: 43.9641, longitude: 28.6431)
private let essence = Activation(id: "essence", name: "Essence", location: spot)
private let evening = "2025-07-12"
private let t0 = Date(timeIntervalSince1970: 1_752_350_400)
/// FNV-1a pe „telefon-a|essence”, modulo 241, calculat separat: 47 de secunde. Pentru „telefon-b”: 133.
private let phone = "telefon-a"
private let delay: TimeInterval = 47

private func at(_ seconds: TimeInterval) -> Date { t0.addingTimeInterval(seconds) }
private func interest(window: ClosedRange<Date>? = nil, zone: String? = "beauty") -> InterestNudges.Interest {
    .init(activation: essence, zoneID: zone, window: window)
}

/// Trei citiri înainte de `t0`, la zece secunde una de alta.
private func nudges(loads: [Double] = [0.30, 0.28, 0.25], zone: String = "beauty") -> InterestNudges {
    var nudges = InterestNudges()
    for (index, load) in loads.enumerated() {
        nudges.record(loads: [zone: load], asOf: at(Double(index - loads.count) * 10), evening: evening)
    }
    return nudges
}

private func observe(
    _ nudges: inout InterestNudges, _ seconds: TimeInterval, metersAway: Double = 100, isInside: Bool = true,
    interests: [InterestNudges.Interest] = [interest()], lastAnnouncement: Date? = nil
) -> InterestNudges.Nudge? {
    nudges.observe(
        spot.offset(east: metersAway, north: 0), isInside: isInside, at: at(seconds), evening: evening,
        deviceID: phone, interests: interests, lastAnnouncement: lastAnnouncement)
}

@Test func delayIsStablePerPhoneAndActivation() {
    #expect(InterestNudges.delay(deviceID: "telefon-a", activationID: "essence") == 47)
    #expect(InterestNudges.delay(deviceID: "telefon-b", activationID: "essence") == 133)
    for id in ["a", "b", "c", "d", "e"] {
        #expect((0...InterestNudges.longestDelay).contains(InterestNudges.delay(deviceID: id, activationID: "essence")))
    }
}

@Test func freeCalmZoneNearbyIsNudgedOnlyAfterThePhonesOwnDelay() throws {
    var nudges = nudges()
    #expect(observe(&nudges, 0) == nil)
    #expect(observe(&nudges, delay - 1) == nil)
    let nudge = try #require(observe(&nudges, delay))
    #expect(nudge.activation == essence)
    // 100 m × 1,3 / 1,2 m/s = 108,3 s, adică 2 minute.
    #expect(abs(nudge.walk - 108.33) < 0.5)
    #expect(nudge.walkMinutes == 2)
    // O dată pe seară.
    #expect(observe(&nudges, 5000) == nil)
}

@Test func onlyInsideTheChosenWindow() throws {
    let window = at(600)...at(1200)
    var early = nudges()
    #expect(observe(&early, 500, interests: [interest(window: window)]) == nil)
    #expect(observe(&early, 599, interests: [interest(window: window)]) == nil)
    // Condiția e îndeplinită abia de la începutul intervalului, deci întârzierea curge de acolo.
    #expect(observe(&early, 600, interests: [interest(window: window)]) == nil)
    #expect(observe(&early, 600 + delay - 1, interests: [interest(window: window)]) == nil)
    #expect(observe(&early, 600 + delay, interests: [interest(window: window)]) != nil)

    var late = nudges()
    #expect(observe(&late, 1201, interests: [interest(window: window)]) == nil)
    #expect(observe(&late, 1201 + delay, interests: [interest(window: window)]) == nil)
}

@Test(arguments: [
    ([0.50, 0.50, 0.50], false),  // se umple, nu e liber
    ([0.90, 0.60, 0.50], false),  // scade, dar tot nu e liber
    ([0.20, 0.25, 0.30], false),  // liber, dar crește
    ([0.30, 0.30, 0.30], true),  // liber și stă pe loc
    ([0.45, 0.20, 0.44], true),  // ultima nu e peste prima din cele trei
    ([0.30, 0.25], false),  // prea puține citiri: necunoscut
    ([0.10, 0.60, 0.30, 0.20], true),  // contează doar ultimele trei: 0,60 → 0,20
    ([0.10, 0.20, 0.30, 0.27], false),  // ultimele trei: 0,20 → 0,27, crește cu 7 puncte
    ([0.20, 0.22, 0.24], true),  // urcă 4 puncte: sub prag, nu se umple
    ([0.128, 0.1337, 0.138], true),  // citirile de pe un telefon real, cât se umple festivalul
])
func zoneMustBeFreeAndNotRisingAcrossThreeSamples(loads: [Double], expected: Bool) {
    var nudges = nudges(loads: loads)
    _ = observe(&nudges, 0)
    #expect((observe(&nudges, delay) != nil) == expected)
}

@Test func unknownCrowdingNeverNudges() {
    // Activare pe promenadă: fără zonă.
    var promenade = nudges()
    _ = observe(&promenade, 0, interests: [interest(zone: nil)])
    #expect(observe(&promenade, delay, interests: [interest(zone: nil)]) == nil)
    // Zona există, dar serverul îi ascunde cifra.
    var hidden = nudges(zone: "alta")
    _ = observe(&hidden, 0)
    #expect(observe(&hidden, delay) == nil)
    // O cifră ascunsă între timp șterge istoricul zonei.
    var lost = nudges()
    lost.record(loads: [:], asOf: at(1), evening: evening)
    lost.record(loads: ["beauty": 0.2], asOf: at(2), evening: evening)
    _ = observe(&lost, 3)
    #expect(observe(&lost, 3 + delay) == nil)
}

@Test func sameReadingTwiceCountsOnce() {
    var nudges = InterestNudges()
    for _ in 0..<3 { nudges.record(loads: ["beauty": 0.2], asOf: at(-10), evening: evening) }
    _ = observe(&nudges, 0)
    #expect(observe(&nudges, delay) == nil)
}

@Test func walkMustStayUnderSixMinutes() {
    // 300 m × 1,3 / 1,2 = 325 s: merge. 340 m → 368 s: prea departe.
    var near = nudges()
    _ = observe(&near, 0, metersAway: 300)
    #expect(observe(&near, delay, metersAway: 300)?.walkMinutes == 5)
    var far = nudges()
    _ = observe(&far, 0, metersAway: 340)
    #expect(observe(&far, delay, metersAway: 340) == nil)
}

@Test func unknownPositionOrOutsideTheVenueNeverNudges() {
    var outside = nudges()
    _ = observe(&outside, 0, isInside: false)
    #expect(observe(&outside, delay, isInside: false) == nil)
    var unknown = nudges()
    for seconds in [0, delay] {
        #expect(unknown.observe(
            nil, isInside: true, at: at(seconds), evening: evening, deviceID: phone, interests: [interest()]) == nil)
    }
    // Abia intrat: întârzierea curge de la prima clipă în care toate condițiile sunt îndeplinite.
    #expect(observe(&outside, delay + 1) == nil)
    #expect(observe(&outside, 2 * delay + 1) != nil)
}

@Test func conditionIsCheckedAgainAfterTheDelay() {
    var nudges = nudges()
    #expect(observe(&nudges, 0) == nil)
    // Între timp zona începe să se umple: 0,28 → 0,25 → 0,40.
    nudges.record(loads: ["beauty": 0.40], asOf: at(30), evening: evening)
    #expect(observe(&nudges, delay) == nil)
    // Se liniștește: 0,25 → 0,40 → 0,25. Așteptarea o ia de la capăt.
    nudges.record(loads: ["beauty": 0.25], asOf: at(60), evening: evening)
    #expect(observe(&nudges, 100) == nil)
    #expect(observe(&nudges, 100 + delay - 1) == nil)
    #expect(observe(&nudges, 100 + delay) != nil)
}

@Test func oneNudgeInTenMinutesSharedWithNearbyActivations() {
    // O activare din apropiere a fost anunțată la t0: liniște până la t0 + 600.
    var nudges = nudges()
    #expect(observe(&nudges, 0, lastAnnouncement: t0) == nil)
    #expect(observe(&nudges, delay, lastAnnouncement: t0) == nil)
    #expect(observe(&nudges, 599, lastAnnouncement: t0) == nil)
    #expect(observe(&nudges, 600, lastAnnouncement: t0) != nil)

    // Două interese gata în același timp: cea mai apropiată acum, cealaltă abia după 10 minute.
    let other = Activation(id: "red-bull", name: "Red Bull", location: spot.offset(east: 250, north: 0))
    let both = [interest(), InterestNudges.Interest(activation: other, zoneID: "beauty")]
    var two = LocationCoreTests.nudges()
    _ = observe(&two, 0, interests: both)
    #expect(observe(&two, 240, interests: both)?.activation == essence)
    #expect(observe(&two, 240 + 599, interests: both) == nil)
    #expect(observe(&two, 240 + 600, interests: both)?.activation == other)
    #expect(observe(&two, 5000, interests: both) == nil)
}

@Test func newOrRestartedEveningStartsOver() {
    var nudges = nudges()
    _ = observe(&nudges, 0)
    #expect(observe(&nudges, delay) != nil)
    // Seara repornită: ora sare înapoi. Istoricul se pierde, deci întâi trei citiri noi.
    #expect(observe(&nudges, -3600) == nil)
    #expect(observe(&nudges, -3600 + delay) == nil)
    for step in 1...3 { nudges.record(loads: ["beauty": 0.2], asOf: at(-3600 + delay + Double(step)), evening: evening) }
    #expect(observe(&nudges, -3500) == nil)
    #expect(observe(&nudges, -3500 + delay) != nil)
}

// MARK: Coada de la stand

private func queue(
    _ level: QueueReading.Level, _ trend: QueueReading.Trend, isFresh: Bool = true, waiting: Int = 4
) -> QueueReading {
    QueueReading(poiID: essence.id, waiting: waiting, waitSeconds: 180, level: level, trend: trend, isFresh: isFresh)
}

@Test(arguments: [
    (QueueReading.Level.free, QueueReading.Trend.falling, true),
    (.free, .steady, true),
    (.free, .rising, false),
    (.moderate, .falling, false),
    (.busy, .steady, false),
])
func freshQueueDecidesForAPromenadeActivation(level: QueueReading.Level, trend: QueueReading.Trend, expected: Bool) {
    // Pe promenadă, fără zonă și fără nicio citire de încărcare: contează doar coada.
    var nudges = InterestNudges()
    nudges.record(queues: [queue(level, trend)], at: at(-5), evening: evening)
    _ = observe(&nudges, 0, interests: [interest(zone: nil)])
    #expect((observe(&nudges, delay, interests: [interest(zone: nil)]) != nil) == expected)
}

@Test func freshQueueWinsOverTheZoneLoad() {
    // Zona e liberă și liniștită, dar la stand e coadă: nu se anunță.
    var busy = nudges()
    busy.record(queues: [queue(.busy, .steady)], at: at(-5), evening: evening)
    _ = observe(&busy, 0)
    #expect(observe(&busy, delay) == nil)
    // Zona e aproape plină, dar la stand e liber: se anunță.
    var free = nudges(loads: [0.85, 0.85, 0.90])
    free.record(queues: [queue(.free, .falling)], at: at(-5), evening: evening)
    _ = observe(&free, 0)
    #expect(observe(&free, delay) != nil)
}

@Test func staleOrMissingQueueFallsBackToTheZone() {
    // Citire veche, care ar spune „ocupat”: contează zona, liberă.
    var stale = nudges()
    stale.record(queues: [queue(.busy, .rising, isFresh: false)], at: at(-5), evening: evening)
    _ = observe(&stale, 0)
    #expect(observe(&stale, delay) != nil)
    // Citire veche care ar spune „liber”, pe promenadă: necunoscut.
    var unknown = InterestNudges()
    unknown.record(queues: [queue(.free, .falling, isFresh: false)], at: at(-5), evening: evening)
    _ = observe(&unknown, 0, interests: [interest(zone: nil)])
    #expect(observe(&unknown, delay, interests: [interest(zone: nil)]) == nil)
    // Standul dispare din răspunsul următor: coada lui nu mai e cunoscută.
    var gone = InterestNudges()
    gone.record(queues: [queue(.free, .steady)], at: at(-5), evening: evening)
    _ = observe(&gone, 0, interests: [interest(zone: nil)])
    gone.record(queues: [], at: at(10), evening: evening)
    #expect(observe(&gone, delay, interests: [interest(zone: nil)]) == nil)
}

@Test func queueThatStartsRisingDuringTheDelayCancelsTheNudge() {
    var nudges = InterestNudges()
    nudges.record(queues: [queue(.free, .steady)], at: at(-5), evening: evening)
    #expect(observe(&nudges, 0, interests: [interest(zone: nil)]) == nil)
    nudges.record(queues: [queue(.free, .rising, waiting: 9)], at: at(20), evening: evening)
    #expect(observe(&nudges, delay, interests: [interest(zone: nil)]) == nil)
}

@Test func nudgeQuietsNearbyActivationsToo() {
    var nearby = NearbyActivations()
    nearby.noteAnnouncement(at: t0, evening: evening)
    #expect(nearby.lastAnnouncement == t0)
    // La 10 m de activare, dar în liniștea de 10 minute de după anunțul de interes.
    let point = spot.offset(east: 10, north: 0)
    #expect(nearby.observe(point, accuracy: 5, isInside: true, at: at(599), evening: evening, among: [essence]) == nil)
    #expect(nearby.observe(point, accuracy: 5, isInside: true, at: at(600), evening: evening, among: [essence]) != nil)
}
