import SwiftUI

/// Cumpărarea unui bilet la un festival, de la alegerea tipului până la confirmare. Se prezintă ca foaie
/// (`.sheet`) și își aduce propria navigare. Plata este simulată.
struct PurchaseSheet: View {
    let festival: Festival
    /// Chemat după ce foaia s-a închis cu biletul cumpărat; cine a deschis-o duce vizitatorul la bilet.
    let onPurchased: () -> Void
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Text(festival.name)
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) { Button("Închide") { dismiss() } }
                }
        }
    }
}
