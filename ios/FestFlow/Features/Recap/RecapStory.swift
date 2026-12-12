import Observation
import SwiftUI

/// Cadrele poveștii. Un cadru fără date nu apare deloc, în loc să arate zero.
enum RecapPage: Hashable {
    case opening, time, topArtist, ranking, favourites, zones, night, profile, summary

    static func pages(for recap: FestivalRecap) -> [RecapPage] {
        var pages: [RecapPage] = [.opening, .time]
        if !recap.artists.isEmpty { pages.append(.topArtist) }
        if recap.artists.count > 1 { pages.append(.ranking) }
        if recap.knowsVisits, !recap.favourites.isEmpty { pages.append(.favourites) }
        if !recap.zones.isEmpty { pages.append(.zones) }
        if recap.timeAfterMidnight > 0 { pages.append(.night) }
        if !recap.zones.isEmpty { pages.append(.profile) }
        return pages + [.summary]
    }

    var palette: StoryPalette {
        switch self {
        case .opening: .electric
        case .time: .rose
        case .topArtist: .night
        case .ranking: .sand
        case .favourites: .lilac
        case .zones: .night
        case .night: .electric
        case .profile: .sea
        case .summary: .night
        }
    }
}

/// Povestea pe tot ecranul: atinge dreapta sau stânga ca să schimbi cadrul, ține apăsat pentru pauză,
/// trage în jos ca să închizi. Cu VoiceOver sau mișcare redusă, cadrele nu trec singure.
struct RecapStory: View {
    let recap: FestivalRecap
    let isSampleData: Bool

    @Environment(\.dismiss) private var dismiss
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityVoiceOverEnabled) private var isVoiceOverRunning
    @Environment(\.scenePhase) private var scenePhase
    @State private var index = 0
    /// Revine singur la `false` și când sistemul întrerupe atingerea, de exemplu la ieșirea din aplicație.
    @GestureState private var isHeld = false
    @State private var touchStart: Date?
    @State private var clock = StoryClock()

    private var pages: [RecapPage] { RecapPage.pages(for: recap) }
    private var page: RecapPage { pages[min(index, pages.count - 1)] }
    private var advancesAlone: Bool { !reduceMotion && !isVoiceOverRunning && page != .summary }

    var body: some View {
        let palette = page.palette
        GeometryReader { proxy in
            ZStack {
                palette.background.ignoresSafeArea()
                RecapPageView(page: page, recap: recap, isSampleData: isSampleData)
                    .id(page)
                    .transition(.opacity)
                touchLayer(width: proxy.size.width)
            }
        }
        .overlay(alignment: .top) { topBar(palette) }
        .overlay(alignment: .bottom) {
            if page == .summary { RecapShareButton(recap: recap, isSampleData: isSampleData) }
        }
        .foregroundStyle(palette.foreground)
        .statusBarHidden()
        .posterScaled()
        .sensoryFeedback(.impact(weight: .light), trigger: index)
        .accessibilityAction(.escape) { dismiss() }
        .task(id: ClockKey(index: index, runs: advancesAlone && !isHeld && scenePhase == .active)) {
            guard advancesAlone, !isHeld, scenePhase == .active else { return }
            if await clock.run() { go(1) }
        }
    }

    private struct ClockKey: Hashable {
        let index: Int
        let runs: Bool
    }

    private func go(_ step: Int) {
        let next = index + step
        guard pages.indices.contains(next) else {
            if step < 0 { clock.reset() }
            return
        }
        clock.reset()
        withAnimation(.easeOut(duration: reduceMotion ? 0 : 0.25)) { index = next }
    }

    private func touchLayer(width: CGFloat) -> some View {
        Color.clear
            .contentShape(.rect)
            .gesture(
                DragGesture(minimumDistance: 0)
                    .updating($isHeld) { _, isHeld, _ in isHeld = true }
                    .onEnded { value in
                        let held = touchStart.map { Date.now.timeIntervalSince($0) } ?? 0
                        if value.translation.height > 110 {
                            dismiss()
                        } else if held < 0.3, abs(value.translation.width) < 20, abs(value.translation.height) < 20 {
                            go(value.startLocation.x < width * 0.3 ? -1 : 1)
                        } else if abs(value.translation.width) > 60 {
                            go(value.translation.width < 0 ? 1 : -1)
                        }
                    }
            )
            .onChange(of: isHeld) { if isHeld { touchStart = .now } }
            .accessibilityRepresentation {
                HStack {
                    Button("Cadrul anterior") { go(-1) }.disabled(index == 0)
                    Button("Cadrul următor") { go(1) }.disabled(index == pages.count - 1)
                }
            }
    }

    private func topBar(_ palette: StoryPalette) -> some View {
        VStack(spacing: 6) {
            HStack(spacing: 4) {
                ForEach(pages.indices, id: \.self) { position in
                    StorySegment(clock: clock, position: position, current: index, fillsAlone: advancesAlone)
                }
            }
            .frame(height: 3)
            .accessibilityElement()
            .accessibilityLabel("Cadrul \(index + 1) din \(pages.count)")

            HStack {
                if isSampleData {
                    Text("Date demo")
                        .font(.caption.weight(.semibold))
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                        .overlay(Capsule().strokeBorder(palette.foreground.opacity(0.6)))
                        .accessibilityLabel("Date demonstrative, nu reale")
                }
                Spacer()
                Button { dismiss() } label: {
                    Image(systemName: "xmark")
                        .font(.body.weight(.bold))
                        .frame(width: 44, height: 44)
                        .contentShape(.rect)
                }
                .accessibilityLabel("Închide povestea")
            }
        }
        .padding(.horizontal, Theme.gutter)
        .padding(.top, 8)
        .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
    }
}

/// Ceasul unui cadru. Separat de ecran, ca doar bara de progres să se redeseneze de 30 de ori pe secundă.
@Observable
final class StoryClock {
    private(set) var progress = 0.0
    @ObservationIgnored private let duration = 6.5

    func reset() { progress = 0 }

    /// Continuă de unde a rămas. Întoarce `true` dacă a ajuns la capăt, `false` dacă a fost oprit.
    func run() async -> Bool {
        var last = ContinuousClock.now
        while progress < 1 {
            do { try await Task.sleep(for: .milliseconds(33)) } catch { return false }
            let now = ContinuousClock.now
            progress = min(1, progress + (now - last) / .seconds(duration))
            last = now
        }
        return true
    }
}

private struct StorySegment: View {
    let clock: StoryClock
    let position: Int
    let current: Int
    let fillsAlone: Bool

    var body: some View {
        let fill = position < current ? 1 : position > current ? 0 : fillsAlone ? clock.progress : 1
        GeometryReader { proxy in
            Capsule().opacity(0.28)
            Capsule().frame(width: proxy.size.width * fill)
        }
    }
}
