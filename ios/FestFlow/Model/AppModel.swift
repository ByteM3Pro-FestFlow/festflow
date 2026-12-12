import Foundation
import LocationCore
import SwiftUI

enum LoadState<Value> {
    case loading
    case loaded(Value)
    case failed(String)

    var value: Value? {
        if case .loaded(let value) = self { value } else { nil }
    }
}

/// Starea comună a ecranelor. Biletul, festivalul ales și favoriții rămân pe telefon între porniri.
@Observable
final class AppModel {
    private(set) var ticket: Ticket?
    /// Festivalurile din care alege vizitatorul.
    private(set) var catalog: LoadState<[Festival]> = .loading
    /// Festivalul ales din catalog. Contează cât nu există bilet: biletul îl aduce pe al lui.
    private(set) var selectedFestivalID: FestivalEvent.ID?
    /// Programul festivalului ales (`chosenEventID`).
    private(set) var event: LoadState<FestivalEvent> = .loading
    private(set) var venue: LoadState<VenueData> = .loading
    /// Separat de hartă: dacă statisticile nu vin, harta se vede oricum.
    private(set) var statistics: LoadState<VisitorStatistics> = .loading
    /// Aglomerația pe zone, de la server; nil fără server sau până la primul răspuns.
    private(set) var crowding: Crowding?
    /// Cozile de la standurile activărilor, după id-ul activării; gol cât serverul nu le servește.
    private(set) var queues: [Activation.ID: QueueReading] = [:]
    /// Artiștii favoriți ai fiecărui festival, în ordinea preferinței. Cei aleși înainte de bilet rămân pe telefon
    /// și pleacă la server odată cu el.
    private var favouritesByEvent: [FestivalEvent.ID: [Artist.ID]] = [:]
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

    /// Festivalul la care se referă programul și favoriții: cel de pe bilet sau, fără bilet, cel ales din catalog.
    var chosenEventID: FestivalEvent.ID? { ticket?.eventID ?? selectedFestivalID }

    /// Nil până se încarcă catalogul sau dacă festivalul ales nu mai e în el.
    var chosenFestival: Festival? {
        guard let chosenEventID else { return nil }
        return catalog.value?.first { $0.id == chosenEventID }
    }

    /// Favoriții festivalului ales, în ordinea preferinței.
    var favouriteIDs: [Artist.ID] { chosenEventID.flatMap { favouritesByEvent[$0] } ?? [] }

    @ObservationIgnored private let service: any FestivalService
    @ObservationIgnored private let defaults: UserDefaults
    @ObservationIgnored private var saveTask: Task<Void, Never>?
    /// Fals până când serverul răspunde despre biletul salvat. Telefonul îl poate avea dinainte de a fi legat
    /// la server, sau serverul îl poate pierde când baza de date e refăcută.
    @ObservationIgnored private var isTicketConfirmed: Bool
    /// Adevărat de la primul `unknown_device` până se încheie trimiterea de după el. Încă un `unknown_device` în
    /// acest timp ține de aceeași golire a serii și nu mai pornește nimic.
    @ObservationIgnored private var isResending = false
    /// Înregistrarea telefonului după o golire, când nu există bilet de trimis.
    @ObservationIgnored private var deviceTask: Task<Void, Never>?
    /// Confirmarea biletului aflată pe drum. O salvare care o înlocuiește pe alta o așteaptă pe aceasta, nu
    /// trimite biletul a doua oară.
    @ObservationIgnored private var confirmation: Task<Void, any Error>?

    private enum Key {
        static let ticket = "ticket"
        static let selectedFestival = "selectedFestivalID"
        static let favourites = "favouritesByEvent"
        /// O singură listă, a biletului de atunci; versiunile de dinaintea catalogului.
        static let legacyFavourites = "favouriteArtistIDs"
    }

    init(service: any FestivalService, defaults: UserDefaults = .standard) {
        self.service = service
        self.defaults = defaults
        isTicketConfirmed = service.isSampleData
        ticket = defaults.data(forKey: Key.ticket).flatMap { try? JSONDecoder().decode(Ticket.self, from: $0) }
        selectedFestivalID = defaults.string(forKey: Key.selectedFestival)
        // Un telefon cu bilet de dinaintea catalogului nu are încă un festival ales: îl primește pe al biletului
        // și îl ține minte, altfel ar rămâne fără el la prima pornire de după eliminarea biletului.
        if selectedFestivalID == nil, let eventID = ticket?.eventID { select(eventID) }
        favouritesByEvent = defaults.dictionary(forKey: Key.favourites) as? [String: [String]] ?? [:]
        if let legacy = defaults.stringArray(forKey: Key.legacyFavourites) {
            if let eventID = ticket?.eventID, favouritesByEvent[eventID] == nil { storeFavourites(legacy, for: eventID) }
            defaults.removeObject(forKey: Key.legacyFavourites)
        }
    }

    // MARK: Catalog

    func loadCatalog() async {
        if catalog.value == nil { catalog = .loading }
        do {
            catalog = .loaded(try await service.festivals())
        } catch {
            guard catalog.value == nil, !Self.isCancellation(error) else { return }
            catalog = .failed(error.localizedDescription)
        }
    }

    /// Un bilet ține programul pe festivalul lui: altul se poate alege abia după ce biletul e eliminat.
    func canChoose(_ festival: Festival) -> Bool { ticket == nil || ticket?.eventID == festival.id }

    /// Face din festival cel „ales”: fila Program îi arată programul, iar favoriții se aleg pentru el.
    /// Nu face nimic dacă un bilet ține alt festival.
    func chooseFestival(_ festival: Festival) {
        guard canChoose(festival) else { return }
        select(festival.id)
        if event.value?.id != festival.id { event = .loading }
    }

    /// Programul unui festival, pentru pagina lui din catalog. Nu schimbă festivalul ales.
    func lineUp(of festival: Festival) async throws -> FestivalEvent {
        try await service.event(id: festival.id)
    }

    private func select(_ eventID: FestivalEvent.ID?) {
        selectedFestivalID = eventID
        defaults.set(eventID, forKey: Key.selectedFestival)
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
        await loadEvent()
    }

    /// Cumpără biletul și îl pune pe telefon, în locul celui de dinainte. Favoriții aleși deja pentru festival rămân.
    func purchaseTicket(_ offer: TicketOffer, for festival: Festival) async throws {
        let newTicket = try await service.purchaseTicket(offerID: offer.id, eventID: festival.id)
        store(newTicket)
        await loadEvent()
    }

    private func store(_ newTicket: Ticket) {
        ticket = newTicket
        select(newTicket.eventID)
        if event.value?.id != newTicket.eventID { event = .loading }
        defaults.set(try? JSONEncoder().encode(newTicket), forKey: Key.ticket)
        // Răspunsul pentru biletul de dinainte nu mai spune nimic despre acesta.
        cancelConfirmation()
        ticketProblem = nil
        isTicketConfirmed = true
        // Pleacă favoriții aleși înainte de bilet. Și o listă goală se trimite: serverul poate avea încă
        // favoriții de dinainte ca biletul să fie eliminat de pe telefon.
        scheduleSave()
    }

    /// Festivalul rămâne ales, deci programul se vede în continuare; favoriții lui se șterg odată cu biletul.
    func removeTicket() {
        saveTask?.cancel()
        cancelConfirmation()
        isResending = false
        if let eventID = ticket?.eventID { storeFavourites([], for: eventID) }
        ticket = nil
        favouritesSaveFailed = false
        ticketProblem = nil
        isTicketConfirmed = service.isSampleData
        defaults.removeObject(forKey: Key.ticket)
    }

    // MARK: Încărcare

    /// Încarcă programul festivalului ales. Fără festival ales nu face nimic.
    func loadEvent() async {
        guard let eventID = chosenEventID else { return }
        if event.value?.id != eventID { event = .loading }
        do {
            let loaded = try await service.event(id: eventID)
            guard chosenEventID == eventID else { return }
            event = .loaded(loaded)
            if ticket != nil, !isTicketConfirmed { scheduleSave() }
        } catch FestivalServiceError.unknownEvent {
            if ticket != nil {
                // Biletul salvat arată spre un eveniment care nu mai există: îl cerem din nou după cod, o singură dată.
                await renewTicket(replacing: eventID)
            } else if chosenEventID == eventID {
                // Festivalul ales a dispărut din catalog: vizitatorul alege altul.
                select(nil)
                event = .loading
            }
        } catch {
            guard chosenEventID == eventID, event.value?.id != eventID, !Self.isCancellation(error) else { return }
            event = .failed(error.localizedDescription)
        }
    }

    private func renewTicket(replacing eventID: FestivalEvent.ID) async {
        guard let code = ticket?.code else { return }
        let renewed = try? await service.registerTicket(code: code)
        guard ticket?.eventID == eventID else { return }
        guard var renewed, renewed.eventID != eventID, let loaded = try? await service.event(id: renewed.eventID) else {
            event = .failed(FestivalServiceError.unknownEvent.localizedDescription)
            return
        }
        renewed.offerName = ticket?.offerName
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

    /// Fără server nu există aglomerație, deci nici comutatorul ei de pe hartă.
    var showsCrowding: Bool { !service.isSampleData }

    /// Recitește aglomerația și cozile de la standuri. La o eroare de ocupare rămâne ultimul răspuns: harta e
    /// orientativă, nu se golește la o sincopă. Cozile, în schimb, nu se țin după o eroare.
    func refreshCrowding() async {
        guard showsCrowding else { return }
        async let readings = try? service.activationQueues()
        if let fresh = try? await service.crowding() { crowding = fresh }
        // Fără răspuns despre cozi nu se știe nimic despre ele: regula și lista se întorc la încărcarea zonei.
        queues = Dictionary((await readings ?? []).map { ($0.poiID, $0) }, uniquingKeysWith: { _, last in last })
    }

    /// SwiftUI anulează încărcarea când ecranul dispare; asta nu e o eroare de arătat.
    private static func isCancellation(_ error: any Error) -> Bool {
        Task.isCancelled || error is CancellationError || (error as? URLError)?.code == .cancelled
    }

    // MARK: Favoriți

    var favouriteArtists: [Artist] {
        guard let loaded = event.value, loaded.id == chosenEventID else { return [] }
        let byID = Dictionary(uniqueKeysWithValues: loaded.artists.map { ($0.id, $0) })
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
        guard let eventID = chosenEventID else { return }
        storeFavourites(ids, for: eventID)
        scheduleSave()
    }

    private func storeFavourites(_ ids: [Artist.ID], for eventID: FestivalEvent.ID) {
        favouritesByEvent[eventID] = ids.isEmpty ? nil : ids
        defaults.set(favouritesByEvent, forKey: Key.favourites)
    }

    /// Trimite favoriții și, înaintea lor, biletul pe care serverul nu l-a confirmat încă.
    /// Așteaptă puțin, ca o reordonare din mai multe mișcări să plece o singură dată.
    /// Fără bilet nu pleacă nimic: serverul primește preferințe doar de la telefoane cu bilet.
    private func scheduleSave() {
        saveTask?.cancel()
        guard let ticket else { return }
        let ids = favouritesByEvent[ticket.eventID] ?? []
        saveTask = Task { [service] in
            do {
                try await Task.sleep(for: .milliseconds(400))
                if !isTicketConfirmed {
                    try await confirmOnce(ticket)
                    // Înlocuită cât aștepta biletul: favoriții pleacă din salvarea nouă, cu lista de acum.
                    try Task.checkCancellation()
                }
                try await service.saveFavourites(ids, eventID: ticket.eventID)
                if !Task.isCancelled { favouritesSaveFailed = false }
            } catch {
                guard !Task.isCancelled else { return }
                favouritesSaveFailed = true
                // Poate serverul nu mai știe telefonul: următoarea încercare ia totul de la capăt.
                isTicketConfirmed = service.isSampleData
            }
            // O salvare anulată lasă încheierea celei care a înlocuit-o.
            if !Task.isCancelled { isResending = false }
        }
    }

    /// Biletul pleacă o singură dată, chiar dacă salvarea care l-a trimis e înlocuită de alta (un ecran deschis,
    /// un favorit schimbat): confirmarea nu ține de salvare, iar salvarea nouă o așteaptă pe cea aflată pe drum.
    private func confirmOnce(_ ticket: Ticket) async throws {
        let task = confirmation ?? Task { try await confirm(ticket) }
        confirmation = task
        defer { if confirmation == task { confirmation = nil } }
        try await task.value
    }

    private func cancelConfirmation() {
        confirmation?.cancel()
        confirmation = nil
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

    // MARK: Când serverul uită telefonul

    /// Serverul a refuzat un eveniment cu `unknown_device`: seara a fost golită (`POST /v1/simulation/reset`) sau baza
    /// de date a fost refăcută, deci serverul a uitat și biletul, și favoriții. Pleacă din nou, fără repornire,
    /// o singură dată pentru fiecare golire: telefonul, biletul salvat și favoriții lui, în această ordine
    /// (`registerTicket` înregistrează întâi telefonul). Fără bilet pleacă doar telefonul.
    ///
    /// Un bilet refuzat (pe alt telefon) se arată în `ticketProblem` și nu se mai cere. O eroare de rețea se reîncearcă
    /// la următorul `unknown_device` sau la următoarea salvare. Pe telefon nu se șterge nimic.
    func serverForgotDevice() {
        guard !service.isSampleData, !isResending else { return }
        isResending = true
        guard ticket != nil else {
            deviceTask = Task { [service] in
                try? await service.registerDevice()
                isResending = false
            }
            return
        }
        isTicketConfirmed = false
        // O confirmare aflată pe drum a pornit înainte de golire (garda de mai sus oprește semnalele din timpul
        // retrimiterii), deci poate să fi ajuns la server înaintea ei: se anulează, nu se așteaptă. Anulată, nu mai
        // scrie nimic în model, iar salvarea care o aștepta e înlocuită chiar acum.
        cancelConfirmation()
        scheduleSave()
    }

    /// Pentru teste: așteaptă salvarea pornită de ultima modificare și înregistrarea de după o golire.
    func waitForPendingSave() async {
        await deviceTask?.value
        await saveTask?.value
    }
}
