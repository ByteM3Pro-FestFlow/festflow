import APIClient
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

    init() {
        guard !FeatureFlags.isDemoApp else {
            _model = State(initialValue: Self.makeModel())
            return
        }
        let service = Self.service()
        let model = AppModel(service: service)
        _model = State(initialValue: model)
        guard FeatureFlags.zoneTracking, let tracking = service as? any TrackingService else { return }
        let folder = URL.applicationSupportDirectory.appending(path: "Localizare")
        let engine = LocationEngine(
            service: tracking,
            store: FileEventStore(url: folder.appending(path: "coada.jsonl")),
            stateURL: folder.appending(path: "stare.json"),
            hasTicket: { model.ticket != nil },
            onDelivery: { await model.reloadStatistics() }
        )
        // Pornește aici, nu la apariția ecranului: sistemul poate trezi aplicația în fundal, fără ecran.
        engine.start()
        _engine = State(initialValue: engine)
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
            RootView()
                .environment(model)
                .environment(permission)
                .environment(engine)
                .onChange(of: scenePhase, initial: true) { _, phase in engine?.setForeground(phase == .active) }
                .onChange(of: model.ticket) { engine?.reconsider() }
                .environment(\.locale, .romanian)
                .tint(Theme.ticketed)
        }
    }
}

struct RootView: View {
    enum Tab { case ticket, lineUp, map, recap }

    @State private var tab = Tab.ticket

    var body: some View {
        TabView(selection: $tab) {
            TicketScreen(showLineUp: { tab = .lineUp })
                .tabItem { Label("Bilet", systemImage: "ticket") }
                .tag(Tab.ticket)
            LineUpScreen(showTicket: { tab = .ticket })
                .tabItem { Label("Program", systemImage: "music.note.list") }
                .tag(Tab.lineUp)
            VenueMapScreen()
                .tabItem { Label("Harta", systemImage: "map") }
                .tag(Tab.map)
            RecapScreen()
                .tabItem { Label("Festivalul tău", systemImage: "sparkles.rectangle.stack") }
                .tag(Tab.recap)
        }
        .posterScaled()
    }
}
