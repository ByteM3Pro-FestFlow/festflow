import SwiftUI

/// Un cadru al poveștii. Elementele intră pe rând, o singură dată; cu mișcare redusă sunt la locul lor din prima.
struct RecapPageView: View {
    let page: RecapPage
    let recap: FestivalRecap
    let isSampleData: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var hasEntered = false

    var body: some View {
        let isShown = hasEntered || reduceMotion
        Group {
            switch page {
            case .opening: OpeningPage(recap: recap, isShown: isShown)
            case .time: TimePage(recap: recap, isShown: isShown)
            case .topArtist: TopArtistPage(recap: recap, isShown: isShown)
            case .ranking: RankingPage(recap: recap, isShown: isShown)
            case .favourites: FavouritesPage(recap: recap, isShown: isShown)
            case .zones: ZonesPage(recap: recap, isShown: isShown)
            case .night: NightPage(recap: recap, isShown: isShown)
            case .profile: ProfilePage(recap: recap, isShown: isShown)
            case .summary:
                RecapPoster(recap: recap, isSampleData: isSampleData)
                    .clipShape(.rect(cornerRadius: Theme.Radius.card))
                    .padding(.horizontal, 34)
                    .padding(.top, 88)
                    .padding(.bottom, 92)
                    .entering(isShown)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .onAppear { hasEntered = true }
    }
}

private struct Entering: ViewModifier {
    let isShown: Bool
    let order: Int
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func body(content: Content) -> some View {
        content
            .opacity(isShown ? 1 : 0)
            .offset(y: isShown || reduceMotion ? 0 : StoryPace.entranceOffset)
            .animation(
                reduceMotion ? nil : StoryPace.entrance.delay(Double(order) * StoryPace.entranceStagger), value: isShown
            )
    }
}

extension View {
    fileprivate func entering(_ isShown: Bool, order: Int = 0) -> some View {
        modifier(Entering(isShown: isShown, order: order))
    }

    /// Marginile comune: sus loc pentru bara de progres, jos pentru indicatorul iOS.
    fileprivate func storyMargins() -> some View {
        padding(.horizontal, Theme.Space.xl).padding(.top, 84).padding(.bottom, 28)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }
}

// MARK: - Deschiderea

private struct OpeningPage: View {
    let recap: FestivalRecap
    let isShown: Bool
    @State private var rowHeight: CGFloat = 0

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            // Câte rânduri de banner încap deasupra titlului; titlul nu cedează loc niciodată.
            GeometryReader { proxy in
                let overlap: CGFloat = 14
                let rows = rowHeight > 0 ? max(1, Int((proxy.size.height - overlap) / (rowHeight - overlap))) : 1
                VStack(spacing: -overlap) {
                    ForEach(0..<rows, id: \.self) { row in
                        let isMain = row == rows / 2
                        Marquee(text: recap.eventName, goesLeft: row.isMultiple(of: 2))
                            .onGeometryChange(for: CGFloat.self, of: \.size.height) { if row == 0 { rowHeight = $0 } }
                            .foregroundStyle(isMain ? RecapPage.opening.palette.accent : RecapPage.opening.palette.foreground)
                            .opacity(isMain ? 1 : 0.2)
                    }
                }
                .frame(maxHeight: .infinity)
            }
            .padding(.top, 84)
            .padding(.bottom, 20)
            .accessibilityHidden(true)

            VStack(alignment: .leading, spacing: 10) {
                Text("Ai fost acolo.")
                    .poster(84, relativeTo: .largeTitle)
                    .lineLimit(1)
                    .minimumScaleFactor(0.5)
                    .entering(isShown, order: 1)
                if let first = recap.nights.first, let last = recap.nights.last {
                    Text("\(festivalDateRange(from: first.date, to: last.date)), \(counted(recap.nights.count, one: "seară", many: "seri")) și ce ai făcut în ele.")
                        .font(.title3.weight(.medium))
                        .fixedSize(horizontal: false, vertical: true)
                        .entering(isShown, order: 2)
                }
            }
            .padding(.horizontal, Theme.Space.xl)
            .padding(.bottom, 36)
        }
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(recap.eventName). Ai fost acolo, \(counted(recap.nights.count, one: "seară", many: "seri")).")
    }
}

/// Numele evenimentului, în buclă, ca pe un banner luminos. Textul e mai lat decât ecranul,
/// deci stă într-un overlay, ca să nu lățească și restul cadrului.
private struct Marquee: View {
    let text: String
    let goesLeft: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var size = CGSize.zero

    var body: some View {
        Color.clear
            .frame(height: size.height)
            .frame(maxWidth: .infinity)
            .overlay(alignment: .leading) {
                // Textele se construiesc o dată; la fiecare cadru se schimbă doar poziția.
                let strip = HStack(spacing: 0) {
                    ForEach(0..<4, id: \.self) { copy in
                        Text(text + "   ")
                            .poster(96, relativeTo: .largeTitle)
                            .lineLimit(1)
                            .fixedSize()
                            .onGeometryChange(for: CGSize.self, of: \.size) { if copy == 0 { size = $0 } }
                    }
                }
                TimelineView(.animation(paused: reduceMotion)) { context in
                    strip.offset(x: offset(at: context.date))
                }
            }
            .clipped()
    }

    private func offset(at date: Date) -> CGFloat {
        guard size.width > 0, !reduceMotion else { return 0 }
        let travelled = (date.timeIntervalSinceReferenceDate * StoryPace.marqueeSpeed)
            .truncatingRemainder(dividingBy: size.width)
        return goesLeft ? -travelled : travelled - size.width
    }
}

// MARK: - Timpul

private struct TimePage: View {
    let recap: FestivalRecap
    let isShown: Bool

    var body: some View {
        let minutes = Int((recap.timeInVenue / 60).rounded())
        VStack(alignment: .leading, spacing: 0) {
            Text("Ai stat în Nibiru")
                .font(.title2.weight(.semibold))
                .entering(isShown)
            Text("\(minutes >= 60 ? minutes / 60 : minutes)")
                .poster(250, relativeTo: .largeTitle)
                .lineLimit(1)
                .minimumScaleFactor(0.5)
                .padding(.vertical, -22)
                .entering(isShown, order: 1)
            Text(unit(minutes))
                .poster(42)
                .lineLimit(1)
                .minimumScaleFactor(0.5)
                .entering(isShown, order: 2)

            Spacer(minLength: 24)
            NightColumns(nights: recap.nights, longestID: recap.longestNight?.id, isShown: isShown)
                .frame(maxHeight: 320)

            if recap.nights.count > 1, let longest = recap.longestNight {
                Text("Cea mai lungă a fost seara de \(longest.date.weekdayName).")
                    .font(.title3.weight(.medium))
                    .padding(.top, 18)
                    .entering(isShown, order: 7)
            }
        }
        .storyMargins()
    }

    /// Ce urmează după cifra mare: „de ore și 31 de minute”, „oră”, „de minute”.
    private func unit(_ minutes: Int) -> String {
        func noun(_ count: Int, _ one: String, _ many: String) -> String {
            String(counted(count, one: one, many: many).drop { $0.isNumber || $0 == " " })
        }
        guard minutes >= 60 else { return noun(minutes, "minut", "minute") }
        let hours = noun(minutes / 60, "oră", "ore")
        return minutes % 60 == 0 ? hours : "\(hours) și \(counted(minutes % 60, one: "minut", many: "minute"))"
    }
}

private struct NightColumns: View {
    let nights: [VisitorStatistics.Day]
    let longestID: VisitorStatistics.Day.ID?
    let isShown: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        let longest = nights.map(\.timeInVenue).max() ?? 1
        HStack(alignment: .bottom, spacing: Theme.Space.s) {
            ForEach(Array(nights.enumerated()), id: \.element.id) { index, night in
                VStack(spacing: Theme.Space.s) {
                    GeometryReader { proxy in
                        VStack(spacing: 6) {
                            Spacer(minLength: 0)
                            Text(night.timeInVenue.durationText)
                                .font(.caption.weight(.semibold).monospacedDigit())
                                .fixedSize()
                            Rectangle()
                                .fill(night.id == longestID ? RecapPage.time.palette.accent : RecapPage.time.palette.foreground)
                                .frame(height: isShown ? max(4, (proxy.size.height - 32) * night.timeInVenue / longest) : 4)
                                .animation(
                                    reduceMotion
                                        ? nil
                                        : StoryPace.columnsGrowth.delay(StoryPace.columnsDelay + Double(index) * StoryPace.barStagger),
                                    value: isShown
                                )
                        }
                    }
                    Text("\(night.date.weekdayCode) \(night.date.dayNumber)")
                        .poster(22, relativeTo: .headline)
                        .lineLimit(1)
                        .frame(height: 34)
                }
                .accessibilityElement(children: .ignore)
                .accessibilityLabel("\(night.date.longDayText), \(night.timeInVenue.spokenDuration)")
            }
        }
        .dynamicTypeSize(...DynamicTypeSize.xxLarge)
    }
}

// MARK: - Artiștii

private struct TopArtistPage: View {
    let recap: FestivalRecap
    let isShown: Bool

    var body: some View {
        if let top = recap.artists.first {
            VStack(alignment: .leading, spacing: 0) {
                Text("Cel mai mult ai stat la")
                    .font(.title2.weight(.semibold))
                    .entering(isShown)
                PosterEcho(text: top.artist.name, isShown: isShown).padding(.vertical, Theme.Space.l)
                Text(top.duration.durationText)
                    .poster(64, relativeTo: .largeTitle, uppercase: false)
                    .entering(isShown, order: 4)
                Text("la Main Stage, în intervalul concertului")
                    .font(.title3.weight(.medium))
                    .entering(isShown, order: 5)
            }
            .storyMargins()
        }
    }
}

/// Același nume, ca un afiș lipit de mai multe ori: cât de mare încape pe lățime și de câte ori încape pe înălțime.
private struct PosterEcho: View {
    let text: String
    let isShown: Bool
    @State private var referenceWidth: CGFloat = 0
    private let referenceSize: CGFloat = 100

    var body: some View {
        GeometryReader { proxy in
            if referenceWidth > 0 {
                let size = min(230, referenceSize * proxy.size.width / referenceWidth * 0.98)
                let rowHeight = size * 0.92
                let rows = max(1, min(6, Int(proxy.size.height / rowHeight)))
                // Locul rămas se umple întinzând literele în înălțime, ca la tiparul de afiș.
                let stretch = min(1.4, max(1, proxy.size.height / (rowHeight * CGFloat(rows))))
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(0..<rows, id: \.self) { row in
                        let isMain = row == rows / 2
                        name(size)
                            .scaleEffect(x: 1, y: stretch)
                            .frame(height: rowHeight * stretch)
                            .foregroundStyle(isMain ? RecapPage.topArtist.palette.accent : RecapPage.topArtist.palette.foreground)
                            .opacity(isMain ? 1 : 0.14)
                            .entering(isShown, order: 1 + abs(row - rows / 2))
                    }
                }
                .frame(maxHeight: .infinity)
            }
        }
        .background {
            name(referenceSize).hidden().onGeometryChange(for: CGFloat.self, of: \.size.width) { referenceWidth = $0 }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(text)
    }

    /// Mărime fixă: literele umplu deja ecranul, nu mai au unde să crească.
    private func name(_ size: CGFloat) -> some View {
        Text(text)
            .font(.system(size: size, weight: .black).width(.compressed))
            .textCase(.uppercase)
            .lineLimit(1)
            .fixedSize()
    }
}

private struct RankingPage: View {
    let recap: FestivalRecap
    let isShown: Bool
    private let sizes: [CGFloat] = [86, 70, 58, 50, 46, 42, 40]

    var body: some View {
        // Pe ecranele înalte încap șapte artiști, pe cele mici cinci.
        ViewThatFits(in: .vertical) {
            ranking(7)
            ranking(6)
            ranking(5)
        }
        .storyMargins()
    }

    private func ranking(_ count: Int) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("Ai prins \(counted(recap.artists.count, one: "artist", many: "artiști"))")
                .poster(44)
                .lineLimit(1)
                .minimumScaleFactor(0.5)
                .foregroundStyle(RecapPage.ranking.palette.accent)
                .entering(isShown)
            Spacer(minLength: Theme.Space.l)
            ForEach(Array(recap.artists.prefix(count).enumerated()), id: \.element.id) { index, entry in
                VStack(alignment: .leading, spacing: 0) {
                    Rectangle().frame(height: 2)
                    HStack(alignment: .firstTextBaseline, spacing: Theme.Space.m) {
                        Text(entry.artist.name)
                            .poster(sizes[index], relativeTo: .largeTitle)
                            .lineLimit(1)
                            .minimumScaleFactor(0.4)
                        Spacer(minLength: Theme.Space.s)
                        Text(entry.duration.durationText)
                            .font(.callout.weight(.semibold).monospacedDigit())
                            .fixedSize()
                    }
                    .padding(.vertical, 2)
                }
                .entering(isShown, order: index + 1)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel("Locul \(index + 1), \(entry.artist.name), \(entry.duration.spokenDuration)")
            }
            Spacer(minLength: Theme.Space.l)
            if recap.artists.count > count {
                Text("Și încă \(recap.artists.count - count), fiecare cel puțin 10 minute.")
                    .font(.title3.weight(.medium))
                    .entering(isShown, order: 8)
            }
        }
    }
}

private struct FavouritesPage: View {
    let recap: FestivalRecap
    let isShown: Bool

    var body: some View {
        let seen = Set(recap.favouritesSeen.map(\.id))
        VStack(alignment: .leading, spacing: 0) {
            Text("Din favoriții tăi ai prins")
                .font(.title2.weight(.semibold))
                .entering(isShown)
            Text("\(seen.count) din \(recap.favourites.count)")
                .poster(150, relativeTo: .largeTitle)
                .lineLimit(1)
                .minimumScaleFactor(0.4)
                .foregroundStyle(RecapPage.favourites.palette.accent)
                .entering(isShown, order: 1)
            Spacer(minLength: Theme.Space.l)
            ForEach(Array(recap.favourites.prefix(6).enumerated()), id: \.element.id) { index, artist in
                let isSeen = seen.contains(artist.id)
                HStack(spacing: 14) {
                    Image(systemName: isSeen ? "checkmark" : "minus")
                        .font(.title3.weight(.black))
                        .frame(width: 28)
                    Text(artist.name)
                        .poster(recap.favourites.count <= 4 ? 64 : 52, relativeTo: .title)
                        .lineLimit(1)
                        .minimumScaleFactor(0.4)
                }
                .opacity(isSeen ? 1 : 0.62)
                .entering(isShown, order: index + 2)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel("\(artist.name), \(isSeen ? "prins" : "ratat")")
            }
            Spacer(minLength: Theme.Space.l)
            Text(message(seen.count, of: recap.favourites.count))
                .font(.title3.weight(.medium))
                .entering(isShown, order: 8)
        }
        .storyMargins()
    }

    private func message(_ seen: Int, of total: Int) -> String {
        if seen == total { return "N-ai ratat pe nimeni de pe lista ta." }
        if seen == 0 { return "Ai lăsat lista acasă și ai mers unde te-a dus seara." }
        return recap.favourites.count > 6 ? "Lista întreagă e în Program." : "Restul rămân pe lista pentru data viitoare."
    }
}

// MARK: - Zonele

private struct ZonesPage: View {
    let recap: FestivalRecap
    let isShown: Bool

    private struct Block: Identifiable {
        let id: String
        let name: String
        let duration: TimeInterval
        let color: Color
        let foreground: Color
    }

    private var blocks: [Block] {
        // Culorile hărții: roz pentru zonele cu bilet, albastru deschis și lila pentru cele cu acces liber.
        let shown = 3
        // Promenada intră la rând cu zonele, deci blocurile adunate dau tot timpul din Nibiru.
        var places = recap.zones.map {
            (id: $0.id, name: $0.zone.name, duration: $0.duration, requiresTicket: $0.zone.requiresTicket)
        }
        if recap.promenadeTime >= 60 {
            places.append((id: "promenada", name: "Promenadă și alei", duration: recap.promenadeTime, requiresTicket: false))
        }
        places.sort { $0.duration > $1.duration }
        var free = [StoryPalette.sky, .lilac].makeIterator()
        var result = places.prefix(shown).map { place in
            let palette = place.requiresTicket ? StoryPalette.pink : free.next() ?? .lilac
            return Block(
                id: place.id, name: place.name, duration: place.duration, color: palette.background,
                foreground: palette.foreground)
        }
        let rest = places.dropFirst(shown)
        if let first = rest.first {
            result.append(Block(
                id: "rest",
                name: rest.count == 1 ? first.name : "Alte \(counted(rest.count, one: "loc", many: "locuri"))",
                duration: rest.reduce(0) { $0 + $1.duration },
                color: StoryPalette.paper.background, foreground: StoryPalette.paper.foreground
            ))
        }
        return result
    }

    var body: some View {
        let blocks = blocks
        let total = blocks.reduce(0) { $0 + $1.duration }
        VStack(alignment: .leading, spacing: 18) {
            Text("Unde ți-ai petrecut timpul")
                .poster(44)
                .padding(.horizontal, Theme.Space.xl)
                .entering(isShown)
            GeometryReader { proxy in
                // Înălțimea fiecărui bloc este chiar partea lui din timp.
                VStack(spacing: 0) {
                    ForEach(Array(blocks.enumerated()), id: \.element.id) { index, block in
                        let height = proxy.size.height * block.duration / total
                        HStack(alignment: height > 120 ? .bottom : .center) {
                            if height > 160 {
                                StackedPoster(lines: block.name.split(separator: " ").map(String.init), size: 76)
                            } else {
                                Text(block.name)
                                    .poster(min(34, max(16, height * 0.62)), relativeTo: .title)
                                    .lineLimit(1)
                                    .minimumScaleFactor(0.5)
                            }
                            Spacer(minLength: Theme.Space.m)
                            Text(block.duration.durationText)
                                .font(.headline.monospacedDigit())
                                .minimumScaleFactor(0.7)
                                .lineLimit(1)
                                .fixedSize()
                        }
                        .foregroundStyle(block.foreground)
                        .padding(.horizontal, Theme.Space.xl)
                        .padding(.vertical, height > 120 ? 16 : 0)
                        .frame(height: height)
                        .background(block.color)
                        .entering(isShown, order: index + 1)
                        .accessibilityElement(children: .ignore)
                        .accessibilityLabel("\(block.name), \(block.duration.spokenDuration)")
                    }
                }
            }
            .dynamicTypeSize(...DynamicTypeSize.large)
        }
        .padding(.top, 84)
        .ignoresSafeArea(edges: .bottom)
    }
}

// MARK: - Noaptea

private struct NightPage: View {
    let recap: FestivalRecap
    let isShown: Bool
    @Environment(\.posterScale) private var scale
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    /// Axa serii, de la 18:00 la 06:00, în secunde de la miezul nopții dinainte.
    private let axisStart: TimeInterval = 18 * 3600
    private let axisLength: TimeInterval = 12 * 3600

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if let latest = recap.latestDeparture {
                Text("Cel mai târziu ai plecat la")
                    .font(.title2.weight(.semibold))
                    .entering(isShown)
                Text(latest.departure.clockText)
                    .poster(170, relativeTo: .largeTitle)
                    .lineLimit(1)
                    .minimumScaleFactor(0.5)
                    .foregroundStyle(RecapPage.night.palette.accent)
                    .entering(isShown, order: 1)
                Text("după seara de \(latest.night.date.weekdayName)")
                    .font(.title3.weight(.medium))
                    .entering(isShown, order: 2)
            } else if let ongoing = recap.ongoingStay {
                // Încă înăuntru: nu există o plecare de povestit, doar de când este aici.
                Text("Ești aici de la")
                    .font(.title2.weight(.semibold))
                    .entering(isShown)
                Text(ongoing.arrival.clockText)
                    .poster(170, relativeTo: .largeTitle)
                    .lineLimit(1)
                    .minimumScaleFactor(0.5)
                    .foregroundStyle(RecapPage.night.palette.accent)
                    .entering(isShown, order: 1)
                Text("din seara de \(ongoing.night.date.weekdayName)")
                    .font(.title3.weight(.medium))
                    .entering(isShown, order: 2)
            }
            Spacer(minLength: 24)
            nights
            Spacer(minLength: 24)
            Text("\(recap.afterMidnightPercent)% din timpul tău a fost după miezul nopții.")
                .font(.title3.weight(.medium))
                .entering(isShown, order: 7)
        }
        .storyMargins()
    }

    private var nights: some View {
        VStack(spacing: 14) {
            ForEach(Array(staysByNight.enumerated()), id: \.element.night.id) { index, entry in
                let (night, stay) = entry
                HStack(spacing: Theme.Space.m) {
                    Text("\(night.date.weekdayCode) \(night.date.dayNumber)")
                        .poster(22, relativeTo: .headline)
                        .fixedSize()
                        .frame(width: 70 * scale, alignment: .leading)
                    GeometryReader { proxy in
                        let start = position(stay.arrival, on: night.date) * proxy.size.width
                        let end = position(stay.departure, on: night.date) * proxy.size.width
                        Rectangle().opacity(0.18)
                        Rectangle()
                            .fill(RecapPage.night.palette.accent)
                            .frame(width: isShown ? max(2, end - start) : 2)
                            .offset(x: start)
                            .animation(
                                reduceMotion
                                    ? nil
                                    : StoryPace.staysGrowth.delay(StoryPace.staysDelay + Double(index) * StoryPace.barStagger),
                                value: isShown
                            )
                        Rectangle().frame(width: 2).offset(x: proxy.size.width / 2 - 1)
                    }
                    .frame(height: scale > 1 ? 40 : 28)
                }
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(
                    stay.isOngoing
                        ? "\(night.date.longDayText), de la \(stay.arrival.clockText) până acum"
                        : "\(night.date.longDayText), de la \(stay.arrival.clockText) la \(stay.departure.clockText)"
                )
            }
            HStack {
                Text("18:00")
                Spacer()
                Text("00:00")
                Spacer()
                Text("06:00")
            }
            .font(.footnote.monospacedDigit().weight(.medium))
            // Sub bare: lățimea zilei și distanța de după ea, din rândurile de deasupra.
            .padding(.leading, 70 * scale + Theme.Space.m)
            .accessibilityHidden(true)
        }
        .dynamicTypeSize(...DynamicTypeSize.xLarge)
        .entering(isShown, order: 3)
    }

    private var staysByNight: [(night: VisitorStatistics.Day, stay: VisitorStatistics.Stay)] {
        recap.nights.compactMap { night in night.stay.map { (night, $0) } }
    }

    private func position(_ time: Date, on date: Date) -> Double {
        min(1, max(0, (time.timeIntervalSince(date) - axisStart) / axisLength))
    }
}

// MARK: - Profilul

extension FestivalRecap {
    /// Titlul pe rânduri, ca pe afiș; cuvintele nu se rup niciodată.
    var profileLines: [String] {
        switch profile {
        case .stage: ["Mereu", "la scenă"]
        case .nightOwl: ["Pasăre", "de noapte"]
        case .explorer: ["Peste tot", "câte puțin"]
        case .balanced: ["Și scenă,", "și plimbare"]
        }
    }

    /// Cifra din care iese profilul, ca titlul să nu pară ghicit.
    var profileReason: String {
        switch profile {
        case .stage: "\(stagePercent)% din timpul tău în Nibiru a fost la o scenă."
        case .nightOwl: "\(afterMidnightPercent)% din timpul tău a fost după miezul nopții."
        case .explorer: "Ai trecut prin \(counted(zones.count, one: "zonă", many: "zone")) diferite."
        case .balanced: "\(stagePercent)% din timpul tău în Nibiru a fost la o scenă, restul prin complex."
        }
    }
}

private struct ProfilePage: View {
    let recap: FestivalRecap
    let isShown: Bool

    var body: some View {
        VStack(spacing: 0) {
            VStack(alignment: .leading, spacing: 14) {
                Text("Profilul tău")
                    .font(.title2.weight(.semibold))
                    .entering(isShown)
                StackedPoster(lines: recap.profileLines, size: 116)
                    .entering(isShown, order: 1)
                Text(recap.profileReason)
                    .font(.title3.weight(.semibold))
                    .entering(isShown, order: 3)
            }
            .padding(.horizontal, Theme.Space.xl)
            .padding(.top, 84)
            .frame(maxWidth: .infinity, alignment: .leading)
            .layoutPriority(1)

            SoundRings(isShown: isShown)
                .foregroundStyle(RecapPage.profile.palette.accent)
                .padding(.top, 24)
                .ignoresSafeArea(edges: .bottom)
        }
    }
}

/// Unde de sunet care pleacă de la scenă, din josul ecranului.
private struct SoundRings: View {
    let isShown: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        GeometryReader { proxy in
            // Raza cea mai mare ajunge exact până sub text, oricât de înalt e ecranul.
            let step = proxy.size.width * 0.125
            let count = max(1, Int((proxy.size.height + 30) / step))
            ForEach(0..<count, id: \.self) { ring in
                let size = (proxy.size.height + 30 - CGFloat(count - 1 - ring) * step) * 2
                Circle()
                    .strokeBorder(lineWidth: step * 0.34)
                    .frame(width: size, height: size)
                    .scaleEffect(isShown || reduceMotion ? 1 : StoryPace.ringStartScale)
                    .opacity(isShown ? 1 : 0)
                    .animation(
                        reduceMotion ? nil : StoryPace.rings.delay(Double(ring) * StoryPace.ringStagger), value: isShown
                    )
                    .position(x: proxy.size.width / 2, y: proxy.size.height + 30)
            }
        }
        .accessibilityHidden(true)
    }
}
