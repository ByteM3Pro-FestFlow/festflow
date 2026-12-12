import SwiftUI

/// Fila „Festivaluri”: catalogul din care vizitatorul alege un festival și își cumpără biletul.
struct DiscoverScreen: View {
    /// Deschide fila „Program”, după ce un festival a fost ales.
    let showLineUp: () -> Void
    /// Deschide fila „Bilet”, după o cumpărare.
    let showTicket: () -> Void
    @Environment(AppModel.self) private var model
    @State private var path: [Festival] = []
    /// Foaia de cumpărare stă aici, nu pe pagina festivalului: după cumpărare catalogul închide tot drumul deodată.
    @State private var purchasing: Festival?
    #if DEBUG
    @State private var didApplyLaunchArguments = false
    #endif

    var body: some View {
        NavigationStack(path: $path) {
            catalog
                // Titlul nu se vede pe listă, dar dă numele butonului „înapoi” de pe pagina festivalului.
                .navigationTitle("Festivaluri")
                .toolbar(.hidden, for: .navigationBar)
                .navigationDestination(for: Festival.self) { festival in
                    FestivalDetailScreen(
                        festival: festival,
                        purchase: { purchasing = festival },
                        showLineUp: showLineUp,
                        showTicket: showTicket
                    )
                }
        }
        .sheet(item: $purchasing) { festival in
            PurchaseSheet(festival: festival, onPurchased: finishPurchase)
        }
        .task {
            await model.loadCatalog()
            #if DEBUG
            applyLaunchArguments()
            #endif
        }
    }

    private var catalog: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Theme.Space.xl) {
                ScreenHeader(title: "Festivaluri", isSampleData: model.isSampleData)
                switch model.catalog {
                case .loading: ProgressView("Se încarcă festivalurile").frame(maxWidth: .infinity)
                case .failed(let message): LoadFailureView(message: message) { await model.loadCatalog() }
                case .loaded(let festivals) where festivals.isEmpty:
                    EmptyStateView(
                        illustration: Illustration.chooseFestival,
                        title: "Niciun festival",
                        message: "Deocamdată nu e niciun festival cu bilete. Trage în jos ca să verifici din nou."
                    ) { EmptyView() }
                case .loaded(let festivals):
                    LazyVStack(alignment: .leading, spacing: Theme.Space.xxl) {
                        ForEach(festivals) { festival in
                            NavigationLink(value: festival) { FestivalCard(festival: festival) }
                                .buttonStyle(.plain)
                                .accessibilityHint("Deschide pagina festivalului")
                        }
                    }
                }
            }
            .padding(.horizontal, Theme.gutter)
            .padding(.vertical, Theme.Space.m)
        }
        .refreshable { await model.loadCatalog() }
        .background(Theme.background)
        .foregroundStyle(Theme.text)
    }

    /// Biletul e pe telefon: catalogul revine la listă, iar vizitatorul ajunge la bilet.
    private func finishPurchase() {
        purchasing = nil
        path.removeAll()
        showTicket()
    }

    #if DEBUG
    /// `-FFFestival` și `-FFPurchase` din `DebugLaunch`. O singură dată: `.task` rulează iar la fiecare
    /// întoarcere în filă, iar pagina nu trebuie să se redeschidă peste ce a ales vizitatorul.
    private func applyLaunchArguments() {
        guard !didApplyLaunchArguments,
              let festival = model.catalog.value?.first(where: { $0.id == DebugLaunch.festivalID })
        else { return }
        didApplyLaunchArguments = true
        path = [festival]
        if DebugLaunch.opensPurchase { purchasing = festival }
    }
    #endif
}

/// Un festival din catalog: coperta, apoi tot ce ajută la alegere, de la date la cel mai mic preț.
private struct FestivalCard: View {
    let festival: Festival
    @Environment(AppModel.self) private var model

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.m) {
            FestivalCover(festival: festival)
            VStack(alignment: .leading, spacing: Theme.Space.s) {
                // Tot rândul pentru nume, ca să încapă pe unul singur; eticheta stă lângă date.
                Text(festival.name)
                    .poster(40)
                    .lineLimit(2)
                    .minimumScaleFactor(0.7)
                    .multilineTextAlignment(.leading)
                HStack(alignment: .firstTextBaseline, spacing: Theme.Space.m) {
                    Text("\(festival.datesText) · \(festival.venue)")
                        .font(.subheadline.weight(.semibold))
                        .multilineTextAlignment(.leading)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    tag
                }
                Text(festival.tagline)
                    .font(.subheadline)
                    .foregroundStyle(Theme.secondaryText)
                    .multilineTextAlignment(.leading)
                if !festival.headliners.isEmpty {
                    // Ca pe un afiș: numele mari, unul după altul.
                    Text(festival.headliners.joined(separator: " · "))
                        .poster(20, relativeTo: .headline)
                        .multilineTextAlignment(.leading)
                        .lineLimit(2)
                }
                if let lowest = festival.lowestPriceLei {
                    HStack(alignment: .firstTextBaseline, spacing: Theme.Space.xs) {
                        Text("de la")
                            .font(.subheadline)
                            .foregroundStyle(Theme.secondaryText)
                        PriceText(lei: lowest, size: 28)
                    }
                }
            }
        }
        .contentShape(.rect)
        // Un singur element pentru VoiceOver, citit ca o propoziție, nu bucată cu bucată.
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(spokenSummary)
    }

    @ViewBuilder
    private var tag: some View {
        if model.ticket?.eventID == festival.id {
            TagLabel(text: "Ai bilet")
        } else if model.chosenEventID == festival.id {
            TagLabel(text: "Ales", color: Theme.open)
        }
    }

    private var spokenSummary: String {
        var parts = [festival.name]
        if model.ticket?.eventID == festival.id {
            parts.append("ai bilet")
        } else if model.chosenEventID == festival.id {
            parts.append("ales")
        }
        parts.append("\(festival.datesText), \(festival.venue)")
        parts.append(festival.tagline)
        if !festival.headliners.isEmpty { parts.append("Cu \(festival.headliners.joined(separator: ", "))") }
        if let lowest = festival.lowestPriceLei { parts.append("Bilete de la \(priceText(lei: lowest))") }
        // Descrierea se termină deja cu punct; fără el nu se aude „punct punct”.
        return parts.map { $0.trimmingCharacters(in: CharacterSet(charactersIn: ". ")) }.joined(separator: ". ")
    }
}

extension Festival {
    /// „10–13 iulie 2025”. Catalogul are festivaluri din ani diferiți, deci anul se vede mereu.
    var datesText: String {
        let year = Calendar.festival.component(.year, from: lastNight)
        return "\(festivalDateRange(from: firstNight, to: lastNight)) \(year)"
    }

    /// Cel mai ieftin bilet; nil cât nu e niciunul în vânzare.
    var lowestPriceLei: Int? { offers.map(\.priceLei).min() }
}
