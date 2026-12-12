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
                .padding(.top, 12)
            content.frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .background(Theme.background)
        .foregroundStyle(Theme.text)
        .task(id: model.chosenEventID) { await model.loadEvent() }
    }

    @ViewBuilder
    private var content: some View {
        if model.chosenEventID == nil {
            VStack(alignment: .leading, spacing: 20) {
                Text("Cine cântă afli cu biletul.")
                    .poster(72, relativeTo: .largeTitle)
                Text("Adaugă-l și îți alegi artiștii pe care nu vrei să-i ratezi.")
                    .font(.title3)
                    .foregroundStyle(Theme.secondaryText)
                Button("Adaugă biletul", action: showTicket)
                    .buttonStyle(PrimaryButtonStyle())
                    .padding(.top, 8)
                Spacer()
            }
            .padding(.horizontal, Theme.gutter)
            .padding(.top, 28)
            .frame(maxWidth: .infinity, alignment: .leading)
        } else {
            switch model.event {
            case .loading: ProgressView("Se încarcă programul")
            case .failed(let message): LoadFailureView(message: message) { await model.loadEvent() }
            case .loaded(let event): LineUpContent(event: event)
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
    @Environment(AppModel.self) private var model
    @State private var filter: Filter

    init(event: FestivalEvent) {
        self.event = event
        _filter = State(initialValue: event.nights.first.map { .night($0.id) } ?? .favourites)
    }

    var body: some View {
        VStack(spacing: 0) {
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
                        .padding(.bottom, 8)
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
        .padding(.vertical, 8)
        .overlay(alignment: .top) { Rectangle().fill(Theme.line).frame(height: 1) }
    }
}

private struct FavouritesList: View {
    let event: FestivalEvent
    @Environment(AppModel.self) private var model

    var body: some View {
        if model.favouriteArtists.isEmpty {
            VStack(alignment: .leading, spacing: 14) {
                Text("Pe cine nu ratezi?").poster(64, relativeTo: .largeTitle)
                Text("Apasă steaua de lângă artiști, apoi pune-i în ordine aici.")
                    .font(.title3)
                    .foregroundStyle(Theme.secondaryText)
                Spacer()
            }
            .padding(.horizontal, Theme.gutter)
            .padding(.top, 18)
            .frame(maxWidth: .infinity, alignment: .leading)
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
            Text(model.isOffline
                ? "Ordinea contează: adunată cu a celorlalți, arată la ce ore vine lumea. În versiunea demo rămâne pe telefon."
                : "Ordinea contează: adunată cu a celorlalți, arată organizatorului la ce ore vine lumea.")
                .font(.footnote)
                .foregroundStyle(Theme.secondaryText)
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
