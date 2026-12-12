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
        try await model.registerTicket(code: " \(SampleFestivalService.ticketCode.lowercased())\n")
        return model
    }

    @Test func ticketLoadsTheLineUpAndSurvivesRestart() async throws {
        let model = try await modelWithTicket()
        #expect(model.event.value?.nights.count == 4)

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

    @Test func ticketFromAnOldEventIsRenewed() async throws {
        let old = Ticket(code: SampleFestivalService.ticketCode, eventID: "demo-festival", eventName: "Festival demo")
        defaults.set(try JSONEncoder().encode(old), forKey: "ticket")
        let model = AppModel(service: SampleFestivalService(), defaults: defaults)
        await model.loadEvent()
        #expect(model.ticket?.eventID == "beach-please-2025")
        #expect(model.event.value?.nights.count == 4)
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

    @Test func cancelledLoadIsNotAFailure() async {
        let model = AppModel(service: StubService(venueError: CancellationError()), defaults: defaults)
        await model.loadVenue()
        if case .failed(let message) = model.venue { Issue.record("Anularea a devenit eroare: \(message)") }
    }

    @Test func failedLoadIsShown() async {
        let model = AppModel(service: StubService(venueError: URLError(.timedOut)), defaults: defaults)
        await model.loadVenue()
        guard case .failed = model.venue else {
            Issue.record("Eroarea nu s-a văzut")
            return
        }
    }

    @Test func failedSaveKeepsTheOrderOnThePhone() async throws {
        let model = try await modelWithTicket(StubService(saveError: URLError(.notConnectedToInternet)))
        let artist = try #require(model.event.value?.artists.first)
        model.toggleFavourite(artist)
        await model.waitForPendingSave()
        #expect(model.favouritesSaveFailed)
        #expect(model.favouriteArtists == [artist])
    }
}

/// Merge ca serviciul demo, cu erori la cerere.
private struct StubService: FestivalService {
    private let sample = SampleFestivalService()
    var venueError: (any Error)?
    var saveError: (any Error)?

    init(venueError: (any Error)? = nil, saveError: (any Error)? = nil) {
        self.venueError = venueError
        self.saveError = saveError
    }

    var isSampleData: Bool { true }
    func festivals() async throws -> [Festival] { try await sample.festivals() }
    func registerTicket(code: String) async throws -> Ticket { try await sample.registerTicket(code: code) }
    func purchaseTicket(offerID: TicketOffer.ID, eventID: FestivalEvent.ID) async throws -> Ticket {
        try await sample.purchaseTicket(offerID: offerID, eventID: eventID)
    }
    func event(id: FestivalEvent.ID) async throws -> FestivalEvent { try await sample.event(id: id) }
    func statistics() async throws -> VisitorStatistics { try await sample.statistics() }
    func currentEvent() async throws -> FestivalEvent { try await sample.currentEvent() }
    func venueLayout() async throws -> VenueLayout {
        if let venueError { throw venueError }
        return try await sample.venueLayout()
    }
    func saveFavourites(_ artistIDs: [Artist.ID], eventID: FestivalEvent.ID) async throws {
        if let saveError { throw saveError }
    }
}
