import Foundation
import LocationCore
import Testing
@testable import FestFlow

@MainActor
struct MapPlaceTests {
    private let service = SampleFestivalService()

    /// Harta arată toate punctele de interes din harta comună și cele patru porți.
    @Test func theBundledMapGivesEveryPlace() {
        let places = MapPlace.bundled
        #expect(places.count == 181)
        #expect(Set(places.map(\.id)).count == places.count)
        let counts = Dictionary(grouping: places, by: \.category).mapValues(\.count)
        #expect(counts == [
            .food: 53, .drink: 31, .shop: 29, .activation: 23, .service: 20, .attraction: 13, .medical: 5, .toilet: 3,
            .gate: 4,
        ])
        #expect(places.allSatisfy { !$0.name.isEmpty })
    }

    /// Zonele de apropiere vin din hartă, în ordinea ei; restul elementelor sunt sărite. Harta comună nu are
    /// încă niciuna, deci motorul nu potrivește nimic.
    @Test func approachZonesComeFromTheMap() throws {
        let map = Data(#"""
            {"type":"FeatureCollection","features":[
             {"type":"Feature","properties":{"kind":"approach_zone","id":"apropiere-gara","gate_id":"poarta-vest"},
              "geometry":{"type":"Polygon","coordinates":[[[28.60,43.96],[28.61,43.96],[28.61,43.97],[28.60,43.97],[28.60,43.96]]]}},
             {"type":"Feature","properties":{"kind":"approach_zone","id":"fara-poarta"},
              "geometry":{"type":"Polygon","coordinates":[[[28.60,43.96],[28.61,43.96],[28.61,43.97]]]}},
             {"type":"Feature","properties":{"kind":"zone","id":"arena","gate_id":"poarta-vest"},
              "geometry":{"type":"Polygon","coordinates":[[[28.60,43.96],[28.61,43.96],[28.61,43.97]]]}},
             {"type":"Feature","properties":{"kind":"approach_zone","id":"punct","gate_id":"poarta-est"},
              "geometry":{"type":"Point","coordinates":[28.60,43.96]}}
            ]}
            """#.utf8)
        let zones = ApproachZone.approachZones(in: map)
        #expect(zones.map(\.id) == ["apropiere-gara"])
        #expect(zones.first?.gateID == "poarta-vest")
        #expect(zones.first?.polygon.vertices.count == 4)
        #expect(zones.first?.polygon.contains(GeoPoint(latitude: 43.965, longitude: 28.605)) == true)
        #expect(ApproachZone.bundled.allSatisfy { !$0.id.isEmpty && !$0.gateID.isEmpty })
    }

    /// Activările din lista „Mă interesează” vin din aceleași locuri.
    @Test func activationsKeepTheirBrandAndZone() throws {
        let essence = try #require(MapPlace.bundled.first { $0.id == "partener-essence" })
        #expect(essence.category == .activation)
        #expect(essence.brand == "Essence")
        #expect(essence.zoneID == "perimetru")
    }

    @Test func everyPlaceIsInsideTheVenue() async throws {
        let venue = AppModel.VenueData(layout: try await service.venueLayout(), event: try await service.currentEvent())
        #expect(venue.places.count == MapPlace.bundled.count)
    }

    /// Un festival din alt oraș nu primește locurile de la Nibiru.
    @Test func aVenueElsewhereHasNoPlaces() async throws {
        let far = GeoPoint(latitude: 46.77, longitude: 23.59)
        let layout = VenueLayout(
            perimeter: GeoPolygon(vertices: [far, far.offset(east: 400, north: 0), far.offset(east: 400, north: 400)]),
            zones: [])
        #expect(AppModel.VenueData(layout: layout, event: try await service.currentEvent()).places.isEmpty)
    }

    @Test func aPlaceSaysWhereItIs() async throws {
        let venue = AppModel.VenueData(layout: try await service.venueLayout(), event: try await service.currentEvent())
        let inZone = try #require(venue.places.first { $0.zoneID == "food-corner" })
        #expect(venue.whereabouts(of: inZone) == "Food Corner")
        let onPromenade = try #require(venue.places.first { $0.id == "toaleta-vest" })
        #expect(venue.whereabouts(of: onPromenade).hasPrefix("Promenadă, lângă "))
    }

    @Test func searchIgnoresCaseAndDiacritics() throws {
        let toilet = try #require(MapPlace.bundled.first { $0.id == "toaleta-vest" })
        #expect(toilet.matches(""))
        #expect(toilet.matches("  "))
        #expect(toilet.matches("toaleta"))
        #expect(toilet.matches("TOALETĂ"))
        #expect(toilet.matches("facilitati"))
        #expect(!toilet.matches("pizza"))
        // După brand și după categorie.
        let found = MapPlace.bundled.filter { $0.matches("lidl") }
        #expect(found.contains { $0.category == .activation } && found.contains { $0.category == .attraction })
        #expect(MapPlace.bundled.filter { $0.matches("mancare") }.count >= 53)
    }

    @Test func placesAreGroupedInTheOrderOfTheFilter() {
        let groups = MapPlace.bundled.byCategory
        #expect(groups.map(\.category) == MapPlace.Category.allCases)
        for group in groups {
            #expect(group.places.map(\.name) == group.places.map(\.name).sorted())
        }
        #expect(MapPlace.bundled.filter { $0.category == .toilet }.byCategory.map(\.category) == [.toilet])
    }

    @Test func anUnknownCategoryOrAPlaceWithoutAPointIsSkipped() {
        let map = Data("""
            {"features": [
              {"properties": {"kind": "poi", "id": "a", "name": "Stand", "category": "food", "zone_id": "perimetru"},
               "geometry": {"type": "Point", "coordinates": [28.64, 43.96]}},
              {"properties": {"kind": "poi", "id": "b", "name": "Ceva nou", "category": "hologram"},
               "geometry": {"type": "Point", "coordinates": [28.64, 43.96]}},
              {"properties": {"kind": "poi", "id": "c", "name": "Fără punct", "category": "food"},
               "geometry": {"type": "Polygon", "coordinates": []}},
              {"properties": {"kind": "gate", "id": "g", "name": "Poartă"},
               "geometry": {"type": "Point", "coordinates": [28.641, 43.966]}},
              {"properties": {"kind": "path", "id": "p"},
               "geometry": {"type": "LineString", "coordinates": [[28.64, 43.96], [28.641, 43.961]]}}
            ]}
            """.utf8)
        let places = MapPlace.places(in: map)
        #expect(places.map(\.id) == ["a", "g"])
        #expect(places[0].location == GeoPoint(latitude: 43.96, longitude: 28.64))
        #expect(places[1].category == .gate)
        #expect(MapPath.paths(in: map).map(\.points.count) == [2])
        #expect(MapPlace.places(in: Data("nu e o hartă".utf8)).isEmpty)
    }

    @Test func thePathsOfTheBundledMapAreDrawn() {
        #expect(MapPath.bundled.count == 33)
    }
}
