import SwiftUI

/// Selectorul de seri, în stilul unui program tipărit: ziua săptămânii și numărul mare.
/// Primul loc e liber pentru altceva decât o seară, de exemplu favoriții sau totalul.
struct NightPicker<Selection: Hashable>: View {
    struct Item: Identifiable {
        let id: Selection
        let top: String
        let bottom: String
        let spoken: String
    }

    let items: [Item]
    @Binding var selection: Selection
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        HStack(spacing: 6) {
            ForEach(items) { item in
                let isSelected = item.id == selection
                Button {
                    withAnimation(Theme.Motion.resolved(reduced: reduceMotion)) { selection = item.id }
                } label: {
                    VStack(spacing: -2) {
                        Text(item.top).poster(15, relativeTo: .caption)
                        // Un număr care se schimbă sub ochii omului, cum e cel al favoriților: cifra nouă o înlocuiește
                        // pe cea veche în sensul în care s-a schimbat, deci se vede că s-a adunat sau s-a scăzut.
                        Text(item.bottom).poster(34, relativeTo: .title2)
                            .contentTransition(countChange(item.bottom))
                            .motion(value: item.bottom)
                    }
                    .lineLimit(1)
                    .minimumScaleFactor(0.6)
                    .foregroundStyle(isSelected ? Theme.background : Theme.text)
                    .frame(maxWidth: .infinity, minHeight: 64)
                    .background(isSelected ? Theme.text : Theme.surface, in: .rect(cornerRadius: Theme.cornerRadius))
                }
                // Buton scris de mână: fără stil propriu nu ar arăta că a fost apăsat.
                .buttonStyle(PressableStyle())
                .accessibilityLabel(item.spoken)
                .accessibilityAddTraits(isSelected ? .isSelected : [])
            }
        }
        .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
        .sensoryFeedback(Theme.Haptic.selection, trigger: selection)
    }

    /// Cifrele se rostogolesc doar fără „Reducere mișcare”; cu ea, doar estompare.
    private func countChange(_ text: String) -> ContentTransition {
        if reduceMotion { return .opacity }
        return Double(text).map { .numericText(value: $0) } ?? .numericText()
    }
}
