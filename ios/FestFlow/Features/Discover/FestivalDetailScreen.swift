import SwiftUI

/// Pagina unui festival din catalog: ce este, ce bilete are și cine cântă. De aici se cumpără biletul
/// și se aleg favoriții, și înainte de bilet.
struct FestivalDetailScreen: View {
    let festival: Festival
    /// Deschide cumpărarea. Foaia o ține catalogul, care știe unde duce vizitatorul după aceea.
    let purchase: () -> Void
    let showLineUp: () -> Void
    let showTicket: () -> Void
    @Environment(AppModel.self) private var model
    /// Programul se încarcă separat: dacă nu vine, biletele rămân la vedere.
    @State private var lineUp: LoadState<FestivalEvent> = .loading
    /// Numele intră în bara de sus abia după ce titlul mare a ieșit din ecran, ca să nu apară de două ori.
    @State private var showsTitle = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                intro
                tickets
                program
            }
            .screenGutter()
            .padding(.top, Theme.Space.s)
            .padding(.bottom, Theme.Space.xxl)
        }
        .background(Theme.background)
        .foregroundStyle(Theme.text)
        // Acțiunea principală stă jos, la îndemâna degetului mare, oricât de lungă e lista biletelor de deasupra.
        .safeAreaInset(edge: .bottom) { actionBar }
        .navigationTitle(showsTitle ? festival.name : "")
        .navigationBarTitleDisplayMode(.inline)
        .sampleDataBadge(model.isSampleData || festival.isSimulated)
        // Pagina are o singură acțiune principală, jos: bara de file i-ar lua locul.
        .toolbar(.hidden, for: .tabBar)
        .task { await loadLineUp() }
    }

    // MARK: Prezentare

    private var intro: some View {
        VStack(alignment: .leading, spacing: 0) {
            FestivalCover(festival: festival)
            Text(festival.name)
                .textRole(.screen)
                .accessibilityAddTraits(.isHeader)
                .onGeometryChange(for: Bool.self) { $0.frame(in: .scrollView).maxY < 0 } action: { showsTitle = $0 }
                .padding(.top, Theme.Space.l)
            Text("\(festival.datesText) · \(festival.venue)")
                .textRole(.body)
                .foregroundStyle(Theme.secondaryText)
            Text(festival.tagline)
                .textRole(.body)
                .padding(.top, Theme.Space.m)
            if !festival.headliners.isEmpty {
                SectionTitle("Capete de afiș")
                Text(festival.headliners.joined(separator: " · ")).textRole(.heading)
            }
        }
    }

    // MARK: Bilete

    private var hasTicket: Bool { model.ticket?.eventID == festival.id }

    private var tickets: some View {
        VStack(alignment: .leading, spacing: 0) {
            SectionTitle("Bilete")
            if festival.offers.isEmpty {
                Text("Biletele nu sunt încă în vânzare.").textRole(.heading)
            } else {
                // Toate biletele pe un singur card, despărțite de linii.
                VStack(spacing: 0) {
                    ForEach(festival.offers) { offer in
                        OfferRow(offer: offer)
                        if offer.id != festival.offers.last?.id { Separator() }
                    }
                }
                .rowCard()
            }
            Text("Prețurile sunt inventate pentru demo, iar plata este simulată.")
                .textRole(.label)
                .foregroundStyle(Theme.secondaryText)
                .padding(.top, Theme.Space.s)
        }
    }

    /// Fără bilet și fără bilete în vânzare nu e nimic de făcut, deci nici bară. Cu bilet, bara spune starea,
    /// iar „Vezi biletul” e acțiunea secundară.
    @ViewBuilder
    private var actionBar: some View {
        if hasTicket || !festival.offers.isEmpty {
            PinnedActionBar {
                if hasTicket {
                    Label("Ai bilet la acest festival", systemImage: Symbol.confirmed)
                        .textRole(.heading)
                        .foregroundStyle(Theme.brand)
                        .frame(maxWidth: .infinity)
                    Button("Vezi biletul", action: showTicket).buttonStyle(.secondary)
                } else {
                    Button("Cumpără bilet", action: purchase).buttonStyle(.primary)
                }
            }
            .motion(value: hasTicket)
        }
    }

    // MARK: Program

    private var program: some View {
        VStack(alignment: .leading, spacing: Theme.Space.m) {
            VStack(alignment: .leading, spacing: 0) {
                SectionTitle(text: "Program") {
                    if let event = lineUp.value {
                        Text(summary(of: event)).textRole(.body)
                    }
                }
                favourites
            }
            // Suprapuse, nu una sub alta: cât timp una se estompează și cealaltă apare, nu se împing.
            ZStack(alignment: .topLeading) {
                switch lineUp {
                case .loading:
                    loadingNights
                case .failed(let message):
                    LoadFailureView(message: message) { await loadLineUp() }
                case .loaded(let event):
                    LazyVStack(alignment: .leading, spacing: Theme.Space.m) {
                        ForEach(event.nights) { NightCard(night: $0) }
                    }
                    .transition(.rise)
                }
            }
        }
        // Programul sosește după pagină: ia locul formei de încărcare, nu apare dintr-odată.
        .motion(value: LineUpPhase(lineUp))
    }

    /// Forma programului cât se încarcă, în locul unui indicator singur.
    private var loadingNights: some View {
        LoadingView(label: "Se încarcă programul") {
            VStack(spacing: 0) {
                LoadingLine(width: 140).frame(maxWidth: .infinity, alignment: .leading).padding(.vertical, Theme.Space.l)
                ForEach(0..<4, id: \.self) { _ in LoadingRow() }
            }
            .rowCard()
        }
    }

    /// Favoriții țin de un singur festival: cel de pe bilet. Fără bilet, de cel ales aici.
    @ViewBuilder
    private var favourites: some View {
        if model.canChoose(festival) {
            Button("Alege-ți favoriții") {
                model.chooseFestival(festival)
                showLineUp()
            }
            .buttonStyle(.secondary)
        } else if let eventName = model.ticket?.eventName {
            Text("Fila Program urmează festivalul de pe biletul tău, \(eventName).")
                .textRole(.body)
                .foregroundStyle(Theme.secondaryText)
        }
    }

    /// „4 seri · 52 de concerte”
    private func summary(of event: FestivalEvent) -> String {
        let performances = event.nights.reduce(0) { $0 + $1.performances.count }
        return "\(counted(event.nights.count, one: "seară", many: "seri")) · \(counted(performances, one: "concert", many: "concerte"))"
    }

    private func loadLineUp() async {
        if lineUp.value == nil { lineUp = .loading }
        do {
            lineUp = .loaded(try await model.lineUp(of: festival))
        } catch {
            // SwiftUI anulează încărcarea când pagina dispare; asta nu e o eroare de arătat.
            let cancelled = Task.isCancelled || error is CancellationError || (error as? URLError)?.code == .cancelled
            guard !cancelled, lineUp.value == nil else { return }
            lineUp = .failed(error.localizedDescription)
        }
    }
}

/// Ce fel de conținut arată programul. Se animă trecerea de la un fel la altul, nu și reîncărcarea aceluiași program.
private enum LineUpPhase: Hashable {
    case loading, failed, loaded

    init(_ state: LoadState<FestivalEvent>) {
        switch state {
        case .loading: self = .loading
        case .failed: self = .failed
        case .loaded: self = .loaded
        }
    }
}

/// Bara de jos cu acțiunea principală, peste conținutul care derulează. Fundalul ei coboară și sub bara de file,
/// ca lista să nu se vadă printre ele. La literă foarte mare se oprește din creștere, altfel ar acoperi pagina.
private struct PinnedActionBar<Content: View>: View {
    @ViewBuilder let content: Content

    var body: some View {
        VStack(spacing: Theme.Space.m) { content }
            .screenGutter()
            .padding(.vertical, Theme.Space.m)
            .background(Theme.background)
            .overlay(alignment: .top) { Separator() }
            .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
    }
}

/// Un tip de bilet, pe rândul lui: ce include și cât costă. La litere foarte mari, prețul trece sub nume.
private struct OfferRow: View {
    let offer: TicketOffer
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        let layout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: Theme.Space.s))
            : AnyLayout(HStackLayout(alignment: .center, spacing: Theme.Space.m))
        layout {
            VStack(alignment: .leading, spacing: 0) {
                Text(offer.name).textRole(.heading)
                Text(offer.detail).textRole(.body).foregroundStyle(Theme.secondaryText)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            PriceText(lei: offer.priceLei, role: .heading)
        }
        .padding(.vertical, Theme.Space.m)
        .frame(minHeight: ListRow<EmptyView>.minHeight)
        .accessibilityElement(children: .combine)
    }
}

/// O seară din program, doar de citit: favoriții se aleg în fila Program.
private struct NightCard: View {
    let night: FestivalNight

    var body: some View {
        // Ca în fila Program: concertele de după miezul nopții țin de seara în care a început programul.
        let midnight = Calendar.festival.date(byAdding: .day, value: 1, to: night.date) ?? night.date
        let late = night.performances.filter { $0.start >= midnight }
        VStack(alignment: .leading, spacing: 0) {
            Text(night.date.longDayText)
                .textRole(.heading)
                .accessibilityAddTraits(.isHeader)
                .padding(.vertical, Theme.Space.l)
            ForEach(night.performances.filter { $0.start < midnight }) { PerformanceLine(performance: $0) }
            if !late.isEmpty {
                SectionTitle("După miezul nopții")
                ForEach(late) { PerformanceLine(performance: $0) }
            }
        }
        .rowCard()
    }
}

/// Un concert: ora și artistul, cu linia de deasupra lui.
private struct PerformanceLine: View {
    let performance: Performance

    var body: some View {
        VStack(spacing: 0) {
            Separator()
            HStack(alignment: .firstTextBaseline, spacing: Theme.Space.m) {
                Text(performance.start.clockText)
                    .textRole(.time)
                    .foregroundStyle(Theme.secondaryText)
                    .frame(minWidth: 44, alignment: .leading)
                Text(performance.artist.name).textRole(.lead)
                Spacer(minLength: 0)
            }
            .frame(minHeight: ListRow<EmptyView>.minHeight)
        }
        .accessibilityElement(children: .combine)
    }
}
