import SwiftUI

struct LineUpScreen: View {
    let showTicket: () -> Void
    @Environment(AppModel.self) private var model

    var body: some View {
        NavigationStack {
            content
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .background(Theme.background)
                .foregroundStyle(Theme.text)
                .navigationTitle("Program")
                .sampleDataToolbar(model.isSampleData)
        }
        .task(id: model.ticket) { await model.loadEvent() }
    }

    @ViewBuilder
    private var content: some View {
        if model.ticket == nil {
            ContentUnavailableView {
                Label("Programul vine cu biletul", systemImage: "ticket")
            } description: {
                Text("Adaugă biletul ca să vezi cine cântă și să-ți alegi favoriții.")
            } actions: {
                Button("Adaugă biletul", action: showTicket)
                    .buttonStyle(PrimaryButtonStyle())
                    .fixedSize(horizontal: false, vertical: true)
            }
        } else {
            switch model.event {
            case .loading: ProgressView("Se încarcă programul")
            case .failed(let message): LoadFailureView(message: message) { await model.loadEvent() }
            case .loaded(let event): LineUpList(event: event)
            }
        }
    }
}

private struct LineUpList: View {
    let event: FestivalEvent
    @Environment(AppModel.self) private var model

    var body: some View {
        List {
            favourites
            ForEach(event.nights) { night in
                Section {
                    ForEach(night.performances) { PerformanceRow(performance: $0) }
                } header: {
                    Text(night.date.longDayText)
                        .font(.headline)
                        .foregroundStyle(Theme.text)
                        .textCase(nil)
                }
                .listRowBackground(Theme.background)
            }
        }
        .listStyle(.plain)
        .scrollContentBackground(.hidden)
        // Mânerele de mutare rămân vizibile, ca ordonarea să se descopere fără explicații.
        .environment(\.editMode, .constant(.active))
    }

    private var favourites: some View {
        Section {
            if model.favouriteArtists.isEmpty {
                Text("Apasă steaua de lângă artiștii pe care vrei să-i vezi, apoi pune-i în ordine.")
                    .foregroundStyle(Theme.secondaryText)
                    .padding(.vertical, 6)
            }
            ForEach(Array(model.favouriteArtists.enumerated()), id: \.element.id) { index, artist in
                HStack(spacing: 14) {
                    Text("\(index + 1)")
                        .font(.title3.monospacedDigit().bold())
                        .foregroundStyle(Theme.ticketed)
                        .frame(minWidth: 24, alignment: .leading)
                        .accessibilityLabel("Locul \(index + 1)")
                    Text(artist.name)
                        .font(.body.weight(.semibold))
                        .frame(maxWidth: .infinity, alignment: .leading)
                    FavouriteButton(artist: artist)
                }
            }
            .onMove(perform: model.moveFavourites)
        } header: {
            Text("Favoriții tăi")
                .font(.headline)
                .foregroundStyle(Theme.text)
                .textCase(nil)
        } footer: {
            if model.favouritesSaveFailed {
                Button("Ordinea e salvată doar pe telefon. Trimite din nou") { model.retrySavingFavourites() }
                    .font(.callout)
                    .foregroundStyle(Theme.error)
            } else if !model.favouriteArtists.isEmpty {
                Text(model.isSampleData
                    ? "Ordinea contează: adunată cu a celorlalți, arată la ce ore vine lumea. În versiunea demo rămâne pe telefon."
                    : "Ordinea contează: adunată cu a celorlalți, arată organizatorului la ce ore vine lumea.")
                    .font(.footnote)
                    .foregroundStyle(Theme.secondaryText)
            }
        }
        .listRowBackground(Theme.surface)
    }
}

private struct PerformanceRow: View {
    let performance: Performance

    var body: some View {
        let artist = performance.artist
        HStack(spacing: 16) {
            VStack(alignment: .leading, spacing: 2) {
                Text(performance.start.clockText).fontWeight(.medium)
                Text(performance.end.clockText).foregroundStyle(Theme.secondaryText)
            }
            .font(.callout.monospacedDigit())

            VStack(alignment: .leading, spacing: 2) {
                Text(artist.name).font(.body.weight(.semibold))
                Text(performance.stage)
                    .font(.callout)
                    .foregroundStyle(Theme.secondaryText)
            }
            .frame(maxWidth: .infinity, alignment: .leading)

            FavouriteButton(artist: artist)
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
