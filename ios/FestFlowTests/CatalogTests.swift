import Foundation
import Testing
@testable import FestFlow

/// Catalogul din aplicație și festivalurile pe care le servește `SampleFestivalService` fără server.
@MainActor
struct CatalogTests {
    /// În ordinea catalogului; primul este evenimentul demo, cu harta și vizitele.
    nonisolated static let eventIDs = ["beach-please-2025", "nopti-de-neon-2027", "foc-de-tabara-2027"]

    private let service = SampleFestivalService()
    private let catalog = FestivalCatalog.bundled

    private func festival(_ id: FestivalEvent.ID) async throws -> Festival {
        try #require(try await service.festivals().first { $0.id == id })
    }

    private func entry(_ id: FestivalEvent.ID) throws -> FestivalCatalog.Entry {
        try #require(catalog.entries.first { $0.eventID == id })
    }

    @Test func catalogListsThreeFestivalsWithTheDemoEventFirst() async throws {
        let festivals = try await service.festivals()
        #expect(festivals.map(\.id) == Self.eventIDs)
        #expect(festivals.map(\.name) == ["Beach, Please! 2025", "Nopți de Neon 2027", "Foc de Tabără 2027"])
        // Id-ul din catalog și cel din fișierul de program trebuie să fie același, altfel cumpărarea nu găsește oferta.
        #expect(catalog.entries.map(\.eventID) == Self.eventIDs)
        #expect(catalog.entries.map(\.isFictional) == [false, true, true])
        #expect(festivals.allSatisfy { $0.isSimulated })
        // Harta și vizitele sunt ale evenimentului curent; trebuie să fie primul din listă.
        let current = try await service.currentEvent()
        #expect(current.id == festivals.first?.id)
    }

    @Test func everyFestivalSellsTickets() async throws {
        for festival in try await service.festivals() {
            #expect(!festival.offers.isEmpty, "\(festival.id) nu are bilete")
            #expect(Set(festival.offers.map(\.id)).count == festival.offers.count, "\(festival.id) are oferte cu același id")
            for offer in festival.offers {
                #expect(offer.priceLei > 0, "\(festival.id)/\(offer.id)")
                #expect(!offer.name.isEmpty && !offer.detail.isEmpty, "\(festival.id)/\(offer.id)")
            }
        }
        let fallback = catalog.fallback.offers
        #expect(!fallback.isEmpty)
        #expect(fallback.allSatisfy { $0.priceLei > 0 })
        #expect(Set(fallback.map(\.id)).count == fallback.count)
    }

    @Test func headlinersPlayAtTheirFestival() async throws {
        for festival in try await service.festivals() {
            let artists = Set(try await service.event(id: festival.id).artists.map(\.name))
            #expect(!festival.headliners.isEmpty, "\(festival.id) nu are capete de afiș")
            for name in festival.headliners {
                #expect(artists.contains(name), "\(name) nu este în programul \(festival.name)")
            }
        }
    }

    @Test func everyFestivalNamesItsCover() async throws {
        for festival in try await service.festivals() {
            #expect(!festival.artwork.trimmingCharacters(in: .whitespaces).isEmpty, "\(festival.id)")
        }
        #expect(catalog.fallback.artwork == Illustration.defaultCover)
        let spots = [Illustration.noTicket, Illustration.chooseFestival, Illustration.noFavourites, Illustration.purchaseDone]
        #expect(spots.allSatisfy { !$0.isEmpty })
        #expect(Set(spots).count == spots.count)
    }

    // MARK: Biletele demo

    @Test func demoTicketCodesAreDistinctAndPrinted() {
        let codes = catalog.entries.map(\.ticketCode)
        #expect(Set(codes).count == codes.count)
        #expect(codes.first == SampleFestivalService.ticketCode)
        // Serviciul compară cu codul scris cu majuscule: un cod cu litere mici în catalog nu s-ar potrivi niciodată.
        #expect(codes.allSatisfy { $0 == $0.uppercased() })
    }

    @Test(arguments: CatalogTests.eventIDs)
    func demoTicketCodeOpensItsFestival(eventID: String) async throws {
        let entry = try entry(eventID)
        let ticket = try await service.registerTicket(code: entry.ticketCode.lowercased())
        let festival = try await festival(eventID)
        #expect(ticket == Ticket(code: entry.ticketCode, eventID: eventID, eventName: festival.name))
    }

    @Test(arguments: CatalogTests.eventIDs)
    func purchaseHandsOutTheFestivalsTicket(eventID: String) async throws {
        let festival = try await festival(eventID)
        let offer = try #require(festival.offers.last)
        let ticket = try await service.purchaseTicket(offerID: offer.id, eventID: eventID)
        #expect(ticket == Ticket(
            code: try entry(eventID).ticketCode, eventID: eventID, eventName: festival.name, offerName: offer.name
        ))
    }

    @Test func purchaseRefusesWhatIsNotForSale() async {
        await #expect(throws: FestivalServiceError.soldOut) {
            try await service.purchaseTicket(offerID: "nu-exista", eventID: "beach-please-2025")
        }
        // „vip” există la Nopți de Neon, nu și la Foc de Tabără: oferta se caută doar la festivalul cerut.
        await #expect(throws: FestivalServiceError.soldOut) {
            try await service.purchaseTicket(offerID: "vip", eventID: "foc-de-tabara-2027")
        }
        await #expect(throws: FestivalServiceError.unknownEvent) {
            try await service.purchaseTicket(offerID: "general", eventID: "nu-exista")
        }
    }

    // MARK: Serile

    /// Fișierele festivalurilor inventate nu scriu ziua săptămânii; serile lor sunt de vineri până duminică.
    @Test(arguments: [("nopti-de-neon-2027", "18–20 iunie"), ("foc-de-tabara-2027", "6–8 august")])
    func inventedFestivalsRunFridayToSunday(eventID: String, dates: String) async throws {
        let event = try await service.event(id: eventID)
        #expect(event.nights.map(\.date.weekdayName) == ["vineri", "sâmbătă", "duminică"])

        let festival = try await festival(eventID)
        #expect(festival.firstNight == event.nights.first?.date)
        #expect(festival.lastNight == event.nights.last?.date)
        #expect(festivalDateRange(from: festival.firstNight, to: festival.lastNight) == dates)
    }

    @Test func pricesReadTheRomanianWay() {
        #expect(priceText(lei: 649) == "649 lei")
        #expect(priceText(lei: 1249) == "1.249 lei")
    }
}
