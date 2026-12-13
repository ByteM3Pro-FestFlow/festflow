import APIClient
import Foundation
import LocationCore
import SyncQueue

extension APIFestivalService: TrackingService {
    func trackingPlan() async throws -> TrackingPlan {
        let event = try await fetchCurrentEvent()
        let features = try await fetchZones(eventID: event.eventId)
        guard let outline = features.first(where: { $0.properties.kind == .perimeter }) else {
            throw FestivalServiceError.serverProblem
        }
        let perimeter = Zone(id: outline.properties.id, name: outline.properties.name, polygon: Self.polygon(outline))
        let destination = GeoPoint(latitude: event.venue.location.lat, longitude: event.venue.location.lon)
        let circle = outline.properties.monitorCircle.flatMap { circle in
            // GeoJSON scrie [lon, lat].
            circle.center.count >= 2
                ? Venue.Circle(center: .init(latitude: circle.center[1], longitude: circle.center[0]), radius: circle.radiusM)
                : nil
        }
        return TrackingPlan(
            eventID: event.eventId,
            destination: destination,
            approachThresholds: event.approachThresholdsM.map(Double.init),
            evenings: event.evenings.map { .init(id: $0.evening, start: $0.startsAt, end: $0.endsAt) },
            venue: Venue(
                perimeter: perimeter,
                circle: circle ?? .init(
                    center: destination,
                    radius: perimeter.polygon.vertices.map { destination.distance(to: $0) }.max() ?? 0
                ),
                zones: features.filter { $0.properties.kind == .zone }.map {
                    Zone(id: $0.properties.id, name: $0.properties.name, polygon: Self.polygon($0))
                }
            )
        )
    }

    func eventClock() async throws -> EventClock {
        let response = try await call { try await self.client.getClock() }
        switch response {
        case .ok(let ok):
            let clock = try ok.body.json
            return EventClock(
                anchorEvent: clock.anchorEvent, anchorWall: clock.anchorWall,
                speed: clock.speed, isRunning: clock.running
            )
        case .unauthorized: throw FestivalServiceError.notAuthorized
        case .undocumented: throw FestivalServiceError.serverProblem
        }
    }

    func presence(eventID: String, evening: String) async throws -> ServerPresence {
        // Un telefon pe care serverul nu îl cunoaște nu este nicăieri.
        guard let stats = try await fetchStatistics(eventID: eventID, evening: evening) else {
            return ServerPresence(isInVenue: false, zoneID: nil)
        }
        return ServerPresence(isInVenue: stats.inVenue, zoneID: stats.currentZoneId)
    }

    func payload(id: UUID, for event: TrackedEvent) throws -> Data {
        let id = id.uuidString.lowercased()
        // Telefonul trimite ora lui; serverul o așază pe ceasul evenimentului.
        let message: Components.Schemas.LocationEvent = switch event {
        case .enter(let zoneID, let at, let fix):
            .zoneEnter(.init(
                id: id, deviceId: deviceID, _type: .zoneEnter, occurredAt: at, timeBasis: .wall,
                zoneId: zoneID, position: Self.position(fix)))
        case .exit(let zoneID, let at, let fix):
            .zoneExit(.init(
                id: id, deviceId: deviceID, _type: .zoneExit, occurredAt: at, timeBasis: .wall,
                zoneId: zoneID, position: fix.map(Self.position)))
        case .point(let at, let fix):
            .location(.init(
                id: id, deviceId: deviceID, _type: .location, occurredAt: at, timeBasis: .wall,
                position: Self.position(fix)))
        // Fără coordonate: doar distanța, timpul de drum și, dacă este, id-ul zonei de apropiere.
        case .approach(let at, let distance, let eta, let zoneID):
            .approach(.init(
                id: id, deviceId: deviceID, _type: .approach, occurredAt: at, timeBasis: .wall,
                distanceM: Int(distance), etaSeconds: eta.map { Int($0) }, approachZoneId: zoneID))
        }
        return try Self.encoder.encode(message)
    }

    func deliver(_ events: [QueuedEvent]) async -> DeliveryOutcome {
        do {
            let messages = events.compactMap {
                try? Self.decoder.decode(Components.Schemas.LocationEvent.self, from: $0.payload)
            }
            // Un conținut pe care nici aplicația nu îl mai poate citi nu are ce căuta în coadă.
            guard !messages.isEmpty else { return .unreadable }
            try await registerDevice()
            let response = try await call {
                try await self.client.ingestLocationEvents(body: .json(.init(events: messages)))
            }
            switch response {
            case .ok(let ok):
                // Serverul a uitat telefonul, de exemplu după golirea serii: data viitoare se înregistrează din nou.
                if try ok.body.json.rejected.contains(where: { $0.reason == .unknownDevice }) {
                    forgetRegistration()
                    return .unknownDevice
                }
                return .delivered
            case .unprocessableContent: return .unreadable
            case .unauthorized, .undocumented: return .retryLater
            }
        } catch {
            return .retryLater
        }
    }

    private static func position(_ fix: LocationFix) -> Components.Schemas.Position {
        .init(lat: fix.point.latitude, lon: fix.point.longitude, accuracyM: fix.horizontalAccuracy)
    }

    private static let encoder: JSONEncoder = {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        return encoder
    }()

    private static let decoder: JSONDecoder = {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        return decoder
    }()
}
