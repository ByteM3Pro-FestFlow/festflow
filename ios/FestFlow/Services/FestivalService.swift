import Foundation
import LocationCore

/// Tot ce cer ecranele de la server. `APIFestivalService` vorbește cu serverul, `SampleFestivalService` merge fără el;
/// ecranele cunosc doar protocolul.
protocol FestivalService: Sendable {
    /// Adevărat când datele sunt inventate; interfața le marchează vizibil.
    var isSampleData: Bool { get }

    /// Festivalurile din care alege vizitatorul, cu biletele puse în vânzare.
    func festivals() async throws -> [Festival]
    /// Face telefonul cunoscut serverului. Fără server nu are ce face.
    func registerDevice() async throws
    func registerTicket(code: String) async throws -> Ticket
    /// Cumpără un bilet și îl leagă de telefon. În demo plata este simulată.
    func purchaseTicket(offerID: TicketOffer.ID, eventID: FestivalEvent.ID) async throws -> Ticket
    func event(id: FestivalEvent.ID) async throws -> FestivalEvent
    /// Evenimentul în curs, și pentru cine nu are bilet.
    func currentEvent() async throws -> FestivalEvent
    func venueLayout() async throws -> VenueLayout
    func statistics() async throws -> VisitorStatistics
    /// Artiștii favoriți, în ordinea preferinței.
    func saveFavourites(_ artistIDs: [Artist.ID], eventID: FestivalEvent.ID) async throws
    /// Cât de aglomerate sunt zonele acum. Nil fără server: atunci harta nu are ce colora.
    func crowding() async throws -> Crowding?
    /// Cozile de la standurile activărilor. Gol cât serverul nu le servește.
    func activationQueues() async throws -> [QueueReading]
}

extension FestivalService {
    func registerDevice() async throws {}
    func crowding() async throws -> Crowding? { nil }
    func activationQueues() async throws -> [QueueReading] { [] }
}

enum FestivalServiceError: LocalizedError, Equatable {
    case unknownTicket
    case unknownEvent
    case ticketInUse
    case soldOut
    case offline
    case notAuthorized
    case serverProblem

    var errorDescription: String? {
        switch self {
        case .unknownTicket: "Codul nu aparține niciunui bilet. Verifică-l și încearcă din nou."
        case .unknownEvent: "Evenimentul de pe bilet nu a fost găsit."
        case .ticketInUse: "Biletul este deja pe alt telefon."
        case .soldOut: "Biletele de acest fel s-au terminat."
        case .offline: "Nu am ajuns la server. Verifică internetul și încearcă din nou."
        case .notAuthorized: "Serverul nu recunoaște aplicația. Tokenul din configurare lipsește sau e greșit."
        case .serverProblem: "Serverul a răspuns neașteptat. Încearcă din nou peste puțin timp."
        }
    }
}
