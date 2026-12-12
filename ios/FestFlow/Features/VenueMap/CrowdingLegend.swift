import LocationCore
import SwiftUI

/// Legenda aglomerației: fiecare treaptă cu simbolul și cuvântul ei, apoi cu ce se compară și de unde vin cifrele.
struct CrowdingLegend: View {
    let crowding: Crowding?
    @ScaledMetric(relativeTo: .footnote) private var symbolSize: CGFloat = 16

    /// Două rânduri: întâi comparația între zone, apoi avertismentele care țin de capacitate.
    private static let rows: [[RelativeCrowdLevel]] = [[.free, .moderate, .busy], [.busiest, .nearlyFull, .full]]

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            ForEach(Self.rows, id: \.self) { row in
                HStack(spacing: 12) {
                    ForEach(row, id: \.self) { level in entry(level) }
                }
            }
            .font(.footnote.weight(.semibold))
            .minimumScaleFactor(0.8)
            Text(caption)
                .font(.footnote)
                .foregroundStyle(Theme.secondaryText)
        }
        .accessibilityElement(children: .combine)
    }

    private func entry(_ level: RelativeCrowdLevel) -> some View {
        HStack(spacing: 5) {
            Image(systemName: Optional(level).symbol)
                .font(.system(size: symbolSize * 0.55, weight: .bold))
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
