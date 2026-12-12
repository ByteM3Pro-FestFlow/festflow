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

@Test func aTornLineDoesNotSwallowTheNextEvent() async throws {
    let url = temporaryFile()
    let first = event(at: 10), second = event(at: 20), third = event(at: 30)
    let store = FileEventStore(url: url)
    try await store.append(first)
    // O scriere eșuată la jumătate, cu coada deja deschisă: discul plin a lăsat o bucată de linie.
    let file = try FileHandle(forWritingTo: url)
    try file.seekToEnd()
    try file.write(contentsOf: Data("{\"id\":\"3F2".utf8))
    try file.close()

    try await store.append(second)
    try await store.append(third)
    #expect(try await store.pending(limit: 10) == [first, second, third])
    #expect(try await FileEventStore(url: url).pending(limit: 10) == [first, second, third])
}

@Test func aFailedAppendLeavesNothingBehindAndCanBeRetried() async throws {
    let url = temporaryFile()
    let first = event(at: 10), second = event(at: 20)
    let store = FileEventStore(url: url)
    try await store.append(first)
    // Fișierul nu se mai poate scrie, ca la un disc plin.
    try FileManager.default.setAttributes([.posixPermissions: 0o400], ofItemAtPath: url.path)
    try FileManager.default.setAttributes(
        [.posixPermissions: 0o500], ofItemAtPath: url.deletingLastPathComponent().path)
    await #expect(throws: (any Error).self) { try await store.append(second) }
    #expect(try await store.pending(limit: 10) == [first])
    try FileManager.default.setAttributes(
        [.posixPermissions: 0o700], ofItemAtPath: url.deletingLastPathComponent().path)
    try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: url.path)

    try await store.append(second)
    #expect(try await FileEventStore(url: url).pending(limit: 10) == [first, second])
}

/// O coadă care refuză scrierile cât e „plină”.
private actor FullDisk: EventStore {
    private let store = InMemoryEventStore()
    private var isFull = true

    func free() { isFull = false }
    func append(_ event: QueuedEvent) async throws {
        if isFull { throw CocoaError(.fileWriteOutOfSpace) }
        await store.append(event)
    }
    func pending(limit: Int) async throws -> [QueuedEvent] { await store.pending(limit: limit) }
    func acknowledge(_ ids: Set<QueuedEvent.ID>) async throws { await store.acknowledge(ids) }
}

@Test func aFailedWriteIsRetriedInOrder() async throws {
    let disk = FullDisk()
    let writer = EventWriter(store: disk)
    let first = event(at: 10), second = event(at: 20), third = event(at: 30)
    #expect(await writer.write([first, second]) == false)
    #expect(await writer.write([third]) == false)
    #expect(await writer.count == 3)
    #expect(try await disk.pending(limit: 10).isEmpty)

    await disk.free()
    #expect(await writer.write())
    #expect(await writer.count == 0)
    #expect(try await disk.pending(limit: 10) == [first, second, third])
    // Nimic nu se scrie de două ori.
    #expect(await writer.write([first]))
    #expect(try await disk.pending(limit: 10).count == 3)
}

@Test func aBatchFromAForgottenPhoneStillLeavesTheQueue() async throws {
    let store = InMemoryEventStore()
    await store.append(event(at: 10))
    let sender = EventSender(store: store) { _ in .unknownDevice }
    #expect(try await sender.flush())
    #expect(await store.pending(limit: 10).isEmpty)
}
