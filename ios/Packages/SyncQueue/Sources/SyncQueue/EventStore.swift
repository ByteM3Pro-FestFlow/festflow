import Foundation

/// Un eveniment care așteaptă trimiterea. Conținutul rămâne opac aici: formatul lui vine din `contracts/`.
public struct QueuedEvent: Identifiable, Hashable, Sendable, Codable {
    /// Serverul ignoră duplicatele după acest UUID.
    public let id: UUID
    /// Ora telefonului la producerea evenimentului, nu la trimitere.
    public let recordedAt: Date
    public let payload: Data

    public init(id: UUID = UUID(), recordedAt: Date, payload: Data) {
        self.id = id
        self.recordedAt = recordedAt
        self.payload = payload
    }
}

/// Păstrarea evenimentelor până la confirmarea serverului. Varianta pe disc și trimiterea vin în taskul 13.
public protocol EventStore: Sendable {
    /// Scrie evenimentul; unul cu același `id` este ignorat.
    func append(_ event: QueuedEvent) async throws
    /// Cele mai vechi evenimente neconfirmate, fără să le scoată din coadă.
    func pending(limit: Int) async throws -> [QueuedEvent]
    /// Șterge doar evenimentele confirmate de server.
    func acknowledge(_ ids: Set<QueuedEvent.ID>) async throws
}

/// Varianta din memorie, pentru teste și previzualizări. Pierde tot la închiderea aplicației.
public actor InMemoryEventStore: EventStore {
    private var events: [QueuedEvent] = []

    public init() {}

    public func append(_ event: QueuedEvent) {
        guard !events.contains(where: { $0.id == event.id }) else { return }
        events.append(event)
    }

    public func pending(limit: Int) -> [QueuedEvent] {
        Array(events.sorted { $0.recordedAt < $1.recordedAt }.prefix(max(0, limit)))
    }

    public func acknowledge(_ ids: Set<QueuedEvent.ID>) {
        events.removeAll { ids.contains($0.id) }
    }
}
