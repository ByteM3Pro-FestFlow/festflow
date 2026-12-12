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
    @Environment(\.dynamicTypeSize) private var typeSize
    /// Programul se încarcă separat: dacă nu vine, biletele rămân la vedere.
    @State private var lineUp: LoadState<FestivalEvent> = .loading
    /// Numele intră în bara de sus abia după ce titlul mare a ieșit din ecran, ca să nu apară de două ori.
    @State private var showsTitle = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Theme.Space.xxl) {
                intro
                tickets
                program
            }
            .padding(.horizontal, Theme.gutter)
            .padding(.top, Theme.Space.s)
            .padding(.bottom, Theme.Space.xxl)
        }
        .background(Theme.background)
        .foregroundStyle(Theme.text)
        // Acțiunea principală stă jos, la îndemâna degetului mare, oricât de lungă e lista biletelor de deasupra.
        .safeAreaInset(edge: .bottom) { actionBar }
        .navigationTitle(showsTitle ? festival.name : "")
        .navigationBarTitleDisplayMode(.inline)
        .task { await loadLineUp() }
    }

    // MARK: Prezentare

    private var intro: some View {
        VStack(alignment: .leading, spacing: Theme.Space.m) {
            FestivalCover(festival: festival)
            // Tot rândul pentru nume: rupt în mai multe, litera de afiș lasă goluri mari între rânduri.
            // Aici numele se vede întreg; doar unul foarte lung se micșorează.
            Text(festival.name)
                .poster(46, relativeTo: .largeTitle)
                .lineLimit(3)
                .minimumScaleFactor(0.7)
                .accessibilityAddTraits(.isHeader)
                .onGeometryChange(for: Bool.self) { $0.frame(in: .scrollView).maxY < 0 } action: { showsTitle = $0 }
            HStack(alignment: .firstTextBaseline, spacing: Theme.Space.m) {
                Text("\(festival.datesText) · \(festival.venue)")
                    .font(.headline)
                    .frame(maxWidth: .infinity, alignment: .leading)
                if model.isSampleData || festival.isSimulated { SampleDataBadge() }
            }
            Text(festival.tagline)
                .foregroundStyle(Theme.secondaryText)
        }
    }

    // MARK: Bilete

    private var hasTicket: Bool { model.ticket?.eventID == festival.id }

    private var tickets: some View {
        VStack(alignment: .leading, spacing: Theme.Space.m) {
            SectionTitle(text: "Bilete")
            ForEach(festival.offers) { OfferCard(offer: $0) }
            ticketStatus.padding(.top, Theme.Space.s)
            Text("Prețurile sunt inventate pentru demo, iar plata este simulată.")
                .font(.footnote)
                .foregroundStyle(Theme.secondaryText)
        }
        .motion(value: hasTicket)
    }

    /// Starea stă lângă bilete; butonul ei, în bara de jos.
    @ViewBuilder
    private var ticketStatus: some View {
        if hasTicket {
            Label("Ai bilet la acest festival", systemImage: "checkmark.seal.fill")
                .font(.headline)
                .foregroundStyle(Theme.ticketed)
        } else if festival.offers.isEmpty {
            Text("Biletele nu sunt încă în vânzare.")
                .font(.headline)
        }
    }

    /// Fără bilet și fără bilete în vânzare nu e nimic de făcut, deci nici bară.
    @ViewBuilder
    private var actionBar: some View {
        if hasTicket || !festival.offers.isEmpty {
            PinnedActionBar {
                // Suprapuse: un buton îl înlocuiește pe celălalt pe loc, cu o estompare.
                ZStack {
                    if hasTicket {
                        Button("Vezi biletul", action: showTicket)
                    } else {
                        Button("Cumpără bilet", action: purchase)
                    }
                }
                .buttonStyle(PrimaryButtonStyle())
                .motion(value: hasTicket)
            }
        }
    }

    // MARK: Program

    private var program: some View {
        // La litere foarte mari, rezumatul trece sub titlu, ca prețul în cardul unui bilet: alături, s-ar
        // strânge într-o coloană îngustă.
        let header = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: Theme.Space.xs))
            : AnyLayout(HStackLayout(alignment: .firstTextBaseline, spacing: Theme.Space.m))
        return VStack(alignment: .leading, spacing: Theme.Space.m) {
            header {
                SectionTitle(text: "Program")
                Spacer(minLength: 0)
                if let event = lineUp.value {
                    Text(summary(of: event))
                        .font(.subheadline)
                        .foregroundStyle(Theme.secondaryText)
                }
            }
            favourites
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
        VStack(alignment: .leading, spacing: Theme.Space.m) {
            ForEach(0..<2, id: \.self) { _ in NightCard(night: .lineUpPlaceholder) }
        }
        .loadingPlaceholder()
        // Formele nu spun nimic cu VoiceOver; se aude doar că programul se încarcă.
        .accessibilityRepresentation { ProgressView("Se încarcă programul") }
    }

    /// Favoriții țin de un singur festival: cel de pe bilet. Fără bilet, de cel ales aici.
    @ViewBuilder
    private var favourites: some View {
        if model.canChoose(festival) {
            Button("Alege-ți favoriții") {
                model.chooseFestival(festival)
                showLineUp()
            }
            .buttonStyle(SecondaryButtonStyle())
        } else if let eventName = model.ticket?.eventName {
            Text("Fila Program urmează festivalul de pe biletul tău, \(eventName).")
                .font(.subheadline)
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
        VStack(alignment: .leading, spacing: Theme.Space.m) { content }
            .padding(.horizontal, Theme.gutter)
            .padding(.vertical, Theme.Space.m)
            .background(Theme.background)
            .overlay(alignment: .top) { Rectangle().fill(Theme.line).frame(height: 1) }
            .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
    }
}

private extension FestivalNight {
    /// O seară inventată, cu nume de lungimi obișnuite: cât se încarcă programul, se vede doar forma ei.
    static let lineUpPlaceholder = FestivalNight(
        id: "placeholder",
        date: .now,
        performances: ["Primul artist", "Al doilea artist", "Al treilea", "Al patrulea artist"].enumerated().map { index, name in
            Performance(
                id: "placeholder-\(index)",
                artist: Artist(id: "placeholder-\(index)", name: name),
                stage: "",
                stageZoneID: "",
                start: .now,
                end: .now
            )
        }
    )
}

private struct SectionTitle: View {
    let text: String

    var body: some View {
        Text(text)
            .poster(34)
            .accessibilityAddTraits(.isHeader)
    }
}

/// Un tip de bilet: ce include și cât costă. La litere foarte mari, prețul trece sub nume.
private struct OfferCard: View {
    let offer: TicketOffer
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        let layout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: Theme.Space.s))
            : AnyLayout(HStackLayout(alignment: .firstTextBaseline, spacing: Theme.Space.m))
        layout {
            VStack(alignment: .leading, spacing: Theme.Space.xs) {
                Text(offer.name).font(.headline)
                Text(offer.detail)
                    .font(.subheadline)
                    .foregroundStyle(Theme.secondaryText)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            PriceText(lei: offer.priceLei, size: 28)
        }
        .card()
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
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            Text(night.date.longDayText)
                .poster(24, relativeTo: .title3)
                .accessibilityAddTraits(.isHeader)
                .padding(.bottom, Theme.Space.xs)
            ForEach(night.performances.filter { $0.start < midnight }) { PerformanceLine(performance: $0) }
            if !late.isEmpty {
                Text("După miezul nopții")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(Theme.secondaryText)
                    .padding(.top, Theme.Space.s)
                    .accessibilityAddTraits(.isHeader)
                ForEach(late) { PerformanceLine(performance: $0) }
            }
        }
        .card()
    }
}

private struct PerformanceLine: View {
    let performance: Performance

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Theme.Space.m) {
            Text(performance.start.clockText)
                .font(.subheadline.monospacedDigit())
                .foregroundStyle(Theme.secondaryText)
                .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
            Text(performance.artist.name)
                .font(.body.weight(.semibold))
        }
        .accessibilityElement(children: .combine)
    }
}
