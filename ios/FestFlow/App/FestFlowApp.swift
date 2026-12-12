import APIClient
import OSLog
import SwiftUI

@main
struct FestFlowApp: App {
    @State private var model: AppModel
    @State private var permission = LocationPermission()

    init() {
        // Serviciul real va lua adresa de aici. Până atunci, o adresă greșită se vede măcar în jurnal.
        let log = Logger(subsystem: "FestFlow", category: "configurare")
        do {
            let configuration = try APIConfiguration(bundle: .main)
            log.info("API: \(configuration.baseURL.absoluteString, privacy: .public)")
        } catch {
            log.error("Adresa API-ului din configurare nu este validă: \(String(describing: error), privacy: .public)")
        }
        _model = State(initialValue: AppModel(service: SampleFestivalService()))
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
