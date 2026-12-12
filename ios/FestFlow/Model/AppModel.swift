import Foundation
import SwiftUI

enum LoadState<Value> {
    case loading
    case loaded(Value)
    case failed(String)

    var value: Value? {
        if case .loaded(let value) = self { value } else { nil }
    }
}

/// Starea comună a ecranelor. Biletul și favoriții rămân pe telefon între porniri.
@Observable
final class AppModel {
    private(set) var ticket: Ticket?
    private(set) var event: LoadState<FestivalEvent> = .loading
    private(set) var venue: LoadState<VenueData> = .loading
    /// Separat de hartă: dacă statisticile nu vin, harta se vede oricum.
    private(set) var statistics: LoadState<VisitorStatistics> = .loading
    /// Artiștii favoriți, în ordinea preferinței.
    private(set) var favouriteIDs: [Artist.ID] = []
    /// Adevărat când ultima ordine nu a ajuns la server; rămâne salvată pe telefon.
    private(set) var favouritesSaveFailed = false
    /// De ce nu recunoaște serverul biletul salvat pe telefon; nil cât totul e în regulă.
    private(set) var ticketProblem: String?

    struct VenueData {
        let layout: VenueLayout
        let event: FestivalEvent

        var zones: [VenueZone] { layout.zones }

        func zone(_ id: VenueZone.ID) -> VenueZone? { zones.first { $0.id == id } }
    }

    /// Adevărat pentru datele din aplicație și pentru evenimentul pe care serverul îl marchează ca simulat.
    var isSampleData: Bool {
        service.isSampleData || event.value?.isSimulated == true || venue.value?.event.isSimulated == true
    }

    /// Adevărat cât aplicația merge fără server: favoriții rămân pe telefon, iar codul demo e afișat.
    var isOffline: Bool { service.isSampleData }

    @ObservationIgnored private let service: any FestivalService
    @ObservationIgnored private let defaults: UserDefaults
    @ObservationIgnored private var saveTask: Task<Void, Never>?
    /// Fals până când serverul răspunde despre biletul salvat. Telefonul îl poate avea dinainte de a fi legat
    /// la server, sau serverul îl poate pierde când baza de date e refăcută.
    @ObservationIgnored private var isTicketConfirmed: Bool

    private enum Key {
        static let ticket = "ticket"
        static let favourites = "favouriteArtistIDs"
    }

    init(service: any FestivalService, defaults: UserDefaults = .standard) {
        self.service = service
        self.defaults = defaults
        isTicketConfirmed = service.isSampleData
        ticket = defaults.data(forKey: Key.ticket).flatMap { try? JSONDecoder().decode(Ticket.self, from: $0) }
        favouriteIDs = defaults.stringArray(forKey: Key.favourites) ?? []
    }

    /// Modelul aplicației demo: biletul înregistrat și favoriții aleși, la fel la fiecare pornire.
    /// Ce a schimbat persoana dinainte se pierde, deci închiderea aplicației o readuce la început.
    static func demo(defaults: UserDefaults = .standard) -> AppModel {
        let service = SampleFestivalService()
        let model = AppModel(service: service, defaults: defaults)
        model.store(service.ticket)
        model.updateFavourites(SampleFestivalService.favouriteIDs)
        return model
    }

    // MARK: Bilet

    func registerTicket(code: String) async throws {
        let code = code.trimmingCharacters(in: .whitespacesAndNewlines)
        let newTicket = try await service.registerTicket(code: code)
        store(newTicket)
        event = .loading
        await loadEvent()
    }

    private func store(_ newTicket: Ticket) {
        if newTicket.eventID != ticket?.eventID { storeFavourites([]) }
        ticket = newTicket
        defaults.set(try? JSONEncoder().encode(newTicket), forKey: Key.ticket)
        ticketProblem = nil
        isTicketConfirmed = true
        // Serverul poate avea încă favoriții de dinainte ca biletul să fie eliminat de pe telefon.
        scheduleSave()
    }

    func removeTicket() {
        saveTask?.cancel()
        ticket = nil
        event = .loading
        favouritesSaveFailed = false
        ticketProblem = nil
        isTicketConfirmed = service.isSampleData
        defaults.removeObject(forKey: Key.ticket)
        storeFavourites([])
    }

    // MARK: Încărcare

    func loadEvent() async {
        guard let eventID = ticket?.eventID else { return }
        if event.value == nil { event = .loading }
        do {
            let loaded = try await service.event(id: eventID)
            guard ticket?.eventID == eventID else { return }
            event = .loaded(loaded)
            if !isTicketConfirmed { scheduleSave() }
        } catch FestivalServiceError.unknownEvent {
            // Biletul salvat arată spre un eveniment care nu mai există: îl cerem din nou după cod, o singură dată.
            await renewTicket(replacing: eventID)
        } catch {
            guard ticket?.eventID == eventID, event.value == nil, !Self.isCancellation(error) else { return }
            event = .failed(error.localizedDescription)
        }
    }

    private func renewTicket(replacing eventID: FestivalEvent.ID) async {
        guard let code = ticket?.code else { return }
        let renewed = try? await service.registerTicket(code: code)
        guard ticket?.eventID == eventID else { return }
        guard let renewed, renewed.eventID != eventID, let loaded = try? await service.event(id: renewed.eventID) else {
            event = .failed(FestivalServiceError.unknownEvent.localizedDescription)
            return
        }
        store(renewed)
        event = .loaded(loaded)
    }

    func loadVenue() async {
        async let statistics: Void = loadStatistics()
        await loadLayout()
        await statistics
    }

    private func loadLayout() async {
        if venue.value == nil { venue = .loading }
        do {
            async let layout = service.venueLayout()
            async let event = service.currentEvent()
            venue = .loaded(VenueData(layout: try await layout, event: try await event))
        } catch {
            guard venue.value == nil, !Self.isCancellation(error) else { return }
            venue = .failed(error.localizedDescription)
        }
    }

    /// Serverul a primit evenimente noi; până la primul răspuns, ecranul rămâne cum este.
    func reloadStatistics() async {
        guard statistics.value != nil else { return }
        await loadStatistics()
    }

    private func loadStatistics() async {
        if statistics.value == nil { statistics = .loading }
        do {
            statistics = .loaded(try await service.statistics())
        } catch {
            guard statistics.value == nil, !Self.isCancellation(error) else { return }
            statistics = .failed(error.localizedDescription)
        }
    }

    /// SwiftUI anulează încărcarea când ecranul dispare; asta nu e o eroare de arătat.
    private static func isCancellation(_ error: any Error) -> Bool {
        Task.isCancelled || error is CancellationError || (error as? URLError)?.code == .cancelled
    }

    // MARK: Favoriți

    var favouriteArtists: [Artist] {
        let byID = Dictionary(uniqueKeysWithValues: (event.value?.artists ?? []).map { ($0.id, $0) })
        return favouriteIDs.compactMap { byID[$0] }
    }

    /// Povestea festivalului; nil până se încarcă datele sau cât nu există nicio seară.
    var recap: FestivalRecap? {
        guard let venue = venue.value, let statistics = statistics.value else { return nil }
        return FestivalRecap(
            event: venue.event, zones: venue.zones, statistics: statistics, favourites: favouriteArtists
        )
    }

    func isFavourite(_ artist: Artist) -> Bool { favouriteIDs.contains(artist.id) }

    func toggleFavourite(_ artist: Artist) {
        if isFavourite(artist) {
            updateFavourites(favouriteIDs.filter { $0 != artist.id })
        } else {
            updateFavourites(favouriteIDs + [artist.id])
        }
    }

    func moveFavourites(from source: IndexSet, to destination: Int) {
        var ids = favouriteArtists.map(\.id)
        ids.move(fromOffsets: source, toOffset: destination)
        updateFavourites(ids)
    }

    func retrySavingFavourites() { scheduleSave() }

    private func updateFavourites(_ ids: [Artist.ID]) {
        storeFavourites(ids)
        scheduleSave()
    }

    private func storeFavourites(_ ids: [Artist.ID]) {
        favouriteIDs = ids
        defaults.set(ids, forKey: Key.favourites)
    }

    /// Trimite favoriții și, înaintea lor, biletul pe care serverul nu l-a confirmat încă.
    /// Așteaptă puțin, ca o reordonare din mai multe mișcări să plece o singură dată.
    private func scheduleSave() {
        saveTask?.cancel()
        guard let ticket else { return }
        let ids = favouriteIDs
        saveTask = Task { [service] in
            do {
                try await Task.sleep(for: .milliseconds(400))
                if !isTicketConfirmed { try await confirm(ticket) }
                try await service.saveFavourites(ids, eventID: ticket.eventID)
                if !Task.isCancelled { favouritesSaveFailed = false }
            } catch {
                guard !Task.isCancelled else { return }
                favouritesSaveFailed = true
                // Poate serverul nu mai știe telefonul: următoarea încercare ia totul de la capăt.
                isTicketConfirmed = service.isSampleData
            }
        }
    }

    /// Un refuz e un răspuns: se arată, iar favoriții pleacă oricum. Doar lipsa răspunsului se reîncearcă.
    private func confirm(_ ticket: Ticket) async throws {
        var problem: String?
        do {
            _ = try await service.registerTicket(code: ticket.code)
        } catch let error as FestivalServiceError where error == .ticketInUse || error == .unknownTicket {
            problem = error.localizedDescription
        }
        try Task.checkCancellation()
        ticketProblem = problem
        isTicketConfirmed = true
    }

    /// Pentru teste: așteaptă salvarea pornită de ultima modificare.
    func waitForPendingSave() async { await saveTask?.value }
}
