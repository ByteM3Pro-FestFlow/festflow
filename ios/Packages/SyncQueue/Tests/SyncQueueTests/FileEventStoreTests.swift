import Foundation
import Testing
@testable import SyncQueue

private func event(at seconds: TimeInterval, _ text: String = "{}") -> QueuedEvent {
    QueuedEvent(recordedAt: Date(timeIntervalSince1970: seconds), payload: Data(text.utf8))
}

private func temporaryFile() -> URL {
    FileManager.default.temporaryDirectory
        .appending(path: "SyncQueueTests-\(UUID().uuidString)").appending(path: "coada.jsonl")
}

@Test func queueSurvivesARestart() async throws {
    let url = temporaryFile()
    let late = event(at: 30), early = event(at: 10, "{\"text\":\"rând\\nnou\"}")
    let store = FileEventStore(url: url)
    for item in [late, early, late] { try await store.append(item) }

    let reopened = FileEventStore(url: url)
    #expect(try await reopened.pending(limit: 10) == [early, late])
    #expect(try await reopened.pending(limit: 1) == [early])
    try await reopened.acknowledge([early.id, UUID()])
    #expect(try await FileEventStore(url: url).pending(limit: 10) == [late])
}

@Test func unfinishedLineDoesNotLoseTheOthers() async throws {
    let url = temporaryFile()
    let first = event(at: 10), second = event(at: 20)
    try await FileEventStore(url: url).append(first)
    // Aplicația a fost oprită în mijlocul scrierii.
    let file = try FileHandle(forWritingTo: url)
    try file.seekToEnd()
    try file.write(contentsOf: Data("{\"id\":\"3F2".utf8))
    try file.close()

    try await FileEventStore(url: url).append(second)
    #expect(try await FileEventStore(url: url).pending(limit: 10) == [first, second])
}

/// Un server care răspunde după un scenariu și ține minte ce a primit.
private actor Server {
    private(set) var batches: [[UUID]] = []
    private var script: [DeliveryOutcome]

    init(_ script: [DeliveryOutcome] = []) { self.script = script }

    func receive(_ events: [QueuedEvent]) async -> DeliveryOutcome {
        batches.append(events.map(\.id))
        await Task.yield()
        return script.isEmpty ? .delivered : script.removeFirst()
    }
}

@Test func sendsOldestFirstInBatches() async throws {
    let store = InMemoryEventStore(), server = Server()
    let events = (0..<450).map { event(at: Double($0)) }
    for item in events.shuffled() { await store.append(item) }
    let sender = EventSender(store: store) { await server.receive($0) }
    #expect(try await sender.flush())
    #expect(await server.batches.map(\.count) == [200, 200, 50])
    #expect(await server.batches.flatMap { $0 } == events.map(\.id))
    #expect(await store.pending(limit: 1).isEmpty)
}

@Test func failedBatchStaysAndAnUnreadableOneIsDropped() async throws {
    let store = InMemoryEventStore(), server = Server([.retryLater, .unreadable])
    let item = event(at: 1)
    await store.append(item)
    let sender = EventSender(store: store) { await server.receive($0) }
    #expect(try await !sender.flush())
    #expect(await store.pending(limit: 10) == [item])
    #expect(try await sender.flush())
    #expect(await store.pending(limit: 10).isEmpty)
    #expect(await server.batches == [[item.id], [item.id]])
}

@Test func simultaneousFlushesSendEachEventOnce() async throws {
    let store = InMemoryEventStore(), server = Server()
    let events = (0..<300).map { event(at: Double($0)) }
    for item in events { await store.append(item) }
    let sender = EventSender(store: store) { await server.receive($0) }
    try await withThrowingTaskGroup(of: Void.self) { group in
        for _ in 0..<5 { group.addTask { try await sender.flush() } }
        try await group.waitForAll()
    }
    #expect(await server.batches.flatMap { $0 } == events.map(\.id))
}
