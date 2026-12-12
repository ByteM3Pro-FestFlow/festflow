import Foundation
@testable import FestFlow

/// Serviciul demo, care ține minte ce i se trimite. Programul unui festival poate întârzia la cerere, iar biletul
/// poate întârzia sau fi refuzat la cerere.
final class RecordingService: FestivalService {
    struct Save: Equatable {
        let artistIDs: [Artist.ID]
        let eventID: FestivalEvent.ID
    }

    /// Ce a plecat spre server, în ordine.
    enum Call: Equatable {
        case device
        case ticket(String)
        case favourites(Save)
    }

    let isSampleData: Bool
    private let sample = SampleFestivalService()
    private(set) var calls: [Call] = []
    private(set) var saves: [Save] = []
    private(set) var registeredCodes: [String] = []
    private(set) var eventRequests: [FestivalEvent.ID] = []
    var eventDelays: [FestivalEvent.ID: Duration] = [:]
    /// Cât durează înregistrarea biletului: un `unknown_device` poate sosi între timp.
    var ticketDelay: Duration?
    /// Cu ce răspunde serverul la înregistrarea biletului; nil înseamnă că o primește.
    var ticketError: (any Error)?
    /// Cât durează salvarea favoriților: retrimiterea nu s-a încheiat încă.
    var favouritesDelay: Duration?

    /// Cu `isSampleData` fals, modelul se poartă ca legat la server: confirmă biletul înainte de favoriți.
    init(isSampleData: Bool = true) {
        self.isSampleData = isSampleData
    }

    /// Uită ce a înregistrat până acum, ca un test să vadă doar ce pleacă după acest moment.
    func clearRecords() {
        calls = []
        saves = []
        registeredCodes = []
        eventRequests = []
    }

    func festivals() async throws -> [Festival] { try await sample.festivals() }

    func registerDevice() async throws {
        calls.append(.device)
    }

    func registerTicket(code: String) async throws -> Ticket {
        calls.append(.ticket(code))
        registeredCodes.append(code)
        if let ticketDelay { try await Task.sleep(for: ticketDelay) }
        if let ticketError { throw ticketError }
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
        let save = Save(artistIDs: artistIDs, eventID: eventID)
        calls.append(.favourites(save))
        saves.append(save)
        if let favouritesDelay { try await Task.sleep(for: favouritesDelay) }
    }
}
