import Foundation
import Testing
@testable import SyncQueue

private func event(at seconds: TimeInterval) -> QueuedEvent {
    QueuedEvent(recordedAt: Date(timeIntervalSince1970: seconds), payload: Data("{}".utf8))
}

@Test func pendingReturnsOldestFirstWithoutRemoving() async {
    let store = InMemoryEventStore()
    let late = event(at: 30), early = event(at: 10), middle = event(at: 20)
    for item in [late, early, middle] { await store.append(item) }

    #expect(await store.pending(limit: 2) == [early, middle])
    #expect(await store.pending(limit: 10).count == 3)
    #expect(await store.pending(limit: 0).isEmpty)
}

@Test func duplicatesAreIgnored() async {
    let store = InMemoryEventStore()
    let item = event(at: 10)
    await store.append(item)
    await store.append(item)
    #expect(await store.pending(limit: 10) == [item])
}

@Test func onlyAcknowledgedEventsAreRemoved() async {
    let store = InMemoryEventStore()
    let sent = event(at: 10), waiting = event(at: 20)
    await store.append(sent)
    await store.append(waiting)
    await store.acknowledge([sent.id, UUID()])
    #expect(await store.pending(limit: 10) == [waiting])
}
