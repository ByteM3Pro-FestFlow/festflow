import APIClient
import LocationCore
import OSLog
import SwiftUI
import SyncQueue

@main
struct FestFlowApp: App {
    @Environment(\.scenePhase) private var scenePhase
    @State private var model: AppModel
    @State private var permission = LocationPermission()
    /// Nil cât aplicația merge cu datele din ea: atunci nu se urmărește nimic.
    @State private var engine: LocationEngine?
    /// Nil când nu se urmărește nimic: fără poziții nu există activări din apropiere de anunțat.
    @State private var notifier: ActivationNotifier?
    /// Activările marcate cu „Mă interesează”; nil odată cu `notifier`.
    @State private var interests: ActivationInterests?

    init() {
        #if DEBUG
        DebugLaunch.resetIfAsked()
        #endif
        guard !FeatureFlags.isDemoApp else {
            _model = State(initialValue: Self.makeModel())
            return
        }
        let service = Self.service()
        let model = AppModel(service: service)
        _model = State(initialValue: model)
        #if DEBUG
        DebugLaunch.prepare(model)
        #endif
        guard FeatureFlags.zoneTracking, let tracking = service as? any TrackingService else { return }
        let notifier = FeatureFlags.nearbyActivations ? ActivationNotifier() : nil
        _notifier = State(initialValue: notifier)
        let interests = notifier != nil && FeatureFlags.interestNudges ? ActivationInterests() : nil
        _interests = State(initialValue: interests)
        let folder = URL.applicationSupportDirectory.appending(path: "Localizare")
        let engine = LocationEngine(
            // După golirea serii serverul a uitat și biletul, și favoriții: modelul îi trimite din nou.
            service: ObservedTrackingService(tracking) { model.serverForgotDevice() },
            store: FileEventStore(url: folder.appending(path: "coada.jsonl")),
            stateURL: folder.appending(path: "stare.json"),
            hasTicket: { model.ticket != nil },
            onDelivery: { await model.reloadStatistics() },
            activations: notifier?.activations ?? [],
            onNearby: { notifier?.announce($0) },
            interests: interests.flatMap { interests in
                guard let notifier, let api = service as? APIFestivalService else { return nil }
                return LocationEngine.InterestSource(
                    deviceID: api.deviceID,
                    interests: { interests.interests(evening: $0, among: notifier.places) },
                    crowd: {
                        await model.refreshCrowding()
                        guard let crowding = model.crowding else { return nil }
                        return .init(
                            loads: crowding.zones.compactMapValues(\.load), asOf: crowding.asOf,
                            queues: Array(model.queues.values))
                    },
                    onNudge: { notifier.announce($0) }
                )
            },
            approachZones: FeatureFlags.approachZones ? ApproachZone.bundled : []
        )
        // Pornește aici, nu la apariția ecranului: sistemul poate trezi aplicația în fundal, fără ecran.
        engine.start()
        _engine = State(initialValue: engine)
        if FeatureFlags.demoNotification, let notifier {
            // Doar pentru demo: la semnalul punții, activarea cea mai apropiată de unde e telefonul acum.
            DemoTrigger.observe { notifier.announceNearest(to: engine.lastKnownPosition ?? engine.venueCenter) }
        }
    }

    static func makeModel(defaults: UserDefaults = .standard) -> AppModel {
        FeatureFlags.isDemoApp ? .demo(defaults: defaults) : AppModel(service: service(), defaults: defaults)
    }

    /// Cu token în configurare, datele vin de la server; fără el, din aplicație.
    private static func service() -> any FestivalService {
        let log = Logger(subsystem: "FestFlow", category: "configurare")
        do {
            let configuration = try APIConfiguration(bundle: .main)
            guard configuration.token != nil else {
                log.info("Fără API_TOKEN: aplicația folosește datele demo.")
                return SampleFestivalService()
            }
            log.info("API: \(configuration.baseURL.absoluteString, privacy: .public)")
            return APIFestivalService(client: Client(configuration: configuration))
        } catch {
            log.error("Adresa API-ului din configurare nu este validă: \(String(describing: error), privacy: .public)")
            return SampleFestivalService()
        }
    }

    var body: some Scene {
        WindowGroup {
            // Cine are deja bilet pornește de la el; ceilalți, de la festivaluri.
            RootView(initialTab: initialTab)
                .environment(model)
                .environment(permission)
                .environment(engine)
                .environment(notifier)
                .environment(interests)
                .onChange(of: scenePhase, initial: true) { _, phase in
                    engine?.setForeground(phase == .active)
                    if phase == .active { Task { await notifier?.refresh() } }
                }
                .onChange(of: model.ticket) { engine?.reconsider() }
                .environment(\.locale, .romanian)
                .tint(Theme.brand)
        }
    }

    private var initialTab: RootView.Tab {
        #if DEBUG
        if let tab = DebugLaunch.tab { return tab }
        #endif
        return model.ticket == nil && FeatureFlags.ticketShop ? .discover : .ticket
    }
}

struct RootView: View {
    enum Tab: String { case discover, ticket, lineUp, map, recap }

    @State private var tab: Tab

    init(initialTab: Tab = .ticket) {
        _tab = State(initialValue: initialTab)
    }
    @Environment(ActivationNotifier.self) private var notifier: ActivationNotifier?

    var body: some View {
        TabView(selection: $tab) {
            if FeatureFlags.ticketShop {
                DiscoverScreen(showLineUp: { tab = .lineUp }, showTicket: { tab = .ticket })
                    .tabItem { Label("Festivaluri", systemImage: Symbol.festivals) }
                    .tag(Tab.discover)
            }
            TicketScreen(showLineUp: { tab = .lineUp }, showDiscover: { tab = .discover })
                .tabItem { Label("Bilet", systemImage: Symbol.ticket) }
                .tag(Tab.ticket)
            LineUpScreen(showTicket: { tab = .ticket }, showDiscover: { tab = .discover })
                .tabItem { Label("Program", systemImage: Symbol.lineUp) }
                .tag(Tab.lineUp)
            VenueMapScreen()
                .tabItem { Label("Harta", systemImage: Symbol.map) }
                .tag(Tab.map)
            RecapScreen()
                // Titlul ecranului e întreg, „Festivalul tău”; eticheta filei e scurtă, ca toate cinci să încapă pe 375 pt.
                .tabItem { Label("Al tău", systemImage: Symbol.recap) }
                .tag(Tab.recap)
        }
        .posterScaled()
        // O notificare apăsată deschide harta, cu activarea marcată; și când apăsarea a pornit aplicația.
        .onChange(of: notifier?.openings ?? 0, initial: true) { _, openings in
            if openings > 0 { tab = .map }
        }
    }
}
