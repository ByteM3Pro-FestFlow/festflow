import Foundation
import LocationCore
import Observation
import OSLog
import UserNotifications

/// Notificarea locală despre o activare din apropiere (docs/07, „Varianta de demo: notificarea pleacă de pe
/// telefon”). Hotărârea o ia `NearbyActivations`, pe telefon; aici sunt permisiunea, textul și apăsarea.
/// Nimic din toate acestea nu ajunge la server.
@Observable
final class ActivationNotifier: NSObject {
    enum Authorization { case unknown, notAsked, allowed, refused }

    /// Activările de pe harta din aplicație. Serverul nu servește încă `GET /v1/events/{event_id}/pois`,
    /// deci vin din același fișier comun, `map/demo-map.geojson`.
    @ObservationIgnored let activations: [Activation]
    /// Aceleași activări, cu brandul și zona lor, pentru lista „Mă interesează”.
    @ObservationIgnored let places: [ActivationPlace]
    private(set) var authorization = Authorization.unknown
    /// Ultima activare anunțată, de marcat pe hartă. Există și fără permisiunea de notificări.
    private(set) var announcement: NearbyActivations.Announcement?
    /// Ultima activare de interes anunțată ca fiind mai liberă. Există și fără permisiunea de notificări.
    private(set) var nudge: InterestNudges.Nudge?
    /// Activarea de marcat pe hartă: cea de interes, altfel cea din apropiere.
    var marked: Activation? { nudge?.activation ?? announcement?.activation }
    /// Crește la fiecare notificare apăsată: atunci se deschide harta.
    private(set) var openings = 0

    @ObservationIgnored private let center = UNUserNotificationCenter.current()
    @ObservationIgnored private let log = Logger(subsystem: "FestFlow", category: "activari")
    private nonisolated static let idKey = "activation"
    private nonisolated static let distanceKey = "distance"
    private nonisolated static let walkKey = "walk"

    override init() {
        places = Self.bundledActivations()
        activations = places.map(\.activation)
        super.init()
        // Înainte ca aplicația să termine pornirea, altfel apăsarea care a deschis-o se pierde.
        center.delegate = self
        Task { await refresh() }
    }

    /// Permisiunea se poate schimba din Setări cât aplicația stă în fundal.
    func refresh() async {
        authorization = switch await center.notificationSettings().authorizationStatus {
        case .notDetermined: .notAsked
        case .denied: .refused
        default: .allowed
        }
    }

    func requestAuthorization() async {
        _ = try? await center.requestAuthorization(options: [.alert, .sound])
        await refresh()
    }

    /// Notificarea de demo (`FeatureFlags.demoNotification`): cea mai apropiată activare de `position`, oricât
    /// de departe ar fi. Fără poziție, cea mai apropiată de mijlocul activărilor. Nu trece prin
    /// `NearbyActivations`, deci nu consumă și nu schimbă limitele ei (o dată pe seară, una la 10 minute).
    func announceNearest(to position: GeoPoint?) {
        guard !activations.isEmpty else { return }
        let from = position ?? GeoPoint(
            latitude: activations.map(\.location.latitude).reduce(0, +) / Double(activations.count),
            longitude: activations.map(\.location.longitude).reduce(0, +) / Double(activations.count))
        guard let nearest = activations.min(by: { $0.location.distance(to: from) < $1.location.distance(to: from) })
        else { return }
        log.info("Notificare de demo: \(nearest.id, privacy: .public)")
        // Activarea de demo se vede pe hartă, nu cea de interes anunțată mai devreme.
        nudge = nil
        announce(.init(activation: nearest, distance: nearest.location.distance(to: from)), identifier: "demo-\(nearest.id)")
    }

    /// Activarea rămâne marcată pe hartă oricum; notificarea apare doar cu permisiune.
    func announce(_ found: NearbyActivations.Announcement, identifier: String? = nil) {
        announcement = found
        guard authorization == .allowed else { return }
        let content = UNMutableNotificationContent()
        content.title = Self.title(for: found)
        content.body = "Activare a unui partener, în incintă. Apasă ca s-o vezi pe hartă."
        content.sound = .default
        content.userInfo = [Self.idKey: found.activation.id, Self.distanceKey: found.distance]
        let request = UNNotificationRequest(identifier: identifier ?? found.activation.id, content: content, trigger: nil)
        Task {
            do { try await center.add(request) } catch {
                log.error("Notificarea nu a putut fi arătată: \(error.localizedDescription, privacy: .public)")
            }
        }
    }

    /// O activare care îl interesează pe vizitator e mai liberă acum. Rândul de sub hartă apare oricum;
    /// notificarea, doar cu permisiune.
    func announce(_ found: InterestNudges.Nudge) {
        nudge = found
        guard authorization == .allowed else { return }
        let content = UNMutableNotificationContent()
        content.title = Self.title(for: found)
        content.body = "Ai ales-o la „Mă interesează”. Apasă ca s-o vezi pe hartă."
        content.sound = .default
        content.userInfo = [Self.idKey: found.activation.id, Self.walkKey: found.walk]
        let request = UNNotificationRequest(identifier: "interes-\(found.activation.id)", content: content, trigger: nil)
        Task {
            do { try await center.add(request) } catch {
                log.error("Notificarea nu a putut fi arătată: \(error.localizedDescription, privacy: .public)")
            }
        }
    }

    func dismiss() {
        announcement = nil
        nudge = nil
    }

    /// „Essence e mai liber acum · 3 min de mers”
    static func title(for found: InterestNudges.Nudge) -> String {
        "\(found.activation.name) e mai liber acum · \(found.walkMinutes) min de mers"
    }

    /// „Red Bull e la 40 m de tine”, cu distanța rotunjită la 10 m; peste un kilometru, „la 1,2 km de tine”.
    static func title(for found: NearbyActivations.Announcement) -> String {
        "\(found.activation.name) e la \(distanceText(found.distance)) de tine"
    }

    static func distanceText(_ distance: Double) -> String {
        let meters = max(10, Int((distance / 10).rounded()) * 10)
        guard meters > 1000 else { return "\(meters) m" }
        let kilometers = (Double(meters) / 1000).formatted(.number.precision(.fractionLength(0...1)).locale(.romanian))
        return "\(kilometers) km"
    }

    private func opened(_ id: Activation.ID, distance: Double?, walk: Double?) {
        if let walk {
            if nudge?.activation.id != id, let activation = activations.first(where: { $0.id == id }) {
                nudge = .init(activation: activation, walk: walk)
            }
        } else if announcement?.activation.id != id, let activation = activations.first(where: { $0.id == id }) {
            announcement = .init(activation: activation, distance: distance ?? 0)
        }
        openings += 1
    }

    private static func bundledActivations() -> [ActivationPlace] {
        guard let url = Bundle.main.url(forResource: "demo-map", withExtension: "geojson"),
            let file = try? JSONDecoder().decode(MapFile.self, from: Data(contentsOf: url))
        else { return [] }
        return file.features.compactMap { feature in
            let properties = feature.properties
            guard properties.kind == "poi", properties.category == "activation", let id = properties.id,
                let name = properties.name, let coordinates = feature.geometry.point
            else { return nil }
            return ActivationPlace(
                activation: Activation(id: id, name: name, location: coordinates), brand: properties.brand,
                zoneID: properties.zoneId)
        }
    }
}

extension ActivationNotifier: UNUserNotificationCenterDelegate {
    /// Și cu aplicația deschisă: în demo telefonul stă pe masă, cu harta pe ecran.
    nonisolated func userNotificationCenter(
        _ center: UNUserNotificationCenter, willPresent notification: UNNotification
    ) async -> UNNotificationPresentationOptions {
        [.banner, .sound, .list]
    }

    nonisolated func userNotificationCenter(
        _ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse
    ) async {
        let userInfo = response.notification.request.content.userInfo
        guard let id = userInfo[Self.idKey] as? String else { return }
        let distance = userInfo[Self.distanceKey] as? Double
        let walk = userInfo[Self.walkKey] as? Double
        await MainActor.run { opened(id, distance: distance, walk: walk) }
    }
}

/// Din harta comună, doar ce trebuie pentru punctele de interes.
private struct MapFile: Decodable {
    struct Feature: Decodable {
        struct Properties: Decodable {
            let kind: String?
            let id: String?
            let name: String?
            let category: String?
            let brand: String?
            let zoneId: String?

            private enum CodingKeys: String, CodingKey {
                case kind, id, name, category, brand
                case zoneId = "zone_id"
            }
        }

        struct Geometry: Decodable {
            /// Nil pentru poligoane și linii.
            let point: GeoPoint?

            private enum CodingKeys: CodingKey { case type, coordinates }

            init(from decoder: any Decoder) throws {
                let container = try decoder.container(keyedBy: CodingKeys.self)
                guard try container.decode(String.self, forKey: .type) == "Point",
                    let pair = try? container.decode([Double].self, forKey: .coordinates), pair.count >= 2
                else {
                    point = nil
                    return
                }
                point = GeoPoint(latitude: pair[1], longitude: pair[0])
            }
        }

        let properties: Properties
        let geometry: Geometry
    }

    let features: [Feature]
}
