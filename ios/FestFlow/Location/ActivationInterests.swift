import Foundation
import LocationCore
import Observation

/// O activare de pe hartă, cu ce se arată despre ea în listă.
struct ActivationPlace: Hashable, Sendable, Identifiable {
    let activation: Activation
    let brand: String?
    /// Zona din hartă în care se află; pentru promenadă, id-ul perimetrului.
    let zoneID: Zone.ID?

    var id: Activation.ID { activation.id }
}

/// Activările pe care vizitatorul le-a marcat cu „Mă interesează” și intervalul în care ar vrea să meargă.
/// Stau doar pe telefon (`UserDefaults`), pentru o singură seară: la altă seară lista pornește goală.
/// Nimic din ele nu ajunge la server.
@Observable
final class ActivationInterests {
    struct Choice: Hashable, Codable {
        /// Pe ceasul evenimentului; nil înseamnă oricând în seara aceasta.
        var window: ClosedRange<Date>?
    }

    private struct Stored: Codable {
        var evening: String
        var choices: [Activation.ID: Choice]
    }

    /// Pasul orelor din interval, în secunde: un sfert de oră.
    static let step: TimeInterval = 900
    private static let key = "activationInterests"

    private(set) var evening: String?
    private(set) var choices: [Activation.ID: Choice] = [:]
    @ObservationIgnored private let defaults: UserDefaults

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        if let stored = defaults.data(forKey: Self.key).flatMap({ try? JSONDecoder().decode(Stored.self, from: $0) }) {
            evening = stored.evening
            choices = stored.choices
        }
    }

    /// Seara pentru care se alege acum. Alegerile altei seri se șterg.
    func open(evening: String) {
        guard self.evening != evening else { return }
        self.evening = evening
        choices = [:]
        save()
    }

    func isInterested(in id: Activation.ID) -> Bool { choices[id] != nil }

    func setInterested(_ isInterested: Bool, in id: Activation.ID) {
        guard isInterested != self.isInterested(in: id) else { return }
        choices[id] = isInterested ? Choice() : nil
        save()
    }

    /// Fără efect pentru o activare care nu e marcată.
    func setWindow(_ window: ClosedRange<Date>?, for id: Activation.ID) {
        guard choices[id] != nil else { return }
        choices[id]?.window = window
        save()
    }

    /// Ce urmărește regula în seara dată; nimic dacă alegerile sunt ale altei seri.
    func interests(evening: String, among places: [ActivationPlace]) -> [InterestNudges.Interest] {
        guard self.evening == evening else { return [] }
        return places.compactMap { place in
            choices[place.id].map { .init(activation: place.activation, zoneID: place.zoneID, window: $0.window) }
        }
    }

    /// Orele din care se alege intervalul: din sfert în sfert de oră, între începutul și sfârșitul serii.
    static func steps(from start: Date, to end: Date) -> [Date] {
        let first = (start.timeIntervalSinceReferenceDate / step).rounded(.up) * step
        return stride(from: first, through: end.timeIntervalSinceReferenceDate, by: step)
            .map(Date.init(timeIntervalSinceReferenceDate:))
    }

    private func save() {
        guard let evening else { return }
        defaults.set(try? JSONEncoder().encode(Stored(evening: evening, choices: choices)), forKey: Self.key)
    }
}
