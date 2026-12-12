import SwiftUI

/// Fila „Festivaluri”: catalogul din care vizitatorul alege un festival și își cumpără biletul.
struct DiscoverScreen: View {
    /// Deschide fila „Program”, după ce un festival a fost ales.
    let showLineUp: () -> Void
    /// Deschide fila „Bilet”, după o cumpărare.
    let showTicket: () -> Void
    @Environment(AppModel.self) private var model
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var path: [Festival] = []
    /// Foaia de cumpărare stă aici, nu pe pagina festivalului: după cumpărare catalogul închide tot drumul deodată.
    @State private var purchasing: Festival?
    /// Leagă coperta din card de pagina festivalului: pagina crește din coperta atinsă.
    @Namespace private var covers
    #if DEBUG
    @State private var didApplyLaunchArguments = false
    #endif

    var body: some View {
        NavigationStack(path: $path) {
            catalog
                // Titlul mare al sistemului; dă și numele butonului „înapoi” de pe pagina festivalului.
                .screenTitle("Festivaluri", isSampleData: model.isSampleData)
                .navigationDestination(for: Festival.self) { festival in
                    FestivalDetailScreen(
                        festival: festival,
                        purchase: { purchasing = festival },
                        showLineUp: showLineUp,
                        showTicket: showTicket
                    )
                    // Arată de unde a venit pagina. Cu „Reducere mișcare”, rămâne trecerea obișnuită, fără mărire.
                    .zoomTransition(from: festival.id, in: covers, isEnabled: !reduceMotion)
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
                // Fără animație pe schimbarea în sine: la pornire, lista sosește odată cu așezarea finală a
                // ecranului și ar porni îngustă. Cardurile intră singure, prin `appears`.
                switch model.catalog {
                case .loading: loadingCards
                case .failed(let message):
                    LoadFailureView(message: message) { await model.loadCatalog() }
                        .containerRelativeFrame(.vertical) { height, _ in height * 0.7 }
                case .loaded(let festivals) where festivals.isEmpty:
                    EmptyStateView(
                        illustration: Illustration.chooseFestival,
                        title: "Niciun festival",
                        message: "Deocamdată nu e niciun festival cu bilete. Trage în jos ca să verifici din nou."
                    ) { EmptyView() }
                case .loaded(let festivals): cards(festivals)
                }
            }
            .screenGutter()
            .padding(.vertical, Theme.Space.m)
        }
        .refreshable { await model.loadCatalog() }
    }

    private func cards(_ festivals: [Festival]) -> some View {
        // Nu leneș: catalogul are câteva festivaluri, iar așa fiecare card intră o singură dată, când sosește
        // lista, nu din nou de fiecare dată când revine în ecran la derulare.
        VStack(alignment: .leading, spacing: Theme.Space.xl) {
            ForEach(Array(festivals.enumerated()), id: \.element.id) { index, festival in
                NavigationLink(value: festival) { FestivalCard(festival: festival, covers: covers) }
                    .buttonStyle(PressableStyle())
                    .accessibilityHint("Deschide pagina festivalului")
                    .appears(order: index)
            }
        }
    }

    /// Forma catalogului cât se încarcă, în locul unui indicator singur pe un ecran gol: coperta și cele două rânduri.
    private var loadingCards: some View {
        VStack(alignment: .leading, spacing: Theme.Space.xl) {
            ForEach(0..<2, id: \.self) { _ in
                VStack(alignment: .leading, spacing: Theme.Space.m) {
                    LoadingCover()
                    LoadingLine(width: 200)
                    LoadingLine(width: 160)
                }
            }
        }
        .loadingPlaceholder()
        // Formele nu spun nimic cu VoiceOver; se aude doar că lista se încarcă.
        .accessibilityRepresentation { ProgressView("Se încarcă festivalurile") }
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

/// Un festival din catalog, mereu în aceeași ordine: coperta, sub ea numele cu starea lui, apoi datele și locul.
/// Pe copertă nu stă niciun text.
private struct FestivalCard: View {
    let festival: Festival
    /// De aici pornește trecerea spre pagina festivalului.
    var covers: Namespace.ID? = nil
    @Environment(AppModel.self) private var model

    private enum Status: Hashable { case ticketed, chosen }

    private var status: Status? {
        if model.ticket?.eventID == festival.id { return .ticketed }
        if model.chosenEventID == festival.id { return .chosen }
        return nil
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.m) {
            FestivalCover(festival: festival)
                .zoomTransitionSource(id: festival.id, in: covers)
            VStack(alignment: .leading, spacing: Theme.Space.xs) {
                HStack(alignment: .firstTextBaseline, spacing: Theme.Space.m) {
                    Text(festival.name)
                        .textRole(.title)
                        .foregroundStyle(Theme.text)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    tag
                }
                // Eticheta se schimbă de obicei cât cardul nu e la vedere; dacă se vede, apare pe loc, nu sare.
                .motion(value: status)
                Text("\(festival.datesText) · \(festival.venue)")
                    .textRole(.body)
                    .foregroundStyle(Theme.secondaryText)
            }
            .multilineTextAlignment(.leading)
            // În eticheta linkului, textele primeau mai puțin loc decât le trebuie: la litere mari, numele se tăia
            // cu „…” în loc să treacă pe rândul următor. Așa coloana ia toată înălțimea.
            .fixedSize(horizontal: false, vertical: true)
        }
        .contentShape(.rect)
        // Un singur element pentru VoiceOver, citit ca o propoziție, nu bucată cu bucată.
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(spokenSummary)
    }

    @ViewBuilder
    private var tag: some View {
        if status == .ticketed {
            Chip(text: "Ai bilet", symbol: Symbol.ticket, kind: .ticket).transition(.pop)
        } else if status == .chosen {
            Chip(text: "Ales", symbol: Symbol.favouriteOn).transition(.pop)
        }
    }

    /// „Beach, Please! 2025. Ai bilet. 10–13 iulie 2025, Costinești”
    private var spokenSummary: String {
        var parts = [festival.name]
        if status == .ticketed {
            parts.append("Ai bilet")
        } else if status == .chosen {
            parts.append("Ales")
        }
        parts.append("\(festival.datesText), \(festival.venue)")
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

// Trecerea „zoom” dintre card și pagina festivalului există doar din iOS 18; pe iOS 17 rămâne trecerea obișnuită.
// Mărirea o face sistemul, nu are durate sau arcuri proprii de pus în `Theme.Motion`.
private extension View {
    /// Coperta din card, de unde crește pagina. Colțurile sunt ale copertei, ca trecerea să nu înceapă dintr-un dreptunghi.
    @ViewBuilder
    func zoomTransitionSource(id: some Hashable, in namespace: Namespace.ID?) -> some View {
        if let namespace {
            if #available(iOS 18, *) {
                matchedTransitionSource(id: id, in: namespace) { $0.clipShape(.rect(cornerRadius: Theme.Radius.card)) }
            } else {
                self
            }
        } else {
            self
        }
    }

    /// Pagina care crește din coperta cu același `id`.
    @ViewBuilder
    func zoomTransition(from id: some Hashable, in namespace: Namespace.ID, isEnabled: Bool) -> some View {
        if isEnabled {
            if #available(iOS 18, *) {
                navigationTransition(.zoom(sourceID: id, in: namespace))
            } else {
                self
            }
        } else {
            self
        }
    }
}
