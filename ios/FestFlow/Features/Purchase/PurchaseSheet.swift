import SwiftUI

/// Cumpărarea unui bilet la un festival, de la alegerea tipului până la confirmare. Se prezintă ca foaie
/// (`.sheet`) și își aduce propria navigare. Plata este simulată și se vede: foaia nu are niciun câmp pentru
/// card sau pentru date personale și spune lângă buton că nu se încasează nimic.
struct PurchaseSheet: View {
    let festival: Festival
    /// Chemat după ce foaia s-a închis cu biletul cumpărat; cine a deschis-o duce vizitatorul la bilet.
    let onPurchased: () -> Void
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    /// Nil înseamnă primul tip de bilet, ales implicit.
    @State private var selectedOfferID: TicketOffer.ID?
    @State private var isBuying = false
    @State private var failure: String?
    /// Biletul de pe telefon dinainte de cumpărare. Modelul îl înlocuiește cu cel nou înainte să termine,
    /// iar foaia nu trebuie să sară la „ai deja bilet” cât butonul încă se învârte.
    @State private var ticketBeforePurchase: Ticket?
    @State private var purchased: Ticket?
    /// „Vezi biletul” închide întâi foaia; `onPurchased` vine abia după, ca schimbarea filei să nu se
    /// petreacă sub o foaie care încă se închide.
    @State private var showsTicketAfterClosing = false

    private var selectedOffer: TicketOffer? {
        festival.offers.first { $0.id == selectedOfferID } ?? festival.offers.first
    }

    private var heldTicket: Ticket? { isBuying ? ticketBeforePurchase : model.ticket }

    /// Adevărat cât se alege biletul și cât se așteaptă comanda; fals pe confirmare și când biletul e deja pe telefon.
    private var isChoosing: Bool {
        guard purchased == nil else { return false }
        return heldTicket?.eventID != festival.id
    }

    var body: some View {
        NavigationStack {
            // Stările se înlocuiesc una pe alta în același loc, nu una sub alta cât durează trecerea.
            ZStack { content }
                .background(Theme.background)
                .foregroundStyle(Theme.text)
                .navigationTitle(purchased == nil ? "Cumpără un bilet" : "")
                .navigationBarTitleDisplayMode(.inline)
                .toolbar { closeButton }
        }
        // O comandă pornită nu se poate abandona la jumătate: biletul ar ajunge pe telefon fără ca vizitatorul să afle.
        // Comanda durează o clipă, deci foaia o așteaptă în loc să ceară confirmarea închiderii.
        .interactiveDismissDisabled(isBuying)
        .presentationBackground(Theme.background)
        .presentationDetents([.large])
        .presentationDragIndicator(.visible)
        .sensoryFeedback(Theme.Haptic.success, trigger: purchased) { $1 != nil }
        .sensoryFeedback(Theme.Haptic.failure, trigger: failure) { $1 != nil }
        .onDisappear { if showsTicketAfterClosing { onPurchased() } }
        #if DEBUG
        .task { applyDebugState() }
        #endif
    }

    @ViewBuilder
    private var content: some View {
        if let purchased {
            PurchaseDoneView(ticket: purchased, festival: festival, showTicket: showTicket)
                .transition(.rise)
        } else if let held = heldTicket, held.eventID == festival.id {
            AlreadyHeldView(ticket: held, festival: festival, showTicket: showTicket)
                .transition(.rise)
        } else {
            offerChoice
                .transition(.rise)
        }
    }

    /// Închiderea stă în colțul obișnuit al unei foi. Cât se confirmă comanda e oprită: nu se poate închide la jumătate.
    @ToolbarContentBuilder
    private var closeButton: some ToolbarContent {
        ToolbarItem(placement: .topBarTrailing) {
            Button { dismiss() } label: { Label(isChoosing ? "Renunță" : "Gata", systemImage: Symbol.close) }
                .tint(Theme.secondaryText)
                .disabled(isBuying)
        }
    }

    // MARK: Alegerea biletului

    private var offerChoice: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                FestivalSummary(festival: festival)
                // Aici biletul de pe telefon e sigur de la alt festival: același festival are ecranul lui.
                if let held = heldTicket { ReplacementNote(ticket: held).padding(.top, Theme.Space.l) }

                SectionTitle("Alege biletul")
                VStack(alignment: .leading, spacing: Theme.Space.m) {
                    if festival.offers.isEmpty {
                        Text("Biletele nu sunt în vânzare acum.")
                            .textRole(.body)
                            .foregroundStyle(Theme.secondaryText)
                    }
                    ForEach(festival.offers) { offer in
                        OfferCard(offer: offer, isSelected: offer.id == selectedOffer?.id) {
                            selectedOfferID = offer.id
                            failure = nil
                        }
                    }
                    // Fără cantitate: biletul se leagă de telefon, deci fiecare om și-l ia pe al lui.
                    Label("Primești un singur bilet, legat de acest telefon.", systemImage: Symbol.phone)
                        .textRole(.label)
                        .foregroundStyle(Theme.secondaryText)
                }
                .disabled(isBuying)
                // Pe biletul efectiv ales: o atingere pe cel deja bifat nu schimbă nimic, deci nu vibrează.
                .sensoryFeedback(Theme.Haptic.selection, trigger: selectedOffer?.id)
            }
            .screenGutter()
            .padding(.vertical, Theme.Space.m)
        }
        .safeAreaInset(edge: .bottom) {
            if let offer = selectedOffer { checkout(offer) }
        }
    }

    /// Totalul, anunțul că plata e simulată și confirmarea, mereu la vedere sub listă.
    private func checkout(_ offer: TicketOffer) -> some View {
        ActionBar {
            HStack(alignment: .firstTextBaseline) {
                Text("Total").textRole(.heading)
                Spacer()
                PriceText(lei: offer.priceLei, role: .title)
                    .modifier(NumericChange(value: offer.priceLei))
            }
            .accessibilityElement(children: .combine)

            Label(
                "Plată simulată, pentru demo: nu se încasează nimic și nu îți cerem datele cardului.",
                systemImage: Symbol.info
            )
            .textRole(.label)
            .foregroundStyle(Theme.secondaryText)

            // Apare pe loc, fără tranziție: un rând nou într-o bară care crește în sus ar trece o clipă peste
            // nota de deasupra. Eroarea se simte oricum prin vibrație și se aude cu VoiceOver.
            if let failure {
                Label(failure, systemImage: Symbol.warning)
                    .textRole(.body)
                    .foregroundStyle(Theme.error)
            }

            // Butonul își ține lățimea cât se confirmă comanda; eticheta lui trece în indicator.
            Button { buy(offer) } label: {
                Text("Confirmă comanda · \(priceText(lei: offer.priceLei))")
                    .modifier(NumericChange(value: offer.priceLei))
            }
            .buttonStyle(.primary(isLoading: isBuying))
            .accessibilityLabel(isBuying ? "Se confirmă comanda" : "Confirmă comanda, \(priceText(lei: offer.priceLei))")
        }
    }

    private func buy(_ offer: TicketOffer) {
        guard !isBuying else { return }
        ticketBeforePurchase = model.ticket
        failure = nil
        isBuying = true
        Task {
            do {
                try await model.purchaseTicket(offer, for: festival)
                withAnimation(Theme.Motion.resolved(reduced: reduceMotion)) { purchased = model.ticket }
                AccessibilityNotification.Announcement("Comanda e confirmată. Ai bilet la \(festival.name).").post()
            } catch {
                failure = error.localizedDescription
                AccessibilityNotification.Announcement(error.localizedDescription).post()
            }
            isBuying = false
        }
    }

    private func showTicket() {
        showsTicketAfterClosing = true
        dismiss()
    }

    #if DEBUG
    /// `-FFPurchaseState done|failed|buying`, pentru capturi în Simulator, unde ecranul nu se poate atinge:
    /// `done` apasă singur „Confirmă comanda” pentru biletul ales implicit, `failed` arată eroarea „fără internet”,
    /// `buying` lasă butonul în așteptare.
    private func applyDebugState() {
        switch UserDefaults.standard.string(forKey: "FFPurchaseState") {
        case "done": if let offer = selectedOffer { buy(offer) }
        case "failed": failure = FestivalServiceError.offline.localizedDescription
        case "buying":
            ticketBeforePurchase = model.ticket
            isBuying = true
        default: break
        }
    }
    #endif
}

// MARK: - Piese

/// Despre ce festival e vorba, pe scurt: numele, serile și locul.
private struct FestivalSummary: View {
    let festival: Festival

    private static let cover = CGSize(width: 80, height: 50)

    var body: some View {
        HStack(spacing: Theme.Space.m) {
            Artwork(name: festival.artwork)
                .frame(width: Self.cover.width, height: Self.cover.height)
                .clipShape(.rect(cornerRadius: Theme.Radius.small))
            VStack(alignment: .leading, spacing: 0) {
                Text(festival.name).textRole(.heading).lineLimit(2)
                Text("\(festivalDateRange(from: festival.firstNight, to: festival.lastNight)) · \(festival.venue)")
                    .textRole(.body)
                    .foregroundStyle(Theme.secondaryText)
            }
        }
        .accessibilityElement(children: .combine)
    }
}

/// O notă despre biletul de pe telefon: un semn, ce s-a întâmplat și ce urmează.
private struct TicketNote: View {
    let systemImage: String
    let title: String
    let message: String

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Theme.Space.m) {
            Image(systemName: systemImage)
                .foregroundStyle(Theme.brand)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 0) {
                Text(title).textRole(.heading)
                Text(message)
                    .textRole(.body)
                    .foregroundStyle(Theme.secondaryText)
            }
        }
        .card()
        .accessibilityElement(children: .combine)
    }
}

/// Pe un telefon stă un singur bilet: vizitatorul află înainte de comandă că îl pierde pe cel de acum.
private struct ReplacementNote: View {
    let ticket: Ticket

    var body: some View {
        TicketNote(
            systemImage: Symbol.change,
            title: "Ai deja bilet la \(ticket.eventName)",
            message: "Cel nou îl va înlocui pe acest telefon."
        )
    }
}

/// Un tip de bilet de ales: bifa, numele cu prețul lui și ce include. Cel ales are contur roz și bifă plină,
/// deci se vede și fără culoare.
private struct OfferCard: View {
    let offer: TicketOffer
    let isSelected: Bool
    let select: () -> Void

    var body: some View {
        Button(action: select) {
            HStack(alignment: .firstTextBaseline, spacing: Theme.Space.m) {
                // Cercul gol rămâne pe loc; bifa apare peste el, ca să se vadă ce s-a ales.
                ZStack {
                    Image(systemName: Symbol.empty)
                        .foregroundStyle(Theme.outline)
                        .opacity(isSelected ? 0 : 1)
                    if isSelected {
                        Image(systemName: Symbol.done)
                            .foregroundStyle(Theme.brand)
                            .transition(.pop)
                    }
                }
                .font(Theme.TextRole.title.font)
                .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: Theme.Space.xs) {
                    HStack(alignment: .firstTextBaseline, spacing: Theme.Space.m) {
                        Text(offer.name).textRole(.heading).frame(maxWidth: .infinity, alignment: .leading)
                        PriceText(lei: offer.priceLei, role: .heading)
                    }
                    Text(offer.detail)
                        .textRole(.body)
                        .foregroundStyle(Theme.secondaryText)
                }
                .multilineTextAlignment(.leading)
            }
            .foregroundStyle(Theme.text)
            .card()
            .overlay {
                if isSelected {
                    RoundedRectangle(cornerRadius: Theme.Radius.card).strokeBorder(Theme.brand, lineWidth: 2)
                }
            }
            .contentShape(.rect(cornerRadius: Theme.Radius.card))
            .motion(value: isSelected)
        }
        .buttonStyle(PressableStyle())
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(isSelected ? .isSelected : [])
    }
}

/// Un preț care se schimbă pe loc: cifrele trec la noua valoare în loc să sară. Cu „Reducere mișcare”, cifrele
/// nu se mai rostogolesc, doar se estompează.
private struct NumericChange: ViewModifier {
    let value: Int
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func body(content: Content) -> some View {
        content
            .contentTransition(reduceMotion ? .opacity : .numericText(value: Double(value)))
            .motion(value: value)
    }
}

/// Bara de jos a foii, cu acțiunea ei. Rămâne la vedere oricât de lungă ar fi lista de deasupra.
private struct ActionBar<Content: View>: View {
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.m) { content }
            .screenGutter()
            .padding(.vertical, Theme.Space.m)
            .background(Theme.background)
            .overlay(alignment: .top) { Separator() }
            // Bara stă peste listă: la literă foarte mare ar acoperi tot ce e de ales.
            .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
    }
}

// MARK: - Bilet deja pe telefon

private struct AlreadyHeldView: View {
    let ticket: Ticket
    let festival: Festival
    let showTicket: () -> Void

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Theme.Space.l) {
                FestivalSummary(festival: festival)
                TicketNote(
                    systemImage: Symbol.confirmed,
                    title: "Ai deja bilet la acest festival",
                    message: "\(ticket.offerName ?? "Biletul") cu codul \(ticket.code) e pe acest telefon."
                )
            }
            .screenGutter()
            .padding(.vertical, Theme.Space.m)
        }
        .safeAreaInset(edge: .bottom) {
            ActionBar {
                Button("Vezi biletul", action: showTicket).buttonStyle(.primary)
            }
        }
    }
}

// MARK: - Confirmare

/// Singurul moment din aplicație cu mișcarea „accentuată”: o cumpărare încheiată merită confirmată (ghidurile Apple,
/// Feedback). Doar desenul și titlul o primesc, iar „Vezi biletul” se poate apăsa de la început.
private struct PurchaseDoneView: View {
    let ticket: Ticket
    let festival: Festival
    let showTicket: () -> Void
    @State private var hasArrived = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private static let illustrationSize: CGFloat = 150

    var body: some View {
        ScrollView {
            VStack(spacing: Theme.Space.s) {
                // Loc fix: desenul apare în el fără să împingă restul paginii.
                ZStack {
                    if hasArrived {
                        Artwork(name: Illustration.purchaseDone, contentMode: .fit).transition(.pop)
                    }
                }
                .frame(width: Self.illustrationSize, height: Self.illustrationSize)
                .padding(.vertical, Theme.Space.s)
                Text("Ai bilet!")
                    .textRole(.title)
                    .accessibilityAddTraits(.isHeader)
                    // Urcă la locul lui fără să miște restul paginii, care e deja așezat.
                    .opacity(hasArrived ? 1 : 0)
                    .offset(y: hasArrived || reduceMotion ? 0 : Theme.Motion.entranceOffset)
                Text("Comanda e confirmată. Biletul e pe acest telefon, în fila Bilet.")
                    .textRole(.body)
                    .foregroundStyle(Theme.secondaryText)
                    .multilineTextAlignment(.center)
                details.padding(.top, Theme.Space.m)
                Label("Plată simulată: nu s-a încasat nimic.", systemImage: Symbol.info)
                    .textRole(.label)
                    .foregroundStyle(Theme.secondaryText)
                    .padding(.top, Theme.Space.s)
            }
            .frame(maxWidth: .infinity)
            .screenGutter()
            .padding(.vertical, Theme.Space.m)
        }
        .safeAreaInset(edge: .bottom) {
            ActionBar {
                Button("Vezi biletul", action: showTicket).buttonStyle(.primary)
            }
        }
        .onAppear {
            guard !hasArrived else { return }
            withAnimation(Theme.Motion.resolved(Theme.Motion.emphasized, reduced: reduceMotion)) { hasArrived = true }
        }
    }

    private var details: some View {
        VStack(alignment: .leading, spacing: Theme.Space.m) {
            VStack(alignment: .leading, spacing: 0) {
                Text(ticket.offerName ?? "Bilet").textRole(.heading)
                Text("\(ticket.eventName) · \(festivalDateRange(from: festival.firstNight, to: festival.lastNight))")
                    .textRole(.body)
                    .foregroundStyle(Theme.secondaryText)
            }
            Separator()
            HStack(alignment: .firstTextBaseline) {
                Text("Codul biletului")
                    .textRole(.body)
                    .foregroundStyle(Theme.secondaryText)
                Spacer()
                Text(ticket.code)
                    .font(Theme.TextRole.heading.font.monospaced())
                    .textSelection(.enabled)
            }
        }
        .card()
        .accessibilityElement(children: .combine)
    }
}
