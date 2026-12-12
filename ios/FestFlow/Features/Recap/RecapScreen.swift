import SwiftUI

/// „Festivalul tău”: intrarea în poveste și, sub ea, cifrele pe seri.
struct RecapScreen: View {
    @Environment(AppModel.self) private var model
    @State private var isPlaying = false

    var body: some View {
        Group {
            switch model.venue {
            case .loading: ProgressView("Se încarcă statisticile")
            case .failed(let message): LoadFailureView(message: message) { await model.loadVenue() }
            case .loaded(let venue): content(venue)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Theme.background)
        .foregroundStyle(Theme.text)
        .task {
            await model.loadVenue()
            await model.loadEvent()
        }
    }

    private func content(_ venue: AppModel.VenueData) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 28) {
                ScreenHeader(title: "Festivalul tău", isSampleData: model.isSampleData)
                if let recap = model.recap {
                    StoryCover(recap: recap) { isPlaying = true }
                    NightBreakdown(venue: venue)
                } else {
                    Text("Încă nu ai timp înregistrat. Povestea începe după prima seară în Nibiru.")
                        .foregroundStyle(Theme.secondaryText)
                }
            }
            .padding(.horizontal, Theme.gutter)
            .padding(.vertical, 12)
        }
        .fullScreenCover(isPresented: $isPlaying) {
            if let recap = model.recap { RecapStory(recap: recap, isSampleData: model.isSampleData) }
        }
    }
}

private struct StoryCover: View {
    let recap: FestivalRecap
    let play: () -> Void
    private let palette = StoryPalette.electric

    var body: some View {
        let hours = Int(recap.timeInVenue / 3600)
        Button(action: play) {
            VStack(alignment: .leading, spacing: 0) {
                VStack(alignment: .leading, spacing: -12) {
                    Text(counted(recap.nights.count, one: "seară", many: "seri"))
                    Text(counted(recap.artists.count, one: "artist", many: "artiști")).foregroundStyle(palette.accent)
                    Text(counted(hours, one: "oră", many: "ore"))
                }
                .poster(92, relativeTo: .largeTitle)
                .lineLimit(1)
                .minimumScaleFactor(0.5)

                HStack {
                    Text("Pornește povestea").font(.headline)
                    Spacer()
                    Image(systemName: "play.fill")
                        .font(.title3)
                        .foregroundStyle(palette.background)
                        .frame(width: 52, height: 52)
                        .background(palette.foreground, in: .circle)
                }
                .padding(.top, 22)
            }
            .foregroundStyle(palette.foreground)
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(palette.background, in: .rect(cornerRadius: 14))
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isButton)
    }
}

/// Cât timp a petrecut vizitatorul în fiecare zonă, în total sau pe seri.
private struct NightBreakdown: View {
    let venue: AppModel.VenueData
    @State private var dayID: VisitorStatistics.Day.ID?

    var body: some View {
        let entries = venue.statistics.timePerZone(dayID: dayID)
        let total = venue.statistics.timeInVenue(dayID: dayID)

        VStack(alignment: .leading, spacing: 18) {
            NightPicker(
                items: [.init(id: nil, top: "Toate", bottom: "\(venue.statistics.days.count)", spoken: "Toate serile")]
                    + venue.statistics.days.map {
                        .init(id: Optional($0.id), top: $0.date.weekdayCode, bottom: $0.date.dayNumber, spoken: $0.date.longDayText)
                    },
                selection: $dayID
            )

            HStack(alignment: .firstTextBaseline) {
                Text("În Nibiru").font(.headline)
                Spacer()
                Text(total.durationText)
                    .poster(40, uppercase: false)
                    .contentTransition(.numericText())
            }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("Timp în Nibiru, \(total.spokenDuration)")

            if entries.isEmpty {
                Text("Nicio zonă vizitată în această seară.").foregroundStyle(Theme.secondaryText)
            }
            VStack(spacing: 16) {
                ForEach(entries, id: \.zoneID) { entry in
                    if let zone = venue.zone(entry.zoneID) { row(zone, entry.duration, longest: entries[0].duration) }
                }
            }
        }
    }

    private func row(_ zone: VenueZone, _ duration: TimeInterval, longest: TimeInterval) -> some View {
        VStack(spacing: 7) {
            HStack {
                Text(zone.name)
                Spacer()
                Text(duration.durationText).monospacedDigit().foregroundStyle(Theme.secondaryText)
            }
            GeometryReader { proxy in
                Rectangle().fill(Theme.line)
                Rectangle().fill(zone.color).frame(width: max(3, proxy.size.width * duration / longest))
            }
            .frame(height: 5)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(zone.name), \(zone.accessText), \(duration.spokenDuration)")
    }
}
