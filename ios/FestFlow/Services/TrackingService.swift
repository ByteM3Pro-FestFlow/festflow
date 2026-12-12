import Foundation
import LocationCore
import SyncQueue

/// Ce trebuie să știe motorul de localizare despre un eveniment. Rămâne pe telefon, ca urmărirea să pornească
/// și fără internet sau când sistemul trezește aplicația în fundal.
struct TrackingPlan: Hashable, Sendable, Codable {
    struct Evening: Hashable, Sendable, Codable {
        let id: String
        let start: Date
        let end: Date
    }

    let eventID: String
    /// Punctul față de care se măsoară distanța și ora sosirii.
    let destination: GeoPoint
    let approachThresholds: [Double]
    let evenings: [Evening]
    let venue: Venue

    /// Cu cât înainte de deschidere și după închidere se mai urmărește ceva.
    static let before: TimeInterval = 6 * 3600
    static let after: TimeInterval = 3600

    /// Seara pentru care se urmărește localizarea acum; nil în afara zilelor de eveniment.
    func evening(at eventTime: Date) -> Evening? {
        evenings.first {
            $0.start.addingTimeInterval(-Self.before) <= eventTime && eventTime < $0.end.addingTimeInterval(Self.after)
        }
    }
}

/// Unde crede serverul că este telefonul acum (`getVisitorStats`).
struct ServerPresence: Hashable, Sendable {
    let isInVenue: Bool
    let zoneID: Zone.ID?
}

/// Ce cere motorul de localizare de la server.
protocol TrackingService: Sendable {
    func trackingPlan() async throws -> TrackingPlan
    func eventClock() async throws -> EventClock
    /// Ce a înțeles serverul din evenimentele acestui telefon, ca o pierdere să poată fi reparată.
    func presence(eventID: String, evening: String) async throws -> ServerPresence
    /// Conținutul unui eveniment, în formatul din contract. Codarea nu are nevoie de rețea.
    func payload(id: UUID, for event: TrackedEvent) throws -> Data
    func deliver(_ events: [QueuedEvent]) async -> DeliveryOutcome
}

/// Serviciul motorului de localizare, prin care află și restul aplicației când serverul nu mai cunoaște telefonul
/// (`unknown_device`). Motorul primește același răspuns ca până acum; nu pleacă nimic în plus.
struct ObservedTrackingService: TrackingService {
    let base: any TrackingService
    let onUnknownDevice: @MainActor @Sendable () -> Void

    init(_ base: any TrackingService, onUnknownDevice: @escaping @MainActor @Sendable () -> Void) {
        self.base = base
        self.onUnknownDevice = onUnknownDevice
    }

    func trackingPlan() async throws -> TrackingPlan { try await base.trackingPlan() }
    func eventClock() async throws -> EventClock { try await base.eventClock() }
    func presence(eventID: String, evening: String) async throws -> ServerPresence {
        try await base.presence(eventID: eventID, evening: evening)
    }
    func payload(id: UUID, for event: TrackedEvent) throws -> Data { try base.payload(id: id, for: event) }

    func deliver(_ events: [QueuedEvent]) async -> DeliveryOutcome {
        let outcome = await base.deliver(events)
        if outcome == .unknownDevice { onUnknownDevice() }
        return outcome
    }
}
