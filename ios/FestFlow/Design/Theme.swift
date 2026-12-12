import SwiftUI

/// Tema aplicației, într-un singur fișier: culori, colțuri, distanțe și rolurile de text.
/// Valorile vin din `design/tokens.json`, prin `DesignTokens` (generat cu `node design/build.mjs`), deci sunt
/// aceleași cu ale panoului și ale simulatorului. Ecranele nu scriu valori proprii: iau de aici, din
/// `Components.swift` și din desenele din `Assets.xcassets/Illustrations`.
nonisolated enum Theme {
    static let background = Color(DesignTokens.background)
    /// Carduri.
    static let surface = Color(DesignTokens.surface)
    /// Ce stă pe un card: blocuri, pictograma unui rând.
    static let surfaceRaised = Color(DesignTokens.surfaceRaised)
    static let text = Color(DesignTokens.text)
    static let secondaryText = Color(DesignTokens.textSecondary)
    /// Separatoare și conturul cardului.
    static let line = Color(DesignTokens.line)
    /// Conturul butonului secundar și al câmpurilor: se vede pe orice fundal al temei.
    static let outline = Color(DesignTokens.outline)

    /// Acțiunea principală și elementul ales.
    static let brand = Color(DesignTokens.brand)
    /// Capătul degradeului abia vizibil de pe butonul principal și de pe bilet.
    static let brandEnd = Color(DesignTokens.brandEnd)
    /// Text și simboluri peste roz.
    static let onBrand = Color(DesignTokens.onBrand)

    /// „Cu bilet”, aceeași culoare ca în panou și în simulator.
    static let ticketed = Color(DesignTokens.ticket)
    /// „Promenadă”, adică acces liber.
    static let open = Color(DesignTokens.promenade)
    /// Text și simboluri peste o suprafață plină în culoarea biletului sau a promenadei.
    static let onAccent = Color(DesignTokens.onBrand)
    /// Punctul „ești aici”: albastrul cunoscut din Hărți, ca să nu pară o zonă cu bilet.
    static let position = Color(DesignTokens.position)
    static let error = Color(DesignTokens.error)

    /// Încărcarea zonelor, cu cele trei culori din panou: verde, auriu, roșu. Înseamnă doar asta și apar doar
    /// pe harta colorată după aglomerație. Treptele care împart o culoare se deosebesc prin simbol și cuvânt.
    static let loadFree = Color(DesignTokens.loadLow)
    static let loadNearlyEmpty = Color(DesignTokens.loadLow)
    static let loadFilling = Color(DesignTokens.loadHigh)
    static let loadNearlyFull = Color(DesignTokens.loadHigh)
    static let loadFull = Color(DesignTokens.loadFull)
    static let loadOverFull = Color(DesignTokens.loadFull)

    /// Codul QR rămâne închis pe deschis în ambele teme, altfel cititoarele îl pot refuza: fundalul e cardul
    /// temei deschise.
    static let codeBackground = Color(hex: DesignTokens.surface.light)

    /// Colțurile rotunjite. Butoanele și etichetele sunt pastile, deci nu au rază.
    nonisolated enum Radius {
        /// Carduri, biletul, copertele.
        static let card = CGFloat(DesignTokens.cardRadius)
        /// Un bloc dintr-un card.
        static let inner = CGFloat(DesignTokens.innerRadius)
        /// Câmpuri și căsuțe, cum sunt serile din selector.
        static let control = CGFloat(DesignTokens.controlRadius)
        /// Piese mici: pictograma unui rând, fundalul codului QR.
        static let small = CGFloat(DesignTokens.smallRadius)
        static let inset = small
    }

    /// Distanțele dintre elemente, pe o grilă de 4.
    nonisolated enum Space {
        static let xs = CGFloat(DesignTokens.spaceXs)
        static let s = CGFloat(DesignTokens.spaceS)
        static let m = CGFloat(DesignTokens.spaceM)
        /// Și marginea laterală a ecranelor, aceeași cu a titlului mare din iOS.
        static let l = CGFloat(DesignTokens.spaceL)
        static let xl = CGFloat(DesignTokens.spaceXl)
        static let xxl = CGFloat(DesignTokens.spaceXxl)
    }

    /// Litera de afiș: groasă, îngustă, cu majuscule. Rămâne doar în cadrele poveștii „Festivalul tău”, pe
    /// cardul care pornește povestea și la numele festivalului de pe bilet. Vezi `poster(_:)`.
    nonisolated enum Poster {
        static let weight: Font.Weight = .black
        static let width: Font.Width = .compressed
        static let uppercase = true
        /// Cu cât se strâng rândurile unui titlu pe mai multe rânduri, ca parte din mărimea literei.
        static let lineTightening: CGFloat = 0.2
    }

    /// Suprafața minimă care răspunde la atingere, din ghidurile Apple.
    static let hitTarget: CGFloat = 44
    /// Înălțimea minimă a butoanelor mari.
    static let buttonHeight: CGFloat = 50

    static let cornerRadius = Radius.control
    static let gutter = Space.l
}

extension Color {
    /// O culoare din tokeni, cu valoarea temei deschise și a celei închise.
    ///
    /// `nonisolated`, ca și închiderea de mai jos: SwiftUI rezolvă culorile și pe firul lui de randare,
    /// iar o închidere legată de MainActor ar opri aplicația acolo.
    fileprivate nonisolated init(_ token: (light: UInt32, dark: UInt32)) {
        let (light, dark) = token
        self.init(uiColor: UIColor { @Sendable traits in traits.userInterfaceStyle == .dark ? UIColor(hex: dark) : UIColor(hex: light) })
    }

    fileprivate nonisolated init(hex: UInt32) { self.init(uiColor: UIColor(hex: hex)) }
}

extension UIColor {
    fileprivate nonisolated convenience init(hex: UInt32) {
        self.init(
            red: CGFloat((hex >> 16) & 0xFF) / 255,
            green: CGFloat((hex >> 8) & 0xFF) / 255,
            blue: CGFloat(hex & 0xFF) / 255,
            alpha: 1
        )
    }
}

/// Culorile unui cadru din povestea „Festivalul tău”: șase fundaluri plate, făcute din culorile temei.
/// Aceleași pe temă deschisă și închisă, ca o serie de afișe. Verdele, auriul și roșul lipsesc intenționat:
/// ele înseamnă doar încărcarea zonelor.
struct StoryPalette: Hashable, Sendable {
    let background: Color
    let foreground: Color
    let accent: Color

    private nonisolated init(_ token: (background: UInt32, text: UInt32, accent: UInt32)) {
        background = Color(hex: token.background)
        foreground = Color(hex: token.text)
        accent = Color(hex: token.accent)
    }

    nonisolated static let night = StoryPalette(DesignTokens.storyNight)
    nonisolated static let indigo = StoryPalette(DesignTokens.storyIndigo)
    nonisolated static let sky = StoryPalette(DesignTokens.storySky)
    nonisolated static let pink = StoryPalette(DesignTokens.storyPink)
    nonisolated static let paper = StoryPalette(DesignTokens.storyPaper)
    nonisolated static let lilac = StoryPalette(DesignTokens.storyLilac)

    // Numele dinaintea temei unice, până trec ecranele poveștii pe cele noi.
    nonisolated static let electric = indigo
    nonisolated static let sea = sky
    nonisolated static let rose = pink
    nonisolated static let sand = paper
}

// MARK: - Rolurile de text

extension Theme {
    /// Cele opt roluri de text ale aplicației. Fiecare e legat de un stil de text din iOS, deci crește cu
    /// mărimea aleasă în sistem. Se pun cu `.textRole(_:)`; ecranele nu scriu mărimi proprii.
    nonisolated enum TextRole: CaseIterable, Sendable {
        /// Titlul fiecărei file.
        case screen
        /// Totalul de ore, prețul total. Cifre de lățime egală.
        case figure
        /// Mesajul principal al unui card, artistul din program.
        case title
        /// Titlul unui card, textul butoanelor.
        case heading
        /// Numele unei zone, un rând de listă.
        case lead
        /// Explicații, de obicei în culoarea secundară.
        case body
        /// Legende, etichete pastilă.
        case label
        /// Ore, durate, prețuri în rânduri. Cifre de lățime egală.
        case time

        var token: DesignTokens.TextRole {
            switch self {
            case .screen: DesignTokens.textScreen
            case .figure: DesignTokens.textFigure
            case .title: DesignTokens.textTitle
            case .heading: DesignTokens.textHeading
            case .lead: DesignTokens.textLead
            case .body: DesignTokens.textBody
            case .label: DesignTokens.textLabel
            case .time: DesignTokens.textTime
            }
        }

        var font: Font {
            let font = Font.system(token.style.textStyle, weight: token.weight.fontWeight)
            return token.tabular ? font.monospacedDigit() : font
        }

        /// De la ce mărime de text din sistem rolul nu mai crește: textul mare ar rupe cuvintele pe un iPhone
        /// îngust. Cu cât rolul e mai mare, cu atât se oprește mai devreme.
        var largestSize: DynamicTypeSize {
            switch token.style {
            case .largeTitle: .accessibility1
            case .title2: .accessibility2
            default: .accessibility3
            }
        }
    }

    /// Rolurile poveștii „Festivalul tău”, pe litera de afiș. Separate de cele opt, fiindcă aici textul e imagine.
    nonisolated enum PosterRole: CaseIterable, Sendable {
        /// Cifra uriașă a unui cadru.
        case figure
        /// Mesajul unui cadru.
        case hero
        /// Titlul unui cadru, numele festivalului de pe bilet.
        case title
        /// Rânduri de afiș: artiști, zile.
        case line

        var size: CGFloat {
            switch self {
            case .figure: 180
            case .hero: 84
            case .title: 48
            case .line: 30
            }
        }

        var style: Font.TextStyle { self == .line ? .title2 : .largeTitle }
    }
}

extension DesignTokens.TextStyle {
    fileprivate nonisolated var textStyle: Font.TextStyle {
        switch self {
        case .largeTitle: .largeTitle
        case .title2: .title2
        case .headline: .headline
        case .body: .body
        case .subheadline: .subheadline
        case .caption: .caption
        }
    }
}

extension DesignTokens.TextWeight {
    fileprivate nonisolated var fontWeight: Font.Weight {
        switch self {
        case .bold: .bold
        case .semibold: .semibold
        case .medium: .medium
        case .regular: .regular
        }
    }
}

extension View {
    /// Pune textul pe unul dintre cele opt roluri ale temei.
    func textRole(_ role: Theme.TextRole) -> some View {
        font(role.font).dynamicTypeSize(...role.largestSize)
    }
}

extension EnvironmentValues {
    /// Cât de lat este telefonul față de iPhone 17 (402 pt). Litera de afiș crește cu el, ca pe un Pro Max
    /// afișul să fie mai mare, nu mai gol.
    @Entry var posterScale: CGFloat = 1
}

extension View {
    /// Se pune o dată, pe rădăcina ecranului.
    func posterScaled() -> some View { modifier(PosterScaling()) }
}

private struct PosterScaling: ViewModifier {
    @State private var width: CGFloat = 402

    func body(content: Content) -> some View {
        content
            .environment(\.posterScale, min(1.2, max(0.9, width / 402)))
            .onGeometryChange(for: CGFloat.self, of: \.size.width) { width = $0 }
    }
}

/// Litera de afiș: groasă, îngustă, cu majuscule. Pentru titluri, artiști și cifre mari; crește cu textul ales
/// în sistem, dar se oprește înainte să rupă cuvintele.
private struct PosterType: ViewModifier {
    @ScaledMetric private var size: CGFloat
    @Environment(\.posterScale) private var scale
    private let uppercase: Bool

    init(size: CGFloat, relativeTo style: Font.TextStyle, uppercase: Bool) {
        _size = ScaledMetric(wrappedValue: size, relativeTo: style)
        self.uppercase = uppercase
    }

    func body(content: Content) -> some View {
        content
            .font(.system(size: size * scale, weight: Theme.Poster.weight).width(Theme.Poster.width))
            .textCase(uppercase ? .uppercase : nil)
    }
}

extension View {
    /// Litera de afiș, pe unul dintre cele patru roluri ale poveștii.
    func poster(_ role: Theme.PosterRole, uppercase: Bool = Theme.Poster.uppercase) -> some View {
        // Plafonul stă în afara modificatorului, altfel @ScaledMetric de dinăuntru nu l-ar vedea.
        modifier(PosterType(size: role.size, relativeTo: role.style, uppercase: uppercase))
            .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
    }

    @available(*, deprecated, message: "Folosește un rol: .textRole(_:) sau, în poveste, .poster(_: Theme.PosterRole).")
    func poster(
        _ size: CGFloat, relativeTo style: Font.TextStyle = .title, uppercase: Bool = Theme.Poster.uppercase
    ) -> some View {
        modifier(PosterType(size: size, relativeTo: style, uppercase: uppercase))
            .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
    }
}

/// Cuvinte de afiș unul sub altul, mai strânse decât rândurile obișnuite de text.
struct StackedPoster: View {
    let lines: [String]
    let size: CGFloat
    @Environment(\.posterScale) private var scale

    var body: some View {
        VStack(alignment: .leading, spacing: -size * scale * Theme.Poster.lineTightening) {
            ForEach(Array(lines.enumerated()), id: \.offset) { _, line in
                Text(line)
                    .poster(size, relativeTo: .largeTitle)
                    .lineLimit(1)
                    .minimumScaleFactor(0.4)
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(lines.joined(separator: " "))
    }
}

/// Titlul unui ecran, în locul titlului mare din iOS.
struct ScreenHeader: View {
    let title: String
    let isSampleData: Bool

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(title)
                .poster(52, relativeTo: .largeTitle)
                .lineLimit(1)
                .minimumScaleFactor(0.6)
                .foregroundStyle(Theme.text)
                .accessibilityAddTraits(.isHeader)
            Spacer(minLength: 12)
            if isSampleData { SampleDataBadge() }
        }
    }
}

/// Acțiunea principală a unui ecran: negru pe deschis și invers. Violetul rămâne pentru „cu bilet”.
struct PrimaryButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.headline)
            .foregroundStyle(isEnabled ? Theme.background : Theme.secondaryText)
            .padding(.horizontal, 20)
            .frame(maxWidth: .infinity, minHeight: Theme.buttonHeight)
            .background(isEnabled ? Theme.text : Theme.line, in: .rect(cornerRadius: Theme.Radius.control))
            .pressed(configuration.isPressed)
    }
}

/// „Date simulate”: apare peste tot unde cifrele sau programul nu vin de la vizitatori reali.
/// O singură piesă, cu același text peste tot; pe un fundal plin de culoare ia culoarea textului de acolo.
struct SampleDataBadge: View {
    /// Pe bilet, pe afiș și în cadrele poveștii: culoarea vine de la textul din jur, nu din temă.
    var onColor = false

    static let text = "Date simulate"
    private static let height: CGFloat = 26

    var body: some View {
        Text(Self.text)
            .font(Theme.TextRole.label.font.weight(.semibold))
            .foregroundStyle(onColor ? AnyShapeStyle(.foreground) : AnyShapeStyle(Theme.secondaryText))
            .padding(.horizontal, 10)
            .frame(minHeight: Self.height)
            .overlay {
                Capsule().strokeBorder(onColor ? AnyShapeStyle(.foreground.opacity(0.55)) : AnyShapeStyle(Theme.secondaryText.opacity(0.5)))
            }
            .fixedSize()
            .dynamicTypeSize(...DynamicTypeSize.xxLarge)
            .accessibilityLabel("Date simulate, nu reale")
    }
}

/// Eroare de încărcare cu reîncercare, la fel pe toate ecranele.
struct LoadFailureView: View {
    let message: String
    let retry: () async -> Void

    var body: some View {
        ContentUnavailableView {
            Label("Nu s-a putut încărca", systemImage: "wifi.exclamationmark")
        } description: {
            Text(message)
        } actions: {
            Button { Task { await retry() } } label: {
                // Înălțimea stă în etichetă, ca toată suprafața de 44 pt să răspundă la atingere.
                Text("Încearcă din nou").frame(minHeight: 44)
            }
            .buttonStyle(.bordered)
        }
    }
}
