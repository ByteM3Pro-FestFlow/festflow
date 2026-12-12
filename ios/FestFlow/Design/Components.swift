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
            Theme.surfaceRaised.accessibilityHidden(true)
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
    /// Suprafața unui card: fundal, colțuri și contur de un pixel.
    func card(padding: CGFloat = Theme.Space.l) -> some View {
        self.padding(padding)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.surface, in: .rect(cornerRadius: Theme.Radius.card))
            .overlay { RoundedRectangle(cornerRadius: Theme.Radius.card).strokeBorder(Theme.line) }
    }

    /// Un bloc dintr-un card: puțin mai deschis decât cardul, cu raza lui.
    func innerBlock(padding: CGFloat = Theme.Space.m) -> some View {
        self.padding(padding)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.surfaceRaised, in: .rect(cornerRadius: Theme.Radius.inner))
    }

    /// Un singur rând de listă, pe cardul lui.
    func rowCard() -> some View {
        padding(.horizontal, Theme.Space.l).card(padding: 0)
    }

    /// Marginea laterală a ecranului, aceeași peste tot.
    func screenGutter() -> some View { padding(.horizontal, Theme.gutter) }
}

/// Separatorul dintre rânduri: un pixel, în culoarea liniei.
struct Separator: View {
    var body: some View {
        Rectangle().fill(Theme.line).frame(height: 1).accessibilityHidden(true)
    }
}

/// Titlul unei secțiuni: „După miezul nopții”, „Bilete”. 24 deasupra, 8 dedesubt.
struct SectionTitle<Trailing: View>: View {
    let text: String
    @ViewBuilder let trailing: Trailing

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(text)
                .font(Theme.TextRole.body.font.weight(.semibold))
                .accessibilityAddTraits(.isHeader)
            Spacer(minLength: Theme.Space.m)
            trailing
        }
        .foregroundStyle(Theme.secondaryText)
        .dynamicTypeSize(...Theme.TextRole.body.largestSize)
        .padding(.top, Theme.Space.xl)
        .padding(.bottom, Theme.Space.s)
    }
}

extension SectionTitle where Trailing == EmptyView {
    init(_ text: String) { self.init(text: text) { EmptyView() } }
}

/// Pictograma de la începutul unui rând: 30 pt, pe un fundal puțin ridicat.
struct RowIcon: View {
    let symbol: String
    var tint = Theme.text

    private static let size: CGFloat = 30

    var body: some View {
        Image(systemName: symbol)
            .font(Theme.TextRole.body.font.weight(.semibold))
            .foregroundStyle(tint)
            .frame(width: Self.size, height: Self.size)
            .background(Theme.surfaceRaised, in: .rect(cornerRadius: Theme.Radius.small))
            .accessibilityHidden(true)
    }
}

/// Rândul de listă: text principal, text secundar, ceva la capăt și, dacă duce undeva, săgeata.
/// Are cel puțin 52 pt înălțime. Dacă primește `action`, tot rândul se apasă și VoiceOver îl citește ca un buton.
struct ListRow<Trailing: View>: View {
    let title: String
    var subtitle: String?
    /// Rolul titlului: `.lead` într-o listă, `.heading` când rândul e singur pe card.
    var titleRole = Theme.TextRole.lead
    var symbol: String?
    var symbolTint = Theme.text
    var showsDisclosure = false
    var action: (() -> Void)?
    @ViewBuilder let trailing: Trailing

    static var minHeight: CGFloat { 52 }

    var body: some View {
        if let action {
            Button(action: action) { content }
                .buttonStyle(PressableStyle())
                .accessibilityElement(children: .combine)
        } else {
            content.accessibilityElement(children: .combine)
        }
    }

    private var content: some View {
        HStack(spacing: Theme.Space.m) {
            if let symbol { RowIcon(symbol: symbol, tint: symbolTint) }
            VStack(alignment: .leading, spacing: 0) {
                Text(title).textRole(titleRole).foregroundStyle(Theme.text)
                if let subtitle {
                    Text(subtitle).textRole(.body).foregroundStyle(Theme.secondaryText)
                }
            }
            .multilineTextAlignment(.leading)
            .frame(maxWidth: .infinity, alignment: .leading)
            trailing.foregroundStyle(Theme.secondaryText)
            if showsDisclosure {
                Image(systemName: Symbol.disclosure)
                    .font(Theme.TextRole.label.font.weight(.semibold))
                    .foregroundStyle(Theme.outline)
                    .accessibilityHidden(true)
            }
        }
        .padding(.vertical, Theme.Space.s)
        .frame(minHeight: Self.minHeight)
        .contentShape(.rect)
    }
}

extension ListRow where Trailing == EmptyView {
    init(
        title: String, subtitle: String? = nil, titleRole: Theme.TextRole = .lead, symbol: String? = nil,
        symbolTint: Color = Theme.text, showsDisclosure: Bool = false, action: (() -> Void)? = nil
    ) {
        self.init(
            title: title, subtitle: subtitle, titleRole: titleRole, symbol: symbol, symbolTint: symbolTint,
            showsDisclosure: showsDisclosure, action: action
        ) { EmptyView() }
    }
}

/// O etichetă pastilă: 26 pt înălțime, 12 semialdin. Lângă culoare stă mereu cuvântul.
struct Chip: View {
    enum Kind {
        /// „Cu bilet”, „Ai bilet”: plină, în culoarea biletului.
        case ticket
        /// „Promenadă”: text în culoarea promenadei, pe fundal ridicat.
        case promenade
        /// Orice altceva: „Ales”, o categorie.
        case neutral
    }

    let text: String
    var symbol: String?
    var kind = Kind.neutral

    private static let height: CGFloat = 26

    var body: some View {
        HStack(spacing: 5) {
            if let symbol { Image(systemName: symbol).imageScale(.small) }
            Text(text)
        }
        .font(Theme.TextRole.label.font.weight(.semibold))
        .foregroundStyle(kind == .ticket ? Theme.onBrand : kind == .promenade ? Theme.open : Theme.text)
        .padding(.horizontal, 10)
        .frame(minHeight: Self.height)
        .background(kind == .ticket ? Theme.ticketed : Theme.surfaceRaised, in: .capsule)
        .overlay { if kind != .ticket { Capsule().strokeBorder(Theme.line) } }
        .fixedSize()
        .dynamicTypeSize(...DynamicTypeSize.xxLarge)
        .accessibilityElement(children: .combine)
    }
}

/// Bara subțire de 4 pt: cât din întreg. Roz pentru „Cu bilet”, albastru pentru promenadă.
struct ThinBar: View {
    /// Între 0 și 1.
    let fraction: Double
    var tint = Theme.ticketed

    private static let height: CGFloat = 4

    var body: some View {
        Capsule()
            .fill(Theme.text.opacity(0.1))
            .frame(height: Self.height)
            .overlay(alignment: .leading) {
                GeometryReader { proxy in
                    Capsule().fill(tint).frame(width: max(Self.height, proxy.size.width * min(1, max(0, fraction))))
                }
            }
            .accessibilityHidden(true)
    }
}

/// Prețul unui bilet, cu cifre care nu „dansează”. Mare pe un card, obișnuit într-un rând.
struct PriceText: View {
    let lei: Int
    /// Rămas de la litera de afiș; mărimea vine acum din rol.
    var size: CGFloat = 34
    var role = Theme.TextRole.title

    var body: some View {
        Text(priceText(lei: lei))
            .font(role.font.monospacedDigit())
            .dynamicTypeSize(...role.largestSize)
            .lineLimit(1)
    }
}

#Preview("Piese comune") {
    ScrollView {
        VStack(alignment: .leading, spacing: 0) {
            SectionTitle("Card")
            VStack(alignment: .leading, spacing: Theme.Space.s) {
                Text("Primul tău favorit").textRole(.heading)
                Text("Yeat, sâmbătă la 23:30").textRole(.body).foregroundStyle(Theme.secondaryText)
                HStack(spacing: Theme.Space.s) {
                    Chip(text: "Cu bilet", symbol: Symbol.ticket, kind: .ticket)
                    Chip(text: "Promenadă", kind: .promenade)
                    Chip(text: "Ales")
                }
                ThinBar(fraction: 0.66)
            }
            .card()
            SectionTitle(text: "Rânduri") { Text("3").textRole(.time) }
            VStack(spacing: 0) {
                ListRow(title: "Nibiru Arena", subtitle: "Cu bilet", symbol: Symbol.ticket, showsDisclosure: true) {}
                Separator()
                ListRow(title: "Vezi unde ești pe hartă", symbol: Symbol.location, showsDisclosure: true) {}
                Separator()
                ListRow(title: "Acces general", subtitle: "Toate cele patru seri") { PriceText(lei: 749, role: .time) }
            }
            .rowCard()
        }
        .foregroundStyle(Theme.text)
        .screenGutter()
    }
    .background(Theme.background)
}
