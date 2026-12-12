import SwiftUI

struct LineUpScreen: View {
    let showTicket: () -> Void
    /// Deschide fila „Festivaluri”, de unde se alege festivalul.
    let showDiscover: () -> Void
    @Environment(AppModel.self) private var model

    var body: some View {
        VStack(spacing: 0) {
            ScreenHeader(title: "Program", isSampleData: model.isSampleData)
                .padding(.horizontal, Theme.gutter)
                .padding(.top, Theme.Space.m)
            content.frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .background(Theme.background)
        .foregroundStyle(Theme.text)
        .task(id: model.chosenEventID) { await model.loadEvent() }
    }

    @ViewBuilder
    private var content: some View {
        if model.chosenEventID == nil {
            if FeatureFlags.ticketShop { noFestival } else { noTicket }
        } else {
            switch model.event {
            case .loading: ProgressView("Se încarcă programul")
            case .failed(let message): LoadFailureView(message: message) { await model.loadEvent() }
            case .loaded(let event): LineUpContent(event: event, showDiscover: showDiscover)
            }
        }
    }

    /// Programul se poate răsfoi și fără bilet, deci primul pas este alegerea festivalului.
    private var noFestival: some View {
        ScrollView {
            EmptyStateView(
                illustration: Illustration.chooseFestival,
                title: "Alege un festival",
                message: joiningHyphens(
                    "Îi vezi programul și îți alegi artiștii pe care nu vrei să-i ratezi, chiar înainte de bilet."
                )
            ) {
                Button("Vezi festivalurile", action: showDiscover)
                    .buttonStyle(PrimaryButtonStyle())
            }
            .padding(.horizontal, Theme.gutter)
            .padding(.vertical, Theme.Space.xl)
        }
    }

    /// Fără catalog, programul vine doar cu biletul.
    private var noTicket: some View {
        VStack(alignment: .leading, spacing: 20) {
            Text("Cine cântă afli cu biletul.")
                .poster(72, relativeTo: .largeTitle)
            Text("Adaugă-l și îți alegi artiștii pe care nu vrei să-i ratezi.")
                .font(.title3)
                .foregroundStyle(Theme.secondaryText)
            Button("Adaugă biletul", action: showTicket)
                .buttonStyle(PrimaryButtonStyle())
                .padding(.top, Theme.Space.s)
            Spacer()
        }
        .padding(.horizontal, Theme.gutter)
        .padding(.top, 28)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// Al cui este programul: fără bilet, vizitatorul poate răsfoi mai multe festivaluri și trebuie să știe
/// pe care îl vede.
private struct FestivalLine: View {
    let event: FestivalEvent
    let showDiscover: () -> Void
    @Environment(AppModel.self) private var model

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Theme.Space.m) {
            Text(event.name)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(Theme.secondaryText)
                .lineLimit(1)
                .frame(maxWidth: .infinity, alignment: .leading)
            // Biletul ține programul pe festivalul lui, deci cu bilet nu există altul de ales.
            if model.ticket == nil && FeatureFlags.ticketShop {
                Button(action: showDiscover) {
                    Text("Schimbă")
                        .font(.subheadline.weight(.semibold))
                        // Ecranul dă tuturor textelor culoarea lui; acțiunea ia culoarea de accent, ca să se vadă că se apasă.
                        .foregroundStyle(.tint)
                        // Ținta de atingere crește fără să împingă rândul în jos.
                        .padding(.vertical, Theme.Space.m)
                        .padding(.leading, Theme.Space.m)
                        .contentShape(.rect)
                }
                .buttonStyle(.borderless)
                .padding(.vertical, -Theme.Space.m)
                .accessibilityLabel("Schimbă festivalul")
            }
        }
    }
}

private struct LineUpContent: View {
    enum Filter: Hashable {
        case favourites
        case night(FestivalNight.ID)
    }

    let event: FestivalEvent
    let showDiscover: () -> Void
    @Environment(AppModel.self) private var model
    @State private var filter: Filter

    init(event: FestivalEvent, showDiscover: @escaping () -> Void) {
        self.event = event
        self.showDiscover = showDiscover
        _filter = State(initialValue: event.nights.first.map { .night($0.id) } ?? .favourites)
    }

    var body: some View {
        VStack(spacing: 0) {
            FestivalLine(event: event, showDiscover: showDiscover)
                .padding(.horizontal, Theme.gutter)
            NightPicker(
                items: event.nights.map {
                    .init(id: .night($0.id), top: $0.date.weekdayCode, bottom: $0.date.dayNumber, spoken: $0.date.longDayText)
                } + [.init(
                    id: .favourites, top: "Ai ales", bottom: "\(model.favouriteArtists.count)",
                    spoken: "Favoriții tăi, \(model.favouriteArtists.count)"
                )],
                selection: $filter
            )
            .padding(.horizontal, Theme.gutter)
            .padding(.vertical, 14)

            switch filter {
            case .favourites: FavouritesList(event: event)
            case .night(let id):
                if let night = event.nights.first(where: { $0.id == id }) {
                    NightList(night: night).id(night.id)
                }
            }
        }
    }
}

private struct NightList: View {
    let night: FestivalNight

    var body: some View {
        let midnight = Calendar.festival.date(byAdding: .day, value: 1, to: night.date) ?? night.date
        ScrollView {
            LazyVStack(spacing: 0) {
                ForEach(night.performances.filter { $0.start < midnight }) { PerformanceRow(performance: $0) }
                let late = night.performances.filter { $0.start >= midnight }
                if !late.isEmpty {
                    Text("După miezul nopții")
                        .font(.headline)
                        .foregroundStyle(Theme.secondaryText)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.top, 26)
                        .padding(.bottom, Theme.Space.s)
                        .accessibilityAddTraits(.isHeader)
                    ForEach(late) { PerformanceRow(performance: $0) }
                }
                Text("Programul anunțat pentru \(night.performances.first?.stage ?? "scenă").")
                    .font(.footnote)
                    .foregroundStyle(Theme.secondaryText)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.vertical, 20)
            }
            .padding(.horizontal, Theme.gutter)
        }
    }
}

private struct PerformanceRow: View {
    let performance: Performance
    @Environment(AppModel.self) private var model

    var body: some View {
        let isFavourite = model.isFavourite(performance.artist)
        HStack(spacing: 14) {
            Text(performance.start.clockText)
                .font(.callout.monospacedDigit().weight(.medium))
                .foregroundStyle(Theme.secondaryText)
                .frame(minWidth: 48, alignment: .leading)
                .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
            Text(performance.artist.name)
                .poster(38)
                .foregroundStyle(isFavourite ? Theme.ticketed : Theme.text)
                .frame(maxWidth: .infinity, alignment: .leading)
            FavouriteButton(artist: performance.artist)
        }
        .padding(.vertical, Theme.Space.s)
        .overlay(alignment: .top) { Rectangle().fill(Theme.line).frame(height: 1) }
    }
}

private struct FavouritesList: View {
    let event: FestivalEvent
    @Environment(AppModel.self) private var model

    var body: some View {
        if model.favouriteArtists.isEmpty {
            ScrollView {
                EmptyStateView(
                    illustration: Illustration.noFavourites,
                    title: "Pe cine nu ratezi?",
                    message: joiningHyphens("Apasă steaua de lângă artiști, apoi pune-i în ordine aici.")
                ) {}
                .padding(.horizontal, Theme.gutter)
                .padding(.vertical, Theme.Space.s)
            }
        } else {
            List {
                Section {
                    ForEach(Array(model.favouriteArtists.enumerated()), id: \.element.id) { index, artist in
                        row(index, artist)
                    }
                    .onMove(perform: model.moveFavourites)
                } footer: { footer }
                .listRowBackground(Theme.background)
                .listRowSeparatorTint(Theme.line)
            }
            .listStyle(.plain)
            .scrollContentBackground(.hidden)
            // Mânerele de mutare rămân vizibile, ca ordonarea să se descopere fără explicații.
            .environment(\.editMode, .constant(.active))
        }
    }

    private func row(_ index: Int, _ artist: Artist) -> some View {
        HStack(spacing: 14) {
            Text("\(index + 1)")
                .poster(52, relativeTo: .largeTitle)
                .foregroundStyle(Theme.ticketed)
                .frame(minWidth: 34, alignment: .leading)
                .accessibilityLabel("Locul \(index + 1)")
            VStack(alignment: .leading, spacing: 0) {
                Text(artist.name).poster(32)
                if let set = event.nights.flatMap(\.performances).first(where: { $0.artist.id == artist.id }) {
                    Text("\(eveningName(of: set)), \(set.start.clockText)")
                        .font(.callout.monospacedDigit())
                        .foregroundStyle(Theme.secondaryText)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            FavouriteButton(artist: artist)
        }
    }

    /// Seara din program, nu ziua de pe calendar: un concert de la 00:20 ține de seara dinainte.
    private func eveningName(of set: Performance) -> String {
        guard let night = event.nights.first(where: { $0.performances.contains(set) }) else { return "" }
        return "seara de \(night.date.weekdayName)"
    }

    @ViewBuilder
    private var footer: some View {
        if model.favouritesSaveFailed {
            Button("Ordinea e salvată doar pe telefon. Trimite din nou") { model.retrySavingFavourites() }
                .font(.callout)
                .foregroundStyle(Theme.error)
        } else {
            Text(footerText)
                .font(.footnote)
                .foregroundStyle(Theme.secondaryText)
        }
    }

    /// Fără bilet nu pleacă nimic la server (vezi `AppModel.scheduleSave`), deci textul nu promite altceva.
    private var footerText: String {
        if model.ticket == nil {
            "Ordinea contează: adunată cu a celorlalți, arată la ce ore vine lumea. Până adaugi biletul, rămâne doar pe telefon."
        } else if model.isOffline {
            "Ordinea contează: adunată cu a celorlalți, arată la ce ore vine lumea. În versiunea demo rămâne pe telefon."
        } else {
            "Ordinea contează: adunată cu a celorlalți, arată organizatorului la ce ore vine lumea."
        }
    }
}

private struct FavouriteButton: View {
    let artist: Artist
    @Environment(AppModel.self) private var model

    var body: some View {
        let isFavourite = model.isFavourite(artist)
        Button {
            withAnimation(.easeOut(duration: 0.25)) { model.toggleFavourite(artist) }
        } label: {
            Image(systemName: isFavourite ? "star.fill" : "star")
                .font(.title3)
                .foregroundStyle(isFavourite ? Theme.ticketed : Theme.secondaryText)
                .frame(width: 44, height: 44)
                .contentShape(.rect)
        }
        .buttonStyle(.borderless)
        .sensoryFeedback(.selection, trigger: isFavourite)
        .accessibilityLabel(artist.name)
        .accessibilityValue(isFavourite ? "Favorit" : "Nu e la favoriți")
        .accessibilityHint(isFavourite ? "Scoate din favoriți" : "Adaugă la favoriți")
    }
}

/// Rândul nu se rupe după cratima din „să-i” sau „pune-i”: „i” ar rămâne singur pe rândul următor.
/// Semnul pus după cratimă (U+2060) nu se vede și nu se citește.
private func joiningHyphens(_ text: String) -> String {
    text.replacing("-", with: "-\u{2060}")
}
