import SwiftUI

extension View {
    /// Titlul unei file: titlul mare al sistemului, cu eticheta „Date simulate” în dreapta lui, pe același loc
    /// în toate filele. Se pune pe conținutul unui `NavigationStack`. La derulare, conținutul trece pe sub bara
    /// sistemului, nu pe sub ceas și baterie.
    func screenTitle(_ title: String, isSampleData: Bool) -> some View {
        navigationTitle(title)
            .toolbarTitleDisplayMode(.inlineLarge)
            .sampleDataBadge(isSampleData)
            .background(Theme.background)
            .foregroundStyle(Theme.text)
    }

    /// „Date simulate” în dreapta barei de sus, pe o pagină care are deja titlul ei (pagina unui festival).
    func sampleDataBadge(_ isSampleData: Bool) -> some View {
        toolbar { if isSampleData { SampleDataToolbarItem() } }
    }
}

/// „Date simulate” în bara de sus, fără fundalul de sticlă pe care iOS 26 îl pune butoanelor din bară:
/// eticheta nu e un buton.
private struct SampleDataToolbarItem: ToolbarContent {
    @ToolbarContentBuilder var body: some ToolbarContent {
        if #available(iOS 26.0, *) {
            ToolbarItem(placement: .topBarTrailing) { SampleDataBadge() }.sharedBackgroundVisibility(.hidden)
        } else {
            ToolbarItem(placement: .topBarTrailing) { SampleDataBadge() }
        }
    }
}
