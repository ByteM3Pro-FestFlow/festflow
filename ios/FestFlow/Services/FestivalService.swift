import Foundation

/// Tot ce cer ecranele de la server. Implementarea reală va împacheta clientul generat din `APIClient`;
/// ecranele cunosc doar protocolul.
protocol FestivalService: Sendable {
    /// Adevărat când datele sunt inventate; interfața le marchează vizibil.
    var isSampleData: Bool { get }

    func registerTicket(code: String) async throws -> Ticket
    func event(id: FestivalEvent.ID) async throws -> FestivalEvent
    /// Evenimentul în curs, și pentru cine nu are bilet.
    func currentEvent() async throws -> FestivalEvent
    func venueLayout() async throws -> VenueLayout
    func statistics() async throws -> VisitorStatistics
    /// Artiștii favoriți, în ordinea preferinței.
    func saveFavourites(_ artistIDs: [Artist.ID], eventID: FestivalEvent.ID) async throws
}

enum FestivalServiceError: LocalizedError, Equatable {
    case unknownTicket
    case unknownEvent

    var errorDescription: String? {
        switch self {
        case .unknownTicket: "Codul nu aparține niciunui bilet. Verifică-l și încearcă din nou."
        case .unknownEvent: "Evenimentul de pe bilet nu a fost găsit."
        }
    }
}
