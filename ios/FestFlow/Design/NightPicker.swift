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

    var body: some View {
        HStack(spacing: 6) {
            ForEach(items) { item in
                let isSelected = item.id == selection
                Button {
                    withAnimation(.easeOut(duration: 0.2)) { selection = item.id }
                } label: {
                    VStack(spacing: -2) {
                        Text(item.top).poster(12, relativeTo: .caption)
                        Text(item.bottom).poster(20, relativeTo: .title2)
                    }
                    .lineLimit(1)
                    .minimumScaleFactor(0.6)
                    .foregroundStyle(isSelected ? Theme.onAccent : Theme.text)
                    .frame(maxWidth: .infinity, minHeight: 64)
                    .background(isSelected ? AnyShapeStyle(Theme.brandFill) : AnyShapeStyle(Theme.surface), in: .rect(cornerRadius: Theme.cornerRadius))
                    .overlay(RoundedRectangle(cornerRadius: Theme.cornerRadius).strokeBorder(Theme.text.opacity(isSelected ? 0 : 0.08)))
                }
                .buttonStyle(.plain)
                .accessibilityLabel(item.spoken)
                .accessibilityAddTraits(isSelected ? .isSelected : [])
            }
        }
        .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
        .sensoryFeedback(.selection, trigger: selection)
    }
}
