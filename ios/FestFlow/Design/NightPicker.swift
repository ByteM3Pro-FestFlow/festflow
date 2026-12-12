import SwiftUI

/// Selectorul de seri: o căsuță pentru fiecare seară, cu ziua săptămânii sus și data jos.
/// Prima căsuță poate fi altceva decât o seară („Ai ales”, „Toate”): are pictogramă sau cuvânt în locul zilei
/// și o linie după ea. Seara aleasă are fundal plin și litere mai groase, deci se vede și fără culoare.
struct NightPicker<Selection: Hashable>: View {
    struct Item: Identifiable {
        let id: Selection
        let top: String
        let bottom: String
        let spoken: String
        /// Pictograma din fața cuvântului de sus; o au doar căsuțele care nu sunt seri.
        var symbol: String?
        /// Căsuța nu e o seară: se desparte de seri printr-o linie.
        var isSummary = false
    }

    let items: [Item]
    @Binding var selection: Selection
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.dynamicTypeSize) private var typeSize

    private static var minWidth: CGFloat { 56 }
    private static var minHeight: CGFloat { 60 }
    private static var spacing: CGFloat { 6 }

    var body: some View {
        Group {
            // La text mare, cinci căsuțe nu mai încap: rândul derulează în loc să taie textul.
            if typeSize >= .accessibility1 {
                ScrollView(.horizontal) { row(fills: false) }.scrollIndicators(.hidden)
            } else {
                row(fills: true)
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel("Seara")
        .sensoryFeedback(Theme.Haptic.selection, trigger: selection)
    }

    private func row(fills: Bool) -> some View {
        HStack(spacing: Self.spacing) {
            ForEach(items) { item in
                box(item, fills: fills)
                if item.isSummary {
                    Rectangle().fill(Theme.line).frame(width: 1, height: Self.minHeight * 0.6).accessibilityHidden(true)
                }
            }
        }
    }

    private func box(_ item: Item, fills: Bool) -> some View {
        let isSelected = item.id == selection
        return Button {
            withAnimation(Theme.Motion.resolved(reduced: reduceMotion)) { selection = item.id }
        } label: {
            VStack(spacing: 0) {
                HStack(spacing: 3) {
                    if let symbol = item.symbol { Image(systemName: symbol).imageScale(.small) }
                    Text(item.top)
                }
                .font(Theme.TextRole.label.font.weight(isSelected ? .bold : .medium))
                .foregroundStyle(isSelected ? Theme.onBrand : Theme.secondaryText)
                // „Ai ales” cu steaua lui e mai lat decât o zi a săptămânii: se strânge puțin în loc să fie tăiat.
                .minimumScaleFactor(0.8)
                // Un număr care se schimbă sub ochii omului, cum e cel al favoriților: cifra nouă o înlocuiește
                // pe cea veche în sensul în care s-a schimbat, deci se vede că s-a adunat sau s-a scăzut.
                Text(item.bottom)
                    .font(.system(.title3, weight: isSelected ? .heavy : .semibold).monospacedDigit())
                    .contentTransition(countChange(item.bottom))
                    .motion(value: item.bottom)
            }
            .lineLimit(1)
            .foregroundStyle(isSelected ? Theme.onBrand : Theme.text)
            .padding(.horizontal, Theme.Space.xs)
            .frame(maxWidth: fills ? .infinity : nil, minHeight: Self.minHeight)
            .frame(minWidth: Self.minWidth)
            .background(isSelected ? Theme.brand : Theme.surface, in: .rect(cornerRadius: Theme.Radius.control))
            .overlay {
                if !isSelected { RoundedRectangle(cornerRadius: Theme.Radius.control).strokeBorder(Theme.line) }
            }
        }
        // Buton scris de mână: fără stil propriu nu ar arăta că a fost apăsat.
        .buttonStyle(PressableStyle())
        .accessibilityLabel(item.spoken)
        .accessibilityAddTraits(isSelected ? .isSelected : [])
    }

    /// Cifrele se rostogolesc doar fără „Reducere mișcare”; cu ea, doar estompare.
    private func countChange(_ text: String) -> ContentTransition {
        if reduceMotion { return .opacity }
        return Double(text).map { .numericText(value: $0) } ?? .numericText()
    }
}
