import Foundation
import Testing
@testable import FestFlow

/// Starea cu care pornește aplicația demo, fără nicio atingere.
@MainActor
struct DemoStateTests {
    private let defaults: UserDefaults

    init() throws {
        defaults = try #require(UserDefaults(suiteName: "DemoStateTests-\(UUID().uuidString)"))
    }

    private func loadedDemo() async -> AppModel {
        let model = AppModel.demo(defaults: defaults)
        await model.loadEvent()
        await model.loadVenue()
        return model
    }

    @Test func everyScreenIsFullOnFirstLaunch() async throws {
        let model = await loadedDemo()
        #expect(model.ticket?.code == SampleFestivalService.ticketCode)
        #expect(model.ticketProblem == nil)
        #expect(model.event.value?.nights.count == 4)
        #expect(model.venue.value?.zones.count == 9)
        #expect(model.favouriteArtists.map(\.id) == SampleFestivalService.favouriteIDs)
        #expect(model.isSampleData)

        let recap = try #require(model.recap)
        #expect(RecapPage.pages(for: recap) == [
            .opening, .time, .topArtist, .ranking, .favourites, .zones, .night, .profile, .summary,
        ])
    }

    /// Favoriții, vizitele și programul spun aceeași poveste.
    @Test func recapMatchesTheFavourites() async throws {
        let recap = try #require(await loadedDemo().recap)
        #expect(recap.favourites.count == 6)
        #expect(recap.favouritesSeen.map(\.name) == ["A$AP Rocky", "Yeat", "Ken Carson", "21 Savage", "INNA"])
        #expect(recap.artists.first?.artist.name == "Yeat")

        // Puya a început după plecare, deci e ratat din cauza vizitei, nu a listei.
        let friday = try #require(recap.nights.first { $0.id == "2025-07-11" })
        let puya = try #require(
            try await SampleFestivalService().currentEvent().nights.flatMap(\.performances).first { $0.artist.id == "puya" }
        )
        #expect(puya.start.timeIntervalSince(try #require(friday.stay).departure) == 9 * 60)
    }

    @Test func relaunchUndoesWhatThePreviousPersonChanged() async throws {
        let first = await loadedDemo()
        first.moveFavourites(from: [5], to: 0)
        first.toggleFavourite(try #require(first.favouriteArtists.last))
        first.removeTicket()
        #expect(first.ticket == nil)

        let next = await loadedDemo()
        #expect(next.ticket == SampleFestivalService().ticket)
        #expect(next.favouriteIDs == SampleFestivalService.favouriteIDs)
    }

    /// Aplicația obișnuită pornește ca înainte: goală, până când vizitatorul își adaugă biletul.
    @Test func normalAppStartsEmpty() {
        #expect(!FeatureFlags.isDemoApp)
        let model = FestFlowApp.makeModel(defaults: defaults)
        #expect(model.ticket == nil)
        #expect(model.favouriteIDs.isEmpty)
    }
}
