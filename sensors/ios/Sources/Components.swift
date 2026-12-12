import SwiftUI

struct Card<Content: View>: View {
    let title: String
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(title)
                .font(.caption.weight(.semibold))
                .foregroundStyle(Theme.secondaryText)
                .textCase(.uppercase)
            content
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.surface, in: .rect(cornerRadius: Theme.cornerRadius))
    }
}

/// Cifra mare a ecranului.
struct Hero: View {
    let value: Int
    let caption: String

    var body: some View {
        HStack(alignment: .lastTextBaseline) {
            Text("\(value)")
                .font(.system(size: 96, weight: .bold, design: .rounded))
                .monospacedDigit()
                .contentTransition(.numericText(value: Double(value)))
                .animation(.snappy, value: value)
            Spacer()
            Text(caption)
                .font(.subheadline)
                .foregroundStyle(Theme.secondaryText)
                .multilineTextAlignment(.trailing)
        }
        .foregroundStyle(Theme.text)
        .accessibilityElement(children: .combine)
    }
}

struct StatTile: View {
    let value: String
    let label: String
    var color: Color = Theme.text

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(value)
                .font(.title2.weight(.semibold).monospacedDigit())
                .foregroundStyle(color)
                .lineLimit(1)
                .minimumScaleFactor(0.6)
            Text(label)
                .font(.caption)
                .foregroundStyle(Theme.secondaryText)
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.surface, in: .rect(cornerRadius: Theme.cornerRadius))
        .accessibilityElement(children: .combine)
    }
}

nonisolated enum Format {
    static func metres(_ mm: Int) -> String {
        (Double(mm) / 1000).formatted(.number.precision(.fractionLength(2)).locale(Locale(identifier: "ro_RO"))) + " m"
    }
}
