import SwiftUI

/// Direcția vizuală a aplicației, într-un singur fișier: culori, colțuri, distanțe și litera de afiș.
/// Ecranele nu scriu valori proprii, deci o direcție nouă înseamnă alte valori aici, alte piese în
/// `Components.swift` și alte desene în `Assets.xcassets/Illustrations`.
///
/// Tema întunecată este cea din docs/07; pe fundal deschis, violetul și turcoazul sunt închise cât să se citească.
nonisolated enum Theme {
    static let background = Color(light: 0xF5F6F8, dark: 0x0B0D10)
    static let surface = Color(light: 0xFCFCFD, dark: 0x14171C)
    static let text = Color(light: 0x14171C, dark: 0xE8EAED)
    static let secondaryText = Color(light: 0x565D69, dark: 0x9AA1AC)
    static let line = Color(light: 0xDCDFE5, dark: 0x272C34)

    /// „Cu bilet”, aceeași semnificație ca în panou.
    static let ticketed = Color(light: 0x5B48D0, dark: 0x8B7CF6)
    /// „Promenadă”, adică acces liber.
    static let open = Color(light: 0x0F766E, dark: 0x2DD4BF)
    /// Text și simboluri peste o suprafață plină violet sau turcoaz.
    static let onAccent = Color(light: 0xFCFCFD, dark: 0x0B0D10)
    /// Punctul „ești aici”: albastrul cunoscut din Hărți, ca să nu pară o zonă cu bilet.
    static let position = Color(light: 0x0A6CFF, dark: 0x4C9BFF)
    static let error = Color(light: 0xB3261E, dark: 0xFF8A80)

    /// Încărcarea zonelor, de la liber la plin. Verdele, galbenul și roșul înseamnă doar asta, ca în panou.
    static let loadFree = Color(light: 0x15803D, dark: 0x4ADE80)
    static let loadFilling = Color(light: 0x8A6A00, dark: 0xFACC15)
    static let loadNearlyFull = Color(light: 0xC2410C, dark: 0xFB923C)
    static let loadFull = Color(light: 0xB91C1C, dark: 0xF87171)
    /// Capetele scării de pe harta aplicației: aproape nimeni (cel mai deschis verde) și peste capacitate.
    static let loadNearlyEmpty = Color(light: 0x3E9B63, dark: 0xA7F3D0)
    static let loadOverFull = Color(light: 0x7F1D1D, dark: 0xDC2626)

    /// Codul QR rămâne închis pe deschis în ambele teme, altfel cititoarele îl pot refuza.
    static let codeBackground = Color(light: 0xFCFCFD, dark: 0xFCFCFD)

    /// Colțurile rotunjite.
    nonisolated enum Radius {
        /// Butoane, câmpuri, etichete.
        static let control: CGFloat = 8
        /// Carduri, biletul, ilustrațiile.
        static let card: CGFloat = 14
        /// Piese mici dintr-un card, cum e fundalul codului QR.
        static let inset: CGFloat = 6
    }

    /// Distanțele dintre elemente, de la cea mai mică.
    nonisolated enum Space {
        static let xs: CGFloat = 4
        static let s: CGFloat = 8
        static let m: CGFloat = 12
        /// Și marginea laterală a ecranelor, aceeași cu a titlului mare din iOS.
        static let l: CGFloat = 16
        static let xl: CGFloat = 22
        static let xxl: CGFloat = 30
    }

    /// Litera de afiș: titluri, artiști și cifre mari. Vezi `poster(_:)`.
    nonisolated enum Poster {
        static let weight: Font.Weight = .black
        static let width: Font.Width = .compressed
        static let uppercase = true
        /// Cu cât se strâng rândurile unui titlu pe mai multe rânduri, ca parte din mărimea literei.
        static let lineTightening: CGFloat = 0.2
    }

    /// Înălțimea minimă a butoanelor mari.
    static let buttonHeight: CGFloat = 54

    static let cornerRadius = Radius.control
    static let gutter = Space.l
}

extension Color {
    fileprivate nonisolated init(hex: UInt32) { self.init(uiColor: UIColor(hex: hex)) }

    /// `nonisolated`, ca și închiderea de mai jos: SwiftUI rezolvă culorile și pe firul lui de randare,
    /// iar o închidere legată de MainActor ar opri aplicația acolo.
    fileprivate nonisolated init(light: UInt32, dark: UInt32) {
        self.init(uiColor: UIColor { @Sendable traits in traits.userInterfaceStyle == .dark ? UIColor(hex: dark) : UIColor(hex: light) })
    }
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

/// Culorile poveștii „Festivalul tău”. Aceleași pe temă deschisă și închisă, ca o serie de afișe.
/// Verdele, galbenul și roșul lipsesc intenționat: ele înseamnă doar încărcarea zonelor.
struct StoryPalette: Hashable, Sendable {
    let background: Color
    let foreground: Color
    let accent: Color

    private nonisolated static let ink = Color(hex: 0x0B0D10)
    private nonisolated static let paper = Color(hex: 0xF3EEE6)
    private nonisolated static let violet = Color(hex: 0x8B7CF6)
    private nonisolated static let deepViolet = Color(hex: 0x4527C9)
    private nonisolated static let teal = Color(hex: 0x2DD4BF)
    private nonisolated static let pink = Color(hex: 0xFF7AB6)

    nonisolated static let night = StoryPalette(background: ink, foreground: paper, accent: violet)
    nonisolated static let electric = StoryPalette(background: deepViolet, foreground: paper, accent: teal)
    nonisolated static let sea = StoryPalette(background: teal, foreground: ink, accent: deepViolet)
    nonisolated static let rose = StoryPalette(background: pink, foreground: ink, accent: deepViolet)
    nonisolated static let sand = StoryPalette(background: paper, foreground: ink, accent: deepViolet)
    nonisolated static let lilac = StoryPalette(background: violet, foreground: ink, accent: ink)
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
    func poster(
        _ size: CGFloat, relativeTo style: Font.TextStyle = .title, uppercase: Bool = Theme.Poster.uppercase
    ) -> some View {
        // Plafonul stă în afara modificatorului, altfel @ScaledMetric de dinăuntru nu l-ar vedea.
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

/// Apare peste tot unde cifrele sau programul sunt inventate.
struct SampleDataBadge: View {
    var body: some View {
        Text("Date demo")
            .font(.caption.weight(.semibold))
            .foregroundStyle(Theme.secondaryText)
            .padding(.horizontal, 10)
            .padding(.vertical, 5)
            .overlay(Capsule().strokeBorder(Theme.secondaryText.opacity(0.5)))
            .fixedSize()
            .dynamicTypeSize(...DynamicTypeSize.xxLarge)
            .accessibilityLabel("Date demonstrative, nu reale")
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
