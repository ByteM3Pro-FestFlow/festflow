import APIClient
import Foundation
import HTTPTypes
import LocationCore
import OpenAPIRuntime
import Testing
@testable import FestFlow

@MainActor
struct APIFestivalServiceTests {
    private let server = FakeServer()
    private let defaults: UserDefaults

    init() throws {
        defaults = try #require(UserDefaults(suiteName: "APIFestivalServiceTests-\(UUID().uuidString)"))
    }

    private var service: APIFestivalService {
        let client = Client(
            serverURL: URL(string: "https://api.test")!,
            transport: server,
            middlewares: [BearerTokenMiddleware(token: "secret")]
        )
        return APIFestivalService(client: client, defaults: defaults)
    }

    // MARK: Aglomerația

    @Test func crowdingKeepsHiddenFiguresHiddenAndGradesTheRest() async throws {
        await server.answer("getOccupancy", with: """
            {"event_id":"beach-please-2025","as_of":"2025-07-12T21:00:00Z","simulated":true,
             "inside":{"total":{"hidden":false,"people":12400,"devices":2480},"ticket":{"hidden":false,"people":9800,"devices":1960},
                       "promenade":{"hidden":false,"people":2600,"devices":520}},
             "departed_last_hour":{"hidden":false,"people":310,"devices":62},
             "zones":[
              {"zone_id":"arena","name":"Nibiru Arena","zone_type":"stage","requires_ticket":true,"capacity":30000,
               "people":{"total":{"hidden":false,"people":9100,"devices":1820},"ticket":{"hidden":false,"people":9100,"devices":1820},
                         "promenade":{"hidden":false,"people":0,"devices":0}},"load":0.3,"trend":"up"},
              {"zone_id":"berarie","name":"Berărie","zone_type":"bar","requires_ticket":false,"capacity":1000,
               "people":{"total":{"hidden":false,"people":850,"devices":170},"ticket":{"hidden":false,"people":600,"devices":120},
                         "promenade":{"hidden":false,"people":250,"devices":50}},"load":0.85,"trend":"flat"},
              {"zone_id":"loc-joaca","name":"Hype Play","zone_type":"attraction","requires_ticket":false,"capacity":1500,
               "people":{"total":{"hidden":true},"ticket":{"hidden":true},"promenade":{"hidden":true}}}
             ]}
            """)
        let crowding = try #require(try await service.crowding())
        #expect(crowding.isSimulated)
        #expect(crowding.zones["arena"] == .init(load: 0.3, people: 9100))
        #expect(crowding.level(of: "arena") == .free)
        #expect(crowding.level(of: "berarie") == .nearlyFull)
        // Sub 10 telefoane: nici oameni, nici treaptă.
        #expect(crowding.zones["loc-joaca"] == .init(load: nil, people: nil, isHidden: true))
        #expect(crowding.level(of: "loc-joaca") == nil)
        #expect(crowding.level(of: "necunoscuta") == nil)
        // Pe hartă: 0,3 / 0,85 = 0,35, deci moderat; 0,85 e peste 80 %; zona ascunsă e liberă, nu gri.
        #expect(crowding.relativeLevels == ["arena": .moderate, "berarie": .nearlyFull, "loc-joaca": .nearlyEmpty])
        #expect(await server.requests.last?.line == "GET /v1/events/beach-please-2025/occupancy")
    }

    @Test func sampleDataHasNoCrowding() async throws {
        #expect(try await SampleFestivalService().crowding() == nil)
        #expect(try await SampleFestivalService().activationQueues().isEmpty)
    }

    @Test func queuesAreReadPerActivationAndNoDataIsNotFresh() async throws {
        await server.answer("getQueues", with: """
            {"event_id":"beach-please-2025","as_of":"2025-07-12T21:42:00Z","simulated":true,"queues":[
              {"poi_id":"partener-essence","name":"Essence","category":"activation","zone_id":"perimetru","brand":"Essence",
               "waiting":4,"wait_seconds":170,"level":"free","trend":"steady","measured_at":"2025-07-12T21:41:00Z","status":"ok"},
              {"poi_id":"partener-lidl","name":"Lidl","category":"activation","zone_id":"muzeul-planetelor",
               "waiting":14,"level":"busy","trend":"rising","measured_at":"2025-07-12T21:20:00Z","status":"no_data"}
            ]}
            """)
        let queues = try await service.activationQueues()
        #expect(queues == [
            QueueReading(poiID: "partener-essence", waiting: 4, waitSeconds: 170, level: .free, trend: .steady, isFresh: true),
            QueueReading(poiID: "partener-lidl", waiting: 14, level: .busy, trend: .rising, isFresh: false),
        ])
        #expect(await server.requests.last?.line == "GET /v1/events/beach-please-2025/queues")
    }

    @Test func serverWithoutQueuesMeansNoQueueData() async throws {
        // Ruta nu există încă pe server: fără date, nu eroare.
        await server.fail("/queues", status: 404)
        #expect(try await service.activationQueues().isEmpty)
    }


    @Test func ticketRegistersThePhoneFirstAndCarriesTheToken() async throws {
        let service = service
        let ticket = try await service.registerTicket(code: "FF-DEMO-2026")
        #expect(ticket == Ticket(code: "FF-DEMO-2026", eventID: "beach-please-2025", eventName: "Beach, Please! 2025"))
        try await service.saveFavourites(["nav", "asap-rocky"], eventID: ticket.eventID)

        let device = try #require(defaults.string(forKey: "deviceID"))
        let requests = await server.requests
        #expect(requests.map(\.line) == [
            "PUT /v1/devices/\(device)",
            "POST /v1/devices/\(device)/tickets",
            "GET /v1/events/beach-please-2025",
            "PUT /v1/devices/\(device)/events/beach-please-2025/preferences",
        ])
        #expect(requests.allSatisfy { $0.authorization == "Bearer secret" })
        // Ordinea preferinței ajunge neschimbată.
        #expect(requests.last?.body.filter { !$0.isWhitespace } == #"{"favorite_artist_ids":["nav","asap-rocky"]}"#)
    }

    @Test(arguments: [
        (404, FestivalServiceError.unknownTicket), (409, .ticketInUse), (422, .unknownTicket),
        (401, .notAuthorized), (500, .serverProblem),
    ])
    func ticketErrorsAreExplained(status: Int, expected: FestivalServiceError) async {
        await server.fail("/tickets", status: status)
        await #expect(throws: expected) { try await service.registerTicket(code: "X") }
    }

    @Test func lowercaseCodeIsSentAsPrinted() async throws {
        _ = try await service.registerTicket(code: "ff-demo-0001")
        #expect(await server.requests.contains { $0.line.hasSuffix("/tickets") && $0.body.contains("FF-DEMO-0001") })
    }

    @Test func phoneRegistrationIsRetriedAfterAFailure() async throws {
        let service = service
        await server.disconnect(true)
        await #expect(throws: FestivalServiceError.offline) { try await service.registerTicket(code: "FF-DEMO-2026") }
        await server.disconnect(false)
        _ = try await service.registerTicket(code: "FF-DEMO-2026")
    }

    @Test func cancellationIsNotReportedAsOffline() async {
        await server.disconnect(true, error: URLError(.cancelled))
        await #expect(throws: CancellationError.self) { try await service.currentEvent() }
    }

    /// Biletul și favoriții salvați înainte ca telefonul să fie legat la server ajung la el la prima pornire.
    @Test func savedTicketAndFavouritesReachTheServerAfterARestart() async throws {
        try saveTicketOnThePhone(favourites: ["nav"])
        let model = AppModel(service: service, defaults: defaults)
        await model.loadEvent()
        await model.waitForPendingSave()

        let device = try #require(defaults.string(forKey: "deviceID"))
        #expect(await server.requests.map(\.line).filter { !$0.hasPrefix("GET") } == [
            "PUT /v1/devices/\(device)",
            "POST /v1/devices/\(device)/tickets",
            "PUT /v1/devices/\(device)/events/beach-please-2025/preferences",
        ])
        #expect(await server.requests.last?.body.contains("nav") == true)
        #expect(model.ticketProblem == nil)

        // O dată confirmat, biletul nu se mai trimite la fiecare ecran deschis.
        let sent = await server.requests.filter { !$0.line.hasPrefix("GET") }.count
        await model.loadEvent()
        await model.waitForPendingSave()
        #expect(await server.requests.filter { !$0.line.hasPrefix("GET") }.count == sent)
    }

    @Test func savedTicketTakenByAnotherPhoneIsExplainedAndFavouritesStillGo() async throws {
        try saveTicketOnThePhone(favourites: ["nav"])
        await server.fail("/tickets", status: 409)
        let model = AppModel(service: service, defaults: defaults)
        await model.loadEvent()
        await model.waitForPendingSave()
        #expect(model.ticketProblem == FestivalServiceError.ticketInUse.localizedDescription)
        #expect(!model.favouritesSaveFailed)
        #expect(await server.requests.last?.line.hasSuffix("/preferences") == true)
    }

    /// Baza refăcută între repetiții uită telefonul: reîncercarea trimite din nou telefonul, biletul și favoriții.
    @Test func retryAfterTheServerForgotThePhoneSendsEverything() async throws {
        let model = AppModel(service: service, defaults: defaults)
        try await model.registerTicket(code: "FF-DEMO-2026")
        await model.waitForPendingSave()
        await server.fail("/preferences", status: 404)
        model.toggleFavourite(try #require(model.event.value?.artists.first))
        await model.waitForPendingSave()
        #expect(model.favouritesSaveFailed)

        await server.recover("/preferences")
        let before = await server.requests.count
        model.retrySavingFavourites()
        await model.waitForPendingSave()
        #expect(!model.favouritesSaveFailed)
        let resent = await server.requests.dropFirst(before).map(\.line).filter { !$0.hasPrefix("GET") }
        #expect(resent.count == 3)
        #expect(resent.dropFirst().first?.hasSuffix("/tickets") == true)
    }

    private func saveTicketOnThePhone(favourites: [String]) throws {
        let ticket = Ticket(code: "FF-DEMO-2026", eventID: "beach-please-2025", eventName: "Beach, Please! 2025")
        defaults.set(try JSONEncoder().encode(ticket), forKey: "ticket")
        defaults.set(favourites, forKey: "favouriteArtistIDs")
    }

    // MARK: Catalogul și cumpărarea

    @Test func festivalsComeFromTheServerAndLookLikeTheCatalog() async throws {
        await server.publish(Self.unknownEvent)
        let festivals = try await service.festivals()
        #expect(festivals.map(\.id) == ["beach-please-2025", "festival-nou-2026"])

        let beach = try #require(festivals.first)
        let presentation = FestivalCatalog.bundled.presentation(for: beach.id)
        #expect(beach.name == "Beach, Please! 2025")
        #expect(beach.venue == "Costinești")
        #expect(beach.firstNight == Calendar.festival.date(fromDay: "2025-07-12"))
        #expect(beach.lastNight == Calendar.festival.date(fromDay: "2025-07-13"))
        #expect(beach.isSimulated)
        #expect(beach.artwork == "cover-beach-please")
        #expect(beach.tagline == presentation.tagline)
        #expect(beach.headliners == presentation.headliners)
        #expect(beach.offers.map(\.id) == ["general", "vip", "camping"])

        // Un eveniment pe care aplicația nu îl cunoaște apare oricum, cu prezentarea de rezervă.
        let other = festivals[1]
        let fallback = FestivalCatalog.bundled.fallback
        #expect(other.name == "Festival Nou 2026")
        #expect(other.venue == "Cluj-Napoca")
        #expect(other.firstNight == Calendar.festival.date(fromDay: "2026-08-14"))
        #expect(other.lastNight == Calendar.festival.date(fromDay: "2026-08-16"))
        #expect(!other.isSimulated)
        #expect(other.artwork == Illustration.defaultCover)
        #expect(other.tagline == fallback.tagline)
        #expect(other.headliners.isEmpty)
        #expect(other.offers == fallback.offers)
    }

    @Test func purchaseSkipsTakenTicketsAndKeepsTheFirstFreeOne() async throws {
        await server.takeTickets(3)
        let ticket = try await service.purchaseTicket(offerID: "vip", eventID: "beach-please-2025")

        let tried = await triedTicketCodes()
        #expect(tried.count == 4)
        #expect(Set(tried).count == tried.count)
        #expect(tried.allSatisfy { Self.isDemoTicket($0) })
        #expect(ticket == Ticket(
            code: try #require(tried.last), eventID: "beach-please-2025", eventName: "Beach, Please! 2025",
            offerName: "Abonament VIP"
        ))
    }

    @Test func purchaseGivesUpAfterTwelveTakenTickets() async throws {
        await server.takeTickets(100)
        await #expect(throws: FestivalServiceError.soldOut) {
            try await service.purchaseTicket(offerID: "general", eventID: "beach-please-2025")
        }
        let tried = await triedTicketCodes()
        #expect(tried.count == 12)
        #expect(Set(tried).count == tried.count)
        #expect(tried.allSatisfy { Self.isDemoTicket($0) })
    }

    @Test func unknownOfferIsRefusedBeforeAnyRequest() async {
        await #expect(throws: FestivalServiceError.soldOut) {
            try await service.purchaseTicket(offerID: "nu-exista", eventID: "beach-please-2025")
        }
        #expect(await server.requests.isEmpty)
    }

    private func triedTicketCodes() async -> [String] {
        await server.requests.filter { $0.line.hasSuffix("/tickets") }.compactMap { FakeServer.code(in: $0.body) }
    }

    /// `FF-DEMO-0001` … `FF-DEMO-0100`, biletele emise pe server.
    private static func isDemoTicket(_ code: String) -> Bool {
        guard code.count == 12, code.hasPrefix("FF-DEMO-"), let number = Int(code.dropFirst(8)) else { return false }
        return APIFestivalService.demoTicketNumbers.contains(number)
    }

    private static let unknownEvent = """
        {"event_id":"festival-nou-2026","name":"Festival Nou 2026","timezone":"Europe/Bucharest",
         "starts_at":"2026-08-14T15:00:00Z","ends_at":"2026-08-17T03:00:00Z","simulated":false,
         "venue":{"name":"Cluj-Napoca","location":{"lat":46.7712,"lon":23.6236}},"approach_thresholds_m":[50000,15000,3000],
         "evenings":[
          {"evening":"2026-08-14","starts_at":"2026-08-14T15:00:00Z","ends_at":"2026-08-15T03:00:00Z"},
          {"evening":"2026-08-15","starts_at":"2026-08-15T15:00:00Z","ends_at":"2026-08-16T03:00:00Z"},
          {"evening":"2026-08-16","starts_at":"2026-08-16T15:00:00Z","ends_at":"2026-08-17T03:00:00Z"}]}
        """

    // MARK: Conținutul

    @Test func lineUpIsGroupedByEveningInLocalTime() async throws {
        let event = try await service.currentEvent()
        #expect(event.isSimulated)
        #expect(event.nights.map(\.id) == ["2025-07-12", "2025-07-13"])
        let saturday = try #require(event.nights.first)
        #expect(saturday.date.longDayText == "Sâmbătă, 12 iulie")
        // 21:00Z este ora 00:00 la Costinești, deci ține tot de seara de sâmbătă.
        #expect(saturday.performances.map { "\($0.start.clockText) \($0.artist.name)" } == ["21:10 NAV", "00:00 A$AP Rocky"])
        #expect(saturday.performances.map(\.stageZoneID) == ["arena", "arena"])
        #expect(event.nights[1].performances.isEmpty)
    }

    @Test func zonesKeepLatitudeAndLongitudeApart() async throws {
        let layout = try await service.venueLayout()
        #expect(layout.perimeter != nil)
        #expect(layout.zones.map(\.id) == ["arena"])
        let arena = try #require(layout.zones.first)
        #expect(arena.requiresTicket)
        #expect(arena.kind == .stage)
        #expect(arena.zone.polygon.contains(GeoPoint(latitude: 43.9635, longitude: 28.6435)))
    }

    // MARK: Statisticile

    @Test func statisticsSkipEveningsWithoutAVisit() async throws {
        let statistics = try await service.statistics()
        #expect(statistics.days.map(\.id) == ["2025-07-12"])
        #expect(statistics.timeInVenue() == 14400)
        #expect(statistics.timePerZone() == [.init(zoneID: "arena", duration: 7800)])
        #expect(statistics.asOf.clockText == "01:00")

        let queries = await server.requests.map(\.line).filter { $0.contains("/stats") }
        #expect(queries.map { $0.suffix(18) } == ["evening=2025-07-12", "evening=2025-07-13"])
    }

    /// Vizitele și șederea din răspunsul serverului ajung întregi în model, pe ceasul evenimentului.
    @Test func statisticsCarryTheVisitsAndTheStayOfTheEvening() async throws {
        let day = try #require(try await service.statistics().days.first)
        #expect(day.visits.map(\.zoneID) == ["arena", "arena"])
        #expect(day.visits.map(\.start.clockText) == ["21:15", "00:00"])
        #expect(day.visits.map(\.end.clockText) == ["22:25", "01:00"])
        #expect(day.visits.map(\.duration) == [4200, 3600])
        let stay = try #require(day.stay)
        #expect((stay.arrival.clockText, stay.departure.clockText) == ("21:00", "01:00"))
        // Telefonul este încă înăuntru: 01:00 este ora cifrelor, nu o plecare.
        #expect(stay.isOngoing)
        // Totalurile rămân ale serverului, nu se refac din vizite.
        #expect(day.timeInVenue == 14400)
        #expect(day.zones == [.init(zoneID: "arena", duration: 7800)])
    }

    @Test func aFinishedEveningHasADeparture() async throws {
        await server.leaveVenue()
        let stay = try #require(try await service.statistics().days.first?.stay)
        #expect(!stay.isOngoing)
        #expect(stay.departure.clockText == "00:40")
    }

    /// Un server de dinaintea vizitelor în contract: răspunsul lui se citește, cu povestea scurtă.
    @Test func anOlderServerGivesTotalsOnly() async throws {
        await server.serveTotalsOnly()
        let day = try #require(try await service.statistics().days.first)
        #expect(day.visits.isEmpty)
        #expect(day.stay == nil)
        #expect(day.timeInVenue == 14400)
        let model = AppModel(service: service, defaults: defaults)
        await model.loadVenue()
        let recap = try #require(model.recap)
        #expect(!recap.knowsVisits)
        #expect(RecapPage.pages(for: recap) == [.opening, .time, .zones, .profile, .summary])
    }

    @Test func mapLoadsWhenStatisticsFail() async {
        await server.fail("evening=2025-07-12", status: 500)
        let model = AppModel(service: service, defaults: defaults)
        await model.loadVenue()
        #expect(model.venue.value?.zones.map(\.id) == ["arena"])
        #expect(model.recap == nil)
        guard case .failed = model.statistics else {
            Issue.record("Eroarea statisticilor nu s-a văzut")
            return
        }
    }

    @Test func wholeAppStateLoadsFromTheServer() async throws {
        let model = AppModel(service: service, defaults: defaults)
        try await model.registerTicket(code: "FF-DEMO-2026")
        await model.loadVenue()
        let nav = try #require(model.event.value?.artists.first)
        model.toggleFavourite(nav)
        await model.waitForPendingSave()
        #expect(!model.favouritesSaveFailed)
        #expect(model.isSampleData)
        #expect(!model.isOffline)
        #expect(model.recap != nil)
    }

    // MARK: Povestea din răspunsul serverului

    /// Cap-coadă: din ce răspunde serverul despre acest telefon ies toate cadrele poveștii.
    @Test func theStoryFromAServerAnswerHasEveryPage() async throws {
        let model = AppModel(service: service, defaults: defaults)
        try await model.registerTicket(code: "FF-DEMO-2026")
        await model.loadVenue()
        for artist in try #require(model.event.value?.artists) { model.toggleFavourite(artist) }
        await model.waitForPendingSave()

        let recap = try #require(model.recap)
        #expect(recap.knowsVisits)
        #expect(RecapPage.pages(for: recap) == [
            .opening, .time, .topArtist, .ranking, .favourites, .zones, .night, .profile, .summary,
        ])
        // NAV: la scenă 21:15–22:25, concert 21:10–22:25. A$AP Rocky: la scenă de la 00:00, concert 00:00–01:30,
        // iar cifrele sunt de la 01:00.
        #expect(recap.artists.map(\.artist.id) == ["nav", "asap-rocky"])
        #expect(recap.artists.map(\.duration) == [4200, 3600])
        // A$AP Rocky încă nu a terminat de cântat la 01:00, deci nu se judecă încă drept favorit prins sau ratat.
        #expect(recap.favourites.map(\.id) == ["nav"])
        #expect(recap.favouritesSeen.map(\.id) == ["nav"])
        #expect(recap.zones.map(\.zone.id) == ["arena"])
        #expect(recap.timeInVenue == 14400)
        #expect(recap.promenadeTime == 6600)
        #expect(recap.stagePercent == 54)
        // 00:00–01:00 din patru ore.
        #expect(recap.timeAfterMidnight == 3600)
        #expect(recap.afterMidnightPercent == 25)
        #expect(recap.profile == .balanced)
        // Vizitatorul este încă înăuntru, deci povestea nu spune că a plecat, ci de când este aici.
        #expect(recap.latestDeparture == nil)
        #expect(recap.ongoingStay?.arrival.clockText == "21:00")
    }

    @Test func theStoryTellsTheDepartureOnceTheVisitorHasLeft() async throws {
        await server.leaveVenue()
        let model = AppModel(service: service, defaults: defaults)
        await model.loadVenue()
        let recap = try #require(model.recap)
        #expect(recap.latestDeparture?.departure.clockText == "00:40")
        #expect(recap.ongoingStay == nil)
        #expect(recap.artists.map(\.artist.id) == ["nav", "asap-rocky"])
        // A$AP Rocky: 00:00–00:30 la scenă.
        #expect(recap.artists.map(\.duration) == [4200, 1800])
        #expect(RecapPage.pages(for: recap).contains(.night))
    }
}

/// Server fals: răspunde după cale, cu exemple care respectă contractul.
actor FakeServer: ClientTransport {
    struct Request {
        let line: String
        let authorization: String?
        let body: String
    }

    private(set) var requests: [Request] = []
    private var failures: [String: Int] = [:]
    private var connectionError: URLError?
    /// Câte bilete cerute de acum înainte sunt deja pe alte telefoane.
    private var takenTickets = 0
    /// Evenimente puse după cel demo în `GET /v1/events`.
    private var extraEvents: [String] = []
    private var answers: [String: String] = [:]
    private var statsShape = StatsShape.inVenue

    /// Ce răspunde `getVisitorStats` pentru seara de 12 iulie.
    enum StatsShape {
        /// Seara în curs, cu telefonul încă înăuntru.
        case inVenue
        /// Aceeași seară, după ce vizitatorul a plecat la 00:40.
        case departed
        /// Un server de dinaintea vizitelor în contract.
        case totalsOnly
    }

    func leaveVenue() { statsShape = .departed }
    func serveTotalsOnly() { statsShape = .totalsOnly }

    func fail(_ pathSuffix: String, status: Int) { failures[pathSuffix] = status }
    func answer(_ operation: String, with json: String) { answers[operation] = json }
    func recover(_ pathSuffix: String) { failures[pathSuffix] = nil }
    func disconnect(_ isDown: Bool, error: URLError = URLError(.notConnectedToInternet)) { connectionError = isDown ? error : nil }
    func takeTickets(_ count: Int) { takenTickets = count }
    func publish(_ event: String) { extraEvents.append(event) }

    func send(
        _ request: HTTPRequest, body: HTTPBody?, baseURL: URL, operationID: String
    ) async throws -> (HTTPResponse, HTTPBody?) {
        if let connectionError { throw connectionError }
        let path = request.path ?? ""
        let sent = if let body { try await String(collecting: body, upTo: 100_000) } else { "" }
        requests.append(Request(
            line: "\(request.method.rawValue) \(path)", authorization: request.headerFields[.authorization], body: sent
        ))
        if let failure = failures.first(where: { path.hasSuffix($0.key) }) {
            return reply(#"{"code":"error","message":"Eroare de test"}"#, status: failure.value)
        }
        if operationID == "registerTicket", takenTickets > 0 {
            takenTickets -= 1
            return reply(#"{"code":"ticket_taken","message":"Biletul este pe alt telefon"}"#, status: 409)
        }
        return reply(
            answers[operationID]
                ?? Self.answer(to: operationID, path: path, sent: sent, extraEvents: extraEvents, statsShape: statsShape)
        )
    }

    /// Codul din corpul unei cereri `POST …/tickets`.
    static func code(in body: String) -> String? {
        (try? JSONSerialization.jsonObject(with: Data(body.utf8)) as? [String: Any])?["code"] as? String
    }

    private func reply(_ json: String, status: Int = 200) -> (HTTPResponse, HTTPBody?) {
        (HTTPResponse(status: .init(code: status), headerFields: [.contentType: "application/json"]), HTTPBody(json))
    }

    private static let event = """
        {"event_id":"beach-please-2025","name":"Beach, Please! 2025","timezone":"Europe/Bucharest",
         "starts_at":"2025-07-12T15:00:00Z","ends_at":"2025-07-14T03:00:00Z","simulated":true,
         "venue":{"name":"Costinești","location":{"lat":43.9643,"lon":28.6436}},"approach_thresholds_m":[50000,15000,3000],
         "evenings":[
          {"evening":"2025-07-12","starts_at":"2025-07-12T15:00:00Z","ends_at":"2025-07-13T03:00:00Z"},
          {"evening":"2025-07-13","starts_at":"2025-07-13T15:00:00Z","ends_at":"2025-07-14T03:00:00Z"}]}
        """

    private static func answer(
        to operation: String, path: String, sent: String, extraEvents: [String], statsShape: StatsShape
    ) -> String {
        let device = "3f2b8f2e-6c1d-4e0a-9b57-2f8f0f6f5c10"
        return switch operation {
        case "registerDevice":
            #"{"device_id":"\#(device)","virtual":false,"puppet":false,"created_at":"2026-12-12T10:00:00Z"}"#
        case "registerTicket":
            // Ca serverul real, răspunde cu biletul cerut; toate biletele demo sunt ale aceluiași eveniment.
            #"{"code":"\#(code(in: sent) ?? "FF-DEMO-2026")","event_id":"beach-please-2025","device_id":"\#(device)","status":"registered","registered_at":"2026-12-12T10:00:00Z"}"#
        case "setPreferences":
            #"{"device_id":"\#(device)","event_id":"beach-please-2025","favorite_artist_ids":[]}"#
        case "listEvents": #"{"events":[\#(([event] + extraEvents).joined(separator: ","))]}"#
        case "getEvent": event
        case "getLineup": """
            {"event_id":"beach-please-2025","performances":[
             {"performance_id":"2025-07-12-asap-rocky","artist":{"artist_id":"asap-rocky","name":"A$AP Rocky"},
              "stage_zone_id":"arena","stage_name":"Main Stage","evening":"2025-07-12",
              "starts_at":"2025-07-12T21:00:00Z","ends_at":"2025-07-12T22:30:00Z"},
             {"performance_id":"2025-07-12-nav","artist":{"artist_id":"nav","name":"NAV"},
              "stage_zone_id":"arena","evening":"2025-07-12",
              "starts_at":"2025-07-12T18:10:00Z","ends_at":"2025-07-12T19:25:00Z"}]}
            """
        case "getZones": """
            {"type":"FeatureCollection","features":[
             {"type":"Feature","geometry":{"type":"Polygon","coordinates":[[[28.63,43.96],[28.65,43.96],[28.65,43.97],[28.63,43.97],[28.63,43.96]]]},
              "properties":{"kind":"perimeter","id":"perimetru","name":"Promenada","monitor_circle":{"center":[28.64,43.965],"radius_m":369}}},
             {"type":"Feature","geometry":{"type":"Polygon","coordinates":[[[28.643,43.963],[28.644,43.963],[28.644,43.964],[28.643,43.964],[28.643,43.963]]]},
              "properties":{"kind":"zone","id":"arena","name":"Nibiru Arena","zone_type":"stage","requires_ticket":true,"capacity":30000}}]}
            """
        case "getVisitorStats":
            // Orele sunt UTC, cu trei ore în urma celor de pe ceasul festivalului: sosire la 21:00,
            // la scenă 21:15–22:25 și de la 00:00, iar cifrele sunt de la 01:00.
            if !path.hasSuffix("2025-07-12") {
                stats(
                    evening: "2025-07-13", inVenue: statsShape != .departed, total: 0, zones: "[]",
                    rest: statsShape == .totalsOnly ? "" : #","visits":[]"#
                )
            } else {
                switch statsShape {
                case .inVenue:
                    stats(
                        evening: "2025-07-12", inVenue: true, total: 14400, zones: arena(seconds: 7800),
                        rest: #"""
                            ,"visits":[{"zone_id":"arena","start":"2025-07-12T18:15:00Z","end":"2025-07-12T19:25:00Z"},
                                       {"zone_id":"arena","start":"2025-07-12T21:00:00Z","end":"2025-07-12T22:00:00Z"}],
                             "stay":{"arrival":"2025-07-12T18:00:00Z","departure":"2025-07-12T22:00:00Z"}
                            """#
                    )
                case .departed:
                    stats(
                        evening: "2025-07-12", inVenue: false, total: 13200, zones: arena(seconds: 6000),
                        rest: #"""
                            ,"visits":[{"zone_id":"arena","start":"2025-07-12T18:15:00Z","end":"2025-07-12T19:25:00Z"},
                                       {"zone_id":"arena","start":"2025-07-12T21:00:00Z","end":"2025-07-12T21:30:00Z"}],
                             "stay":{"arrival":"2025-07-12T18:00:00Z","departure":"2025-07-12T21:40:00Z"}
                            """#
                    )
                case .totalsOnly:
                    stats(evening: "2025-07-12", inVenue: true, total: 14400, zones: arena(seconds: 7800))
                }
            }
        case "getClock": """
            {"mode":"simulated","running":true,"speed":72,"now":"2025-07-12T18:36:00Z","wall_now":"2026-12-12T14:03:00Z",
             "anchor_event":"2025-07-12T15:00:00Z","anchor_wall":"2026-12-12T14:00:00Z"}
            """
        case "ingestLocationEvents": #"{"accepted":1,"duplicates":0,"rejected":[]}"#
        default: "{}"
        }

        func arena(seconds: Int) -> String {
            #"[{"zone_id":"arena","name":"Nibiru Arena","zone_type":"stage","seconds":\#(seconds),"visits":2}]"#
        }

        func stats(evening: String, inVenue: Bool, total: Int, zones: String, rest: String = "") -> String {
            #"{"device_id":"\#(device)","event_id":"beach-please-2025","evening":"\#(evening)","as_of":"2025-07-12T22:00:00Z","simulated":true,"in_venue":\#(inVenue),"total_seconds":\#(total),"zones":\#(zones),"by_type":[]\#(rest)}"#
        }
    }
}
