import SwiftUI

// Cele trei stări pe care le are orice ecran înainte de conținut: se încarcă, gol și eroare. Folosesc aceleași
// roluri de text, aceleași distanțe și butoanele temei. Starea goală și eroarea stau în mijlocul spațiului liber.

// MARK: - Se încarcă

/// Ține locul conținutului cât se încarcă: formele dinăuntru pulsează împreună (pulsul se oprește cu
/// „Reducere mișcare”), iar VoiceOver citește tot locul ca un singur element, cu `label`.
struct LoadingView<Shapes: View>: View {
    /// „Se încarcă programul”, „Se încarcă festivalurile”.
    let label: String
    @ViewBuilder let shapes: Shapes

    var body: some View {
        shapes
            .loadingPlaceholder()
            .accessibilityElement()
            .accessibilityLabel(label)
            .accessibilityAddTraits(.updatesFrequently)
    }
}

/// O linie de text care încă nu a sosit.
struct LoadingLine: View {
    var width: CGFloat?
    var height: CGFloat = 14

    var body: some View {
        RoundedRectangle(cornerRadius: Theme.Radius.small)
            .fill(Theme.surfaceRaised)
            .frame(maxWidth: width ?? .infinity)
            .frame(height: height)
    }
}

/// Un rând de listă care încă nu a sosit: ora, numele și locul stelei, la înălțimea rândului din program.
struct LoadingRow: View {
    var titleWidth: CGFloat = 140

    static var height: CGFloat { 56 }

    var body: some View {
        HStack(spacing: Theme.Space.l) {
            LoadingLine(width: 40)
            LoadingLine(width: titleWidth)
            Spacer(minLength: 0)
            Circle().fill(Theme.surfaceRaised).frame(width: 22, height: 22)
        }
        .frame(height: Self.height)
    }
}

/// Un card care încă nu a sosit: fundalul, conturul și raza cardului adevărat, cu rânduri de text și locul butonului.
struct LoadingCard: View {
    var showsButton = true

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.m) {
            LoadingLine(width: 160)
            LoadingLine()
            LoadingLine(width: 230)
            if showsButton {
                Capsule().fill(Theme.surfaceRaised).frame(height: Theme.buttonHeight)
            }
        }
        .card()
    }
}

/// O copertă care încă nu a sosit, la proporția desenelor (8:5), cu raza cardului.
struct LoadingCover: View {
    var body: some View {
        RoundedRectangle(cornerRadius: Theme.Radius.card)
            .fill(Theme.surfaceRaised)
            .aspectRatio(8 / 5, contentMode: .fit)
    }
}

// MARK: - Gol

/// O stare goală: desenul, ce lipsește (titlul), ce se poate face (textul) și cel mult o acțiune.
struct EmptyStateView<Actions: View>: View {
    let illustration: String
    let title: String
    let message: String
    @ViewBuilder let actions: Actions

    /// Desenele stărilor goale sunt pătrate.
    private static var illustrationSize: CGFloat { 150 }

    var body: some View {
        StateLayout(title: title, message: message) {
            // Mărime fixă: într-un ecran care derulează, o înălțime maximă s-ar strânge la zero.
            Artwork(name: illustration, contentMode: .fit)
                .frame(width: Self.illustrationSize, height: Self.illustrationSize)
        } actions: {
            actions
        }
    }
}

extension EmptyStateView where Actions == EmptyView {
    init(illustration: String, title: String, message: String) {
        self.init(illustration: illustration, title: title, message: message) { EmptyView() }
    }
}

// MARK: - Eroare

/// Eroare de încărcare: ce s-a întâmplat, în cuvintele aplicației, și o singură acțiune, „Încearcă din nou”.
struct LoadFailureView: View {
    var title = "Nu s-a putut încărca"
    let message: String
    let retry: () async -> Void
    @State private var isRetrying = false

    var body: some View {
        SymbolStateView(symbol: Symbol.offline, title: title, message: message) {
            Button("Încearcă din nou") {
                Task {
                    isRetrying = true
                    await retry()
                    isRetrying = false
                }
            }
            .buttonStyle(.primary(isLoading: isRetrying))
        }
    }
}

/// O stare fără desen propriu: o pictogramă într-un cerc de 120 pt, ce s-a întâmplat și ce se poate face.
/// Camera oprită, o încărcare eșuată.
struct SymbolStateView<Actions: View>: View {
    let symbol: String
    let title: String
    let message: String
    @ViewBuilder let actions: Actions

    private static var badgeSize: CGFloat { 120 }

    var body: some View {
        StateLayout(title: title, message: message) {
            Image(systemName: symbol)
                .font(.system(.largeTitle))
                .foregroundStyle(Theme.secondaryText)
                .frame(width: Self.badgeSize, height: Self.badgeSize)
                .background(Theme.surface, in: .circle)
                .overlay { Circle().strokeBorder(Theme.line) }
                .accessibilityHidden(true)
        } actions: {
            actions
        }
    }
}

/// Așezarea comună a stării goale și a erorii: totul la mijloc, textul pe cel mult 280 pt.
private struct StateLayout<Art: View, Actions: View>: View {
    let title: String
    let message: String
    @ViewBuilder let art: Art
    @ViewBuilder let actions: Actions

    private static var textWidth: CGFloat { 280 }
    private static var buttonWidth: CGFloat { 200 }

    var body: some View {
        VStack(spacing: Theme.Space.s) {
            art.padding(.bottom, Theme.Space.s).appears()
            Text(title)
                .textRole(.title)
                .foregroundStyle(Theme.text)
                .accessibilityAddTraits(.isHeader)
                .appears(order: 1)
            Text(message)
                .textRole(.body)
                .foregroundStyle(Theme.secondaryText)
                .frame(maxWidth: Self.textWidth)
                .appears(order: 2)
            actions
                .frame(minWidth: Self.buttonWidth)
                .fixedSize(horizontal: true, vertical: false)
                .padding(.top, Theme.Space.m)
                .appears(order: 3)
        }
        .multilineTextAlignment(.center)
        .padding(Theme.Space.xl)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

#Preview("Stări") {
    TabView {
        LoadingView(label: "Se încarcă programul") {
            VStack(spacing: Theme.Space.l) {
                LoadingCover()
                LoadingCard()
                LoadingRow()
                LoadingRow(titleWidth: 90)
            }
            .padding(Theme.gutter)
        }
        .tabItem { Text("Se încarcă") }
        EmptyStateView(
            illustration: Illustration.chooseFestival, title: "Alege un festival",
            message: "Îi vezi programul și îți alegi artiștii pe care nu vrei să-i ratezi, chiar înainte de bilet."
        ) {
            Button("Vezi festivalurile") {}.buttonStyle(.primary)
        }
        .tabItem { Text("Gol") }
        LoadFailureView(
            title: "Festivalurile nu s-au încărcat",
            message: "Nu am ajuns la server. Verifică internetul și încearcă din nou."
        ) {}
        .tabItem { Text("Eroare") }
    }
    .background(Theme.background)
}
