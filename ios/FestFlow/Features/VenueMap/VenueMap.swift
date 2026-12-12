import CoreLocation
import LocationCore
import SwiftUI

/// Harta din panou, desenată la fel: aceeași rotire, aceleași alei, zone, intrări și pictograme.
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
    let activity: VenueActivity
    let category: VenueDetails.Category?
    let showsPosition: Bool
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
        let center: CGPoint
        let showsName: Bool

        var id: VenueZone.ID { zone.id }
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
            context.fill(Path(ellipseIn: CGRect(center: center, side: 18)), with: .color(.white))
            context.fill(Path(ellipseIn: CGRect(center: center, side: 13)), with: .color(Theme.position))
        }
    }

    private func draw(_ zone: VenueZone, in context: inout GraphicsContext, projection: VenueProjection) {
        let path = projection.path(zone.zone.polygon)
        let load = activity.loads[zone.id]
        let color = load.map { LoadLevel($0).color } ?? Theme.forecast
        // Cu cât zona e mai plină, cu atât umplerea și haloul sunt mai intense.
        let intensity = load.map { LoadLevel.intensity($0) } ?? 0.25
        let glow = max(0, (intensity - 0.4) / 0.6) * 0.5
        let isSelected = zone.id == selectedZoneID
        context.drawLayer { halo in
            halo.addFilter(.blur(radius: 6))
            halo.stroke(path, with: .color(color.opacity(glow)), lineWidth: 9)
        }
        context.fill(path, with: .color(color.opacity(0.04 + 0.3 * intensity)))
        let edge = isSelected ? Theme.text : color.opacity(0.35 + 0.55 * intensity)
        context.stroke(path, with: .color(edge), lineWidth: isSelected ? 2 : 1)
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

    /// Numele apare unde are loc, întâi la zonele mari; la celelalte rămâne procentul, până mărești harta.
    private func placedLabels(_ projection: VenueProjection, obstacles: [CGRect]) -> [PlacedLabel] {
        let zones = layout.zones
            .map { (zone: $0, bounds: projection.path($0.zone.polygon).boundingRect) }
            .sorted { $0.bounds.width * $0.bounds.height > $1.bounds.width * $1.bounds.height }
        var taken = obstacles + zones.map { CGRect(center: $0.bounds.center, size: CGSize(width: 34, height: 18)) }
        return zones.indices.map { index in
            let (zone, bounds) = zones[index]
            let full = CGRect(center: bounds.center, size: CGSize(width: ZoneLabel.width(of: zone.name), height: 34))
            let own = obstacles.count + index
            let isFree = taken.indices.allSatisfy { $0 == own || !taken[$0].intersects(full) }
            let showsName = isFree || zone.id == selectedZoneID
            if showsName { taken[own] = full }
            return PlacedLabel(zone: zone, center: bounds.center, showsName: showsName)
        }
    }

    private func labels(_ projection: VenueProjection, in size: CGSize) -> some View {
        let frame = CGRect(origin: .zero, size: size)
        let gates = details.gates.filter { frame.contains(projection.point($0.point)) }
        let obstacles = gates.map { gateFrame($0, projection: projection, in: size) }
        return ZStack(alignment: .topLeading) {
            ForEach(placedLabels(projection, obstacles: obstacles)) { label in
                Button { select(label.zone.id) } label: {
                    ZoneLabel(
                        zone: label.zone, load: activity.loads[label.zone.id], showsName: label.showsName,
                        isSelected: label.zone.id == selectedZoneID
                    )
                }
                .buttonStyle(.plain)
                .position(label.center)
            }
            ForEach(gates) { gate in
                GateLabel(gate: gate, entries: activity.entries[gate.id])
                    .position(gateFrame(gate, projection: projection, in: size).center)
                    .allowsHitTesting(false)
            }
        }
    }

    /// Eticheta stă deasupra porții, dar nu iese din cadru.
    private func gateFrame(_ gate: VenueDetails.Gate, projection: VenueProjection, in size: CGSize) -> CGRect {
        let point = projection.point(gate.point)
        let width = GateLabel.width(entries: activity.entries[gate.id])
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

/// Cât de plină e o zonă, cu aceleași praguri și pictograme ca în panou.
enum LoadLevel {
    case low, high, full

    private static let almostFull = 0.8

    init(_ load: Double) { self = load >= 1 ? .full : load >= Self.almostFull ? .high : .low }

    /// 0 când zona e goală, 1 când mai are puțin până la auriu.
    static func intensity(_ load: Double) -> Double { min(1, max(0, load / almostFull)) }

    var color: Color {
        switch self {
        case .low: Theme.loadLow
        case .high: Theme.loadHigh
        case .full: Theme.loadFull
        }
    }

    var symbol: String {
        switch self {
        case .low: "harta-lejer"
        case .high: "harta-aproape-plin"
        case .full: "harta-plin"
        }
    }
}

extension Double {
    /// Ca în panou: procentul lipit de cifră.
    var percentText: String { "\(Int((self * 100).rounded()))%" }
}

/// Textul nu crește cu setarea de text mare, ca să nu iasă din zonă; VoiceOver citește tot.
private struct ZoneLabel: View {
    let zone: VenueZone
    let load: Double?
    let showsName: Bool
    let isSelected: Bool

    static func width(of name: String) -> CGFloat { measure(name, font: "Inter-Medium", size: 11) + 12 }

    var body: some View {
        VStack(spacing: 1) {
            if showsName { Text(zone.name).font(.custom("Inter-Medium", fixedSize: 11)) }
            if let load {
                HStack(spacing: 3) {
                    if showsName {
                        Image(LoadLevel(load).symbol)
                            .resizable()
                            .frame(width: 10, height: 10)
                            .foregroundStyle(LoadLevel(load).color)
                    }
                    Text(load.percentText).font(.custom("JetBrainsMono-Medium", fixedSize: 10))
                }
            } else if !showsName {
                Image(systemName: zone.symbol).font(.system(size: 10, weight: .semibold))
            }
        }
        .lineLimit(1)
        .fixedSize()
        .foregroundStyle(Theme.text)
        .padding(.horizontal, showsName ? 6 : 4)
        .padding(.vertical, 2)
        .background(Theme.background.opacity(isSelected ? 0.85 : 0.65), in: .rect(cornerRadius: 8))
        .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(Theme.text.opacity(isSelected ? 1 : 0)))
        .contentShape(.rect)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(spoken)
        .accessibilityAddTraits(isSelected ? .isSelected : [])
    }

    private var spoken: String {
        let filled = load.map { ", \($0.percentText) plină" } ?? ""
        return "\(zone.name), \(zone.accessText)\(filled)"
    }
}

private struct GateLabel: View {
    static let height: CGFloat = 20

    let gate: VenueDetails.Gate
    /// Nil când nu știm câți au intrat.
    let entries: Int?

    static func width(entries: Int?) -> CGFloat {
        24 + (entries.map { measure($0.formatted(), font: "JetBrainsMono-Medium", size: 10) + 4 } ?? 0)
    }

    var body: some View {
        HStack(spacing: 4) {
            Image("harta-poarta").resizable().frame(width: 12, height: 12)
            if let entries { Text(entries.formatted()).font(.custom("JetBrainsMono-Medium", fixedSize: 10)) }
        }
        .lineLimit(1)
        .fixedSize()
        .foregroundStyle(Theme.text)
        .padding(.horizontal, 6)
        .frame(height: Self.height)
        .background(Theme.surface, in: .capsule)
        .overlay(Capsule().strokeBorder(Theme.text.opacity(0.15)))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(gate.name + (entries.map { ", \($0) intrări în ultimele 30 de minute" } ?? ""))
    }
}

private func measure(_ text: String, font name: String, size: CGFloat) -> CGFloat {
    let font = UIFont(name: name, size: size) ?? .systemFont(ofSize: size)
    return (text as NSString).size(withAttributes: [.font: font]).width.rounded(.up)
}
