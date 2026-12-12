import Foundation
import LocationCore

/// Ce mai e pe hartă în afară de zone: alei, intrări și puncte de interes. Vin din `map/demo-map.geojson`,
/// fișierul folosit și de panou, ca harta să arate peste tot la fel.
struct VenueDetails: Sendable {
    struct Alley: Sendable {
        let start: GeoPoint
        let end: GeoPoint
        /// În metri.
        let width: Double
    }

    struct Gate: Identifiable, Sendable {
        let id: String
        let name: String
        let point: GeoPoint
    }

    struct PointOfInterest: Identifiable, Sendable {
        let id: String
        let name: String
        let category: Category
        let zoneID: String?
        let point: GeoPoint
    }

    /// În ordinea importanței: când nu încap toate pe hartă, primele rămân.
    enum Category: String, CaseIterable, Identifiable, Sendable {
        case medical, toilet, activation, attraction, service, drink, food, shop

        var id: Self { self }
        var symbol: String { "harta-\(rawValue)" }

        var name: String {
            switch self {
            case .medical: "Medical"
            case .toilet: "Toalete"
            case .activation: "Activări"
            case .attraction: "Experiențe"
            case .service: "Servicii"
            case .drink: "Băuturi"
            case .food: "Mâncare"
            case .shop: "Magazine"
            }
        }
    }

    let alleys: [Alley]
    let gates: [Gate]
    let points: [PointOfInterest]

    static let demo = VenueDetails(resource: "demo-map")

    /// Fără fișier, harta rămâne doar cu zonele; un test verifică faptul că el există.
    init(resource: String) {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        let file = Bundle.main.url(forResource: resource, withExtension: "geojson")
            .flatMap { try? Data(contentsOf: $0) }
            .flatMap { try? decoder.decode(DetailsFile.self, from: $0) }
        let features = file?.features ?? []

        alleys = features.filter { $0.properties.kind == "path" }.compactMap { feature in
            guard let start = feature.geometry.points.first, let end = feature.geometry.points.last,
                  let width = feature.properties.widthM else { return nil }
            return Alley(start: start, end: end, width: width)
        }
        // Intrarea angajaților e doar pe harta din panou.
        gates = features.filter { $0.properties.kind == "gate" && $0.properties.access != "staff" }.compactMap { feature in
            guard let point = feature.geometry.points.first else { return nil }
            return Gate(id: feature.properties.id, name: feature.properties.name ?? feature.properties.id, point: point)
        }
        points = features.filter { $0.properties.kind == "poi" }.compactMap { feature in
            guard let point = feature.geometry.points.first, let name = feature.properties.name,
                  let category = feature.properties.category.flatMap(Category.init(rawValue:)) else { return nil }
            return PointOfInterest(
                id: feature.properties.id, name: name, category: category, zoneID: feature.properties.zoneId, point: point
            )
        }
    }
}

/// Cât de plin e fiecare loc acum. Doar cifre de grup, aceleași ca în panou; gol cât nu le știm.
struct VenueActivity: Hashable, Sendable {
    /// Oamenii din zonă împărțiți la capacitate: 1 înseamnă plină.
    var loads: [VenueZone.ID: Double] = [:]
    /// Câți au intrat pe fiecare poartă în ultimele 30 de minute.
    var entries: [VenueDetails.Gate.ID: Int] = [:]
}

private struct DetailsFile: Decodable {
    struct Feature: Decodable {
        struct Properties: Decodable {
            let kind: String
            let id: String
            let name: String?
            let category: String?
            let zoneId: String?
            let widthM: Double?
            let access: String?
        }

        struct Geometry: Decodable {
            /// Un punct sau capetele unei linii; gol pentru poligoane, pe care le citește `VenueLayout`.
            let points: [GeoPoint]

            private enum CodingKeys: CodingKey { case coordinates }

            init(from decoder: any Decoder) throws {
                let container = try decoder.container(keyedBy: CodingKeys.self)
                var pairs = (try? container.decode([[Double]].self, forKey: .coordinates)) ?? []
                if let single = try? container.decode([Double].self, forKey: .coordinates) { pairs = [single] }
                // GeoJSON scrie [lon, lat].
                points = pairs.filter { $0.count >= 2 }.map { GeoPoint(latitude: $0[1], longitude: $0[0]) }
            }
        }

        let properties: Properties
        let geometry: Geometry
    }

    let features: [Feature]
}
