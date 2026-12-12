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
            // Cât ține estomparea, conținutul vechi și cel nou stau unul peste altul, nu unul sub altul.
            ZStack { content.frame(maxWidth: .infinity, maxHeight: .infinity) }
                .motion(value: phase)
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
            case .loading: LineUpPlaceholder()
            case .failed(let message): LoadFailureView(message: message) { await model.loadEvent() }
            case .loaded(let event): LineUpContent(event: event, showDiscover: showDiscover).id(event.id)
            }
        }
    }

    /// Ce arată ecranul. Când se schimbă, conținutul nou îl înlocuiește pe cel vechi printr-o estompare: programul
    /// sosit ia locul formelor care l-au ținut, fără să apară dintr-odată.
    private enum Phase: Equatable {
        case noFestival, loading, failed
        case loaded(FestivalEvent.ID)
    }

    private var phase: Phase {
        guard model.chosenEventID != nil else { return .noFestival }
        switch model.event {
        case .loading: return .loading
        case .failed: return .failed
        case .loaded(let event): return .loaded(event.id)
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
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        // La literele cele mai mari nu încap amândouă pe un rând: numele s-ar tăia, iar „Schimbă” s-ar rupe în silabe.
        let isStacked = typeSize.isAccessibilitySize
        let layout = isStacked
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: 0))
            : AnyLayout(HStackLayout(alignment: .firstTextBaseline, spacing: Theme.Space.m))
        layout {
            Text(event.name)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(Theme.secondaryText)
                .lineLimit(isStacked ? nil : 1)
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
                        .padding(.leading, isStacked ? 0 : Theme.Space.m)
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
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var filter: Filter
    /// Vibrațiile pornesc de la acțiunile de aici, nu de la lista de favoriți: aceasta se schimbă și din alte file
    /// (biletul eliminat o golește), iar acolo o vibrație n-ar avea nicio cauză.
    @State private var starTaps = 0
    @State private var reorders = 0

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

            // Lista nouă intră peste cea veche, în același loc, ca să se vadă că s-a schimbat seara.
            ZStack {
                switch filter {
                case .favourites:
                    FavouritesList(event: event, toggle: toggle, move: move).transition(.listChange)
                case .night(let id):
                    if let night = event.nights.first(where: { $0.id == id }) {
                        NightList(night: night, toggle: toggle).id(night.id).transition(.listChange)
                    }
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .sensoryFeedback(Theme.Haptic.selection, trigger: starTaps)
        .sensoryFeedback(Theme.Haptic.settle, trigger: reorders)
    }

    /// Steaua e apăsată des, deci răspunsul e scurt: simbolul se umple sau se golește, numele își schimbă culoarea,
    /// iar în lista de favoriți rândul iese din listă.
    private func toggle(_ artist: Artist) {
        withAnimation(Theme.Motion.resolved(Theme.Motion.quick, reduced: reduceMotion)) { model.toggleFavourite(artist) }
        starTaps += 1
    }

    /// Mutarea prin tragere e deja arătată de listă; vibrația confirmă că favoritul s-a așezat.
    private func move(from source: IndexSet, to destination: Int) {
        model.moveFavourites(from: source, to: destination)
        reorders += 1
    }
}

private struct NightList: View {
    let night: FestivalNight
    let toggle: (Artist) -> Void

    var body: some View {
        let midnight = Calendar.festival.date(byAdding: .day, value: 1, to: night.date) ?? night.date
        ScrollView {
            LazyVStack(spacing: 0) {
                ForEach(night.performances.filter { $0.start < midnight }) { PerformanceRow(performance: $0, toggle: toggle) }
                let late = night.performances.filter { $0.start >= midnight }
                if !late.isEmpty {
                    Text("După miezul nopții")
                        .font(.headline)
                        .foregroundStyle(Theme.secondaryText)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.top, 26)
                        .padding(.bottom, Theme.Space.s)
                        .accessibilityAddTraits(.isHeader)
                    ForEach(late) { PerformanceRow(performance: $0, toggle: toggle) }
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
    let toggle: (Artist) -> Void
    @Environment(AppModel.self) private var model

    var body: some View {
        let artist = performance.artist
        let isFavourite = model.isFavourite(artist)
        PerformanceLine(time: performance.start.clockText, name: artist.name, isHighlighted: isFavourite) {
            FavouriteButton(isFavourite: isFavourite) { toggle(artist) }
        }
        .favouriteAccessibility(label: "\(artist.name), \(performance.start.clockText)", isFavourite: isFavourite) {
            toggle(artist)
        }
    }
}

/// Rândul unui concert: ora, artistul și, la capăt, steaua. Îl folosesc și rândurile care țin locul programului
/// cât se încarcă, ca la sosirea lui nimic să nu sară din loc.
private struct PerformanceLine<Trailing: View>: View {
    let time: String
    let name: String
    var isHighlighted = false
    @ViewBuilder let trailing: Trailing

    var body: some View {
        HStack(spacing: 14) {
            Text(time)
                .font(.callout.monospacedDigit().weight(.medium))
                .foregroundStyle(Theme.secondaryText)
                .frame(minWidth: 48, alignment: .leading)
                .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
            Text(name)
                .poster(38)
                .foregroundStyle(isHighlighted ? Theme.ticketed : Theme.text)
                .frame(maxWidth: .infinity, alignment: .leading)
            trailing
        }
        .padding(.vertical, Theme.Space.s)
        .overlay(alignment: .top) { Rectangle().fill(Theme.line).frame(height: 1) }
    }
}

/// Ce se vede cât se încarcă programul: forma ecranului, cu forme gri în locul textelor, ca locul să nu rămână gol.
/// Textele de aici nu se văd niciodată; dau doar lungimea formelor.
private struct LineUpPlaceholder: View {
    private static let names = ["Artist ales", "Alt artist", "Încă un nume", "Artist", "Artist nou", "Ultimul"]

    var body: some View {
        VStack(spacing: 0) {
            Text(verbatim: "Festivalul ales")
                .font(.subheadline.weight(.semibold))
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, Theme.gutter)
            NightPicker(
                items: (0..<4).map { .init(id: $0, top: "Zi", bottom: "00", spoken: "") },
                selection: .constant(-1)
            )
            .padding(.horizontal, Theme.gutter)
            .padding(.vertical, 14)
            VStack(spacing: 0) {
                ForEach(Self.names, id: \.self) { name in
                    PerformanceLine(time: "00:00", name: name) { FavouriteButton(isFavourite: false) {} }
                }
            }
            .padding(.horizontal, Theme.gutter)
            Spacer(minLength: 0)
        }
        .loadingPlaceholder()
        .allowsHitTesting(false)
        .accessibilityRepresentation { Text("Se încarcă programul") }
    }
}

private struct FavouritesList: View {
    let event: FestivalEvent
    let toggle: (Artist) -> Void
    let move: (IndexSet, Int) -> Void
    @Environment(AppModel.self) private var model
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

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
            let favourites = model.favouriteArtists
            List {
                Section {
                    ForEach(Array(favourites.enumerated()), id: \.element.id) { index, artist in
                        row(index, artist, count: favourites.count)
                    }
                    .onMove(perform: move)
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

    private func row(_ index: Int, _ artist: Artist, count: Int) -> some View {
        let set = event.nights.flatMap(\.performances).first { $0.artist.id == artist.id }
        let when = set.map { "\(eveningName(of: $0)), \($0.start.clockText)" }
        let isFavourite = model.isFavourite(artist)
        return HStack(spacing: 14) {
            Text("\(index + 1)")
                .poster(52, relativeTo: .largeTitle)
                .foregroundStyle(Theme.ticketed)
                .frame(minWidth: 34, alignment: .leading)
            VStack(alignment: .leading, spacing: 0) {
                Text(artist.name).poster(32)
                if let when {
                    Text(when)
                        .font(.callout.monospacedDigit())
                        .foregroundStyle(Theme.secondaryText)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            FavouriteButton(isFavourite: isFavourite) { toggle(artist) }
        }
        .favouriteAccessibility(
            label: ["Locul \(index + 1)", artist.name, when].compactMap(\.self).joined(separator: ", "),
            isFavourite: isFavourite
        ) { toggle(artist) }
        // Tragerea de mâner e singurul gest de mutare; cine nu-l poate face mută favoritul cu un loc din acțiunile
        // elementului (VoiceOver, Control vocal, Control prin comutatoare, tastatura).
        .accessibilityActions {
            if index > 0 {
                Button("Mută mai sus") { moveByOne(index, to: index - 1) }
            }
            if index < count - 1 {
                Button("Mută mai jos") { moveByOne(index, to: index + 2) }
            }
        }
    }

    /// `destination` are sensul din `onMove`: locul dinaintea căruia ajunge favoritul, numărat înainte de mutare.
    private func moveByOne(_ index: Int, to destination: Int) {
        withAnimation(Theme.Motion.resolved(reduced: reduceMotion)) { move(IndexSet(integer: index), destination) }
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
    let isFavourite: Bool
    let toggle: () -> Void
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        Button(action: toggle) {
            Image(systemName: isFavourite ? "star.fill" : "star")
                .font(.title3)
                .foregroundStyle(isFavourite ? Theme.ticketed : Theme.secondaryText)
                .contentTransition(.symbolChange(reduced: reduceMotion))
                // Crește cu textul ales în sistem, dar se oprește odată cu numele artiștilor de lângă ea: mai mare,
                // ar strânge rândul până la un cuvânt pe linie. Ținta rămâne de cel puțin 44 pt și cuprinde steaua.
                .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
                .frame(minWidth: 44, minHeight: 44)
                .contentShape(.rect)
        }
        .buttonStyle(.borderless)
    }
}

extension View {
    /// Tot rândul e un singur element pentru VoiceOver: se citește o dată, cu artistul, iar dubla atingere îl pune
    /// la favoriți sau îl scoate, ca steaua. Altfel ora, numele și steaua ar fi trei opriri, cu numele spus de două ori.
    fileprivate func favouriteAccessibility(
        label: String, isFavourite: Bool, toggle: @escaping () -> Void
    ) -> some View {
        accessibilityElement(children: .ignore)
            .accessibilityLabel(label)
            .accessibilityValue(isFavourite ? "Favorit" : "Nu e la favoriți")
            .accessibilityHint(isFavourite ? "Scoate din favoriți" : "Adaugă la favoriți")
            .accessibilityAddTraits(.isButton)
            .accessibilityAction(.default, toggle)
    }
}

// Mișcările de mai jos lipsesc din `Design/Motion.swift`. Sunt făcute din piesele de acolo și pot fi mutate în el
// dacă le mai folosește un ecran.

extension AnyTransition {
    /// O listă care o înlocuiește pe alta în același loc: cea nouă urcă puțin și se limpezește, cea veche dispare
    /// pe loc. Dacă s-ar estompa și ea, timp de o clipă s-ar citi două liste de nume mari una peste alta.
    /// Cu „Reducere mișcare”, `rise` e doar estompare.
    fileprivate static var listChange: AnyTransition {
        .asymmetric(insertion: .rise, removal: AnyTransition(LeavingAtOnce()))
    }
}

/// Ieșirea fără animație: conținutul devine invizibil chiar în clipa în care e scos, oricare ar fi animația
/// schimbării. Nu se mișcă nimic, deci nu are nimic de redus.
private struct LeavingAtOnce: Transition {
    func body(content: Content, phase: TransitionPhase) -> some View {
        content
            .opacity(phase == .didDisappear ? 0 : 1)
            .animation(nil, value: phase)
    }
}

extension ContentTransition {
    /// Un simbol care trece dintr-o stare în alta, cum e steaua plină și cea goală: efectul de înlocuire al
    /// sistemului, scurt și pe loc. Cu „Reducere mișcare”, doar estompare, fără micșorare.
    fileprivate static func symbolChange(reduced: Bool) -> ContentTransition {
        reduced ? .opacity : .symbolEffect(.replace)
    }
}

/// Rândul nu se rupe după cratima din „să-i” sau „pune-i”: „i” ar rămâne singur pe rândul următor.
/// Semnul pus după cratimă (U+2060) nu se vede și nu se citește.
private func joiningHyphens(_ text: String) -> String {
    text.replacing("-", with: "-\u{2060}")
}
