import Foundation
import LocationCore
import Testing
@testable import FestFlow

@MainActor
struct ActivationInterestsTests {
    private let defaults: UserDefaults
    private let essence = ActivationPlace(
        activation: Activation(id: "partener-essence", name: "Essence", location: GeoPoint(latitude: 43.9656795, longitude: 28.6421831)),
        brand: "Essence", zoneID: "perimetru")
    private let lidl = ActivationPlace(
        activation: Activation(id: "partener-lidl", name: "Lidl", location: GeoPoint(latitude: 43.965, longitude: 28.641)),
        brand: "Lidl", zoneID: "muzeul-planetelor")
    private let start = Date(timeIntervalSince1970: 1_752_332_400)  // 2025-07-12 15:00 UTC

    init() throws {
        defaults = try #require(UserDefaults(suiteName: "ActivationInterestsTests-\(UUID().uuidString)"))
    }

    @Test func choicesStayOnThePhoneForTheSameEvening() {
        let interests = ActivationInterests(defaults: defaults)
        interests.open(evening: "2025-07-12")
        interests.setInterested(true, in: essence.id)
        let window = start.addingTimeInterval(3600)...start.addingTimeInterval(7200)
        interests.setWindow(window, for: essence.id)
        // Fără „Mă interesează”, intervalul nu are de ce să se țină.
        interests.setWindow(window, for: lidl.id)

        let reopened = ActivationInterests(defaults: defaults)
        reopened.open(evening: "2025-07-12")
        #expect(reopened.choices == [essence.id: .init(window: window)])
        #expect(reopened.interests(evening: "2025-07-12", among: [essence, lidl]) == [
            .init(activation: essence.activation, zoneID: "perimetru", window: window)
        ])
    }

    @Test func anotherEveningStartsEmpty() {
        let interests = ActivationInterests(defaults: defaults)
        interests.open(evening: "2025-07-12")
        interests.setInterested(true, in: essence.id)
        // Motorul întreabă pentru altă seară înainte ca lista să fie deschisă: alegerile de ieri nu contează.
        #expect(interests.interests(evening: "2025-07-13", among: [essence]).isEmpty)
        interests.open(evening: "2025-07-13")
        #expect(interests.choices.isEmpty)
        #expect(ActivationInterests(defaults: defaults).choices.isEmpty)
    }

    @Test func turningInterestOffForgetsTheWindow() {
        let interests = ActivationInterests(defaults: defaults)
        interests.open(evening: "2025-07-12")
        interests.setInterested(true, in: essence.id)
        interests.setWindow(start...start.addingTimeInterval(900), for: essence.id)
        interests.setInterested(false, in: essence.id)
        interests.setInterested(true, in: essence.id)
        #expect(interests.choices[essence.id] == .init(window: nil))
    }

    @Test func windowIsChosenInQuarterHoursWithinTheEvening() {
        // De la 15:10 la 16:05: 15:15, 15:30, 15:45, 16:00.
        let steps = ActivationInterests.steps(from: start.addingTimeInterval(600), to: start.addingTimeInterval(3900))
        #expect(steps == [900, 1800, 2700, 3600].map { start.addingTimeInterval($0) })
        #expect(ActivationInterests.steps(from: start, to: start.addingTimeInterval(1800)).count == 3)
    }

    @Test func nudgeTextsSayTheWalkAndTheQueue() {
        // 150 m × 1,3 / 1,2 = 162,5 s: 3 minute.
        let walk = InterestNudges.walk(from: essence.activation.location, to: essence.activation.location.offset(east: 150, north: 0))
        #expect(ActivationNotifier.title(for: InterestNudges.Nudge(activation: essence.activation, walk: walk))
            == "Essence e mai liber acum · 3 min de mers")
        let queue = QueueReading(poiID: essence.id, waiting: 4, waitSeconds: 170, level: .free, trend: .steady, isFresh: true)
        #expect(ActivationInterestsView.queueText(queue) == "4 la coadă · cam 3 min")
        #expect(ActivationInterestsView.queueText(
            QueueReading(poiID: essence.id, waiting: 0, waitSeconds: 0, level: .free, trend: .steady, isFresh: true)) == "Fără coadă")
        #expect(ActivationInterestsView.queueText(
            QueueReading(poiID: essence.id, waiting: 12, level: .busy, trend: .rising, isFresh: true)) == "12 la coadă")
    }
}
