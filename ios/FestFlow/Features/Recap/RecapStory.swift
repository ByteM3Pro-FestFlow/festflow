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

/// Ritmul poveștii: cât stă un cadru și cum îi intră elementele. Stă aici, nu în `Theme.Motion`, pentru că ritmul
/// este chiar conținutul poveștii, nu o mișcare comună a aplicației. Cu „Reducere mișcare” nu se aplică nimic de aici:
/// cadrele nu trec singure, iar elementele sunt la locul lor din prima.
nonisolated enum StoryPace {
    /// Cât stă un cadru până trece singur la următorul.
    static let page: Duration = .seconds(6.5)
    /// Cât de des înaintează bara de progres.
    static let tick: Duration = .milliseconds(33)
    /// O atingere mai scurtă de atât schimbă cadrul; una mai lungă a fost o pauză.
    static let tapLimit: TimeInterval = 0.3

    /// Elementele unui cadru urcă de la `entranceOffset` și se limpezesc, la `entranceStagger` unul după altul.
    static let entrance = Animation.easeOut(duration: 0.55)
    static let entranceStagger = 0.11
    static let entranceOffset: CGFloat = 36

    /// Coloanele serilor („timp”) și barele de prezență („noapte”) cresc după ce au intrat titlurile.
    static let columnsGrowth = Animation.easeOut(duration: 0.7)
    static let columnsDelay = 0.35
    static let staysGrowth = Animation.easeOut(duration: 0.8)
    static let staysDelay = 0.4
    /// Decalajul dintre două coloane sau bare.
    static let barStagger = 0.1

    /// Undele de sunet din cadrul „profil” cresc dintr-o cincime din mărimea lor.
    static let rings = Animation.easeOut(duration: 0.9)
    static let ringStagger = 0.07
    static let ringStartScale: CGFloat = 0.2

    /// Viteza bannerului din deschidere, în puncte pe secundă.
    static let marqueeSpeed: Double = 46
}

/// Povestea pe tot ecranul: atinge dreapta sau stânga ca să schimbi cadrul, ține apăsat sau apasă pauza ca să o
/// oprești, trage în jos sau apasă X ca să închizi. Cu VoiceOver sau mișcare redusă, cadrele nu trec singure.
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
    /// Pauza pusă din buton. Ține și peste schimbările de cadru: vizitatorul a cerut-o, tot el o scoate.
    @State private var isPaused = false
    /// Câte cadre a schimbat vizitatorul. Doar ele vibrează; cele schimbate de ceas nu au o cauză pe care s-o simtă.
    @State private var turns = 0

    private var pages: [RecapPage] { RecapPage.pages(for: recap) }
    private var page: RecapPage { pages[min(index, pages.count - 1)] }
    private var advancesAlone: Bool { !reduceMotion && !isVoiceOverRunning && page != .summary }
    private var clockRuns: Bool { advancesAlone && !isHeld && !isPaused && scenePhase == .active }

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
        .sensoryFeedback(Theme.Haptic.selection, trigger: turns)
        .accessibilityAction(.escape) { dismiss() }
        .task(id: ClockKey(index: index, runs: clockRuns)) {
            guard clockRuns else { return }
            if await clock.run() { go(1, byVisitor: false) }
        }
        #if DEBUG
        .onAppear {
            if let name = DebugStory.page, let start = pages.firstIndex(where: { "\($0)" == name }) { index = start }
        }
        #endif
    }

    private struct ClockKey: Hashable {
        let index: Int
        let runs: Bool
    }

    private func go(_ step: Int, byVisitor: Bool = true) {
        let next = index + step
        guard pages.indices.contains(next) else {
            if step < 0 { clock.reset() }
            return
        }
        clock.reset()
        if byVisitor { turns += 1 }
        // Cu numele modulului: într-un `View`, `motion` simplu e modificatorul `motion(_:value:)`.
        withAnimation(Theme.Motion.resolved(Theme.Motion.standard, reduced: reduceMotion)) { index = next }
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
                        } else if held < StoryPace.tapLimit, abs(value.translation.width) < 20, abs(value.translation.height) < 20 {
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
            HStack(spacing: Theme.Space.xs) {
                ForEach(pages.indices, id: \.self) { position in
                    StorySegment(clock: clock, position: position, current: index, fillsAlone: advancesAlone)
                }
            }
            .frame(height: 3)
            .accessibilityElement()
            .accessibilityLabel("Cadrul \(index + 1) din \(pages.count)")

            HStack(spacing: 0) {
                if isSampleData {
                    Text("Date demo")
                        .font(.caption.weight(.semibold))
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                        .overlay(Capsule().strokeBorder(palette.foreground.opacity(0.6)))
                        .accessibilityLabel("Date demonstrative, nu reale")
                }
                Spacer()
                // Apăsarea lungă oprește și ea povestea, dar nimic de pe ecran nu spune asta: butonul e varianta ei
                // vizibilă și arată dacă povestea stă. Apare doar cât cadrele trec singure.
                if advancesAlone {
                    Button { isPaused.toggle() } label: { barIcon(isPaused ? "play.fill" : "pause.fill") }
                        .accessibilityLabel(isPaused ? "Continuă povestea" : "Pune povestea pe pauză")
                }
                Button { dismiss() } label: { barIcon("xmark") }
                    .accessibilityLabel("Închide povestea")
            }
        }
        .padding(.horizontal, Theme.gutter)
        .padding(.top, Theme.Space.s)
        .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
    }

    private func barIcon(_ symbol: String) -> some View {
        Image(systemName: symbol)
            .font(.body.weight(.bold))
            .frame(width: 44, height: 44)
            .contentShape(.rect)
    }
}

/// Ceasul unui cadru. Separat de ecran, ca doar bara de progres să se redeseneze de 30 de ori pe secundă.
@Observable
final class StoryClock {
    private(set) var progress = 0.0

    func reset() { progress = 0 }

    /// Continuă de unde a rămas. Întoarce `true` dacă a ajuns la capăt, `false` dacă a fost oprit.
    func run() async -> Bool {
        var last = ContinuousClock.now
        while progress < 1 {
            do { try await Task.sleep(for: StoryPace.tick) } catch { return false }
            let now = ContinuousClock.now
            progress = min(1, progress + (now - last) / StoryPace.page)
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

#if DEBUG
/// `-FFStory <cadru>`, împreună cu `-FFTab recap`: povestea se deschide singură la pornire, direct la cadrul dat
/// (`opening`, `time`, `topArtist`, `ranking`, `favourites`, `zones`, `night`, `profile`, `summary`). În Simulator
/// nu se poate atinge, deci altfel cadrele nu se pot captura.
enum DebugStory {
    static var page: String? { UserDefaults.standard.string(forKey: "FFStory") }
    /// O singură dată pe pornire: după ce e închisă, povestea nu se redeschide la întoarcerea în filă.
    static var hasOpened = false
}
#endif
