import Foundation
import Testing
@testable import FestFlow

/// Festivalul ales, favoriții ținuți pe festival și cumpărarea biletului, văzute prin `AppModel`.
@MainActor
struct FestivalChoiceTests {
    private static let beach = "beach-please-2025"
    private static let neon = "nopti-de-neon-2027"
    private static let foc = "foc-de-tabara-2027"

    private let defaults: UserDefaults

    init() throws {
        defaults = try #require(UserDefaults(suiteName: "FestivalChoiceTests-\(UUID().uuidString)"))
    }

    /// Modelul cu catalogul încărcat, ca după ce vizitatorul a deschis fila „Festivaluri”.
    private func model(_ service: RecordingService = RecordingService()) async -> AppModel {
        let model = AppModel(service: service, defaults: defaults)
        await model.loadCatalog()
        return model
    }

    /// Aceeași memorie a telefonului, după o repornire a aplicației.
    private func restarted() -> AppModel { AppModel(service: RecordingService(), defaults: defaults) }

    private func festival(_ id: FestivalEvent.ID, in model: AppModel) throws -> Festival {
        try #require(model.catalog.value?.first { $0.id == id })
    }

    /// Alege festivalul și îi încarcă programul, cum face fila „Program” când se schimbă alegerea.
    private func choose(_ id: FestivalEvent.ID, in model: AppModel) async throws -> FestivalEvent {
        model.chooseFestival(try festival(id, in: model))
        await model.loadEvent()
        let event = try #require(model.event.value)
        try #require(event.id == id)
        return event
    }

    // MARK: Fără bilet

    @Test func choosingAFestivalWithoutATicketShowsItsLineUp() async throws {
        let model = await model()
        #expect(model.chosenEventID == nil)
        #expect(model.chosenFestival == nil)

        let event = try await choose(Self.neon, in: model)
        #expect(model.ticket == nil)
        #expect(model.chosenFestival?.name == "Nopți de Neon 2027")
        #expect(event.nights.count == 3)

        let artist = try #require(event.artists.first)
        model.toggleFavourite(artist)
        #expect(model.isFavourite(artist))
        #expect(model.favouriteArtists == [artist])

        let restarted = restarted()
        #expect(restarted.chosenEventID == Self.neon)
        #expect(restarted.favouriteIDs == [artist.id])
    }

    @Test func favouritesAreKeptPerFestival() async throws {
        let model = await model()
        let neon = try await choose(Self.neon, in: model)
        model.toggleFavourite(neon.artists[0])

        model.chooseFestival(try festival(Self.foc, in: model))
        // Până vine programul celuilalt festival, nu se văd favoriții primului.
        #expect(model.favouriteIDs.isEmpty)
        #expect(model.favouriteArtists.isEmpty)

        let foc = try await choose(Self.foc, in: model)
        model.toggleFavourite(foc.artists[1])
        #expect(model.favouriteArtists == [foc.artists[1]])

        _ = try await choose(Self.neon, in: model)
        #expect(model.favouriteArtists == [neon.artists[0]])
    }

    @Test func nothingIsSentWithoutATicket() async throws {
        let service = RecordingService(isSampleData: false)
        let model = await model(service)
        let event = try await choose(Self.neon, in: model)
        for artist in event.artists.prefix(3) { model.toggleFavourite(artist) }
        model.moveFavourites(from: [2], to: 0)
        model.toggleFavourite(event.artists[1])
        model.retrySavingFavourites()
        await model.waitForPendingSave()

        #expect(service.saves.isEmpty)
        #expect(service.registeredCodes.isEmpty)
        #expect(!model.favouritesSaveFailed)
        #expect(model.favouriteIDs == [event.artists[2].id, event.artists[0].id])
    }

    /// Vizitatorul trece repede de la un festival la altul: programul care vine târziu nu îl acoperă pe cel ales după.
    @Test func aLateLineUpDoesNotReplaceTheNewChoice() async throws {
        let service = RecordingService()
        service.eventDelays[Self.neon] = .milliseconds(300)
        let model = await model(service)
        model.chooseFestival(try festival(Self.neon, in: model))
        async let slow: Void = model.loadEvent()
        while !service.eventRequests.contains(Self.neon) { await Task.yield() }

        model.chooseFestival(try festival(Self.foc, in: model))
        await model.loadEvent()
        await slow
        #expect(model.chosenEventID == Self.foc)
        #expect(model.event.value?.id == Self.foc)
    }

    /// Pagina unui festival din catalog își cere programul fără să schimbe ce arată fila „Program”.
    @Test func browsingAnotherLineUpChangesNothing() async throws {
        let model = await model()
        _ = try await choose(Self.neon, in: model)
        let foc = try await model.lineUp(of: try festival(Self.foc, in: model))
        #expect(foc.id == Self.foc)
        #expect(model.chosenEventID == Self.neon)
        #expect(model.event.value?.id == Self.neon)
    }

    @Test func aChosenFestivalThatNoLongerExistsIsForgotten() async {
        defaults.set("festival-anulat", forKey: "selectedFestivalID")
        let model = AppModel(service: RecordingService(), defaults: defaults)
        #expect(model.chosenEventID == "festival-anulat")

        await model.loadEvent()
        #expect(model.chosenEventID == nil)
        if case .failed(let message) = model.event { Issue.record("Festivalul dispărut a devenit eroare: \(message)") }
        #expect(restarted().chosenEventID == nil)
    }

    // MARK: Cumpărarea

    /// Online, cumpărarea leagă deja biletul de telefon; offline, totul rămâne pe telefon. În ambele cazuri
    /// lista pleacă o singură dată, în ordinea aleasă, sub festivalul biletului.
    @Test(arguments: [true, false])
    func favouritesPickedBeforeBuyingAreSentOnceForThatFestival(isSampleData: Bool) async throws {
        let service = RecordingService(isSampleData: isSampleData)
        let model = await model(service)
        // Și la alt festival, ca să se vadă că nu pleacă odată cu biletul acesta.
        let foc = try await choose(Self.foc, in: model)
        model.toggleFavourite(foc.artists[0])
        let neon = try await choose(Self.neon, in: model)
        let chosen = [neon.artists[2], neon.artists[0], neon.artists[1]]
        for artist in chosen { model.toggleFavourite(artist) }

        let festival = try festival(Self.neon, in: model)
        try await model.purchaseTicket(try #require(festival.offers.first), for: festival)
        await model.waitForPendingSave()
        #expect(service.saves == [.init(artistIDs: chosen.map(\.id), eventID: Self.neon)])
        #expect(model.favouriteArtists == chosen)
        #expect(!model.favouritesSaveFailed)

        // Fila „Program” reîncarcă programul la fiecare deschidere; biletul e confirmat, deci nu mai pleacă nimic.
        await model.loadEvent()
        await model.waitForPendingSave()
        #expect(service.saves.count == 1)
        #expect(service.registeredCodes.isEmpty)
    }

    @Test func purchaseStoresTheTicketWithTheOfferName() async throws {
        let model = await model()
        let festival = try festival(Self.foc, in: model)
        let offer = try #require(festival.offers.last)
        try await model.purchaseTicket(offer, for: festival)

        let ticket = try #require(model.ticket)
        #expect(ticket.eventID == Self.foc)
        #expect(ticket.eventName == festival.name)
        #expect(ticket.offerName == offer.name)
        #expect(model.chosenEventID == Self.foc)
        #expect(model.event.value?.id == Self.foc)

        let restarted = restarted()
        #expect(restarted.ticket == ticket)
        #expect(restarted.ticket?.offerName == offer.name)
        #expect(restarted.chosenEventID == Self.foc)
    }

    @Test func buyingForTheTicketsFestivalKeepsItsFavourites() async throws {
        let service = RecordingService()
        let model = await model(service)
        try await model.registerTicket(code: SampleFestivalService.ticketCode)
        let artist = try #require(model.event.value?.artists.first)
        model.toggleFavourite(artist)

        let beach = try festival(Self.beach, in: model)
        let vip = try #require(beach.offers.first { $0.id == "vip" })
        try await model.purchaseTicket(vip, for: beach)
        await model.waitForPendingSave()
        #expect(model.ticket?.offerName == vip.name)
        #expect(model.favouriteArtists == [artist])
        #expect(service.saves.last == .init(artistIDs: [artist.id], eventID: Self.beach))
    }

    @Test func buyingForAnotherFestivalReplacesTheTicket() async throws {
        let service = RecordingService()
        let model = await model(service)
        try await model.registerTicket(code: SampleFestivalService.ticketCode)
        model.toggleFavourite(try #require(model.event.value?.artists.first))
        await model.waitForPendingSave()

        let neon = try festival(Self.neon, in: model)
        try await model.purchaseTicket(neon.offers[0], for: neon)
        await model.waitForPendingSave()
        #expect(model.ticket?.eventID == Self.neon)
        #expect(model.ticket?.code == "FF-NEON-2027")
        #expect(model.chosenEventID == Self.neon)
        #expect(model.event.value?.id == Self.neon)
        #expect(model.favouriteIDs.isEmpty)
        // Favoriții plajei nu pleacă sub alt festival.
        #expect(service.saves.last == .init(artistIDs: [], eventID: Self.neon))
        #expect(!model.canChoose(try festival(Self.beach, in: model)))
        #expect(restarted().ticket?.eventID == Self.neon)
    }

    @Test func failedPurchaseLeavesTheTicketAlone() async throws {
        let model = await model()
        try await model.registerTicket(code: SampleFestivalService.ticketCode)
        let before = try #require(model.ticket)
        let artist = try #require(model.event.value?.artists.first)
        model.toggleFavourite(artist)

        let neon = try festival(Self.neon, in: model)
        let missing = TicketOffer(id: "epuizat", name: "Bilet epuizat", detail: "", priceLei: 1)
        await #expect(throws: FestivalServiceError.soldOut) { try await model.purchaseTicket(missing, for: neon) }
        #expect(model.ticket == before)
        #expect(model.chosenEventID == Self.beach)
        #expect(model.event.value?.id == Self.beach)
        #expect(model.favouriteIDs == [artist.id])
        #expect(restarted().ticket == before)
    }

    // MARK: Cu bilet

    @Test func aTicketKeepsTheLineUpOnItsFestival() async throws {
        let model = await model()
        try await model.registerTicket(code: SampleFestivalService.ticketCode)
        let neon = try festival(Self.neon, in: model)
        #expect(model.canChoose(try festival(Self.beach, in: model)))
        #expect(!model.canChoose(neon))
        #expect(!model.canChoose(try festival(Self.foc, in: model)))

        model.chooseFestival(neon)
        #expect(model.chosenEventID == Self.beach)
        #expect(model.selectedFestivalID == Self.beach)
        // Programul încărcat rămâne pe ecran, fără să treacă din nou prin „se încarcă”.
        #expect(model.event.value?.id == Self.beach)
        #expect(restarted().selectedFestivalID == Self.beach)
    }

    @Test func removingTheTicketKeepsTheFestivalAndClearsOnlyItsFavourites() async throws {
        let model = await model()
        let neon = try await choose(Self.neon, in: model)
        model.toggleFavourite(neon.artists[0])
        try await model.registerTicket(code: SampleFestivalService.ticketCode)
        model.toggleFavourite(try #require(model.event.value?.artists.first))

        model.removeTicket()
        #expect(model.ticket == nil)
        #expect(model.chosenEventID == Self.beach)
        #expect(model.event.value?.id == Self.beach)
        #expect(model.favouriteIDs.isEmpty)
        #expect(model.canChoose(try festival(Self.neon, in: model)))

        let restarted = restarted()
        await restarted.loadCatalog()
        #expect(restarted.ticket == nil)
        #expect(restarted.chosenEventID == Self.beach)
        #expect(restarted.favouriteIDs.isEmpty)
        _ = try await choose(Self.neon, in: restarted)
        #expect(restarted.favouriteIDs == [neon.artists[0].id])
    }

    // MARK: Versiunile de dinainte

    @Test func legacyFavouritesMoveToTheTicketsFestival() throws {
        let ticket = Ticket(code: SampleFestivalService.ticketCode, eventID: Self.beach, eventName: "Beach, Please! 2025")
        defaults.set(try JSONEncoder().encode(ticket), forKey: "ticket")
        defaults.set(["nav", "asap-rocky"], forKey: "favouriteArtistIDs")

        let model = AppModel(service: RecordingService(), defaults: defaults)
        #expect(model.chosenEventID == Self.beach)
        #expect(model.favouriteIDs == ["nav", "asap-rocky"])
        #expect(defaults.object(forKey: "favouriteArtistIDs") == nil)
        // A doua pornire nu mai are ce muta și păstrează lista.
        #expect(restarted().favouriteIDs == ["nav", "asap-rocky"])
    }

    /// Telefonul vine dintr-o versiune fără catalog: are biletul, dar nu și festivalul ales. După ce biletul e eliminat,
    /// festivalul rămâne ales, ca la orice alt bilet, și după o repornire.
    @Test func festivalOfAnUpgradedTicketStaysChosenAfterRemovingIt() async throws {
        let ticket = Ticket(code: SampleFestivalService.ticketCode, eventID: Self.beach, eventName: "Beach, Please! 2025")
        defaults.set(try JSONEncoder().encode(ticket), forKey: "ticket")

        let model = AppModel(service: RecordingService(), defaults: defaults)
        await model.loadEvent()
        model.removeTicket()
        #expect(model.chosenEventID == Self.beach)
        #expect(restarted().chosenEventID == Self.beach)
    }

    /// Versiunile vechi țineau favoriți doar cu bilet; o listă rămasă fără el nu are festival și nu mai e citită.
    @Test func legacyFavouritesWithoutATicketAreDropped() {
        defaults.set(["nav"], forKey: "favouriteArtistIDs")
        let model = AppModel(service: RecordingService(), defaults: defaults)
        #expect(model.chosenEventID == nil)
        #expect(model.favouriteIDs.isEmpty)
        #expect(defaults.object(forKey: "favouriteArtistIDs") == nil)
    }
}

/// Serviciul demo, care ține minte ce i se trimite. Programul unui festival poate întârzia la cerere.
private final class RecordingService: FestivalService {
    struct Save: Equatable {
        let artistIDs: [Artist.ID]
        let eventID: FestivalEvent.ID
    }

    let isSampleData: Bool
    private let sample = SampleFestivalService()
    private(set) var saves: [Save] = []
    private(set) var registeredCodes: [String] = []
    private(set) var eventRequests: [FestivalEvent.ID] = []
    var eventDelays: [FestivalEvent.ID: Duration] = [:]

    /// Cu `isSampleData` fals, modelul se poartă ca legat la server: confirmă biletul înainte de favoriți.
    init(isSampleData: Bool = true) {
        self.isSampleData = isSampleData
    }

    func festivals() async throws -> [Festival] { try await sample.festivals() }

    func registerTicket(code: String) async throws -> Ticket {
        registeredCodes.append(code)
        return try await sample.registerTicket(code: code)
    }

    func purchaseTicket(offerID: TicketOffer.ID, eventID: FestivalEvent.ID) async throws -> Ticket {
        try await sample.purchaseTicket(offerID: offerID, eventID: eventID)
    }

    func event(id: FestivalEvent.ID) async throws -> FestivalEvent {
        eventRequests.append(id)
        if let delay = eventDelays[id] { try await Task.sleep(for: delay) }
        return try await sample.event(id: id)
    }

    func currentEvent() async throws -> FestivalEvent { try await sample.currentEvent() }
    func venueLayout() async throws -> VenueLayout { try await sample.venueLayout() }
    func statistics() async throws -> VisitorStatistics { try await sample.statistics() }

    func saveFavourites(_ artistIDs: [Artist.ID], eventID: FestivalEvent.ID) async throws {
        saves.append(Save(artistIDs: artistIDs, eventID: eventID))
    }
}
