import SwiftUI

/// „Festivalul tău”: intrarea în poveste și, sub ea, cifrele pe seri.
struct RecapScreen: View {
    @Environment(AppModel.self) private var model
    /// Povestea pornită, înghețată la apăsare: nu se schimbă sub ochi dacă între timp sosesc date.
    @State private var playing: FestivalRecap?

    var body: some View {
        Group {
            switch model.venue {
            case .failed(let message): LoadFailureView(message: message) { await model.loadVenue() }
            // Aceeași ramură cât se încarcă și după: titlul stă pe loc, doar locul cifrelor se umple.
            case .loading, .loaded: content(model.venue.value)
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

    private func content(_ venue: AppModel.VenueData?) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 28) {
                ScreenHeader(title: "Festivalul tău", isSampleData: model.isSampleData)
                if case .failed(let message) = model.statistics {
                    LoadFailureView(message: message) { await model.loadVenue() }
                } else if let venue, let statistics = model.statistics.value {
                    if let recap = model.recap {
                        StoryCover(recap: recap) { playing = recap }
                        #if DEBUG
                            .onAppear {
                                guard DebugStory.page != nil, !DebugStory.hasOpened else { return }
                                DebugStory.hasOpened = true
                                playing = recap
                            }
                        #endif
                        NightBreakdown(venue: venue, statistics: statistics)
                    } else {
                        Text("Încă nu ai timp înregistrat. Povestea începe după prima seară în Nibiru.")
                            .foregroundStyle(Theme.secondaryText)
                    }
                } else {
                    RecapPlaceholder()
                }
            }
            .padding(.horizontal, Theme.gutter)
            .padding(.vertical, Theme.Space.m)
        }
        .fullScreenCover(item: $playing) { recap in
            RecapStory(recap: recap, isSampleData: model.isSampleData)
                .dynamicTypeSize(...DynamicTypeSize.xLarge)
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
                    if !recap.artists.isEmpty {
                        Text(counted(recap.artists.count, one: "artist", many: "artiști")).foregroundStyle(palette.accent)
                    }
                    Text(hours > 0
                        ? counted(hours, one: "oră", many: "ore")
                        : counted(Int(recap.timeInVenue / 60), one: "minut", many: "minute"))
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
                .padding(.top, Theme.Space.xl)
            }
            .foregroundStyle(palette.foreground)
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(palette.background, in: .rect(cornerRadius: Theme.Radius.card))
        }
        .buttonStyle(PressableStyle())
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isButton)
    }
}

/// Ține locul copertei și al cifrelor cât se încarcă. Aceleași litere și aceleași rânduri ca ele, deci aceeași
/// înălțime la orice mărime a textului: când sosesc datele, nimic nu sare.
private struct RecapPlaceholder: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 28) {
            VStack(alignment: .leading, spacing: 0) {
                VStack(alignment: .leading, spacing: -12) {
                    ForEach(0..<3, id: \.self) { _ in Text(verbatim: "00 de ore") }
                }
                .poster(92, relativeTo: .largeTitle)
                .lineLimit(1)
                .minimumScaleFactor(0.5)
                Text(verbatim: "Pornește povestea").font(.headline).padding(.top, Theme.Space.xl)
            }
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.surface, in: .rect(cornerRadius: Theme.Radius.card))

            VStack(spacing: Theme.Space.l) {
                ForEach(0..<4, id: \.self) { _ in
                    VStack(spacing: 7) {
                        HStack {
                            Text(verbatim: "Nibiru Arena")
                            Spacer()
                            Text(verbatim: "0 h 00 min")
                        }
                        Rectangle().fill(Theme.line).frame(height: 5)
                    }
                }
            }
        }
        .loadingPlaceholder()
        // Formele goale nu înseamnă nimic pentru VoiceOver: se citește doar ce se încarcă.
        .accessibilityElement()
        .accessibilityLabel("Se încarcă statisticile")
    }
}

/// Cât timp a petrecut vizitatorul în fiecare zonă, în total sau pe seri.
private struct NightBreakdown: View {
    let venue: AppModel.VenueData
    let statistics: VisitorStatistics
    @State private var dayID: VisitorStatistics.Day.ID?

    var body: some View {
        let entries = statistics.timePerZone(dayID: dayID)
        let total = statistics.timeInVenue(dayID: dayID)
        let promenade = max(0, total - entries.reduce(0) { $0 + $1.duration })
        let longest = max(promenade, entries.first?.duration ?? 0)

        VStack(alignment: .leading, spacing: 18) {
            NightPicker(
                items: [.init(id: nil, top: "Toate", bottom: "\(statistics.days.count)", spoken: "Toate serile")]
                    + statistics.days.map {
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

            VStack(spacing: Theme.Space.l) {
                ForEach(entries, id: \.zoneID) { entry in
                    if let zone = venue.zone(entry.zoneID) {
                        row(zone.name, zone.color, entry.duration, longest: longest)
                            .accessibilityLabel("\(zone.name), \(zone.accessText), \(entry.duration.spokenDuration)")
                    }
                }
                // Cu rândul acesta, zonele adunate dau chiar timpul de deasupra.
                if promenade >= 60 {
                    row("Promenadă și alei", Theme.open, promenade, longest: longest)
                        .accessibilityLabel("Promenadă și alei, \(promenade.spokenDuration)")
                }
            }
        }
    }

    private func row(_ name: String, _ color: Color, _ duration: TimeInterval, longest: TimeInterval) -> some View {
        VStack(spacing: 7) {
            HStack {
                Text(name)
                Spacer()
                Text(duration.durationText).monospacedDigit().foregroundStyle(Theme.secondaryText)
            }
            GeometryReader { proxy in
                Rectangle().fill(Theme.line)
                Rectangle().fill(color).frame(width: max(3, proxy.size.width * duration / longest))
            }
            .frame(height: 5)
        }
        .accessibilityElement(children: .ignore)
    }
}
