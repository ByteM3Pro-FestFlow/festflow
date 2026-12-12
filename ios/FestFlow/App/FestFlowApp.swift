import APIClient
import OSLog
import SwiftUI

@main
struct FestFlowApp: App {
    @State private var model: AppModel
    @State private var permission = LocationPermission()

    init() {
        _model = State(initialValue: Self.makeModel())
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
