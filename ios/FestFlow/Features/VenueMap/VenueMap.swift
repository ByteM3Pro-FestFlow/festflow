import CoreLocation
import LocationCore
import SwiftUI

/// Harta festivalului, desenată ca în panou: aceeași rotire, aceleași alei, zone, intrări și pictograme.
/// Cât de aglomerat e undeva se vede doar în panou.
/// Nu folosește hărți de pe internet, deci merge și fără semnal.
struct VenueMap: View {
    /// Cât de mărită e harta și unde a fost trasă.
    struct Viewport: Equatable {
        var zoom: CGFloat = 1
        var pan: CGSize = .zero

        /// Mărește în jurul mijlocului, ca locul privit să rămână pe ecran.
        func zoomed(by factor: CGFloat) -> Viewport {
            let next = min(max(zoom * factor, 1), 8)
            let ratio = next / zoom
            return Viewport(zoom: next, pan: CGSize(width: pan.width * ratio, height: pan.height * ratio))
        }

        func moved(by offset: CGSize) -> Viewport {
            Viewport(zoom: zoom, pan: CGSize(width: pan.width + offset.width, height: pan.height + offset.height))
        }

        /// Harta nu poate fi trasă de tot afară din cadru.
        func clamped(to size: CGSize) -> Viewport {
            let x = size.width * (zoom - 1) / 2
            let y = size.height * (zoom - 1) / 2
            return Viewport(zoom: zoom, pan: CGSize(width: min(max(pan.width, -x), x), height: min(max(pan.height, -y), y)))
        }
    }

    let layout: VenueLayout
    let details: VenueDetails
    let category: VenueDetails.Category?
    let showsPosition: Bool
    /// Activarea anunțată, marcată pe hartă cât rândul ei e deschis.
    let activation: Activation?
    @Binding var viewport: Viewport
    @Binding var selectedZoneID: VenueZone.ID?
    @Binding var selectedPointID: VenueDetails.PointOfInterest.ID?

    @State private var position: Position?
    @GestureState private var magnification: CGFloat = 1
    @GestureState private var drag: CGSize = .zero

    private struct Position: Equatable {
        let point: GeoPoint
        /// În metri.
        let accuracy: Double
    }

    private struct PlacedPoint {
        let point: VenueDetails.PointOfInterest
        let center: CGPoint
    }

    private struct PlacedLabel: Identifiable {
        let zone: VenueZone
        let frame: CGRect
        /// Gol când numele nu încape.
        let lines: [String]

        var id: VenueZone.ID { zone.id }
    }

    private struct PlacedGate: Identifiable {
        let gate: VenueDetails.Gate
        let frame: CGRect
        let showsName: Bool

        var id: VenueDetails.Gate.ID { gate.id }
    }

    var body: some View {
        GeometryReader { proxy in
            let size = proxy.size
            let current = viewport.zoomed(by: magnification).moved(by: drag).clamped(to: size)
            let projection = VenueProjection(fitting: outline, in: size, zoom: current.zoom, pan: current.pan)
            let icons = visiblePoints(projection, in: size)
            ZStack(alignment: .topLeading) {
                Canvas { context, size in draw(in: &context, size: size, projection: projection, icons: icons) }
                    .contentShape(.rect)
                    .gesture(SpatialTapGesture().onEnded { tap(at: $0.location, projection: projection, icons: icons) })
                    .accessibilityHidden(true)
                labels(projection, in: size)
                markers(projection)
            }
            // Cât se vede toată harta, degetul derulează pagina; după ce e mărită, o mută.
            .gesture(
                DragGesture(minimumDistance: 8)
                    .updating($drag) { value, state, _ in state = value.translation }
                    .onEnded { viewport = viewport.moved(by: $0.translation).clamped(to: size) },
                including: viewport.zoom > 1 ? .all : .subviews
            )
            .simultaneousGesture(
                MagnifyGesture()
                    .updating($magnification) { value, state, _ in state = value.magnification }
                    .onEnded { viewport = viewport.zoomed(by: $0.magnification).clamped(to: size) }
            )
            .onChange(of: activation, initial: true) { previous, current in
                guard selectedZoneID == nil, previous != nil || current != nil else { return }
                viewport = current.map { surroundings(of: $0, in: size) } ?? Viewport()
            }
        }
        .aspectRatio(5 / 4, contentMode: .fit)
        .background(Theme.background)
        .clipShape(.rect(cornerRadius: Theme.innerRadius))
        .overlay(RoundedRectangle(cornerRadius: Theme.innerRadius).strokeBorder(Theme.text.opacity(0.08)))
        .task(id: showsPosition) { await followPosition() }
    }

    private var outline: [GeoPoint] { layout.perimeter?.vertices ?? layout.zones.flatMap(\.zone.polygon.vertices) }

    private func followPosition() async {
        position = nil
        guard showsPosition else { return }
        do {
            for try await update in CLLocationUpdate.liveUpdates() {
                guard let location = update.location else { continue }
                position = Position(
                    point: GeoPoint(latitude: location.coordinate.latitude, longitude: location.coordinate.longitude),
                    accuracy: max(0, location.horizontalAccuracy)
                )
            }
        } catch {
            position = nil
        }
    }

    /// Activarea și cei 60 m din jurul ei, în care se află și vizitatorul.
    private func surroundings(of activation: Activation, in size: CGSize) -> Viewport {
        let whole = VenueProjection(fitting: outline, in: size, zoom: 1, pan: .zero)
        let zoom = min(max(min(size.width, size.height) / (180 * whole.scale), 1), 8)
        let center = whole.point(activation.location)
        let pan = CGSize(width: (size.width / 2 - center.x) * zoom, height: (size.height / 2 - center.y) * zoom)
        return Viewport(zoom: zoom, pan: pan).clamped(to: size)
    }

    // MARK: Apăsarea

    private func tap(at location: CGPoint, projection: VenueProjection, icons: [PlacedPoint]) {
        let nearest = icons
            .map { (id: $0.point.id, distance: hypot($0.center.x - location.x, $0.center.y - location.y)) }
            .min { $0.distance < $1.distance }
        if let nearest, nearest.distance < 14 {
            selectedPointID = nearest.id
            selectedZoneID = nil
            return
        }
        let place = projection.place(at: location)
        select(layout.zones.first { $0.zone.polygon.contains(place) }?.id)
    }

    /// A doua apăsare pe aceeași zonă o închide.
    private func select(_ zoneID: VenueZone.ID?) {
        selectedPointID = nil
        selectedZoneID = zoneID == selectedZoneID ? nil : zoneID
    }

    // MARK: Desenul

    private func draw(
        in context: inout GraphicsContext, size: CGSize, projection: VenueProjection, icons: [PlacedPoint]
    ) {
        var grid = Path()
        for x in stride(from: CGFloat(9), to: size.width, by: 18) {
            for y in stride(from: CGFloat(9), to: size.height, by: 18) {
                grid.addEllipse(in: CGRect(center: CGPoint(x: x, y: y), side: 1.6))
            }
        }
        context.fill(grid, with: .color(Theme.text.opacity(0.07)))

        if let perimeter = layout.perimeter {
            let path = projection.path(perimeter)
            context.fill(path, with: .color(Theme.text.opacity(0.02)))
            context.stroke(path, with: .color(Theme.text.opacity(0.2)), style: StrokeStyle(lineWidth: 1.2, dash: [4, 6]))
        }
        for alley in details.alleys {
            var path = Path()
            path.move(to: projection.point(alley.start))
            path.addLine(to: projection.point(alley.end))
            // Lățimea reală, în metri, oricât de mărită e harta.
            let width = CGFloat(alley.width) * projection.scale
            context.stroke(path, with: .color(Theme.line), style: StrokeStyle(lineWidth: width, lineCap: .round))
        }
        for zone in layout.zones { draw(zone, in: &context, projection: projection) }
        draw(icons, in: &context, projection: projection)
        for gate in details.gates {
            let circle = Path(ellipseIn: CGRect(center: projection.point(gate.point), side: 10))
            context.fill(circle, with: .color(Theme.background))
            context.stroke(circle, with: .color(Theme.secondaryText), lineWidth: 2)
        }
        if let position {
            let center = projection.point(position.point)
            let area = CGRect(center: center, side: 2 * CGFloat(position.accuracy) * projection.scale)
            context.fill(Path(ellipseIn: area), with: .color(Theme.position.opacity(0.14)))
        }
    }

    private func draw(_ zone: VenueZone, in context: inout GraphicsContext, projection: VenueProjection) {
        let path = projection.path(zone.zone.polygon)
        let isSelected = zone.id == selectedZoneID
        context.fill(path, with: .color(zone.color.opacity(isSelected ? 0.26 : 0.14)))
        context.stroke(path, with: .color(isSelected ? Theme.text : zone.color.opacity(0.6)), lineWidth: isSelected ? 2 : 1)
    }

    // MARK: Punctele de interes

    private func iconSide(_ projection: VenueProjection) -> CGFloat { min(26, max(13, 10 + 5 * projection.scale)) }

    /// Cele care nu încap se ascund și apar pe măsură ce mărești harta. O categorie aleasă se vede toată.
    private func visiblePoints(_ projection: VenueProjection, in size: CGSize) -> [PlacedPoint] {
        let frame = CGRect(origin: .zero, size: size)
        let placed = details.points
            .map { PlacedPoint(point: $0, center: projection.point($0.point)) }
            .filter { frame.contains($0.center) }
        if let category { return placed.filter { $0.point.category == category } }
        let gap = iconSide(projection) + 2
        var visible: [PlacedPoint] = []
        for category in VenueDetails.Category.allCases {
            for candidate in placed where candidate.point.category == category {
                let isFree = visible.allSatisfy {
                    abs($0.center.x - candidate.center.x) >= gap || abs($0.center.y - candidate.center.y) >= gap
                }
                if isFree { visible.append(candidate) }
            }
        }
        return visible
    }

    private func draw(_ icons: [PlacedPoint], in context: inout GraphicsContext, projection: VenueProjection) {
        let side = iconSide(projection)
        var symbols: [VenueDetails.Category: GraphicsContext.ResolvedImage] = [:]
        for category in Set(icons.map(\.point.category)) {
            var image = context.resolve(Image(category.symbol).renderingMode(.template))
            image.shading = .color(Theme.secondaryText)
            symbols[category] = image
        }
        for icon in icons {
            let isSelected = icon.point.id == selectedPointID
            let circle = Path(ellipseIn: CGRect(center: icon.center, side: side))
            context.fill(circle, with: .color(Theme.surface))
            context.stroke(circle, with: .color(isSelected ? Theme.text : Theme.control), lineWidth: isSelected ? 2 : 1)
            if let symbol = symbols[icon.point.category] {
                context.draw(symbol, in: CGRect(center: icon.center, side: side * 0.65))
            }
        }
    }

    // MARK: Etichetele

    /// Numele apare unde are loc, pe un rând sau pe două, întâi la zonele mari; la celelalte rămâne simbolul,
    /// până mărești harta.
    private func placedLabels(_ projection: VenueProjection, obstacles: [CGRect]) -> [PlacedLabel] {
        let zones = layout.zones
            .map { (zone: $0, bounds: projection.path($0.zone.polygon).boundingRect) }
            .sorted { $0.bounds.width * $0.bounds.height > $1.bounds.width * $1.bounds.height }
        var taken = obstacles + zones.map { CGRect(center: $0.bounds.center, side: 18) }
        return zones.indices.map { index in
            let (zone, bounds) = zones[index]
            let own = obstacles.count + index
            func frame(_ lines: [String]) -> CGRect {
                CGRect(center: bounds.center, size: ZoneLabel.size(of: lines, hasTicket: zone.requiresTicket))
            }
            func isFree(_ lines: [String]) -> Bool {
                let full = frame(lines)
                return taken.indices.allSatisfy { $0 == own || !taken[$0].intersects(full) }
            }
            let variants = [[zone.name], ZoneLabel.twoLines(zone.name)]
            let lines = variants.first(where: isFree) ?? (zone.id == selectedZoneID ? variants[0] : [])
            if !lines.isEmpty { taken[own] = frame(lines) }
            return PlacedLabel(zone: zone, frame: taken[own], lines: lines)
        }
    }

    /// Zonele au întâietate: intrarea își arată numele doar dacă mai are loc, altfel rămâne pictograma.
    private func placedGates(
        _ gates: [VenueDetails.Gate], around labels: [PlacedLabel], projection: VenueProjection, in size: CGSize
    ) -> [PlacedGate] {
        var taken = labels.map(\.frame) + gates.map { gateFrame($0, showsName: false, projection: projection, in: size) }
        return gates.indices.map { index in
            let own = labels.count + index
            let full = gateFrame(gates[index], showsName: true, projection: projection, in: size)
            let showsName = taken.indices.allSatisfy { $0 == own || !taken[$0].intersects(full) }
            if showsName { taken[own] = full }
            return PlacedGate(gate: gates[index], frame: taken[own], showsName: showsName)
        }
    }

    private func labels(_ projection: VenueProjection, in size: CGSize) -> some View {
        let frame = CGRect(origin: .zero, size: size)
        let gates = details.gates.filter { frame.contains(projection.point($0.point)) }
        let obstacles = gates.map { gateFrame($0, showsName: false, projection: projection, in: size) }
        let zones = placedLabels(projection, obstacles: obstacles)
        return ZStack(alignment: .topLeading) {
            ForEach(zones) { label in
                Button { select(label.zone.id) } label: {
                    ZoneLabel(zone: label.zone, lines: label.lines, isSelected: label.zone.id == selectedZoneID)
                }
                .buttonStyle(.plain)
                .position(label.frame.center)
            }
            ForEach(placedGates(gates, around: zones, projection: projection, in: size)) { placed in
                GateLabel(gate: placed.gate, showsName: placed.showsName)
                    .position(placed.frame.center)
                    .allowsHitTesting(false)
            }
        }
    }

    /// Peste toate etichetele, ca numele unei zone să nu ascundă vizitatorul.
    @ViewBuilder
    private func markers(_ projection: VenueProjection) -> some View {
        if let activation {
            ActivationMarker(name: activation.name).position(projection.point(activation.location))
        }
        if let position {
            PositionMarker().position(projection.point(position.point))
        }
    }

    /// Eticheta stă deasupra porții, dar nu iese din cadru.
    private func gateFrame(
        _ gate: VenueDetails.Gate, showsName: Bool, projection: VenueProjection, in size: CGSize
    ) -> CGRect {
        let point = projection.point(gate.point)
        let width = GateLabel.width(of: showsName ? gate.name : nil)
        let above = point.y - 10 - GateLabel.height
        return CGRect(
            x: min(max(point.x - width / 2, 4), size.width - width - 4),
            y: above < 4 ? point.y + 10 : above,
            width: width, height: GateLabel.height
        )
    }
}

// MARK: - Proiecția

/// Din coordonate în puncte de ecran. Harta oficială e rotită cu 20° față de nord; așa zonele stau drepte.
private struct VenueProjection {
    private static let bearing = 20 * Double.pi / 180
    private static let earthRadius = 6_371_008.8

    private let anchor: GeoPoint
    private let offset: CGPoint
    /// Câte puncte de ecran are un metru.
    let scale: CGFloat

    init(fitting outline: [GeoPoint], in size: CGSize, zoom: CGFloat, pan: CGSize) {
        let anchor = outline.first ?? GeoPoint(latitude: 0, longitude: 0)
        let corners = outline.map { Self.metres($0, from: anchor) }
        let xs = corners.map(\.x)
        let ys = corners.map(\.y)
        let left = xs.min() ?? 0
        let right = xs.max() ?? 1
        let top = ys.min() ?? 0
        let bottom = ys.max() ?? 1
        let margin: CGFloat = 8
        let fit = min((size.width - 2 * margin) / max(1, right - left), (size.height - 2 * margin) / max(1, bottom - top))
        let scale = max(0.01, fit * zoom)
        self.anchor = anchor
        self.scale = scale
        offset = CGPoint(
            x: size.width / 2 + pan.width - (left + right) / 2 * scale,
            y: size.height / 2 + pan.height - (top + bottom) / 2 * scale
        )
    }

    /// Metri pe planul hărții: x spre dreapta, y în jos.
    private static func metres(_ point: GeoPoint, from anchor: GeoPoint) -> CGPoint {
        let degree = Double.pi / 180
        let east = (point.longitude - anchor.longitude) * degree * earthRadius * cos(anchor.latitude * degree)
        let north = (point.latitude - anchor.latitude) * degree * earthRadius
        return CGPoint(x: east * cos(bearing) - north * sin(bearing), y: -(east * sin(bearing) + north * cos(bearing)))
    }

    func point(_ place: GeoPoint) -> CGPoint {
        let metres = Self.metres(place, from: anchor)
        return CGPoint(x: metres.x * scale + offset.x, y: metres.y * scale + offset.y)
    }

    func place(at point: CGPoint) -> GeoPoint {
        let x = Double((point.x - offset.x) / scale)
        let up = -Double((point.y - offset.y) / scale)
        return anchor.offset(
            east: x * cos(Self.bearing) + up * sin(Self.bearing), north: up * cos(Self.bearing) - x * sin(Self.bearing)
        )
    }

    func path(_ polygon: GeoPolygon) -> Path {
        var path = Path()
        path.addLines(polygon.vertices.map { point($0) })
        path.closeSubpath()
        return path
    }
}

extension CGRect {
    fileprivate init(center: CGPoint, size: CGSize) {
        self.init(x: center.x - size.width / 2, y: center.y - size.height / 2, width: size.width, height: size.height)
    }

    fileprivate init(center: CGPoint, side: CGFloat) { self.init(center: center, size: CGSize(width: side, height: side)) }

    fileprivate var center: CGPoint { CGPoint(x: midX, y: midY) }
}

// MARK: - Etichete

/// Textul nu crește cu setarea de text mare, ca să nu iasă din zonă; VoiceOver citește tot.
private struct ZoneLabel: View {
    let zone: VenueZone
    /// Gol când numele nu încape: rămâne simbolul zonei.
    let lines: [String]
    let isSelected: Bool

    private static let lineHeight: CGFloat = 14

    static func size(of lines: [String], hasTicket: Bool) -> CGSize {
        let text = lines.map { measure($0, font: "Inter-Medium", size: 11) }.max() ?? 0
        return CGSize(width: text + (hasTicket ? 15 : 0) + 12, height: CGFloat(lines.count) * lineHeight + 4)
    }

    /// Rupe numele la spațiul cel mai apropiat de mijloc.
    static func twoLines(_ name: String) -> [String] {
        let words = name.split(separator: " ").map(String.init)
        guard words.count > 1 else { return [name] }
        return (1..<words.count)
            .map { [words[..<$0].joined(separator: " "), words[$0...].joined(separator: " ")] }
            .min { abs($0[0].count - $0[1].count) < abs($1[0].count - $1[1].count) } ?? [name]
    }

    var body: some View {
        HStack(spacing: 4) {
            if lines.isEmpty {
                Image(systemName: zone.symbol).font(.system(size: 10, weight: .semibold))
            } else {
                if zone.requiresTicket {
                    Image(systemName: "ticket.fill").font(.system(size: 8)).frame(width: 11).foregroundStyle(Theme.ticketed)
                }
                VStack(spacing: 0) {
                    ForEach(lines, id: \.self) { line in
                        Text(line).font(.custom("Inter-Medium", fixedSize: 11)).frame(height: Self.lineHeight)
                    }
                }
            }
        }
        .lineLimit(1)
        .fixedSize()
        .foregroundStyle(Theme.text)
        .padding(.horizontal, lines.isEmpty ? 3 : 6)
        .padding(.vertical, 2)
        .background(Theme.background.opacity(isSelected ? 0.85 : 0.65), in: .rect(cornerRadius: 8))
        .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(Theme.text.opacity(isSelected ? 1 : 0)))
        .contentShape(.rect)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(zone.name), \(zone.accessText)")
        .accessibilityAddTraits(isSelected ? .isSelected : [])
    }
}

private struct GateLabel: View {
    static let height: CGFloat = 20

    let gate: VenueDetails.Gate
    let showsName: Bool

    /// Fără nume rămâne doar pictograma.
    static func width(of name: String?) -> CGFloat {
        24 + (name.map { measure($0, font: "Inter-Medium", size: 10) + 4 } ?? 0)
    }

    var body: some View {
        HStack(spacing: 4) {
            Image("harta-poarta").resizable().frame(width: 12, height: 12)
            if showsName { Text(gate.name).font(.custom("Inter-Medium", fixedSize: 10)) }
        }
        .lineLimit(1)
        .fixedSize()
        .foregroundStyle(Theme.text)
        .padding(.horizontal, 6)
        .frame(height: Self.height)
        .background(Theme.surface, in: .capsule)
        .overlay(Capsule().strokeBorder(Theme.text.opacity(0.15)))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(gate.name)
    }
}

/// Unde e vizitatorul: punctul albastru, cu eticheta deasupra.
private struct PositionMarker: View {
    var body: some View {
        Circle()
            .fill(Theme.position)
            .overlay { Circle().strokeBorder(.white, lineWidth: 3) }
            .frame(width: 20, height: 20)
            .overlay(alignment: .top) {
                Text("Tu")
                    .font(.custom("Inter-SemiBold", fixedSize: 13))
                    .foregroundStyle(.white)
                    .padding(.horizontal, 9)
                    .frame(height: 22)
                    .background(Theme.position, in: .capsule)
                    .fixedSize()
                    .offset(y: -26)
            }
            // Apăsarea trece la zona de dedesubt.
            .allowsHitTesting(false)
            .accessibilityElement()
            .accessibilityLabel("Ești aici")
    }
}

/// Activarea anunțată, în culoarea textului, ca să nu se confunde cu zonele.
private struct ActivationMarker: View {
    let name: String

    var body: some View {
        Image(systemName: "megaphone.fill")
            .font(.system(size: 13, weight: .semibold))
            .foregroundStyle(Theme.background)
            .frame(width: 30, height: 30)
            .background(Theme.text, in: .circle)
            .overlay { Circle().stroke(Theme.background, lineWidth: 2) }
            .overlay(alignment: .bottom) {
                Text(name)
                    .font(.custom("Inter-SemiBold", fixedSize: 12))
                    .foregroundStyle(Theme.background)
                    .padding(.horizontal, 9)
                    .frame(height: 22)
                    .background(Theme.text, in: .capsule)
                    .fixedSize()
                    .offset(y: 25)
            }
            .allowsHitTesting(false)
            .accessibilityElement()
            .accessibilityLabel("Activare: \(name)")
    }
}

private func measure(_ text: String, font name: String, size: CGFloat) -> CGFloat {
    let font = UIFont(name: name, size: size) ?? .systemFont(ofSize: size)
    return (text as NSString).size(withAttributes: [.font: font]).width.rounded(.up)
}
