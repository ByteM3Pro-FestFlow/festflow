import SwiftUI

/// Culorile vin din design/tokens.json, aceleași ca în panou; aici se spune doar ce rol au în aplicație.
nonisolated enum Theme {
    static let background = Color(DesignTokens.background)
    /// Pe temă deschisă fundalul e alb, deci suprafețele iau griul deschis ca să se vadă.
    static let surface = Color(light: DesignTokens.surfaceRaised.light, dark: DesignTokens.surface.dark)
    static let text = Color(DesignTokens.text)
    static let secondaryText = Color(DesignTokens.textSecondary)
    static let line = Color(DesignTokens.line)
    /// Marginea mai vizibilă a unui control sau a unei pictograme de pe hartă.
    static let control = Color(DesignTokens.control)
    /// Cât de plină e o zonă; nimic altceva nu folosește verdele, auriul și roșul.
    static let loadLow = Color(DesignTokens.loadLow)
    static let loadHigh = Color(DesignTokens.loadHigh)
    static let loadFull = Color(DesignTokens.loadFull)
    /// O zonă despre care nu știm cât e de plină.
    static let forecast = Color(DesignTokens.forecast)
    /// Partea neumplută a unei bare.
    static let track = Color(DesignTokens.text).opacity(0.1)

    /// Acțiunea principală și elementul selectat.
    static let brand = Color(DesignTokens.brand)
    /// Aceeași culoare, cu degradeul fin de pe butoanele din panou. Și pe bilet.
    static let brandFill = LinearGradient(
        colors: [brand, Color(DesignTokens.brandEnd)], startPoint: .topLeading, endPoint: .bottomTrailing
    )
    /// „Cu bilet”, aceeași semnificație ca în panou.
    static let ticketed = Color(DesignTokens.ticket)
    /// „Promenadă”, adică acces liber.
    static let open = Color(DesignTokens.promenade)
    /// Text și simboluri peste o suprafață plină roz sau albastră.
    static let onAccent = Color(DesignTokens.onBrand)
    /// Punctul „ești aici”: albastrul cunoscut din Hărți, mai închis decât cel de promenadă.
    static let position = Color(light: 0x0A6CFF, dark: 0x4C9BFF)
    static let error = Color(DesignTokens.error)

    /// Codul QR rămâne închis pe deschis în ambele teme, altfel cititoarele îl pot refuza.
    static let codeBackground = Color(light: 0xFFFFFF, dark: 0xFFFFFF)

    static let cardRadius: CGFloat = DesignTokens.cardRadius
    /// Harta, ca blocurile dintr-un card al panoului.
    static let innerRadius: CGFloat = DesignTokens.innerRadius
    /// Butoane, câmpuri și blocuri dintr-un card.
    static let cornerRadius: CGFloat = DesignTokens.controlRadius
    /// Marginea laterală a ecranelor, aceeași cu a titlului mare din iOS.
    static let gutter: CGFloat = 16
}

/// Fundalul ecranelor: negrul cald din panou, cu o lumină abia vizibilă în colțurile de sus.
struct ScreenBackground: View {
    var body: some View {
        ZStack {
            Theme.background
            glow(DesignTokens.brand.dark, at: UnitPoint(x: 0.1, y: -0.04))
            glow(DesignTokens.glow.dark, at: UnitPoint(x: 0.9, y: -0.02))
        }
        .ignoresSafeArea()
        .accessibilityHidden(true)
    }

    private func glow(_ hex: UInt32, at center: UnitPoint) -> some View {
        EllipticalGradient(
            colors: [Color(hex: hex).opacity(0.1), Color(hex: hex).opacity(0)],
            center: center, startRadiusFraction: 0, endRadiusFraction: 0.45
        )
    }
}

extension Color {
    fileprivate nonisolated init(hex: UInt32) { self.init(uiColor: UIColor(hex: hex)) }

    fileprivate nonisolated init(_ token: (light: UInt32, dark: UInt32)) { self.init(light: token.light, dark: token.dark) }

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
    /// Unde ajunge degradeul fundalului, în colțul de jos.
    let backgroundEnd: Color
    let foreground: Color
    let accent: Color

    var fill: LinearGradient {
        LinearGradient(colors: [background, backgroundEnd], startPoint: .topLeading, endPoint: .bottomTrailing)
    }

    private nonisolated static let black = Color(hex: DesignTokens.background.dark)
    private nonisolated static let ink = Color(hex: DesignTokens.onBrand.dark)
    private nonisolated static let white = Color(hex: DesignTokens.background.light)
    private nonisolated static let pink = Color(hex: DesignTokens.brand.dark)
    private nonisolated static let magenta = Color(hex: DesignTokens.brand.light)
    private nonisolated static let blue = Color(hex: DesignTokens.promenade.dark)
    private nonisolated static let orchid = Color(hex: DesignTokens.brandEnd.dark)
    private nonisolated static let lavender = Color(hex: DesignTokens.glow.dark)
    private nonisolated static let indigo = Color(hex: DesignTokens.staff.light)

    nonisolated static let night = StoryPalette(background: black, backgroundEnd: ink, foreground: white, accent: pink)
    nonisolated static let electric = StoryPalette(background: indigo, backgroundEnd: magenta, foreground: white, accent: blue)
    nonisolated static let sea = StoryPalette(background: blue, backgroundEnd: lavender, foreground: ink, accent: indigo)
    nonisolated static let rose = StoryPalette(background: pink, backgroundEnd: orchid, foreground: ink, accent: magenta)
    nonisolated static let sand = StoryPalette(background: white, backgroundEnd: white, foreground: ink, accent: magenta)
    nonisolated static let lilac = StoryPalette(background: lavender, backgroundEnd: pink, foreground: ink, accent: ink)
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

extension Font {
    enum TextWeight: String {
        case regular = "Inter-Regular"
        case medium = "Inter-Medium"
        case semibold = "Inter-SemiBold"
    }

    /// Litera de text a aplicației, la mărimile din iOS; crește cu textul ales în sistem.
    static func text(_ style: TextStyle, _ weight: TextWeight = .regular) -> Font {
        .custom(weight.rawValue, size: size(of: style), relativeTo: style)
    }

    /// Ore și coduri, cu cifre de lățime egală.
    static func mono(_ style: TextStyle) -> Font { .custom("JetBrainsMono-Medium", size: size(of: style), relativeTo: style) }

    private static func size(of style: TextStyle) -> CGFloat {
        switch style {
        case .title2: 22
        case .title3: 20
        case .callout: 16
        case .subheadline: 15
        case .footnote: 13
        case .caption: 12
        case .caption2: 11
        default: 17
        }
    }

    /// Mărime fixă: cine o folosește o scalează singur.
    static func display(_ size: CGFloat) -> Font { .custom("PlusJakartaSans-SemiBold", fixedSize: size) }
}

/// Litera de titlu, Plus Jakarta Sans. Pentru titluri, artiști și cifre mari; crește cu textul ales
/// în sistem, dar se oprește înainte să rupă cuvintele.
private struct PosterType: ViewModifier {
    @ScaledMetric private var size: CGFloat
    @Environment(\.posterScale) private var scale

    init(size: CGFloat, relativeTo style: Font.TextStyle) {
        _size = ScaledMetric(wrappedValue: size, relativeTo: style)
    }

    func body(content: Content) -> some View {
        content
            .font(.display(size * scale))
            // Literele mici rămân la spațierea lor, altfel cuvintele se lipesc.
            .tracking(size < 20 ? 0 : size * scale * -0.025)
    }
}

extension View {
    func poster(_ size: CGFloat, relativeTo style: Font.TextStyle = .title) -> some View {
        // Plafonul stă în afara modificatorului, altfel @ScaledMetric de dinăuntru nu l-ar vedea.
        modifier(PosterType(size: size, relativeTo: style))
            .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
    }
}

/// Cuvinte de afiș unul sub altul, mai strânse decât rândurile obișnuite de text.
struct StackedPoster: View {
    let lines: [String]
    let size: CGFloat
    @Environment(\.posterScale) private var scale

    var body: some View {
        VStack(alignment: .leading, spacing: -size * scale * 0.2) {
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
                .poster(30, relativeTo: .largeTitle)
                .lineLimit(1)
                .minimumScaleFactor(0.6)
                .foregroundStyle(Theme.text)
                .accessibilityAddTraits(.isHeader)
            Spacer(minLength: 12)
            if isSampleData { SampleDataBadge() }
        }
    }
}

/// Acțiunea principală a unui ecran, roz ca în panou.
struct PrimaryButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.text(.headline, .semibold))
            .foregroundStyle(isEnabled ? Theme.onAccent : Theme.secondaryText)
            .padding(.horizontal, 20)
            .frame(maxWidth: .infinity, minHeight: 54)
            .background(isEnabled ? AnyShapeStyle(Theme.brandFill) : AnyShapeStyle(Theme.line), in: .capsule)
            .shadow(color: isEnabled ? Theme.brand.opacity(0.28) : .clear, radius: 9, y: 4)
            .opacity(configuration.isPressed ? 0.8 : 1)
    }
}

/// Apare peste tot unde cifrele sau programul sunt inventate.
struct SampleDataBadge: View {
    var body: some View {
        Text("Date simulate")
            .font(.text(.caption, .medium))
            .foregroundStyle(Theme.secondaryText)
            .padding(.horizontal, 10)
            .padding(.vertical, 5)
            .background(Theme.surface, in: .capsule)
            .overlay(Capsule().strokeBorder(Theme.text.opacity(0.08)))
            .fixedSize()
            .dynamicTypeSize(...DynamicTypeSize.xxLarge)
            .accessibilityLabel("Date simulate, nu reale")
    }
}

/// Bară subțire și rotunjită, ca în panou.
struct ProportionBar: View {
    /// Între 0 și 1.
    let fraction: Double
    let color: Color

    var body: some View {
        GeometryReader { proxy in
            Capsule().fill(Theme.track)
            Capsule().fill(color).frame(width: max(proxy.size.height, proxy.size.width * fraction))
        }
        .frame(height: 5)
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
            Button("Încearcă din nou") { Task { await retry() } }
                .buttonStyle(.bordered)
        }
    }
}
