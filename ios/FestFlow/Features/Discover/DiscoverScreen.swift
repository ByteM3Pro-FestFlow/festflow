import SwiftUI

/// Fila „Festivaluri”: catalogul din care vizitatorul alege un festival și își cumpără biletul.
struct DiscoverScreen: View {
    /// Deschide fila „Program”, după ce un festival a fost ales.
    let showLineUp: () -> Void
    /// Deschide fila „Bilet”, după o cumpărare.
    let showTicket: () -> Void
    @Environment(AppModel.self) private var model
    @State private var purchasing: Festival?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Theme.Space.xl) {
                ScreenHeader(title: "Festivaluri", isSampleData: model.isSampleData)
                switch model.catalog {
                case .loading: ProgressView("Se încarcă festivalurile").frame(maxWidth: .infinity)
                case .failed(let message): LoadFailureView(message: message) { await model.loadCatalog() }
                case .loaded(let festivals):
                    ForEach(festivals) { festival in
                        Text(festival.name).poster(38)
                    }
                }
            }
            .padding(.horizontal, Theme.gutter)
            .padding(.vertical, Theme.Space.m)
        }
        .background(Theme.background)
        .foregroundStyle(Theme.text)
        .sheet(item: $purchasing) { festival in
            PurchaseSheet(festival: festival, onPurchased: showTicket)
        }
        .task {
            await model.loadCatalog()
            #if DEBUG
            if DebugLaunch.opensPurchase {
                purchasing = model.catalog.value?.first { $0.id == DebugLaunch.festivalID }
            }
            #endif
        }
    }
}
