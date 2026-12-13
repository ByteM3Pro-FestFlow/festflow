import Foundation
import LocationCore

/// Un loc de pe harta comună (`map/demo-map.geojson`): un punct de interes (`kind = "poi"`), adică un stand de
/// mâncare, un bar, activarea unui partener, o toaletă, sau o poartă (`kind = "gate"`). Serverul nu servește încă
/// `GET /v1/events/{event_id}/pois`, deci locurile vin din fișierul pus în aplicație. Sunt aceleași pe care le
/// arată harta simulatorului.
struct MapPlace: Identifiable, Hashable, Sendable {
    /// Lista închisă de categorii din `map/README.md`, în ordinea în care apar în filtru, și porțile la capăt.
    enum Category: String, CaseIterable, Sendable {
        case food, drink, activation, attraction, shop, service, toilet, medical, gate

        var title: String {
            switch self {
            case .food: "Mâncare"
            case .drink: "Băuturi"
            case .activation: "Activări"
            case .attraction: "Experiențe"
            case .shop: "Magazine"
            case .service: "Servicii"
            case .toilet: "Toalete"
            case .medical: "Medical"
            case .gate: "Intrări"
            }
        }

        var symbol: String {
            switch self {
            case .food: Symbol.food
            case .drink: Symbol.bar
            case .activation: Symbol.activation
            case .attraction: Symbol.attraction
            case .shop: Symbol.stand
            case .service: Symbol.service
            case .toilet: Symbol.toilet
            case .medical: Symbol.medical
            case .gate: Symbol.gate
            }
        }
    }

    let id: String
    let name: String
    let category: Category
    let location: GeoPoint
    /// Zona din hartă în care se află; pentru promenadă, id-ul perimetrului.
    let zoneID: String?
    let brand: String?
    /// Secțiunea din legenda festivalului: „Food Corner”, „Fashion Street”.
    let section: String?

    /// Locurile din harta pusă în aplicație. Se citesc o singură dată.
    static let bundled: [MapPlace] = MapFile.bundled.map { places(in: $0) } ?? []

    /// Locurile dintr-o hartă GeoJSON. Un loc fără nume, fără punct sau cu o categorie necunoscută este sărit.
    static func places(in map: Data) -> [MapPlace] {
        guard let file = try? JSONDecoder().decode(MapFile.self, from: map) else { return [] }
        return file.features.compactMap { feature in
            let properties = feature.properties
            let category: Category? = switch properties.kind {
            case "poi": properties.category.flatMap(Category.init)
            case "gate": .gate
            default: nil
            }
            guard let category, let id = properties.id, let name = properties.name,
                let location = feature.geometry.point
            else { return nil }
            return MapPlace(
                id: id, name: name, category: category, location: location,
                zoneID: properties.zoneId, brand: properties.brand, section: properties.legendSection)
        }
    }

    /// Adevărat dacă locul se potrivește cu ce a scris omul: în nume, brand, secțiune sau categorie, fără să
    /// conteze literele mari și diacriticele. Un text gol se potrivește cu orice.
    func matches(_ query: String) -> Bool {
        let wanted = Self.folded(query.trimmingCharacters(in: .whitespaces))
        guard !wanted.isEmpty else { return true }
        return [name, brand, section, category.title].compactMap { $0 }.contains { Self.folded($0).contains(wanted) }
    }

    private static func folded(_ text: String) -> String {
        text.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: Locale(identifier: "ro"))
    }
}

extension [MapPlace] {
    /// Locurile grupate pe categorii, în ordinea filtrului, fiecare grup după nume. Categoriile goale lipsesc.
    var byCategory: [(category: MapPlace.Category, places: [MapPlace])] {
        let groups = Dictionary(grouping: self, by: \.category)
        return MapPlace.Category.allCases.compactMap { category in
            groups[category].map { places in
                (category, places.sorted { ($0.name, $0.id) < ($1.name, $1.id) })
            }
        }
    }
}

/// O alee din harta comună (`kind = "path"`), desenată sub locuri ca incinta să se citească și fără străzi.
struct MapPath: Identifiable, Hashable, Sendable {
    let id: String
    let points: [GeoPoint]

    static let bundled: [MapPath] = MapFile.bundled.map { paths(in: $0) } ?? []

    static func paths(in map: Data) -> [MapPath] {
        guard let file = try? JSONDecoder().decode(MapFile.self, from: map) else { return [] }
        return file.features.compactMap { feature in
            guard feature.properties.kind == "path", let id = feature.properties.id,
                let points = feature.geometry.line, points.count > 1
            else { return nil }
            return MapPath(id: id, points: points)
        }
    }
}

extension ApproachZone {
    /// Zonele de apropiere din harta pusă în aplicație, în ordinea din hartă. Se citesc o singură dată.
    static let bundled: [ApproachZone] = MapFile.bundled.map { approachZones(in: $0) } ?? []

    /// Elementele `kind = "approach_zone"` cu `id`, `gate_id` și un poligon. Celelalte sunt sărite.
    static func approachZones(in map: Data) -> [ApproachZone] {
        guard let file = try? JSONDecoder().decode(MapFile.self, from: map) else { return [] }
        return file.features.compactMap { feature in
            guard feature.properties.kind == "approach_zone", let id = feature.properties.id,
                let gateID = feature.properties.gateId, let ring = feature.geometry.polygon, ring.count >= 3
            else { return nil }
            return ApproachZone(id: id, gateID: gateID, polygon: GeoPolygon(vertices: ring))
        }
    }
}

/// Din harta comună, doar ce trebuie pentru locuri, alei și zonele de apropiere.
private struct MapFile: Decodable {
    static var bundled: Data? {
        Bundle.main.url(forResource: "demo-map", withExtension: "geojson").flatMap { try? Data(contentsOf: $0) }
    }

    struct Feature: Decodable {
        struct Properties: Decodable {
            let kind: String?
            let id: String?
            let name: String?
            let category: String?
            let brand: String?
            let zoneId: String?
            let legendSection: String?
            let gateId: String?

            private enum CodingKeys: String, CodingKey {
                case kind, id, name, category, brand
                case zoneId = "zone_id"
                case gateId = "gate_id"
                case legendSection = "legend_section"
            }
        }

        struct Geometry: Decodable {
            /// Doar pentru un punct.
            let point: GeoPoint?
            /// Doar pentru o linie.
            let line: [GeoPoint]?
            /// Doar pentru un poligon: inelul exterior.
            let polygon: [GeoPoint]?

            private enum CodingKeys: CodingKey { case type, coordinates }

            init(from decoder: any Decoder) throws {
                let container = try decoder.container(keyedBy: CodingKeys.self)
                func geo(_ pair: [Double]) -> GeoPoint? {
                    pair.count >= 2 ? GeoPoint(latitude: pair[1], longitude: pair[0]) : nil
                }
                let type = try container.decode(String.self, forKey: .type)
                point = type == "Point" ? (try? container.decode([Double].self, forKey: .coordinates)).flatMap(geo) : nil
                line = type == "LineString"
                    ? (try? container.decode([[Double]].self, forKey: .coordinates))?.compactMap(geo) : nil
                polygon = type == "Polygon"
                    ? (try? container.decode([[[Double]]].self, forKey: .coordinates))?.first?.compactMap(geo) : nil
            }
        }

        let properties: Properties
        let geometry: Geometry
    }

    let features: [Feature]
}
