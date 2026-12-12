import SwiftUI

struct BarView: View {
    let bar: SensorData.Bar
    let config: SensorData.Config

    var body: some View {
        VStack(spacing: 10) {
            Hero(value: bar.q, caption: bar.q == 1 ? "om la coadă" : "oameni la coadă")

            HStack(spacing: 10) {
                StatTile(value: wait, label: "așteptare", color: Theme.open)
                StatTile(value: "\(bar.served)", label: "serviți")
                StatTile(
                    value: "\(bar.served > 0 ? Int(bar.avg.rounded()) : config.svc) s",
                    label: bar.served > 0 ? "pe comandă" : "estimat"
                )
            }

            Card(title: "Coada") {
                QueueLane(people: bar.p, config: config)
                    .frame(height: 340)
                HStack(spacing: 14) {
                    legend("circle.fill", Theme.open, "comandă")
                    legend("circle.fill", Theme.position, "văzut de radar")
                    legend("circle.dashed", Theme.position, "reținut pe loc")
                }
                .font(.caption2)
                .foregroundStyle(Theme.secondaryText)
            }
        }
    }

    private var wait: String {
        Duration.seconds(bar.q == 0 ? 0 : bar.wait).formatted(.time(pattern: .minuteSecond))
    }

    private func legend(_ symbol: String, _ color: Color, _ text: String) -> some View {
        HStack(spacing: 4) {
            Image(systemName: symbol).foregroundStyle(color)
            Text(text)
        }
    }
}

/// Barul sus, coada în jos: cu cât omul e mai jos, cu atât e mai departe de tejghea.
private struct QueueLane: View {
    let people: [SensorData.Person]
    let config: SensorData.Config

    private let barHeight = 30.0

    var body: some View {
        GeometryReader { geo in
            let width = geo.size.width
            let top = barHeight + 4
            let usable = geo.size.height - top - 18
            let y = { (mm: Int) in top + max(0, min(1, Double(mm) / Double(config.len))) * usable }
            let x = { (mm: Int) in width / 2 + max(-1, min(1, Double(mm) / Double(config.hw))) * (width / 2 - 40) }

            ZStack(alignment: .topLeading) {
                Theme.open.opacity(0.12)
                    .frame(height: max(0, y(config.spot) - top))
                    .overlay(alignment: .bottomTrailing) {
                        Text("tejghea").font(.caption2).foregroundStyle(Theme.open).padding(4)
                    }
                    .offset(y: top)

                Text("BAR")
                    .font(.caption.weight(.bold))
                    .kerning(3)
                    .foregroundStyle(Theme.secondaryText)
                    .frame(width: width, height: barHeight)
                    .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(Theme.line))

                ForEach(Array(stride(from: 1000, through: config.len, by: 1000)), id: \.self) { mm in
                    Text("\(mm / 1000) m")
                        .font(.caption2)
                        .foregroundStyle(Theme.secondaryText)
                        .position(x: 16, y: y(mm))
                }

                ForEach(Array(people.sorted { $0.y < $1.y }.enumerated()), id: \.element.id) { index, person in
                    dot(person, number: index + 1)
                        .position(x: x(person.x), y: max(y(person.y), top + 16))
                }
                .animation(.easeOut(duration: 0.4), value: people)
            }
        }
    }

    private func dot(_ person: SensorData.Person, number: Int) -> some View {
        let remembered = person.st == .remembered
        let color = person.st == .counter ? Theme.open : Theme.position
        return Text("\(number)")
            .font(.footnote.weight(.bold).monospacedDigit())
            .foregroundStyle(remembered ? Theme.text : Theme.onAccent)
            .frame(width: 30, height: 30)
            .background(remembered ? Color.clear : color, in: .circle)
            .overlay {
                if remembered {
                    Circle().strokeBorder(color, style: StrokeStyle(lineWidth: 2, dash: [4]))
                }
            }
    }
}
