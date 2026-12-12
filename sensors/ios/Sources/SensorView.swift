import Charts
import SwiftUI

/// Fila Senzori: ce văd radarul și laserul, fără nicio numărătoare peste ele.
struct SensorView: View {
    let model: SensorModel
    let data: SensorData

    var body: some View {
        VStack(spacing: 10) {
            HStack(spacing: 10) {
                StatTile(value: "\(data.radar.targets.count)", label: "ținte radar", color: Theme.position)
                if data.laser.mounted {
                    StatTile(value: laserText, label: "laser", color: Theme.open)
                }
                StatTile(value: "\(Int(data.radar.fps.rounded()))/s", label: "cadre radar")
            }

            Card(title: "Din unitate") {
                CameraView(data: data, trail: model.radarTrail)
                    // Între două cadre radar (~0,1 s) omul alunecă, nu sare.
                    .animation(.linear(duration: 0.1), value: data.radar.targets)
                    .aspectRatio(1.15, contentMode: .fit)
                    .clipShape(.rect(cornerRadius: 10))
                    .environment(\.colorScheme, .dark)
                HStack(spacing: 14) {
                    legend("figure.stand", Theme.position, "om văzut de radar")
                    if data.laser.mounted {
                        legend("circle.circle", Theme.open, "conul laserului")
                    }
                    legend("square.dashed", Theme.secondaryText, "zona numărată")
                }
                .font(.caption2)
                .foregroundStyle(Theme.secondaryText)
            }

            Card(title: "De sus") {
                TopDownView(data: data, trail: model.radarTrail)
                    .animation(.linear(duration: 0.1), value: data.radar.targets)
                    .aspectRatio(1.55, contentMode: .fit)
            }

            if data.laser.mounted {
                Card(title: "Distanța măsurată de laser") {
                    DepthChart(history: model.laserHistory, config: data.cfg)
                        .frame(height: 140)
                    HStack {
                        Text("acum 20 s")
                        Spacer()
                        Text("acum")
                    }
                    .font(.caption2)
                    .foregroundStyle(Theme.secondaryText)
                }
            }

            Text(footnote)
                .font(.footnote)
                .foregroundStyle(Theme.secondaryText)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private var footnote: String {
        let radar = "Radarul vede cel mult trei oameni, până la 6 m, în ±60°."
        guard data.laser.mounted else {
            return radar + " Unitatea rulează fără laser: radarul numără singur trecerile, când un om ajunge de pe o parte a liniei pe cealaltă."
        }
        return radar + " Laserul VL53L0X măsoară o singură distanță, în fața lui, până la 2 m; nu dă o imagine de adâncime."
    }

    private var laserText: String {
        guard data.laser.ok else { return "—" }
        return data.laser.mm < SensorModel.laserRangeMM ? Format.metres(data.laser.mm) : "liber"
    }

    private func legend(_ symbol: String, _ color: Color, _ text: String) -> some View {
        HStack(spacing: 4) {
            Image(systemName: symbol).foregroundStyle(color)
            Text(text)
        }
    }
}

/// O cameră imaginară în locul unității: la înălțimea pieptului, privind drept înainte,
/// cu unghiul radarului. Axa `x` a radarului este lateral, `z` (adică `y` din date) înainte.
nonisolated struct Pinhole {
    static let halfFieldOfView = 60.0 * .pi / 180
    static let laserHalfAngle = 12.5 * .pi / 180
    static let eyeMM = 1200.0
    static let headMM = 1750.0
    static let nearMM = 250.0
    static let farMM = 6000.0

    let size: CGSize

    var horizon: CGFloat { size.height * 0.36 }
    var focal: CGFloat { size.width / 2 / tan(Self.halfFieldOfView) }
    var laserRadius: CGFloat { focal * tan(Self.laserHalfAngle) }

    /// Unde apare pe ecran un punct de pe podea.
    func floor(x: Double, z: Double) -> CGPoint {
        let z = max(z, Self.nearMM)
        return CGPoint(x: size.width / 2 + focal * x / z, y: horizon + focal * Self.eyeMM / z)
    }

    /// Cât de mare apare, la distanța `z`, ceva lung de `mm`.
    func length(_ mm: Double, z: Double) -> CGFloat {
        focal * mm / max(z, Self.nearMM)
    }
}

private struct CameraView: View {
    let data: SensorData
    let trail: [[SensorData.RawTarget]]

    var body: some View {
        GeometryReader { geo in
            let cam = Pinhole(size: geo.size)
            ZStack(alignment: .topLeading) {
                Theme.background
                LinearGradient(colors: [Theme.open.opacity(0), Theme.open.opacity(0.22)], startPoint: .top, endPoint: .bottom)
                    .frame(height: geo.size.height - cam.horizon)
                    .offset(y: cam.horizon)
                grid(cam).stroke(Theme.line, lineWidth: 1)
                ForEach(1...3, id: \.self) { metres in
                    Text("\(metres) m")
                        .font(.caption2)
                        .foregroundStyle(Theme.secondaryText)
                        .position(x: 18, y: cam.floor(x: 0, z: Double(metres) * 1000).y - 7)
                }

                zone(cam)

                ForEach(Array(trail.dropLast().enumerated()), id: \.offset) { age, frame in
                    ForEach(Array(frame.enumerated()), id: \.offset) { _, target in
                        let feet = cam.floor(x: Double(target.x), z: Double(target.y))
                        Ellipse()
                            .fill(Theme.position.opacity(0.08 + 0.3 * Double(age) / Double(max(1, trail.count))))
                            .frame(width: cam.length(300, z: Double(target.y)), height: cam.length(90, z: Double(target.y)))
                            .position(feet)
                    }
                }

                // De la cel mai îndepărtat la cel mai apropiat: cine e în față îl acoperă pe cel din spate.
                let people = data.radar.targets.sorted { $0.y > $1.y }
                ForEach(Array(people.enumerated()), id: \.offset) { _, target in
                    person(target, cam)
                }
                // Distanțele deasupra tuturor, ca să nu le ascundă un om mai apropiat.
                ForEach(Array(people.enumerated()), id: \.offset) { _, target in
                    personLabel(target, cam)
                }
                if data.cfg.mode == .gate {
                    let wall = Double(data.cfg.gateW)
                    tag("perete · \(Format.metres(data.cfg.gateW))")
                        .position(x: 62, y: cam.horizon - cam.length(2000 - Pinhole.eyeMM, z: wall) + 12)
                }

                if data.laser.mounted {
                    laser(cam)
                }

                if !data.radar.ok {
                    Text("Radarul nu trimite date")
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(Theme.error)
                        .position(x: geo.size.width / 2, y: geo.size.height - 20)
                }
            }
        }
        .clipped()
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(accessibilityText)
    }

    private func grid(_ cam: Pinhole) -> Path {
        Path { path in
            path.move(to: CGPoint(x: 0, y: cam.horizon))
            path.addLine(to: CGPoint(x: cam.size.width, y: cam.horizon))
            for metres in 1...6 {
                let y = cam.floor(x: 0, z: Double(metres) * 1000).y
                path.move(to: CGPoint(x: 0, y: y))
                path.addLine(to: CGPoint(x: cam.size.width, y: y))
            }
            for metres in -4...4 {
                path.move(to: cam.floor(x: Double(metres) * 1000, z: 300))
                path.addLine(to: cam.floor(x: Double(metres) * 1000, z: Pinhole.farMM))
            }
        }
    }

    /// Zona pe care o numără modul activ, desenată pe podea.
    @ViewBuilder private func zone(_ cam: Pinhole) -> some View {
        let cfg = data.cfg
        if cfg.mode == .gate {
            let wall = Double(cfg.gateW)
            let floorY = cam.floor(x: 0, z: wall).y
            let top = cam.horizon - cam.length(2000 - Pinhole.eyeMM, z: wall)
            Rectangle()
                .fill(Theme.secondaryText.opacity(0.12))
                .overlay(alignment: .bottom) { Rectangle().fill(Theme.secondaryText.opacity(0.6)).frame(height: 1.5) }
                .frame(width: cam.size.width, height: max(0, floorY - top))
                .offset(y: top)
            Path { path in
                path.move(to: cam.floor(x: 0, z: 300))
                path.addLine(to: cam.floor(x: 0, z: wall))
            }
            .stroke(Theme.open, style: StrokeStyle(lineWidth: 1.5, dash: [5, 5]))
        } else {
            let hw = Double(cfg.hw), len = Double(cfg.len), spot = Double(cfg.spot)
            Path { path in
                path.move(to: cam.floor(x: -hw, z: 300))
                path.addLine(to: cam.floor(x: hw, z: 300))
                path.addLine(to: cam.floor(x: hw, z: spot))
                path.addLine(to: cam.floor(x: -hw, z: spot))
                path.closeSubpath()
            }
            .fill(Theme.open.opacity(0.18))
            Path { path in
                path.move(to: cam.floor(x: -hw, z: 300))
                path.addLine(to: cam.floor(x: -hw, z: len))
                path.addLine(to: cam.floor(x: hw, z: len))
                path.addLine(to: cam.floor(x: hw, z: 300))
            }
            .stroke(Theme.secondaryText.opacity(0.7), style: StrokeStyle(lineWidth: 1.5, dash: [5, 5]))
        }
    }

    private func person(_ target: SensorData.RawTarget, _ cam: Pinhole) -> some View {
        let z = Double(target.y)
        let feet = cam.floor(x: Double(target.x), z: z)
        let head = cam.length(115, z: z)
        let top = cam.horizon - cam.length(Pinhole.headMM - Pinhole.eyeMM, z: z)
        let width = cam.length(460, z: z)
        let bodyTop = top + head * 2.3
        return ZStack(alignment: .topLeading) {
            Circle()
                .fill(Theme.position)
                .overlay(Circle().strokeBorder(Theme.background, lineWidth: 2))
                .frame(width: head * 2, height: head * 2)
                .position(x: feet.x, y: top + head)
            RoundedRectangle(cornerRadius: width * 0.4)
                .fill(Theme.position)
                .overlay(RoundedRectangle(cornerRadius: width * 0.4).strokeBorder(Theme.background, lineWidth: 2))
                .frame(width: width, height: max(0, feet.y - bodyTop))
                .position(x: feet.x, y: (bodyTop + feet.y) / 2)
        }
        .opacity(abs(target.s) > 10 ? 1 : 0.8)
    }

    private func personLabel(_ target: SensorData.RawTarget, _ cam: Pinhole) -> some View {
        let feet = cam.floor(x: Double(target.x), z: Double(target.y))
        let distance = Int(hypot(Double(target.x), Double(target.y)))
        return tag(Format.metres(distance) + (abs(target.s) > 10 ? " · se mișcă" : ""))
            .position(x: min(max(feet.x, 60), cam.size.width - 60), y: min(feet.y + 10, cam.size.height - 10))
    }

    private func tag(_ text: String) -> some View {
        Text(text)
            .font(.caption2.weight(.semibold).monospacedDigit())
            .foregroundStyle(Theme.text)
            .padding(.horizontal, 5)
            .background(Theme.background.opacity(0.75), in: .capsule)
            .fixedSize()
    }

    /// Laserul privește drept înainte, la înălțimea unității: un con de 25° în centrul imaginii.
    private func laser(_ cam: Pinhole) -> some View {
        let center = CGPoint(x: cam.size.width / 2, y: cam.horizon)
        let hit = data.laser.ok && data.laser.mm < SensorModel.laserRangeMM
        let nearness = hit ? 1 - Double(data.laser.mm) / Double(SensorModel.laserRangeMM) : 0
        let label = !data.laser.ok ? "laser oprit" : hit ? Format.metres(data.laser.mm) : "liber"
        return ZStack(alignment: .topLeading) {
            Circle()
                .fill(Theme.open.opacity(hit ? 0.25 + 0.6 * nearness : 0.06))
                .overlay(Circle().strokeBorder(data.laser.ok ? Theme.open : Theme.secondaryText,
                                               style: StrokeStyle(lineWidth: 1.5, dash: data.laser.ok ? [] : [4, 4])))
                .frame(width: cam.laserRadius * 2, height: cam.laserRadius * 2)
                .position(center)
            Text(label)
                .font(.caption.weight(.bold).monospacedDigit())
                .foregroundStyle(hit ? Theme.onAccent : Theme.text)
                .padding(.horizontal, 6)
                .padding(.vertical, 2)
                .background(hit ? Theme.open : Theme.background.opacity(0.7), in: .capsule)
                .fixedSize()
                .position(x: center.x, y: center.y - cam.laserRadius - 12)
        }
        .animation(.easeOut(duration: 0.1), value: data.laser)
    }

    private var accessibilityText: String {
        let people = data.radar.targets.map { Format.metres(Int(hypot(Double($0.x), Double($0.y)))) }
        let laser = data.laser.ok && data.laser.mm < SensorModel.laserRangeMM ? Format.metres(data.laser.mm) : "nimic"
        let seen = "Vederea unității: \(people.count) oameni văzuți de radar\(people.isEmpty ? "" : ", la " + people.joined(separator: ", "))."
        return data.laser.mounted ? seen + " Laserul vede \(laser)." : seen
    }
}

/// Radarul văzut de sus: unitatea jos la mijloc, conul de ±60° până la 6 m.
private struct TopDownView: View {
    let data: SensorData
    let trail: [[SensorData.RawTarget]]

    var body: some View {
        GeometryReader { geo in
            let scale = min((geo.size.height - 14) / Pinhole.farMM,
                            (geo.size.width / 2 - 6) / (Pinhole.farMM * sin(Pinhole.halfFieldOfView)))
            let origin = CGPoint(x: geo.size.width / 2, y: geo.size.height - 6)
            let point = { (x: Double, z: Double) in CGPoint(x: origin.x + x * scale, y: origin.y - z * scale) }
            let polar = { (mm: Double, degrees: Double) in
                point(mm * sin(degrees * .pi / 180), mm * cos(degrees * .pi / 180))
            }

            ZStack(alignment: .topLeading) {
                Path { path in
                    path.move(to: origin)
                    for degrees in stride(from: -60.0, through: 60, by: 2) {
                        path.addLine(to: polar(Pinhole.farMM, degrees))
                    }
                    path.closeSubpath()
                }
                .fill(Theme.position.opacity(0.06))

                Path { path in
                    for metres in 1...6 {
                        path.move(to: polar(Double(metres) * 1000, -60))
                        for degrees in stride(from: -58.0, through: 60, by: 2) {
                            path.addLine(to: polar(Double(metres) * 1000, degrees))
                        }
                    }
                    for degrees in [-60.0, -30, 0, 30, 60] {
                        path.move(to: origin)
                        path.addLine(to: polar(Pinhole.farMM, degrees))
                    }
                }
                .stroke(Theme.line, lineWidth: 1)

                ForEach([2, 4, 6], id: \.self) { metres in
                    Text("\(metres) m")
                        .font(.caption2)
                        .foregroundStyle(Theme.secondaryText)
                        .position(polar(Double(metres) * 1000 - 220, 50))
                }

                zone(point)

                let hit = data.laser.ok && data.laser.mm < SensorModel.laserRangeMM
                let reach = Double(hit ? data.laser.mm : SensorModel.laserRangeMM)
                Path { path in
                    path.move(to: origin)
                    path.addLine(to: polar(reach, -12.5))
                    path.addLine(to: polar(reach, 12.5))
                    path.closeSubpath()
                }
                .fill(Theme.open.opacity(hit ? 0.45 : 0.08))
                .opacity(data.laser.ok ? 1 : 0)

                ForEach(Array(trail.dropLast().enumerated()), id: \.offset) { age, frame in
                    ForEach(Array(frame.enumerated()), id: \.offset) { _, target in
                        Circle()
                            .fill(Theme.position.opacity(0.1 + 0.35 * Double(age) / Double(max(1, trail.count))))
                            .frame(width: 6, height: 6)
                            .position(point(Double(target.x), Double(target.y)))
                    }
                }
                ForEach(Array(data.radar.targets.enumerated()), id: \.offset) { _, target in
                    Circle()
                        .fill(Theme.position)
                        .overlay(Circle().strokeBorder(Theme.surface, lineWidth: 2))
                        .frame(width: 16, height: 16)
                        .position(point(Double(target.x), Double(target.y)))
                }

                RoundedRectangle(cornerRadius: 3)
                    .fill(Theme.text)
                    .frame(width: 28, height: 8)
                    .position(origin)
            }
        }
        .clipped()
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Radarul văzut de sus, \(data.radar.targets.count) ținte")
    }

    @ViewBuilder private func zone(_ point: @escaping (Double, Double) -> CGPoint) -> some View {
        let cfg = data.cfg
        if cfg.mode == .gate {
            let wall = Double(cfg.gateW)
            Path { path in
                path.move(to: point(-4000, wall))
                path.addLine(to: point(4000, wall))
            }
            .stroke(Theme.secondaryText.opacity(0.7), lineWidth: 2)
            Path { path in
                path.move(to: point(0, 0))
                path.addLine(to: point(0, wall))
            }
            .stroke(Theme.open, style: StrokeStyle(lineWidth: 1.5, dash: [4, 4]))
        } else {
            let hw = Double(cfg.hw), len = Double(cfg.len), spot = Double(cfg.spot)
            Path(CGRect(origin: point(-hw, spot), size: CGSize(width: point(hw, 0).x - point(-hw, 0).x, height: point(0, 0).y - point(0, spot).y)))
                .fill(Theme.open.opacity(0.18))
            Path(CGRect(origin: point(-hw, len), size: CGSize(width: point(hw, 0).x - point(-hw, 0).x, height: point(0, 0).y - point(0, len).y)))
                .stroke(Theme.secondaryText.opacity(0.7), style: StrokeStyle(lineWidth: 1.5, dash: [4, 4]))
        }
    }
}

/// Distanța laserului în timp. Linia se rupe unde laserul nu a văzut nimic.
private struct DepthChart: View {
    let history: [LaserSample]
    let config: SensorData.Config

    private struct Point: Identifiable {
        let id: Int
        let time: Date
        let metres: Double
        let segment: Int
    }

    var body: some View {
        let now = history.last?.time ?? .now
        let threshold = Double(config.mode == .gate ? config.gateW : config.spot) / 1000
        Chart {
            ForEach(points) { point in
                LineMark(x: .value("Timp", point.time), y: .value("Distanță", point.metres),
                         series: .value("Segment", point.segment))
                    .foregroundStyle(Theme.open)
                    .interpolationMethod(.monotone)
            }
            RuleMark(y: .value("Prag", threshold))
                .foregroundStyle(Theme.secondaryText)
                .lineStyle(StrokeStyle(lineWidth: 1, dash: [4, 4]))
                .annotation(position: .top, alignment: .leading) {
                    Text(config.mode == .gate ? "sub linie: trecere" : "sub linie: la tejghea")
                        .font(.caption2)
                        .foregroundStyle(Theme.secondaryText)
                }
        }
        .chartXScale(domain: now.addingTimeInterval(-SensorModel.historySeconds)...now)
        .chartYScale(domain: 0...2)
        .chartXAxis(.hidden)
        .chartYAxis {
            AxisMarks(values: [0, 0.5, 1, 1.5, 2]) { value in
                AxisGridLine()
                AxisValueLabel {
                    if let metres = value.as(Double.self) {
                        Text(metres.formatted(.number.precision(.fractionLength(0...1)).locale(Locale(identifier: "ro_RO"))) + " m")
                    }
                }
            }
        }
        .accessibilityLabel("Distanța măsurată de laser în ultimele 20 de secunde")
    }

    private var points: [Point] {
        var segment = 0
        var out: [Point] = []
        for (index, sample) in history.enumerated() {
            guard let mm = sample.mm else {
                segment += 1
                continue
            }
            out.append(Point(id: index, time: sample.time, metres: Double(mm) / 1000, segment: segment))
        }
        return out
    }
}
