import SwiftUI

// Piesele din care sunt făcute ecranele. Împreună cu `Theme.swift` și cu desenele din
// `Assets.xcassets/Illustrations`, ele sunt toată direcția vizuală: ecranele le folosesc și nu își
// scriu propriile culori, colțuri sau butoane.

/// Numele desenelor din `Assets.xcassets/Illustrations`. Copertele festivalurilor au numele în catalog
/// (`Resources/festivals.json`, câmpul `artwork`).
nonisolated enum Illustration {
    /// Coperta unui festival fără desen propriu.
    static let defaultCover = "cover-default"
    /// Nu există bilet pe telefon.
    static let noTicket = "spot-ticket"
    /// Nu a fost ales niciun festival.
    static let chooseFestival = "spot-festival"
    /// Lista de favoriți e goală.
    static let noFavourites = "spot-favourites"
    /// Biletul tocmai a fost cumpărat.
    static let purchaseDone = "spot-purchase-done"
}

/// Un desen din catalogul de imagini. Dacă lipsește, rămâne o suprafață colorată, nu un gol:
/// ecranele merg și înainte ca desenele să fie gata, și după ce unul e scos.
struct Artwork: View {
    let name: String
    var contentMode: ContentMode = .fill

    var body: some View {
        if UIImage(named: name) != nil {
            Image(name)
                .resizable()
                .aspectRatio(contentMode: contentMode)
                .accessibilityHidden(true)
        } else {
            LinearGradient(colors: [Theme.ticketed, Theme.open], startPoint: .topLeading, endPoint: .bottomTrailing)
                .accessibilityHidden(true)
        }
    }
}

/// Coperta unui festival, la proporția desenelor (8:5), cu colțurile cardului.
struct FestivalCover: View {
    let festival: Festival

    var body: some View {
        Color.clear
            .aspectRatio(8 / 5, contentMode: .fit)
            .overlay { Artwork(name: festival.artwork) }
            .clipShape(.rect(cornerRadius: Theme.Radius.card))
    }
}

extension View {
    /// Suprafața unui card: fundal, colțuri și contur.
    func card(padding: CGFloat = Theme.Space.l) -> some View {
        self.padding(padding)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.surface, in: .rect(cornerRadius: Theme.Radius.card))
            .overlay { RoundedRectangle(cornerRadius: Theme.Radius.card).strokeBorder(Theme.line) }
    }
}

/// Acțiunea a doua a unui ecran: doar contur, ca să nu concureze cu butonul principal.
struct SecondaryButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.headline)
            .foregroundStyle(isEnabled ? Theme.text : Theme.secondaryText)
            .padding(.horizontal, 20)
            .frame(maxWidth: .infinity, minHeight: Theme.buttonHeight)
            .overlay { RoundedRectangle(cornerRadius: Theme.Radius.control).strokeBorder(isEnabled ? Theme.text : Theme.line) }
            .contentShape(.rect(cornerRadius: Theme.Radius.control))
            .pressed(configuration.isPressed)
    }
}

/// O etichetă scurtă pe un card: „Ai bilet”, „Ales”.
struct TagLabel: View {
    let text: String
    var color = Theme.ticketed

    var body: some View {
        Text(text)
            .font(.caption.weight(.bold))
            .foregroundStyle(Theme.onAccent)
            .padding(.horizontal, 10)
            .padding(.vertical, 5)
            .background(color, in: .capsule)
            .fixedSize()
            .dynamicTypeSize(...DynamicTypeSize.xxLarge)
    }
}

/// Prețul unui bilet, cu litera de afiș și cifre care nu „dansează”.
struct PriceText: View {
    let lei: Int
    var size: CGFloat = 34

    var body: some View {
        Text(priceText(lei: lei))
            .poster(size, uppercase: false)
            .monospacedDigit()
            .lineLimit(1)
    }
}

/// O stare goală cu desen: ce lipsește, de ce și ce se poate face.
struct EmptyStateView<Actions: View>: View {
    let illustration: String
    let title: String
    let message: String
    @ViewBuilder let actions: Actions

    private static var illustrationHeight: CGFloat { 180 }

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.l) {
            // Înălțime fixă: într-un ecran care derulează, o înălțime maximă s-ar strânge la zero.
            Artwork(name: illustration, contentMode: .fit)
                .frame(maxWidth: .infinity)
                .frame(height: Self.illustrationHeight)
                .appears()
            Text(title).poster(56, relativeTo: .largeTitle).appears(order: 1)
            Text(message)
                .font(.title3)
                .foregroundStyle(Theme.secondaryText)
                .appears(order: 2)
            actions.padding(.top, Theme.Space.s).appears(order: 3)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
