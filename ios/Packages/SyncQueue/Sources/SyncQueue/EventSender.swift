/// Răspunsul serverului la un lot, după regulile din contracts/README.md, „Ingestie”.
public enum DeliveryOutcome: Hashable, Sendable {
    /// 200: lotul s-a încheiat, inclusiv evenimentele refuzate, care nu ar trece nici altă dată.
    case delivered
    /// 200, dar serverul nu mai cunoaște telefonul, de exemplu după golirea serii: lotul s-a încheiat, iar
    /// telefonul trebuie să își anunțe din nou locul.
    case unknownDevice
    /// 422: lotul nu poate fi citit niciodată, deci se aruncă.
    case unreadable
    /// 401, 5xx sau rețea căzută: lotul rămâne în coadă.
    case retryLater
}

/// Golește coada în loturi, cele mai vechi întâi. Un eveniment iese din coadă doar după răspunsul serverului.
public actor EventSender {
    /// Contractul primește cel mult 1.000 pe cerere; mai puține trec mai ușor pe o rețea slabă.
    public static let batchSize = 200

    private let store: any EventStore
    private let deliver: @Sendable ([QueuedEvent]) async -> DeliveryOutcome
    private var current: Task<Bool, any Error>?

    public init(store: any EventStore, deliver: @escaping @Sendable ([QueuedEvent]) async -> DeliveryOutcome) {
        self.store = store
        self.deliver = deliver
    }

    /// Trimite tot ce așteaptă. Adevărat dacă nu a mai rămas nimic. Două apeluri simultane nu trimit de două ori.
    @discardableResult
    public func flush() async throws -> Bool {
        // Ce s-a adăugat în timpul unei treceri în curs pleacă în trecerea următoare.
        while let current {
            _ = try? await current.value
            if self.current == current { self.current = nil }
        }
        let task = Task { try await drain() }
        current = task
        defer { if current == task { current = nil } }
        return try await task.value
    }

    private func drain() async throws -> Bool {
        while true {
            let batch = try await store.pending(limit: Self.batchSize)
            if batch.isEmpty { return true }
            switch await deliver(batch) {
            case .delivered, .unknownDevice, .unreadable: try await store.acknowledge(Set(batch.map(\.id)))
            case .retryLater: return false
            }
        }
    }
}

/// Evenimentele primite de la urmărire, până ajung pe disc. O scriere eșuată nu pierde nimic: evenimentul
/// rămâne aici și se reîncearcă, în aceeași ordine, la următorul apel.
public actor EventWriter {
    private let store: any EventStore
    private var waiting: [QueuedEvent] = []

    public init(store: any EventStore) {
        self.store = store
    }

    /// Câte evenimente nu au ajuns încă pe disc.
    public var count: Int { waiting.count }

    /// Scrie ce a rămas și ce e nou. Adevărat dacă tot ce a fost primit până acum este pe disc.
    @discardableResult
    public func write(_ events: [QueuedEvent] = []) async -> Bool {
        waiting += events
        while let next = waiting.first {
            do { try await store.append(next) } catch { return false }
            waiting.removeAll { $0.id == next.id }
        }
        return true
    }
}
