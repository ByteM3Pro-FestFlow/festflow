import SwiftUI

/// „Festivalul tău”: intrarea în poveste și, sub ea, cifrele pe seri.
struct RecapScreen: View {
    @Environment(AppModel.self) private var model
    /// Povestea pornită, înghețată la apăsare: nu se schimbă sub ochi dacă între timp sosesc date.
    @State private var playing: FestivalRecap?

    var body: some View {
        NavigationStack {
            Group {
                switch model.venue {
                case .failed(let message): LoadFailureView(message: message) { await model.loadVenue() }
                // Aceeași ramură cât se încarcă și după: titlul stă pe loc, doar locul cifrelor se umple.
                case .loading, .loaded: content(model.venue.value)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .screenTitle("Festivalul tău", isSampleData: model.isSampleData)
        }
        .task {
            await model.loadVenue()
            await model.loadEvent()
        }
    }

    @ViewBuilder private func content(_ venue: AppModel.VenueData?) -> some View {
        if case .failed(let message) = model.statistics {
            LoadFailureView(message: message) { await model.loadVenue() }
        } else if let venue, let statistics = model.statistics.value {
            if let recap = model.recap {
                ScrollView {
                    VStack(alignment: .leading, spacing: Theme.Space.xl) {
                        StoryCover(recap: recap) { playing = recap }
                        #if DEBUG
                            .onChange(of: DebugStory.isReady(model), initial: true) { _, isReady in
                                guard isReady, DebugStory.page != nil, !DebugStory.hasOpened else { return }
                                DebugStory.hasOpened = true
                                playing = model.recap ?? recap
                            }
                        #endif
                        NightBreakdown(venue: venue, statistics: statistics)
                    }
                    .screenGutter()
                    .padding(.vertical, Theme.Space.m)
                }
                .fullScreenCover(item: $playing) { recap in
                    RecapStory(recap: recap, isSampleData: model.isSampleData)
                        .dynamicTypeSize(...DynamicTypeSize.xLarge)
                }
            } else {
                NoVisits()
            }
        } else {
            ScrollView { RecapPlaceholder().screenGutter().padding(.vertical, Theme.Space.m) }
        }
    }
}

/// Fără nicio vizită: de ce e gol și ce se poate face. Butonul apare doar cât localizarea nu e pornită.
private struct NoVisits: View {
    @Environment(LocationPermission.self) private var permission
    @State private var isExplainingLocation = false

    var body: some View {
        EmptyStateView(
            illustration: Illustration.chooseFestival,
            title: "Încă nu ai timp înregistrat",
            message: "Povestea începe după prima seară în Nibiru. Cu localizarea pornită, timpul din zone se numără singur."
        ) {
            if !permission.access.showsPosition {
                Button("Pornește localizarea") { isExplainingLocation = true }.buttonStyle(.primary)
            }
        }
        .sheet(isPresented: $isExplainingLocation) { LocationPermissionView() }
    }
}

/// Cardul care pornește povestea: un singur buton, pe indigo, cu cele trei cifre ale festivalului pe litera de afiș.
private struct StoryCover: View {
    let recap: FestivalRecap
    let play: () -> Void
    private let palette = StoryPalette.indigo

    var body: some View {
        let hours = Int(recap.timeInVenue / 3600)
        Button(action: play) {
            VStack(alignment: .leading, spacing: Theme.Space.xl) {
                VStack(alignment: .leading, spacing: 0) {
                    Text(counted(recap.nights.count, one: "seară", many: "seri"))
                    if !recap.artists.isEmpty {
                        Text(counted(recap.artists.count, one: "artist", many: "artiști")).foregroundStyle(palette.accent)
                    }
                    Text(hours > 0
                        ? counted(hours, one: "oră", many: "ore")
                        : counted(Int(recap.timeInVenue / 60), one: "minut", many: "minute"))
                }
                .poster(.hero)
                .lineLimit(1)
                .minimumScaleFactor(0.5)

                HStack {
                    Text("Pornește povestea").textRole(.heading)
                    Spacer()
                    Image(systemName: Symbol.play)
                        .font(Theme.TextRole.body.font)
                        .foregroundStyle(palette.background)
                        .frame(width: Theme.hitTarget, height: Theme.hitTarget)
                        .background(palette.foreground, in: .circle)
                }
            }
            .foregroundStyle(palette.foreground)
            .padding(Theme.Space.l)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(palette.background, in: .rect(cornerRadius: Theme.Radius.card))
        }
        .buttonStyle(PressableStyle())
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isButton)
    }
}

/// Ține locul cardului și al cifrelor cât se încarcă.
private struct RecapPlaceholder: View {
    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.xl) {
            LoadingCover()
            VStack(spacing: Theme.Space.l) {
                ForEach(0..<4, id: \.self) { _ in
                    VStack(alignment: .leading, spacing: Theme.Space.s) {
                        LoadingLine(width: 180)
                        LoadingLine(height: 4)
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

        VStack(alignment: .leading, spacing: 0) {
            NightPicker(
                items: [
                    .init(
                        id: nil, top: "Toate", bottom: "\(statistics.days.count)", spoken: "Toate serile",
                        isSummary: true)
                ] + statistics.days.map {
                    .init(id: Optional($0.id), top: $0.date.weekdayCode, bottom: $0.date.dayNumber, spoken: $0.date.longDayText)
                },
                selection: $dayID
            )

            VStack(alignment: .leading, spacing: 0) {
                Text("În Nibiru").textRole(.body).foregroundStyle(Theme.secondaryText)
                Text(total.durationText)
                    .textRole(.figure)
                    .contentTransition(.numericText())
            }
            .padding(.top, Theme.Space.xl)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("Timp în Nibiru, \(total.spokenDuration)")

            SectionTitle(text: "Pe zone") {
                HStack(spacing: Theme.Space.m) {
                    legend("Cu bilet", Theme.ticketed)
                    legend("Promenadă", Theme.open)
                }
                .accessibilityElement(children: .combine)
            }

            VStack(spacing: Theme.Space.m) {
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
        .motion(value: dayID)
    }

    /// Culoarea barelor, mereu cu cuvântul ei.
    private func legend(_ text: String, _ color: Color) -> some View {
        HStack(spacing: Theme.Space.xs) {
            Circle().fill(color).frame(width: Theme.Space.s, height: Theme.Space.s)
            Text(text).textRole(.label).foregroundStyle(Theme.secondaryText)
        }
    }

    private func row(_ name: String, _ color: Color, _ duration: TimeInterval, longest: TimeInterval) -> some View {
        VStack(spacing: Theme.Space.s) {
            HStack(alignment: .firstTextBaseline) {
                Text(name).textRole(.lead)
                Spacer(minLength: Theme.Space.m)
                Text(duration.durationText).textRole(.time).foregroundStyle(Theme.secondaryText)
            }
            ThinBar(fraction: longest > 0 ? duration / longest : 0, tint: color)
        }
        .accessibilityElement(children: .ignore)
    }
}
