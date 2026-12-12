import Foundation
import Testing
@testable import FestFlowDemo

/// Rulează în aplicația demo construită: verifică legăturile din `project.yml`, nu doar codul comun.
@MainActor
struct DemoAppTests {
    @Test func launchesFullWithoutAServer() async throws {
        let defaults = try #require(UserDefaults(suiteName: "DemoAppTests-\(UUID().uuidString)"))
        #expect(FeatureFlags.isDemoApp)
        let model = FestFlowApp.makeModel(defaults: defaults)
        await model.loadEvent()
        await model.loadVenue()
        #expect(model.isOffline)
        #expect(model.isSampleData)
        #expect(model.ticket != nil)
        #expect(model.favouriteArtists.count == 6)
        #expect(model.recap != nil)
    }

    /// Aplicația ajunge pe telefoanele altora: nu are voie să conțină adresa sau tokenul API-ului.
    @Test func carriesNoServerAddressOrToken() {
        let info = Bundle.main.infoDictionary ?? [:]
        #expect(Bundle.main.bundleIdentifier?.hasSuffix(".demo") == true)
        #expect(info["FFAPIToken"] == nil)
        #expect(info["FFAPIBaseURL"] == nil)
    }
}
