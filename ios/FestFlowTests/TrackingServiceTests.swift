import APIClient
import Foundation
import LocationCore
import SyncQueue
import Testing
@testable import FestFlow

@MainActor
struct TrackingServiceTests {
    private let server = FakeServer()
    private let defaults: UserDefaults
    private let service: APIFestivalService
    private let fix = LocationFix(
        point: GeoPoint(latitude: 43.9651, longitude: 28.6421), horizontalAccuracy: 9,
        timestamp: Date(timeIntervalSince1970: 1_797_084_000)
    )

    init() throws {
        defaults = try #require(UserDefaults(suiteName: "TrackingServiceTests-\(UUID().uuidString)"))
        defaults.set("3f2b8f2e-6c1d-4e0a-9b57-2f8f0f6f5c10", forKey: "deviceID")
        service = APIFestivalService(
            client: Client(serverURL: URL(string: "https://api.test")!, transport: server), defaults: defaults
        )
    }

    private func queued(_ event: TrackedEvent) throws -> QueuedEvent {
        let id = UUID()
        return QueuedEvent(id: id, recordedAt: event.date, payload: try service.payload(id: id, for: event))
    }

    @Test func planComesFromTheEventAndTheMap() async throws {
        let plan = try await service.trackingPlan()
        #expect(plan.eventID == "beach-please-2025")
        #expect(plan.destination == GeoPoint(latitude: 43.9643, longitude: 28.6436))
        #expect(plan.approachThresholds == [50_000, 15_000, 3_000])
        #expect(plan.venue.perimeter.id == "perimetru")
        #expect(plan.venue.circle == .init(center: GeoPoint(latitude: 43.965, longitude: 28.64), radius: 369))
        #expect(plan.venue.zones.map(\.id) == ["arena"])
        // Planul se păstrează pe telefon, pentru pornirile fără internet.
        #expect(try JSONDecoder().decode(TrackingPlan.self, from: JSONEncoder().encode(plan)) == plan)
    }

    @Test func trackingRunsOnlyAroundTheEvenings() async throws {
        let plan = try await service.trackingPlan()
        func evening(_ text: String) throws -> String? {
            plan.evening(at: try Date(text, strategy: .iso8601))?.id
        }
        #expect(try evening("2025-07-12T08:59:59Z") == nil)
        #expect(try evening("2025-07-12T09:00:00Z") == "2025-07-12")
        #expect(try evening("2025-07-13T03:59:59Z") == "2025-07-12")
        #expect(try evening("2025-07-13T04:00:00Z") == nil)
        #expect(try evening("2025-07-13T20:00:00Z") == "2025-07-13")
        #expect(try evening("2026-12-12T20:00:00Z") == nil)
    }

    @Test func clockFollowsTheServer() async throws {
        let clock = try await service.eventClock()
        let wall = try Date("2026-12-12T14:03:00Z", strategy: .iso8601)
        #expect(clock.eventTime(at: wall) == (try Date("2025-07-12T18:36:00Z", strategy: .iso8601)))
    }

    /// Formele sunt cele din `contracts/examples/location-events`.
    @Test func eventsAreWrittenAsTheContractAsks() throws {
        let at = fix.timestamp
        let id = try #require(UUID(uuidString: "7B0C3A52-0D5E-4C53-9D0E-0A1F6F1F1A01"))
        func json(_ event: TrackedEvent) throws -> NSDictionary {
            try #require(try JSONSerialization.jsonObject(with: service.payload(id: id, for: event)) as? NSDictionary)
        }
        let common: [String: Any] = [
            "id": "7b0c3a52-0d5e-4c53-9d0e-0a1f6f1f1a01", "device_id": "3f2b8f2e-6c1d-4e0a-9b57-2f8f0f6f5c10",
            "occurred_at": "2026-12-12T14:00:00Z", "time_basis": "wall",
        ]
        let position: [String: Any] = ["lat": 43.9651, "lon": 28.6421, "accuracy_m": 9]
        func expected(_ more: [String: Any]) -> NSDictionary {
            NSDictionary(dictionary: common.merging(more) { $1 })
        }
        #expect(try json(.enter(zoneID: "arena", at: at, fix: fix))
            == expected(["type": "zone_enter", "zone_id": "arena", "position": position]))
        #expect(try json(.exit(zoneID: "perimetru", at: at, fix: fix))
            == expected(["type": "zone_exit", "zone_id": "perimetru", "position": position]))
        #expect(try json(.point(at: at, fix: fix)) == expected(["type": "location", "position": position]))
        #expect(try json(.approach(at: at, distance: 14_200.7, eta: 1_500.4))
            == expected(["type": "approach", "distance_m": 14_200, "eta_seconds": 1_500]))
        #expect(try json(.approach(at: at, distance: 900, eta: nil)) == expected(["type": "approach", "distance_m": 900]))
    }

    /// Cu o zonă de apropiere pleacă doar id-ul ei; fără zonă cheia lipsește de tot. Niciodată coordonate.
    @Test func approachCarriesOnlyTheZoneID() throws {
        let at = fix.timestamp
        func json(_ event: TrackedEvent) throws -> [String: Any] {
            try #require(try JSONSerialization.jsonObject(with: service.payload(id: UUID(), for: event)) as? [String: Any])
        }
        let inZone = try json(.approach(at: at, distance: 1_400.2, eta: 300, zoneID: "apropiere-vest"))
        #expect(inZone["approach_zone_id"] as? String == "apropiere-vest")
        #expect(inZone["distance_m"] as? Int == 1_400)
        let outside = try json(.approach(at: at, distance: 1_400, eta: 300, zoneID: nil))
        #expect(!outside.keys.contains("approach_zone_id"))
        for payload in [inZone, outside] {
            #expect(Set(payload.keys).isDisjoint(with: ["position", "lat", "lon", "accuracy_m"]))
            #expect(Set(payload.keys).isSubset(of: [
                "id", "device_id", "type", "occurred_at", "time_basis", "distance_m", "eta_seconds", "approach_zone_id",
            ]))
        }
        // Un eveniment pus în coadă de versiunea de dinainte, fără zonă, se citește și se trimite la fel.
        let old = Data(#"{"id":"7b0c3a52-0d5e-4c53-9d0e-0a1f6f1f1a01","device_id":"3f2b8f2e-6c1d-4e0a-9b57-2f8f0f6f5c10","type":"approach","occurred_at":"2026-12-12T14:00:00Z","time_basis":"wall","distance_m":900}"#.utf8)
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        guard case .approach(let event) = try decoder.decode(Components.Schemas.LocationEvent.self, from: old) else {
            Issue.record("Evenimentul vechi nu mai este un approach")
            return
        }
        #expect(event.approachZoneId == nil)
    }

    @Test func momentsHaveWholeSeconds() throws {
        let payload = try service.payload(id: UUID(), for: .point(at: fix.timestamp.addingTimeInterval(0.6), fix: fix))
        #expect(String(decoding: payload, as: UTF8.self).contains("\"2026-12-12T14:00:00Z\""))
    }

    @Test func thePhoneIsRegisteredBeforeTheFirstBatch() async throws {
        let events = [try queued(.enter(zoneID: "arena", at: fix.timestamp, fix: fix)), try queued(.point(at: fix.timestamp, fix: fix))]
        #expect(await service.deliver(events) == .delivered)
        let requests = await server.requests
        #expect(requests.map(\.line) == ["PUT /v1/devices/3f2b8f2e-6c1d-4e0a-9b57-2f8f0f6f5c10", "POST /v1/location-events"])
        for event in events { #expect(requests[1].body.contains(event.id.uuidString.lowercased())) }
    }

    @Test(arguments: [(422, DeliveryOutcome.unreadable), (401, .retryLater), (500, .retryLater), (503, .retryLater)])
    func serverErrorsDecideTheQueue(status: Int, expected: DeliveryOutcome) async throws {
        await server.fail("/location-events", status: status)
        #expect(await service.deliver([try queued(.point(at: fix.timestamp, fix: fix))]) == expected)
    }

    @Test func noNetworkKeepsTheEvents() async throws {
        await server.disconnect(true)
        #expect(await service.deliver([try queued(.point(at: fix.timestamp, fix: fix))]) == .retryLater)
    }

    @Test func anUnreadablePayloadDoesNotBlockTheOthers() async throws {
        let broken = QueuedEvent(recordedAt: fix.timestamp, payload: Data("{}".utf8))
        #expect(await service.deliver([broken]) == .unreadable)
        #expect(await service.deliver([broken, try queued(.point(at: fix.timestamp, fix: fix))]) == .delivered)
    }

    /// Golirea serii șterge telefoanele virtuale, deci și iPhone-ul mutat pe hartă.
    @Test func aForgottenPhoneRegistersAgain() async throws {
        let event = try queued(.point(at: fix.timestamp, fix: fix))
        await server.answer("ingestLocationEvents", with: """
            {"accepted":0,"duplicates":0,"rejected":[{"id":"\(event.id.uuidString.lowercased())","reason":"unknown_device"}]}
            """)
        // Lotul s-a încheiat, dar motorul află că trebuie să își anunțe din nou locul.
        #expect(await service.deliver([event]) == .unknownDevice)
        #expect(await service.deliver([event]) == .unknownDevice)
        #expect(await server.requests.filter { $0.line.hasPrefix("PUT") }.count == 2)
    }

    /// După o pauză în urmărire nu pleacă nicio poziție din afara incintei: ieșirea poate să nu aibă niciuna.
    @Test func anExitMayHaveNoPosition() throws {
        let payload = try service.payload(id: UUID(), for: .exit(zoneID: "arena", at: fix.timestamp, fix: nil))
        let json = try #require(JSONSerialization.jsonObject(with: payload) as? [String: Any])
        #expect(json["type"] as? String == "zone_exit")
        #expect(json["position"] == nil)
    }

    @Test func theServerSaysWhereItSeesThePhone() async throws {
        #expect(try await service.presence(eventID: "beach-please-2025", evening: "2025-07-12")
            == ServerPresence(isInVenue: true, zoneID: nil))
        await server.answer("getVisitorStats", with: """
            {"device_id":"3f2b8f2e-6c1d-4e0a-9b57-2f8f0f6f5c10","event_id":"beach-please-2025","evening":"2025-07-12",\
            "as_of":"2025-07-12T22:00:00Z","simulated":true,"in_venue":true,"current_zone_id":"arena",\
            "total_seconds":600,"zones":[],"by_type":[]}
            """)
        #expect(try await service.presence(eventID: "beach-please-2025", evening: "2025-07-12")
            == ServerPresence(isInVenue: true, zoneID: "arena"))
        // Un telefon necunoscut serverului nu este nicăieri.
        await server.fail("/stats?evening=2025-07-12", status: 404)
        #expect(try await service.presence(eventID: "beach-please-2025", evening: "2025-07-12")
            == ServerPresence(isInVenue: false, zoneID: nil))
    }
}
