import Foundation
import Testing
@testable import LocationCore

private let anchor = GeoPoint(latitude: 43.9641761, longitude: 28.6431255)
private let start = Date(timeIntervalSince1970: 1_752_000_000)
private let redBull = Activation(id: "red-bull", name: "Red Bull", location: anchor)
/// La 200 m spre est de Red Bull.
private let lidl = Activation(id: "lidl", name: "Lidl", location: anchor.offset(east: 200, north: 0))

/// Un vizitator care se mișcă pe axa est-vest, la `east` metri de Red Bull.
private struct Visitor {
    var rule = NearbyActivations()

    mutating func at(
        _ seconds: Double, east: Double, accuracy: Double = 10, isInside: Bool = true, evening: String = "vineri",
        among activations: [Activation] = [redBull, lidl]
    ) -> String? {
        let found = rule.observe(
            anchor.offset(east: east, north: 0), accuracy: accuracy, isInside: isInside,
            at: start.addingTimeInterval(seconds), evening: evening, among: activations)
        return found.map { "\($0.activation.id) \(Int($0.distance.rounded()))" }
    }
}

@Test func announcesAtFiftyNineMetresAndNotAtSixtyOne() {
    var visitor = Visitor()
    #expect(visitor.at(0, east: -61) == nil)
    #expect(visitor.at(1, east: -59) == "red-bull 59")
}

@Test func saysNothingOutsideTheVenue() {
    var visitor = Visitor()
    #expect(visitor.at(0, east: 10, isInside: false) == nil)
    #expect(visitor.at(1, east: 10) == "red-bull 10")
}

@Test func saysNothingWithAnImprecisePosition() {
    var visitor = Visitor()
    #expect(visitor.at(0, east: 10, accuracy: 51) == nil)
    #expect(visitor.at(1, east: 10, accuracy: -1) == nil)
    #expect(visitor.at(2, east: 10, accuracy: 50) == "red-bull 10")
}

@Test func theSecondActivationWaitsTenMinutesOfTheEvening() {
    var visitor = Visitor()
    #expect(visitor.at(0, east: 0) == "red-bull 0")
    #expect(visitor.at(599, east: 190) == nil)
    #expect(visitor.at(600, east: 190) == "lidl 10")
}

@Test func theSameActivationIsNeverAnnouncedTwiceInAnEvening() {
    var visitor = Visitor()
    #expect(visitor.at(0, east: 20) == "red-bull 20")
    #expect(visitor.at(3600, east: 20) == nil)
    #expect(visitor.at(7200, east: 0) == nil)
}

@Test func aNewEveningStartsOver() {
    var visitor = Visitor()
    #expect(visitor.at(0, east: 20) == "red-bull 20")
    #expect(visitor.at(60, east: 20, evening: "sambata") == "red-bull 20")
}

@Test func theClockSteppingBackStartsOver() {
    var visitor = Visitor()
    #expect(visitor.at(3600, east: 20) == "red-bull 20")
    // O pauză sau altă viteză mută ora cu puțin: nu e o seară nouă.
    #expect(visitor.at(3540, east: 20) == nil)
    #expect(visitor.at(600, east: 20) == "red-bull 20")
}

@Test func theNearestOfSeveralWins() {
    var visitor = Visitor()
    let near = Activation(id: "aproape", name: "Aproape", location: anchor.offset(east: 30, north: 0))
    #expect(visitor.at(0, east: 20, among: [redBull, near, lidl]) == "aproape 10")
    // Cea rămasă vine după pauză, cât vizitatorul e tot lângă ea.
    #expect(visitor.at(600, east: 20, among: [redBull, near, lidl]) == "red-bull 20")
}

@Test func theStateSurvivesBeingSaved() throws {
    var visitor = Visitor()
    #expect(visitor.at(0, east: 20) == "red-bull 20")
    visitor.rule = try JSONDecoder().decode(NearbyActivations.self, from: JSONEncoder().encode(visitor.rule))
    #expect(visitor.at(900, east: 20) == nil)
}
