import Charts
import SwiftUI

struct GateView: View {
    let gate: SensorData.Gate
    let config: SensorData.Config
    let laserMM: Int

    var body: some View {
        VStack(spacing: 10) {
            Hero(value: gate.total, caption: "treceri de la\nultima resetare")

            HStack(spacing: 10) {
                StatTile(value: "\(gate.entries)", label: "→ intrări", color: Theme.open)
                StatTile(value: "\(gate.exits)", label: "← ieșiri", color: Theme.ticketed)
                StatTile(value: "\(gate.unknown)", label: "fără sens")
            }

            Card(title: "Poarta văzută de sus") {
                GatePlan(gate: gate, config: config, laserMM: laserMM)
                    .frame(height: 170)
                HStack {
                    Text("AFARĂ")
                    Spacer()
                    Text("ÎNĂUNTRU")
                }
                .font(.caption2.weight(.semibold))
                .foregroundStyle(Theme.secondaryText)
            }

            Card(title: "Treceri pe minut") {
                Chart(Array(gate.minutes.enumerated()), id: \.offset) { minute, count in
                    BarMark(x: .value("Minut", minute - 9), y: .value("Treceri", count), width: .fixed(20))
                        .foregroundStyle(Theme.position)
                }
                .chartXScale(domain: -9.5...0.5)
                .chartXAxis(.hidden)
                .frame(height: 100)
                HStack {
                    Text("acum 10 min")
                    Spacer()
                    Text("acum")
                }
                .font(.caption2)
                .foregroundStyle(Theme.secondaryText)
            }

            Card(title: "Ultimele treceri") {
                if gate.last.isEmpty {
                    Text("Încă nu a trecut nimeni.")
                        .font(.footnote)
                        .foregroundStyle(Theme.secondaryText)
                }
                ForEach(Array(gate.last.enumerated()), id: \.offset) { _, pass in
                    HStack {
                        Text(pass.at)
                        Spacer()
                        switch pass.dir {
                        case .entry: Text("→ intrare").foregroundStyle(Theme.open)
                        case .exit: Text("← ieșire").foregroundStyle(Theme.ticketed)
                        case .unknown: Text("fără sens").foregroundStyle(Theme.secondaryText)
                        }
                    }
                    .font(.footnote.monospaced())
                    .foregroundStyle(Theme.text)
                }
            }
        }
        .sensoryFeedback(.impact(weight: .light), trigger: gate.seq)
    }
}

/// Unitatea jos la mijloc, zidul din fața ei sus, oamenii trec de la un capăt la altul.
private struct GatePlan: View {
    let gate: SensorData.Gate
    let config: SensorData.Config
    let laserMM: Int

    private let halfSpanMM = 1800.0
    private let depthMM = 2000.0

    var body: some View {
        GeometryReader { geo in
            let size = geo.size
            let base = size.height - 12
            let y = { (mm: Int) in base - min(Double(mm), depthMM) / depthMM * (base - 8) }
            let x = { (mm: Int) in size.width / 2 + Double(config.gateSwap == 0 ? mm : -mm) / halfSpanMM * size.width / 2 }
            let wall = y(config.gateW)
            let beamEnd = gate.broken ? y(laserMM) : wall

            ZStack {
                Path { path in
                    path.move(to: CGPoint(x: 0, y: wall))
                    path.addLine(to: CGPoint(x: size.width, y: wall))
                }
                .stroke(Theme.secondaryText.opacity(0.5), lineWidth: 2)

                Path { path in
                    path.move(to: CGPoint(x: size.width / 2, y: base))
                    path.addLine(to: CGPoint(x: size.width / 2, y: beamEnd))
                }
                .stroke(gate.broken ? Theme.open : Theme.line, lineWidth: gate.broken ? 5 : 3)

                ForEach(Array(gate.targets.enumerated()), id: \.offset) { _, target in
                    Circle()
                        .fill(Theme.position)
                        .frame(width: 22, height: 22)
                        .position(x: x(target.x), y: y(target.y))
                }
                .animation(.linear(duration: 0.25), value: gate.targets)

                RoundedRectangle(cornerRadius: 4)
                    .fill(Theme.text)
                    .frame(width: 40, height: 12)
                    .position(x: size.width / 2, y: base + 6)
            }
        }
        .clipped()
        .accessibilityLabel("Vedere de sus a porții, \(gate.targets.count) oameni în fața senzorului")
    }
}
