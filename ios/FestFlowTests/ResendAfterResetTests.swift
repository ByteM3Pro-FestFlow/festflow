import APIClient
import Foundation
import LocationCore
import SyncQueue
import Testing
@testable import FestFlow

/// După golirea serii (`POST /v1/simulation/reset`) serverul uită telefonul, biletul și favoriții. La primul
/// `unknown_device`, aplicația le trimite din nou, fără repornire, o singură dată pe golire (#76).
@MainActor
struct ResendAfterResetTests {
    private let defaults: UserDefaults

    init() throws {
        defaults = try #require(UserDefaults(suiteName: "ResendAfterResetTests-\(UUID().uuidString)"))
    }

    /// Telefonul legat la server, cu biletul înregistrat și un favorit trimis, ca înainte de golirea serii.
    /// Ce a plecat până aici nu se mai numără.
    private func connectedModel(
        _ service: RecordingService
    ) async throws -> (model: AppModel, ticket: Ticket, favourite: Artist.ID) {
        let model = AppModel(service: service, defaults: defaults)
        try await model.registerTicket(code: SampleFestivalService.ticketCode)
        let artist = try #require(model.event.value?.artists.first)
        model.toggleFavourite(artist)
        await model.waitForPendingSave()
        service.clearRecords()
        return (model, try #require(model.ticket), artist.id)
    }

    /// Așteaptă până se îndeplinește condiția, cel mult câteva secunde.
    private func waitUntil(_ what: String, _ condition: () -> Bool) async {
        for _ in 0..<300 {
            if condition() { return }
            try? await Task.sleep(for: .milliseconds(10))
        }
        Issue.record("Nu s-a întâmplat: \(what)")
    }

    // MARK: 1. O singură dată pe golire, în ordine

    @Test func aBurstOfUnknownDeviceSendsTheTicketThenTheFavouritesOnce() async throws {
        let service = RecordingService(isSampleData: false)
        let (model, ticket, favourite) = try await connectedModel(service)
        service.ticketDelay = .milliseconds(600)

        // Mai multe evenimente refuzate în același lot.
        model.serverForgotDevice()
        model.serverForgotDevice()
        model.serverForgotDevice()
        await waitUntil("biletul pleacă din nou") { !service.registeredCodes.isEmpty }
        // Alte loturi refuzate cât biletul e încă pe drum.
        model.serverForgotDevice()
        model.serverForgotDevice()
        await model.waitForPendingSave()

        #expect(service.calls == [
            .ticket(ticket.code),
            .favourites(.init(artistIDs: [favourite], eventID: ticket.eventID)),
        ])
        #expect(model.ticketProblem == nil)
        #expect(!model.favouritesSaveFailed)
    }

    // MARK: 2. O nouă golire, o nouă trimitere

    @Test func aSecondResetSendsEverythingAgain() async throws {
        let service = RecordingService(isSampleData: false)
        let (model, ticket, favourite) = try await connectedModel(service)

        model.serverForgotDevice()
        await model.waitForPendingSave()
        model.serverForgotDevice()
        await model.waitForPendingSave()

        let favourites = RecordingService.Call.favourites(.init(artistIDs: [favourite], eventID: ticket.eventID))
        #expect(service.calls == [.ticket(ticket.code), favourites, .ticket(ticket.code), favourites])
    }

    // MARK: 3. Biletul e pe alt telefon

    @Test func aTicketOnAnotherPhoneIsShownAndNotRetried() async throws {
        let service = RecordingService(isSampleData: false)
        let (model, ticket, favourite) = try await connectedModel(service)
        service.ticketError = FestivalServiceError.ticketInUse
        service.ticketDelay = .milliseconds(600)
        service.favouritesDelay = .milliseconds(600)

        model.serverForgotDevice()
        await waitUntil("biletul pleacă din nou") { !service.registeredCodes.isEmpty }
        // Alte loturi refuzate cât biletul e încă pe drum.
        model.serverForgotDevice()
        model.serverForgotDevice()
        await waitUntil("serverul refuză biletul") { model.ticketProblem != nil }
        // Și după refuz, cât retrimiterea se încheie: tot aceeași golire.
        model.serverForgotDevice()
        model.serverForgotDevice()
        await model.waitForPendingSave()
        // Nimic nu mai pleacă singur după refuz.
        try await Task.sleep(for: .seconds(1))
        await model.waitForPendingSave()

        #expect(model.ticketProblem == FestivalServiceError.ticketInUse.localizedDescription)
        #expect(service.registeredCodes == [ticket.code])
        // Un refuz e un răspuns: favoriții pleacă oricum, ca la pornire.
        #expect(service.saves == [.init(artistIDs: [favourite], eventID: ticket.eventID)])
        #expect(model.ticket == ticket)
    }

    // MARK: Un ecran sau un favorit schimbat în timpul retrimiterii

    /// Un ecran care se deschide reîncarcă programul și vede biletul neconfirmat: nu trimite biletul a doua oară.
    @Test(arguments: [false, true])
    func openingAScreenDuringTheResendSendsTheTicketOnce(ticketIsRefused: Bool) async throws {
        let service = RecordingService(isSampleData: false)
        let (model, ticket, favourite) = try await connectedModel(service)
        service.ticketDelay = .milliseconds(600)
        if ticketIsRefused { service.ticketError = FestivalServiceError.ticketInUse }

        model.serverForgotDevice()
        await waitUntil("biletul pleacă din nou") { !service.registeredCodes.isEmpty }
        await model.loadEvent()
        await model.waitForPendingSave()

        #expect(service.calls == [
            .ticket(ticket.code),
            .favourites(.init(artistIDs: [favourite], eventID: ticket.eventID)),
        ])
        #expect((model.ticketProblem != nil) == ticketIsRefused)
    }

    /// Un favorit schimbat cât biletul e pe drum ajunge la server, după bilet, fără ca biletul să plece din nou.
    @Test(arguments: [false, true])
    func aFavouriteChangedDuringTheResendIsSavedAfterTheTicket(ticketIsRefused: Bool) async throws {
        let service = RecordingService(isSampleData: false)
        let (model, ticket, favourite) = try await connectedModel(service)
        let another = try #require(model.event.value?.artists.first { $0.id != favourite })
        service.ticketDelay = .milliseconds(600)
        if ticketIsRefused { service.ticketError = FestivalServiceError.ticketInUse }

        model.serverForgotDevice()
        await waitUntil("biletul pleacă din nou") { !service.registeredCodes.isEmpty }
        model.toggleFavourite(another)
        await model.waitForPendingSave()

        #expect(service.calls == [
            .ticket(ticket.code),
            .favourites(.init(artistIDs: [favourite, another.id], eventID: ticket.eventID)),
        ])
        #expect(model.favouriteIDs == [favourite, another.id])
        #expect(!model.favouritesSaveFailed)
        #expect((model.ticketProblem != nil) == ticketIsRefused)
    }

    /// O confirmare pornită înainte de golire (la pornire, cu biletul încă neconfirmat) poate să fi ajuns la server
    /// înainte de golire. Retrimiterea nu se agață de ea: pleacă un bilet nou, apoi favoriții.
    @Test func aConfirmationFromBeforeTheResetIsNotJoinedByTheResend() async throws {
        let (_, ticket, favourite) = try await connectedModel(RecordingService(isSampleData: false))
        // Aplicația repornită, cu biletul salvat pe telefon și neconfirmat încă.
        let service = RecordingService(isSampleData: false)
        let model = AppModel(service: service, defaults: defaults)
        service.ticketDelay = .milliseconds(800)

        await model.loadEvent()
        await waitUntil("biletul pleacă la pornire") { !service.registeredCodes.isEmpty }
        model.serverForgotDevice()
        await model.waitForPendingSave()

        let favourites = RecordingService.Call.favourites(.init(artistIDs: [favourite], eventID: ticket.eventID))
        #expect(service.calls == [.ticket(ticket.code), .ticket(ticket.code), favourites])
        #expect(model.ticketProblem == nil)
        #expect(!model.favouritesSaveFailed)

        // Biletul e confirmat: un ecran deschis nu îl mai trimite.
        service.ticketDelay = nil
        await model.loadEvent()
        await model.waitForPendingSave()
        #expect(service.calls.count == 3)
        // Retrimiterea s-a încheiat: o nouă golire trimite din nou.
        model.serverForgotDevice()
        await model.waitForPendingSave()
        #expect(service.calls.suffix(2) == [.ticket(ticket.code), favourites])
    }

    // MARK: 4. O eroare de rețea se reîncearcă și nu șterge nimic

    @Test(arguments: [true, false])
    func aNetworkErrorIsRetriedLaterAndLosesNothing(retryOnAnotherUnknownDevice: Bool) async throws {
        let service = RecordingService(isSampleData: false)
        let (model, ticket, favourite) = try await connectedModel(service)
        service.ticketError = FestivalServiceError.offline

        model.serverForgotDevice()
        await model.waitForPendingSave()
        #expect(service.registeredCodes == [ticket.code])
        #expect(service.saves.isEmpty)
        #expect(model.favouritesSaveFailed)
        #expect(model.ticketProblem == nil)
        #expect(model.ticket == ticket)
        #expect(model.favouriteIDs == [favourite])
        let restarted = AppModel(service: RecordingService(), defaults: defaults)
        #expect(restarted.ticket == ticket)
        #expect(restarted.favouriteIDs == [favourite])

        service.ticketError = nil
        if retryOnAnotherUnknownDevice {
            model.serverForgotDevice()
        } else {
            model.retrySavingFavourites()
        }
        await model.waitForPendingSave()
        #expect(service.calls == [
            .ticket(ticket.code),
            .ticket(ticket.code),
            .favourites(.init(artistIDs: [favourite], eventID: ticket.eventID)),
        ])
        #expect(!model.favouritesSaveFailed)
    }

    // MARK: 5. Fără bilet, doar telefonul

    @Test func withoutATicketOnlyThePhoneIsRegisteredAgain() async throws {
        let service = RecordingService(isSampleData: false)
        let model = AppModel(service: service, defaults: defaults)
        // Favoriții aleși fără bilet rămân pe telefon: serverul primește preferințe doar cu bilet.
        await model.loadCatalog()
        model.chooseFestival(try #require(model.catalog.value?.first))
        await model.loadEvent()
        model.toggleFavourite(try #require(model.event.value?.artists.first))
        await model.waitForPendingSave()
        service.clearRecords()

        model.serverForgotDevice()
        model.serverForgotDevice()
        await model.waitForPendingSave()

        #expect(service.calls == [.device])
        #expect(!model.favouriteIDs.isEmpty)
    }

    // MARK: 6. Fără server, nimic nu se schimbă

    @Test func sampleDataSendsNothing() async throws {
        let service = RecordingService()
        let (model, ticket, favourite) = try await connectedModel(service)

        model.serverForgotDevice()
        await model.waitForPendingSave()

        #expect(service.calls.isEmpty)
        #expect(model.ticket == ticket)
        #expect(model.favouriteIDs == [favourite])
        #expect(model.ticketProblem == nil)
        #expect(!model.favouritesSaveFailed)
    }

    // MARK: Cap-coadă, prin clientul generat

    /// Motorul primește `unknown_device` pentru două loturi; serverul primește, după ele, telefonul, biletul și
    /// favoriții, o singură dată și în această ordine, fără câmpuri sau adrese noi.
    @Test func theServerGetsThePhoneTheTicketAndTheFavouritesBackInOrder() async throws {
        let server = FakeServer()
        let deviceID = "3f2b8f2e-6c1d-4e0a-9b57-2f8f0f6f5c10"
        defaults.set(deviceID, forKey: "deviceID")
        let api = APIFestivalService(
            client: Client(serverURL: URL(string: "https://api.test")!, transport: server), defaults: defaults
        )
        let model = AppModel(service: api, defaults: defaults)
        try await model.registerTicket(code: "FF-DEMO-0007")
        let artist = try #require(model.event.value?.artists.first)
        model.toggleFavourite(artist)
        await model.waitForPendingSave()

        let tracking = ObservedTrackingService(api) { model.serverForgotDevice() }
        let at = Date(timeIntervalSince1970: 1_797_084_000)
        let fix = LocationFix(point: GeoPoint(latitude: 43.9651, longitude: 28.6421), horizontalAccuracy: 9, timestamp: at)
        let id = UUID()
        let event = QueuedEvent(id: id, recordedAt: at, payload: try api.payload(id: id, for: .point(at: at, fix: fix)))
        await server.answer("ingestLocationEvents", with: """
            {"accepted":0,"duplicates":0,"rejected":[{"id":"\(id.uuidString.lowercased())","reason":"unknown_device"}]}
            """)
        let before = await server.requests.count

        #expect(await tracking.deliver([event]) == .unknownDevice)
        #expect(await tracking.deliver([event]) == .unknownDevice)
        await model.waitForPendingSave()

        let sent = await server.requests.dropFirst(before).filter { !$0.line.hasPrefix("GET ") }
        let device = "/v1/devices/\(deviceID)"
        // Primul lot pleacă pe înregistrarea de dinainte de golire; al doilea, după ce telefonul a fost uitat.
        #expect(sent.map(\.line) == [
            "POST /v1/location-events",
            "PUT \(device)", "POST /v1/location-events",
            "PUT \(device)", "POST \(device)/tickets",
            "PUT \(device)/events/beach-please-2025/preferences",
        ])
        let resent = Array(sent.suffix(3))
        #expect(try json(resent[0].body) == ["virtual": false])
        #expect(try json(resent[1].body) == ["code": "FF-DEMO-0007"])
        #expect(try json(resent[2].body) == ["favorite_artist_ids": [artist.id]])
        #expect(model.ticketProblem == nil)
        #expect(!model.favouritesSaveFailed)
    }

    private func json(_ body: String) throws -> NSDictionary {
        try #require(try JSONSerialization.jsonObject(with: Data(body.utf8)) as? NSDictionary)
    }
}
