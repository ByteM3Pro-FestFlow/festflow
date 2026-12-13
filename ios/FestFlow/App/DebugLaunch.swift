#if DEBUG
import Foundation

/// Argumente de pornire pentru capturi și verificări în Simulator; nu există în varianta de lansare. Exemplu:
///
///     xcrun simctl launch booted com.andreinita.festflow -FFReset YES -FFTicket FF-DEMO-2026 -FFTab lineUp
///
/// - `-FFReset YES`: șterge biletul, festivalul ales și favoriții înainte de pornire.
/// - `-FFTab discover|ticket|lineUp|map|recap`: fila deschisă la pornire.
/// - `-FFTicket <cod>`: adaugă biletul cu acest cod.
/// - `-FFChoose <id festival>`: alege festivalul, fără bilet.
/// - `-FFFavourites <id artist>,<id artist>`: îi pune la favoriți, în această ordine.
/// - `-FFFestival <id festival>`: fila „Festivaluri” deschide direct pagina festivalului.
/// - `-FFPurchase YES`: împreună cu `-FFFestival`, deschide direct cumpărarea.
/// - `-FFPurchaseState done|failed|buying`: starea în care pornește cumpărarea (citit în `PurchaseSheet.swift`).
/// - `-FFStory <cadru>`: împreună cu `-FFTab recap`, deschide povestea la un cadru (citit în `RecapStory.swift`).
/// - `-FFLocation YES`: împreună cu `-FFTab map`, deschide explicația de localizare (citit în `VenueMapScreen.swift`).
/// - `-FFZone <id zonă>`: împreună cu `-FFTab map`, harta pornește cu zona aleasă (citit în `VenueMapScreen.swift`).
/// - `-FFInterests <id activare>`: împreună cu `-FFTab map`, deschide lista de activări, cu aceasta marcată
///   „Mă interesează” și cu un interval de o oră, de la a doua oră a serii (citit în `ActivationInterestsView.swift`).
/// - `-FFPlaces <categorie>`, `-FFPlace <id loc>`, `-FFPlaceList YES`: împreună cu `-FFTab map`, harta pornește cu
///   filtrul de locuri, cu un loc ales sau cu lista de locuri deschisă (citit în `VenueMapScreen.swift`).
/// - `-FFColoring crowding`: împreună cu `-FFTab map`, harta pornește colorată după aglomerație (tot acolo).
/// - `-FFApproachZones YES`: pornește zonele de apropiere, ca `APPROACH_ZONES_ENABLED = YES` (citit în `FeatureFlags`).
enum DebugLaunch {
    private static var arguments: UserDefaults { .standard }

    static var tab: RootView.Tab? { arguments.string(forKey: "FFTab").flatMap(RootView.Tab.init(rawValue:)) }
    static var festivalID: FestivalEvent.ID? { arguments.string(forKey: "FFFestival") }
    static var opensPurchase: Bool { arguments.bool(forKey: "FFPurchase") }

    static func resetIfAsked() {
        guard arguments.bool(forKey: "FFReset"), let domain = Bundle.main.bundleIdentifier else { return }
        // Argumentele de pornire stau în alt domeniu, deci rămân.
        UserDefaults.standard.removePersistentDomain(forName: domain)
    }

    static var approachZones: Bool { arguments.bool(forKey: "FFApproachZones") }

    static var interestID: String? { arguments.string(forKey: "FFInterests") }

    /// Deschide lista de activări doar o dată pe pornire.
    static var hasShownInterests = false

    static func prepare(_ model: AppModel) {
        let ticket = arguments.string(forKey: "FFTicket")
        let chosen = arguments.string(forKey: "FFChoose")
        let favourites = arguments.string(forKey: "FFFavourites")?.split(separator: ",").map(String.init) ?? []
        guard ticket != nil || chosen != nil || !favourites.isEmpty else { return }
        Task {
            if let ticket { try? await model.registerTicket(code: ticket) }
            if let chosen {
                await model.loadCatalog()
                if let festival = model.catalog.value?.first(where: { $0.id == chosen }) { model.chooseFestival(festival) }
            }
            await model.loadEvent()
            // În ordinea dată: un favorit nou intră la coada listei.
            let byID = Dictionary(uniqueKeysWithValues: (model.event.value?.artists ?? []).map { ($0.id, $0) })
            for artist in favourites.compactMap({ byID[$0] }) where !model.isFavourite(artist) {
                model.toggleFavourite(artist)
            }
        }
    }
}
#endif
