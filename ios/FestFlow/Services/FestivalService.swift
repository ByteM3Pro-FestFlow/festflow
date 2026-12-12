import Foundation

/// Tot ce cer ecranele de la server. `APIFestivalService` vorbește cu serverul, `SampleFestivalService` merge fără el;
/// ecranele cunosc doar protocolul.
protocol FestivalService: Sendable {
    /// Adevărat când datele sunt inventate; interfața le marchează vizibil.
    var isSampleData: Bool { get }

    func registerTicket(code: String) async throws -> Ticket
    func event(id: FestivalEvent.ID) async throws -> FestivalEvent
    /// Evenimentul în curs, și pentru cine nu are bilet.
    func currentEvent() async throws -> FestivalEvent
    func venueLayout() async throws -> VenueLayout
    /// Cât de pline sunt zonele acum; gol când serviciul nu o spune.
    func venueActivity() async throws -> VenueActivity
    func statistics() async throws -> VisitorStatistics
    /// Artiștii favoriți, în ordinea preferinței.
    func saveFavourites(_ artistIDs: [Artist.ID], eventID: FestivalEvent.ID) async throws
}

extension FestivalService {
    // Serverul are cifrele la `GET /v1/events/{event_id}/occupancy`, dar operația nu e încă în clientul generat.
    func venueActivity() async throws -> VenueActivity { VenueActivity() }
}

enum FestivalServiceError: LocalizedError, Equatable {
    case unknownTicket
    case unknownEvent
    case ticketInUse
    case offline
    case notAuthorized
    case serverProblem

    var errorDescription: String? {
        switch self {
        case .unknownTicket: "Codul nu aparține niciunui bilet. Verifică-l și încearcă din nou."
        case .unknownEvent: "Evenimentul de pe bilet nu a fost găsit."
        case .ticketInUse: "Biletul este deja pe alt telefon."
        case .offline: "Nu am ajuns la server. Verifică internetul și încearcă din nou."
        case .notAuthorized: "Serverul nu recunoaște aplicația. Tokenul din configurare lipsește sau e greșit."
        case .serverProblem: "Serverul a răspuns neașteptat. Încearcă din nou peste puțin timp."
        }
    }
}
