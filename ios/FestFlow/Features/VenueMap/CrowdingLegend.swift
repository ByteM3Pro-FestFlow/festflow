import LocationCore
import SwiftUI

/// Legenda aglomerației: fiecare treaptă cu simbolul și cuvântul ei, apoi cu ce se compară și de unde vin cifrele.
struct CrowdingLegend: View {
    let crowding: Crowding?
    @ScaledMetric(relativeTo: .footnote) private var symbolSize: CGFloat = 16

    /// Două rânduri: întâi comparația între zone, apoi avertismentele care țin de capacitate.
    private static let rows: [[RelativeCrowdLevel]] = [[.free, .moderate, .busy], [.busiest, .nearlyFull, .full]]

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            ForEach(Self.rows, id: \.self) { row in
                HStack(spacing: Theme.Space.m) {
                    ForEach(row, id: \.self) { level in entry(level) }
                }
            }
            .font(Theme.TextRole.label.font.weight(.semibold))
            .foregroundStyle(Theme.text)
            .minimumScaleFactor(0.8)
            Text(caption)
                .textRole(.label)
                .foregroundStyle(Theme.secondaryText)
        }
        .accessibilityElement(children: .combine)
    }

    private func entry(_ level: RelativeCrowdLevel) -> some View {
        HStack(spacing: Theme.Space.xs) {
            Image(systemName: Optional(level).symbol)
                .font(Theme.TextRole.label.font.weight(.bold))
                .imageScale(.small)
                .foregroundStyle(Theme.onAccent)
                .frame(width: symbolSize, height: symbolSize)
                .background(Optional(level).color, in: .circle)
            Text(Optional(level).shortName).lineLimit(1)
        }
    }

    private var caption: String {
        guard let crowding else { return "Se încarcă aglomerația…" }
        return "Comparat cu cea mai aglomerată zonă de acum · orientativ\(crowding.isSimulated ? " · date simulate" : "")"
    }
}
