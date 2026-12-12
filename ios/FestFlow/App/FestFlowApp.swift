import APIClient
import OSLog
import SwiftUI

@main
struct FestFlowApp: App {
    @State private var model: AppModel
    @State private var permission = LocationPermission()

    init() {
        #if DEBUG
        DebugLaunch.resetIfAsked()
        #endif
        let model = AppModel(service: Self.service())
        _model = State(initialValue: model)
        #if DEBUG
        DebugLaunch.prepare(model)
        #endif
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
                .environment(\.locale, .romanian)
                .tint(Theme.ticketed)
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

    var body: some View {
        TabView(selection: $tab) {
            if FeatureFlags.ticketShop {
                DiscoverScreen(showLineUp: { tab = .lineUp }, showTicket: { tab = .ticket })
                    .tabItem { Label("Festivaluri", systemImage: "sparkles") }
                    .tag(Tab.discover)
            }
            TicketScreen(showLineUp: { tab = .lineUp }, showDiscover: { tab = .discover })
                .tabItem { Label("Bilet", systemImage: "ticket") }
                .tag(Tab.ticket)
            LineUpScreen(showTicket: { tab = .ticket }, showDiscover: { tab = .discover })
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
