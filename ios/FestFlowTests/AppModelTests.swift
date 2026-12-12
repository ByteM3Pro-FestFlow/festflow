import Foundation
import Testing
@testable import FestFlow

@MainActor
struct AppModelTests {
    private let defaults: UserDefaults

    init() throws {
        defaults = try #require(UserDefaults(suiteName: "AppModelTests-\(UUID().uuidString)"))
    }

    private func modelWithTicket(_ service: any FestivalService = SampleFestivalService()) async throws -> AppModel {
        let model = AppModel(service: service, defaults: defaults)
        try await model.registerTicket(code: " \(SampleFestivalService.ticketCode)\n")
        return model
    }

    @Test func ticketLoadsTheLineUpAndSurvivesRestart() async throws {
        let model = try await modelWithTicket()
        #expect(model.event.value?.nights.count == 3)

        let restarted = AppModel(service: SampleFestivalService(), defaults: defaults)
        #expect(restarted.ticket == model.ticket)
    }

    @Test func unknownTicketChangesNothing() async {
        let model = AppModel(service: SampleFestivalService(), defaults: defaults)
        await #expect(throws: FestivalServiceError.unknownTicket) {
            try await model.registerTicket(code: "ALTCEVA")
        }
        #expect(model.ticket == nil)
    }

    @Test func favouritesKeepTheChosenOrder() async throws {
        let model = try await modelWithTicket()
        let artists = try #require(model.event.value?.artists)
        for artist in artists.prefix(3) { model.toggleFavourite(artist) }
        model.moveFavourites(from: [2], to: 0)
        let expected = [artists[2], artists[0], artists[1]]
        #expect(model.favouriteArtists == expected)

        let restarted = AppModel(service: SampleFestivalService(), defaults: defaults)
        await restarted.loadEvent()
        #expect(restarted.favouriteArtists == expected)

        model.toggleFavourite(artists[0])
        #expect(model.favouriteArtists == [artists[2], artists[1]])
    }

    @Test func removingTheTicketClearsFavourites() async throws {
        let model = try await modelWithTicket()
        model.toggleFavourite(try #require(model.event.value?.artists.first))
        model.removeTicket()
        #expect(model.ticket == nil)
        #expect(model.favouriteIDs.isEmpty)
        #expect(AppModel(service: SampleFestivalService(), defaults: defaults).ticket == nil)
    }

    @Test func failedSaveKeepsTheOrderOnThePhone() async throws {
        let model = try await modelWithTicket(OfflineSaveService())
        let artist = try #require(model.event.value?.artists.first)
        model.toggleFavourite(artist)
        await model.waitForPendingSave()
        #expect(model.favouritesSaveFailed)
        #expect(model.favouriteArtists == [artist])
    }
}

/// Merge ca serviciul demo, dar salvarea favoriților cade.
private struct OfflineSaveService: FestivalService {
    private let sample = SampleFestivalService()
    var isSampleData: Bool { true }
    func registerTicket(code: String) async throws -> Ticket { try await sample.registerTicket(code: code) }
    func event(id: FestivalEvent.ID) async throws -> FestivalEvent { try await sample.event(id: id) }
    func venueZones() async throws -> [VenueZone] { try await sample.venueZones() }
    func statistics() async throws -> VisitorStatistics { try await sample.statistics() }
    func saveFavourites(_ artistIDs: [Artist.ID], eventID: FestivalEvent.ID) async throws {
        throw URLError(.notConnectedToInternet)
    }
}
