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
    private(set) var authorization = Authorization.unknown
    /// Ultima activare anunțată, de marcat pe hartă. Există și fără permisiunea de notificări.
    private(set) var announcement: NearbyActivations.Announcement?
    /// Crește la fiecare notificare apăsată: atunci se deschide harta.
    private(set) var openings = 0

    @ObservationIgnored private let center = UNUserNotificationCenter.current()
    @ObservationIgnored private let log = Logger(subsystem: "FestFlow", category: "activari")
    private nonisolated static let idKey = "activation"
    private nonisolated static let distanceKey = "distance"

    override init() {
        activations = Self.bundledActivations()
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

    /// Activarea rămâne marcată pe hartă oricum; notificarea apare doar cu permisiune.
    func announce(_ found: NearbyActivations.Announcement) {
        announcement = found
        guard authorization == .allowed else { return }
        let content = UNMutableNotificationContent()
        content.title = Self.title(for: found)
        content.body = "Activare a unui partener, în incintă. Apasă ca s-o vezi pe hartă."
        content.sound = .default
        content.userInfo = [Self.idKey: found.activation.id, Self.distanceKey: found.distance]
        let request = UNNotificationRequest(identifier: found.activation.id, content: content, trigger: nil)
        Task {
            do { try await center.add(request) } catch {
                log.error("Notificarea nu a putut fi arătată: \(error.localizedDescription, privacy: .public)")
            }
        }
    }

    func dismiss() { announcement = nil }

    /// „Red Bull e la 40 m de tine”, cu distanța rotunjită la 10 m.
    static func title(for found: NearbyActivations.Announcement) -> String {
        "\(found.activation.name) e la \(distanceText(found.distance)) de tine"
    }

    static func distanceText(_ distance: Double) -> String {
        "\(max(10, Int((distance / 10).rounded()) * 10)) m"
    }

    private func opened(_ id: Activation.ID, distance: Double?) {
        if announcement?.activation.id != id, let activation = activations.first(where: { $0.id == id }) {
            announcement = .init(activation: activation, distance: distance ?? 0)
        }
        openings += 1
    }

    private static func bundledActivations() -> [Activation] {
        guard let url = Bundle.main.url(forResource: "demo-map", withExtension: "geojson"),
            let file = try? JSONDecoder().decode(MapFile.self, from: Data(contentsOf: url))
        else { return [] }
        return file.features.compactMap { feature in
            let properties = feature.properties
            guard properties.kind == "poi", properties.category == "activation", let id = properties.id,
                let name = properties.name, let coordinates = feature.geometry.point
            else { return nil }
            return Activation(id: id, name: name, location: coordinates)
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
        await MainActor.run { opened(id, distance: distance) }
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
