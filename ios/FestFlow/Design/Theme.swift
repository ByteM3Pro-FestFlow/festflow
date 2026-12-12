import SwiftUI

/// Singurul loc cu valori de culoare. Tema întunecată este cea din docs/07;
/// pe fundal deschis, violetul și turcoazul sunt închise cât să se citească.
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

    /// Codul QR rămâne închis pe deschis în ambele teme, altfel cititoarele îl pot refuza.
    static let codeBackground = Color(light: 0xFCFCFD, dark: 0xFCFCFD)

    static let cornerRadius: CGFloat = 14
    /// Marginea laterală a ecranelor, aceeași cu a titlului mare din iOS.
    static let gutter: CGFloat = 16
}

extension Color {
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

/// Acțiunea principală a unui ecran.
struct PrimaryButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.headline)
            .foregroundStyle(Theme.onAccent)
            .frame(maxWidth: .infinity, minHeight: 50)
            .background(Theme.ticketed, in: .rect(cornerRadius: Theme.cornerRadius))
            .opacity(isEnabled ? (configuration.isPressed ? 0.8 : 1) : 0.45)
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
            .accessibilityLabel("Date demonstrative, nu reale")
    }
}

extension View {
    /// Eticheta „Date demo” în bara de sus, cât timp datele sunt inventate.
    func sampleDataToolbar(_ isSampleData: Bool) -> some View {
        toolbar {
            if isSampleData {
                if #available(iOS 26.0, *) {
                    // Fără capsula de sticlă a barei: eticheta are deja conturul ei și nu e un buton.
                    ToolbarItem(placement: .topBarTrailing) { SampleDataBadge() }
                        .sharedBackgroundVisibility(.hidden)
                } else {
                    ToolbarItem(placement: .topBarTrailing) { SampleDataBadge() }
                }
            }
        }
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
