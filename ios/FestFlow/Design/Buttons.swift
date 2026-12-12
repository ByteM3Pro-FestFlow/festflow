import SwiftUI

// Butoanele temei: patru stiluri (principal, secundar, legătură, distructiv), fiecare cu stările normal,
// apăsat, dezactivat și „se încarcă”. Toate sunt pastile de 50 pt, cu textul pe rolul „titlu de card”.
// O singură acțiune principală pe ecran sau pe card.

/// Stilul unui buton al temei. Se pune cu `.buttonStyle(.primary)`, `.secondary`, `.link` sau `.destructive`;
/// starea „se încarcă” se cere cu `.primary(isLoading: true)`.
struct ThemeButtonStyle: ButtonStyle {
    enum Kind { case primary, secondary, link, destructive, destructiveLink }

    let kind: Kind
    /// Rotița ține locul textului: butonul își păstrează lățimea și nu mai răspunde la atingere.
    var isLoading = false
    /// Butonul mic dintr-un rând sau dintr-un card: cât textul lui, 36 pt la vedere, 44 la atingere.
    var isSmall = false
    @Environment(\.isEnabled) private var isEnabled

    private static let smallHeight: CGFloat = 36

    func makeBody(configuration: Configuration) -> some View {
        let shape = Capsule()
        configuration.label
            .font(isSmall ? Theme.TextRole.body.font.weight(.semibold) : Theme.TextRole.heading.font)
            .multilineTextAlignment(.center)
            .lineLimit(2)
            .opacity(isLoading ? 0 : 1)
            .overlay {
                if isLoading { ProgressView().tint(foreground).accessibilityHidden(true) }
            }
            .foregroundStyle(foreground)
            .padding(.horizontal, isSmall ? Theme.Space.l : Theme.Space.xl)
            .padding(.vertical, Theme.Space.xs)
            .frame(maxWidth: isSmall || isTextOnly ? nil : .infinity, minHeight: visibleHeight)
            .background { background.clipShape(shape) }
            .overlay { if let stroke { shape.strokeBorder(stroke) } }
            // Dezactivat: butonul principal își pierde culoarea; celelalte se estompează.
            .opacity(isEnabled || kind == .primary ? 1 : Theme.Motion.disabledOpacity)
            .frame(minHeight: Theme.hitTarget)
            .contentShape(.rect)
            .pressed(configuration.isPressed)
            .allowsHitTesting(!isLoading)
            .accessibilityValue(isLoading ? "Se încarcă" : "")
            .dynamicTypeSize(...Theme.TextRole.heading.largestSize)
    }

    private var visibleHeight: CGFloat {
        isSmall ? Self.smallHeight : isTextOnly ? Theme.hitTarget : Theme.buttonHeight
    }

    private var isTextOnly: Bool { kind == .link || kind == .destructiveLink }

    private var foreground: Color {
        switch kind {
        case .primary: isEnabled ? Theme.onBrand : Theme.secondaryText
        case .secondary: Theme.text
        case .link: Theme.brand
        case .destructive, .destructiveLink: Theme.error
        }
    }

    @ViewBuilder private var background: some View {
        if kind == .primary {
            if isEnabled {
                LinearGradient(colors: [Theme.brand, Theme.brandEnd], startPoint: .topLeading, endPoint: .bottomTrailing)
            } else {
                Theme.surfaceRaised
            }
        } else {
            Color.clear
        }
    }

    private var stroke: Color? {
        switch kind {
        case .primary, .link, .destructiveLink: nil
        case .secondary: Theme.outline
        case .destructive: Theme.error.opacity(0.45)
        }
    }
}

extension ButtonStyle where Self == ThemeButtonStyle {
    /// Acțiunea principală: roz, cu text închis.
    static var primary: ThemeButtonStyle { ThemeButtonStyle(kind: .primary) }
    /// A doua acțiune, lângă cea principală: doar contur.
    static var secondary: ThemeButtonStyle { ThemeButtonStyle(kind: .secondary) }
    /// Acțiuni mici: doar text roz.
    static var link: ThemeButtonStyle { ThemeButtonStyle(kind: .link) }
    /// Elimină ceva; cere confirmare.
    static var destructive: ThemeButtonStyle { ThemeButtonStyle(kind: .destructive) }
    /// Aceeași acțiune, ca legătură sub conținut: doar text, în culoarea de eroare.
    static var destructiveLink: ThemeButtonStyle { ThemeButtonStyle(kind: .destructiveLink, isSmall: true) }

    static func primary(isLoading: Bool = false, isSmall: Bool = false) -> ThemeButtonStyle {
        ThemeButtonStyle(kind: .primary, isLoading: isLoading, isSmall: isSmall)
    }

    static func secondary(isLoading: Bool = false, isSmall: Bool = false) -> ThemeButtonStyle {
        ThemeButtonStyle(kind: .secondary, isLoading: isLoading, isSmall: isSmall)
    }

    static func link(isLoading: Bool) -> ThemeButtonStyle { ThemeButtonStyle(kind: .link, isLoading: isLoading) }

    static func destructive(isLoading: Bool) -> ThemeButtonStyle {
        ThemeButtonStyle(kind: .destructive, isLoading: isLoading)
    }
}

/// Butonul doar cu pictogramă: 44 × 44 la atingere. Cere o etichetă pentru VoiceOver.
struct IconButton: View {
    let symbol: String
    let label: String
    /// Starea aleasă, de exemplu steaua unui favorit: roz în loc de culoarea secundară.
    var isOn = false
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Image(systemName: symbol)
                .font(Theme.TextRole.lead.font)
                .foregroundStyle(isOn ? Theme.brand : Theme.secondaryText)
                .frame(width: Theme.hitTarget, height: Theme.hitTarget)
        }
        .buttonStyle(PressableStyle())
        .accessibilityLabel(label)
    }
}

/// Butonul rotund din bară sau din colțul unui card (închide, distribuie): 44 × 44 la atingere, 30 la vedere.
struct RoundIconButton: View {
    let symbol: String
    let label: String
    let action: () -> Void

    private static let visibleSize: CGFloat = 30

    var body: some View {
        Button(action: action) {
            Image(systemName: symbol)
                .font(Theme.TextRole.label.font.weight(.bold))
                .foregroundStyle(Theme.secondaryText)
                .frame(width: Self.visibleSize, height: Self.visibleSize)
                .background(Theme.surfaceRaised, in: .circle)
                .overlay { Circle().strokeBorder(Theme.line) }
                .frame(width: Theme.hitTarget, height: Theme.hitTarget)
        }
        .buttonStyle(PressableStyle())
        .accessibilityLabel(label)
    }
}

#Preview("Butoane") {
    ScrollView {
        VStack(alignment: .leading, spacing: Theme.Space.xl) {
            ForEach(["Principal", "Secundar", "Legătură", "Distructiv"], id: \.self) { name in
                let kind: ThemeButtonStyle.Kind = switch name {
                case "Principal": .primary
                case "Secundar": .secondary
                case "Legătură": .link
                default: .destructive
                }
                VStack(alignment: .leading, spacing: Theme.Space.s) {
                    Text(name).textRole(.heading)
                    Button("Cumpără bilet") {}.buttonStyle(ThemeButtonStyle(kind: kind))
                    Button("Dezactivat") {}.buttonStyle(ThemeButtonStyle(kind: kind)).disabled(true)
                    Button("Se încarcă") {}.buttonStyle(ThemeButtonStyle(kind: kind, isLoading: true))
                    Button("Mic") {}.buttonStyle(ThemeButtonStyle(kind: kind, isSmall: true))
                }
            }
            HStack {
                IconButton(symbol: Symbol.favourite, label: "Adaugă la favoriți") {}
                IconButton(symbol: Symbol.favouriteOn, label: "Scoate de la favoriți", isOn: true) {}
                RoundIconButton(symbol: Symbol.close, label: "Închide") {}
            }
        }
        .padding(Theme.gutter)
    }
    .background(Theme.background)
    .foregroundStyle(Theme.text)
}
