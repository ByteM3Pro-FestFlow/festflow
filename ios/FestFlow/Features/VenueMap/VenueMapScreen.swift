import LocationCore
import MapKit
import SwiftUI

struct VenueMapScreen: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        NavigationStack {
            Group {
                switch model.venue {
                case .failed(let message): LoadFailureView(message: message) { await model.loadVenue() }
                // Aceeași ramură cât se încarcă și după, ca explicația localizării deschisă între timp să rămână deschisă.
                case .loading, .loaded: VenueContent(venue: model.venue.value)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .screenTitle("Harta", isSampleData: model.isSampleData)
        }
        .task { await model.loadVenue() }
    }
}

private struct VenueContent: View {
    /// Nil cât se încarcă: în locul hărții stă o suprafață care pulsează, iar legenda și localizarea merg deja.
    let venue: AppModel.VenueData?
    @Environment(AppModel.self) private var model
    @Environment(LocationEngine.self) private var engine: LocationEngine?
    @Environment(LocationPermission.self) private var permission
    @Environment(ActivationNotifier.self) private var notifier: ActivationNotifier?
    @Environment(\.scenePhase) private var scenePhase
    @State private var selectedZoneID: VenueZone.ID?
    @State private var isExplainingLocation = false
    @State private var coloring = MapColoring.access
    @State private var isChoosingInterests = false

    /// Aglomerația de arătat: doar cât e aleasă și serverul a răspuns măcar o dată.
    private var crowding: Crowding? { coloring == .crowding ? model.crowding : nil }

    var body: some View {
        VStack(spacing: 0) {
            if model.showsCrowding {
                Picker("Ce arată culorile", selection: $coloring) {
                    ForEach(MapColoring.allCases, id: \.self) { Text($0.title).tag($0) }
                }
                .pickerStyle(.segmented)
                .screenGutter()
                .padding(.vertical, Theme.Space.s)
            }
            Separator()
            if let venue {
                VenueMap(
                    layout: venue.layout, selectedZoneID: $selectedZoneID, showsPosition: permission.access.showsPosition,
                    activation: notifier?.marked, crowding: crowding
                )
            } else {
                Theme.surface
                    .loadingPlaceholder()
                    .accessibilityElement()
                    .accessibilityLabel("Se încarcă harta")
            }
            Separator()
            panel
        }
        .sheet(isPresented: $isExplainingLocation) { LocationPermissionView() }
        .sheet(isPresented: $isChoosingInterests) { ActivationInterestsView() }
        // Cât fila e pe ecran și aplicația în față; la întoarcere pornește din nou, cu o citire imediată.
        .task(id: scenePhase) {
            guard model.showsCrowding, scenePhase == .active else { return }
            while !Task.isCancelled {
                await model.refreshCrowding()
                try? await Task.sleep(for: MapColoring.refreshInterval)
            }
        }
        #if DEBUG
        .onAppear {
            // `-FFColoring crowding`: harta pornește pe aglomerație, pentru capturi în Simulator.
            if model.showsCrowding, UserDefaults.standard.string(forKey: "FFColoring") == "crowding" { coloring = .crowding }
        }
        #endif
        #if DEBUG
        // `-FFZone <id>`: zona aleasă la pornire, pentru capturi în Simulator.
        .onChange(of: venue == nil, initial: true) { _, isLoading in
            if !isLoading, let id = UserDefaults.standard.string(forKey: "FFZone") { selectedZoneID = id }
        }
        #endif
        #if DEBUG
        .onAppear {
            // `-FFLocation YES`: explicația localizării se deschide la pornire, pentru capturi în Simulator.
            guard UserDefaults.standard.bool(forKey: "FFLocation"), !Self.debugHasExplained else { return }
            Self.debugHasExplained = true
            isExplainingLocation = true
        }
        #endif
    }

    #if DEBUG
    private static var debugHasExplained = false
    #endif

    /// Sub hartă: legenda sau ce e ales acum, apoi rândurile de localizare și de activări. Nimic nu stă peste hartă.
    private var panel: some View {
        VStack(alignment: .leading, spacing: 0) {
            Group {
                if let zone = selectedZoneID.flatMap({ venue?.zone($0) }) {
                    selected(zone)
                } else if let notifier, let nudge = notifier.nudge {
                    InterestNudgeRow(nudge: nudge) { notifier.dismiss() }
                } else if let notifier, let found = notifier.announcement {
                    ActivationRow(found: found) { notifier.dismiss() }
                } else if coloring == .crowding {
                    CrowdingLegend(crowding: model.crowding)
                } else {
                    MapLegend()
                }
            }
            .padding(.bottom, Theme.Space.m)
            Separator().padding(.bottom, Theme.Space.xs)
            LocationStatusRow { isExplainingLocation = true }
            InterestsEntryRow { isChoosingInterests = true }
            if let notifier, notifier.authorization == .notAsked {
                NotificationPermissionRow { await notifier.requestAuthorization() }
            }
            if FeatureFlags.trackingCheckpoint, let checkpoint = engine?.checkpoint {
                CheckpointView(checkpoint: checkpoint).padding(.top, Theme.Space.s)
            }
        }
        .screenGutter()
        .padding(.top, Theme.Space.m)
        .padding(.bottom, Theme.Space.s)
        .background(Theme.background)
    }

    private func selected(_ zone: VenueZone) -> some View {
        // Fără statistici încărcate nu știm dacă a fost aici, deci spunem doar accesul.
        let visit = model.statistics.value.map { statistics in
            statistics.timePerZone().first { $0.zoneID == zone.id }
                .map { "Ai stat aici \($0.duration.durationText)." } ?? "Încă n-ai fost aici."
        }
        // Treapta față de cea mai aglomerată zonă de acum, aceeași ca pe hartă.
        let level = crowding.map { $0.relativeLevels[zone.id] }
        return MapCard(title: zone.name, closeLabel: "Închide zona") { selectedZoneID = nil } content: {
            if let crowding, let level {
                HStack(alignment: .firstTextBaseline, spacing: Theme.Space.s) {
                    Image(systemName: level.symbol).foregroundStyle(level.color).accessibilityHidden(true)
                    Text(Self.crowdText(crowding.zones[zone.id], level: level))
                }
                .font(Theme.TextRole.body.font.weight(.semibold))
            }
            // Pastila și textul stau pe un rând cât încap; la text mare, textul coboară sub pastilă.
            ViewThatFits(in: .horizontal) {
                HStack(spacing: Theme.Space.s) { access(of: zone, visit: visit) }
                VStack(alignment: .leading, spacing: Theme.Space.xs) { access(of: zone, visit: visit) }
            }
        }
    }

    @ViewBuilder private func access(of zone: VenueZone, visit: String?) -> some View {
        if zone.requiresTicket {
            Chip(text: "Cu bilet", symbol: Symbol.ticket, kind: .ticket)
        } else {
            Chip(text: "Acces liber", symbol: zone.symbol, kind: .promenade)
        }
        if let visit {
            Text(visit).textRole(.body).foregroundStyle(Theme.secondaryText).fixedSize(horizontal: false, vertical: true)
        }
    }
}

/// Cardul care ia locul legendei: zona aleasă sau o activare. Titlu, butonul de închidere și ce e de spus dedesubt.
struct MapCard<Content: View>: View {
    let title: String
    let closeLabel: String
    let close: () -> Void
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            HStack(alignment: .center, spacing: Theme.Space.s) {
                Text(title)
                    .textRole(.title)
                    .lineLimit(2)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .accessibilityAddTraits(.isHeader)
                RoundIconButton(symbol: Symbol.close, label: closeLabel, action: close)
            }
            // Butonul are 44 pt la atingere și 30 la vedere: cercul lui se aliniază cu marginea cardului.
            .padding(.top, -Theme.Space.xs)
            .padding(.trailing, -Theme.Space.s)
            content
        }
        .card()
    }
}

extension VenueContent {
    /// „Moderat · cam 1.200 de oameni, 30 % din capacitate”. Oamenii apar doar când serverul îi arată;
    /// sub 10 telefoane rămâne doar „Liber, aproape nimeni”.
    static func crowdText(_ state: Crowding.ZoneState?, level: RelativeCrowdLevel?) -> String {
        guard let state, let people = state.people else { return level.name }
        let count = "cam \(people.formatted(.number.locale(.romanian))) \(people % 100 >= 20 || people >= 100 && people % 100 == 0 ? "de " : "")oameni"
        guard let load = state.load else { return "Fără capacitate cunoscută · \(count)" }
        return "\(level.name) · \(count), \(Int((load * 100).rounded())) % din capacitate"
    }
}

/// Ce spun culorile zonelor de pe hartă.
enum MapColoring: CaseIterable {
    case access, crowding

    /// Cât de des se recitește aglomerația cât harta e pe ecran.
    static let refreshInterval = Duration.seconds(15)

    var title: String {
        switch self {
        case .access: "Zone"
        case .crowding: "Aglomerație"
        }
    }
}

// MARK: - Harta

private struct VenueMap: View {
    let layout: VenueLayout
    @Binding var selectedZoneID: VenueZone.ID?
    let showsPosition: Bool
    /// Activarea anunțată, marcată pe hartă cât rândul ei e deschis.
    let activation: Activation?
    /// Nil cât harta e colorată după acces.
    let crowding: Crowding?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var camera: MapCameraPosition

    init(
        layout: VenueLayout, selectedZoneID: Binding<VenueZone.ID?>, showsPosition: Bool, activation: Activation?,
        crowding: Crowding?
    ) {
        self.layout = layout
        self.activation = activation
        self.crowding = crowding
        self.showsPosition = showsPosition
        _selectedZoneID = selectedZoneID
        _camera = State(initialValue: Self.overview(of: layout))
    }

    var body: some View {
        // O singură comparație între zone la fiecare desenare.
        let levels = crowding?.relativeLevels
        GeometryReader { proxy in
            map(levels: levels, placements: Self.placements(of: layout, in: proxy.size, levels: levels))
        }
    }

    private func map(
        levels: [VenueZone.ID: RelativeCrowdLevel]?, placements: [VenueZone.ID: ZoneMarker.Placement]
    ) -> some View {
        Map(position: $camera) {
            // Promenada: tot ce e în perimetru și nu e zonă.
            if let perimeter = layout.perimeter {
                MapPolygon(coordinates: perimeter.vertices.map(CLLocationCoordinate2D.init))
                    .foregroundStyle(Theme.text.opacity(0.04))
                    .stroke(Theme.outline, style: StrokeStyle(lineWidth: 1, dash: [3, 4]))
            }
            ForEach(layout.zones) { zone in
                let level = levels.map { $0[zone.id] }
                let color = level?.color ?? zone.color
                // Aglomerația se citește din umplere, deci e mai plină decât culoarea accesului; o zonă
                // aproape goală sau fără date rămâne ștearsă.
                let isSelected = zone.id == selectedZoneID
                let fill = isSelected ? 0.5 : level == nil ? (zone.requiresTicket ? 0.24 : 0.13)
                    : level == .some(nil) ? 0.18 : level == .some(.nearlyEmpty) ? 0.3 : 0.5
                // Accesul se citește și fără culoare: contur plin la zonele cu bilet, întrerupt la promenadă.
                MapPolygon(coordinates: zone.zone.polygon.vertices.map(CLLocationCoordinate2D.init))
                    .foregroundStyle(color.opacity(fill))
                    .stroke(color, style: StrokeStyle(
                        lineWidth: isSelected ? 3 : zone.requiresTicket ? 1.5 : 1.2, lineJoin: .round,
                        dash: zone.requiresTicket ? [] : [4, 3]))
                if let label = zone.zone.polygon.labelPoint {
                    Annotation(zone.name, coordinate: CLLocationCoordinate2D(label), anchor: .center) {
                        Button { selectedZoneID = selectedZoneID == zone.id ? nil : zone.id } label: {
                            ZoneMarker(
                                zone: zone, placement: placements[zone.id] ?? .init(), level: level, isSelected: isSelected)
                        }
                        .buttonStyle(PressableStyle())
                        .accessibilityLabel("\(zone.name), \(zone.accessText)\(level.map { ", \($0.name.lowercased())" } ?? "")")
                        .accessibilityAddTraits(zone.id == selectedZoneID ? .isSelected : [])
                    }
                    .annotationTitles(.hidden)
                }
            }
            if let activation {
                Annotation(activation.name, coordinate: CLLocationCoordinate2D(activation.location), anchor: .center) {
                    ActivationMarker(name: activation.name)
                }
                .annotationTitles(.hidden)
            }
            if showsPosition { UserAnnotation { PositionMarker() } }
        }
        .tint(Theme.position)
        .mapStyle(.standard(emphasis: .muted, pointsOfInterest: .excludingAll))
        .mapControls {
            MapCompass()
            if showsPosition { MapUserLocationButton() }
        }
        .onChange(of: selectedZoneID) { _, id in
            // Mutarea camerei e o apropiere, deci cu „Reducere mișcare” harta sare direct la zonă, fără zoom animat.
            withAnimation(reduceMotion ? nil : Theme.Motion.standard) {
                camera = if let zone = layout.zones.first(where: { $0.id == id }) {
                    Self.region(around: zone.zone.polygon.vertices, margin: 3)
                } else {
                    Self.overview(of: layout)
                }
            }
        }
        .onChange(of: activation, initial: true) { _, activation in
            guard selectedZoneID == nil else { return }
            withAnimation(reduceMotion ? nil : Theme.Motion.standard) {
                camera = activation.map(Self.surroundings) ?? Self.overview(of: layout)
            }
        }
    }

    /// Activarea și cei 60 m din jurul ei, în care se află și vizitatorul.
    private static func surroundings(of activation: Activation) -> MapCameraPosition {
        region(
            around: [(-1.0, -1.0), (1, 1)].map { activation.location.offset(east: $0.0 * 90, north: $0.1 * 90) },
            margin: 1)
    }

    /// Unde stă eticheta fiecărei zone pe harta întreagă, ca două etichete să nu se acopere: pe centrul zonei, apoi
    /// mutată într-o parte, în sus sau în jos; dacă nicăieri nu are loc, rămâne doar pictograma, iar numele apare
    /// la apăsare. Zonele cu bilet își aleg locul primele.
    private static func placements(
        of layout: VenueLayout, in size: CGSize, levels: [VenueZone.ID: RelativeCrowdLevel]?
    ) -> [VenueZone.ID: ZoneMarker.Placement] {
        let frame = mapRect(around: overviewVertices(of: layout), margin: overviewMargin)
        guard let frame, frame.width > 0, frame.height > 0, size.width > 0, size.height > 0 else { return [:] }
        let scale = min(size.width / frame.width, size.height / frame.height)
        let gap = Theme.Space.xs / 2
        var taken: [CGRect] = []
        var placements: [VenueZone.ID: ZoneMarker.Placement] = [:]
        // Întâi zonele cu bilet, apoi cele mai întinse: dacă una rămâne fără nume, să fie una mică.
        let byImportance = layout.zones.sorted {
            $0.requiresTicket != $1.requiresTicket ? $0.requiresTicket : extent(of: $0) > extent(of: $1)
        }
        for zone in byImportance {
            guard let label = zone.zone.polygon.labelPoint else { continue }
            let point = MKMapPoint(CLLocationCoordinate2D(label))
            let centre = CGPoint(
                x: size.width / 2 + (point.x - frame.midX) * scale, y: size.height / 2 + (point.y - frame.midY) * scale)
            let chip = ZoneMarker.size(of: zone.name, level: levels.map { $0[zone.id] })
            func rect(_ offset: CGSize, _ size: CGSize) -> CGRect {
                CGRect(
                    x: centre.x + offset.width - size.width / 2, y: centre.y + offset.height - size.height / 2,
                    width: size.width, height: size.height
                ).insetBy(dx: -gap, dy: -gap)
            }
            // Mutată într-o parte, eticheta începe sau se termină pe centrul zonei.
            let aside = (chip.width - ZoneMarker.iconOnly.width) / 2
            let offsets = [
                CGSize.zero, CGSize(width: aside, height: 0), CGSize(width: -aside, height: 0),
                CGSize(width: 0, height: -chip.height), CGSize(width: 0, height: chip.height),
                CGSize(width: aside, height: -chip.height), CGSize(width: -aside, height: -chip.height),
                CGSize(width: aside, height: chip.height), CGSize(width: -aside, height: chip.height),
            ]
            let free = offsets.first { offset in
                let rect = rect(offset, chip)
                return rect.minX >= 0 && rect.maxX <= size.width && !taken.contains { $0.intersects(rect) }
            }
            placements[zone.id] = .init(offset: free ?? .zero, showsName: free != nil)
            taken.append(rect(free ?? .zero, free == nil ? ZoneMarker.iconOnly : chip))
        }
        return placements
    }

    /// Aria zonei pe hartă, doar pentru comparația dintre zone.
    private static func extent(of zone: VenueZone) -> Double {
        let points = zone.zone.polygon.vertices.map { MKMapPoint(CLLocationCoordinate2D($0)) }
        return abs(zip(points, points.dropFirst() + points.prefix(1)).reduce(0) { $0 + $1.0.x * $1.1.y - $1.1.x * $1.0.y }) / 2
    }

    private static let overviewMargin = 1.06

    private static func overviewVertices(of layout: VenueLayout) -> [GeoPoint] {
        layout.perimeter?.vertices ?? layout.zones.flatMap(\.zone.polygon.vertices)
    }

    private static func overview(of layout: VenueLayout) -> MapCameraPosition {
        region(around: overviewVertices(of: layout), margin: overviewMargin)
    }

    private static func region(around vertices: [GeoPoint], margin: Double) -> MapCameraPosition {
        mapRect(around: vertices, margin: margin).map { .rect($0) } ?? .automatic
    }

    private static func mapRect(around vertices: [GeoPoint], margin: Double) -> MKMapRect? {
        let points = vertices.map { MKMapPoint(CLLocationCoordinate2D($0)) }
        guard let first = points.first else { return nil }
        let rect = points.reduce(MKMapRect(origin: first, size: .init())) {
            $0.union(MKMapRect(origin: $1, size: .init()))
        }
        return rect.insetBy(dx: -rect.width * (margin - 1) / 2, dy: -rect.height * (margin - 1) / 2)
    }
}

/// Eticheta zonei, pe harta însăși: pictograma și numele pe un fundal care lasă harta să se vadă. Zonele cu bilet
/// au pictograma biletului, celelalte pe a locului; cât harta arată aglomerația, pictograma și al doilea rând spun
/// treapta. Textul nu crește cu setarea de text mare, ca să nu acopere harta; VoiceOver citește numele și accesul.
private struct ZoneMarker: View {
    /// Cât e mutată eticheta față de centrul zonei și dacă are loc și numele.
    struct Placement {
        var offset = CGSize.zero
        var showsName = true
    }

    /// Lățimea etichetei fără nume: pictograma și marginile ei.
    static var iconOnly: CGSize {
        CGSize(width: symbolWidth + 2 * Theme.Space.s, height: lineHeight + 2 * Theme.Space.xs)
    }

    private static var symbolWidth: CGFloat { 14 }
    private static var font: UIFont {
        .systemFont(ofSize: CGFloat(DesignTokens.textLabel.size), weight: .semibold)
    }
    private static var lineHeight: CGFloat { font.lineHeight }

    /// Mărimea etichetei cu nume, pentru așezarea pe hartă. Textul are mărime fixă, deci se poate măsura dinainte.
    static func size(of name: String, level: RelativeCrowdLevel??) -> CGSize {
        let width = ([name] + (level.map { [$0.shortName] } ?? []))
            .map { ($0 as NSString).size(withAttributes: [.font: font]).width }.max() ?? 0
        return CGSize(
            width: iconOnly.width + Theme.Space.xs + width.rounded(.up),
            height: iconOnly.height + (level == nil ? 0 : lineHeight))
    }

    let zone: VenueZone
    let placement: Placement
    /// Treapta de aglomerație, cât harta o arată: nil în afara ei, `.some(nil)` pentru o zonă fără date.
    var level: RelativeCrowdLevel?? = nil
    var isSelected = false

    var body: some View {
        // Unde eticheta ar sta peste a altei zone rămâne doar pictograma; numele apare la apăsare.
        let showsName = placement.showsName || isSelected
        HStack(alignment: .firstTextBaseline, spacing: Theme.Space.xs) {
            Image(systemName: level?.symbol ?? (zone.requiresTicket ? Symbol.ticket : zone.symbol))
                .imageScale(.small)
                .foregroundStyle(isSelected ? onTint : tint)
            if showsName {
                VStack(alignment: .leading, spacing: 0) {
                    Text(zone.name).fontWeight(.semibold)
                    // Treapta în cuvinte, sub nume: culoarea singură nu ajunge.
                    if let level {
                        Text(level.shortName).foregroundStyle(isSelected ? onTint : Theme.secondaryText)
                    }
                }
                .lineLimit(1)
            }
        }
        .font(Theme.TextRole.label.font)
        .foregroundStyle(isSelected ? onTint : Theme.text)
        .padding(.horizontal, Theme.Space.s)
        .padding(.vertical, Theme.Space.xs)
        .background(isSelected ? tint : Theme.background.opacity(0.7), in: .rect(cornerRadius: Theme.Radius.small))
        .fixedSize()
        .dynamicTypeSize(.large)
        .frame(minWidth: Theme.hitTarget, minHeight: Theme.hitTarget)
        .contentShape(.rect)
        .offset(placement.showsName ? placement.offset : .zero)
    }

    private var tint: Color { level?.color ?? zone.color }
    private var onTint: Color { level == nil && zone.requiresTicket ? Theme.onBrand : Theme.onAccent }
}

/// Unde e vizitatorul: punctul albastru din Hărți, cu eticheta „Tu” deasupra, ca să se vadă și lângă eticheta unei zone.
private struct PositionMarker: View {
    private static let size: CGFloat = 18

    var body: some View {
        Circle()
            .fill(Theme.position)
            .strokeBorder(Theme.onAccent, lineWidth: 3)
            .frame(width: Self.size, height: Self.size)
            .padding(Theme.Space.s)
            .background(Theme.position.opacity(0.22), in: .circle)
            .overlay(alignment: .top) {
                Text("Tu")
                    .font(Theme.TextRole.label.font.weight(.bold))
                    .foregroundStyle(Theme.onAccent)
                    .padding(.horizontal, Theme.Space.s)
                    .padding(.vertical, Theme.Space.xs / 2)
                    .background(Theme.position, in: .capsule)
                    .fixedSize()
                    .dynamicTypeSize(.large)
                    .alignmentGuide(.top) { $0[.bottom] + Theme.Space.xs }
            }
            // Apăsarea trece la zona de dedesubt.
            .allowsHitTesting(false)
            .accessibilityElement()
            .accessibilityLabel("Ești aici")
    }
}

/// Activarea anunțată: în culoarea textului, ca să nu se confunde cu zonele și nici cu poziția vizitatorului.
private struct ActivationMarker: View {
    let name: String

    private static let size: CGFloat = 30

    var body: some View {
        Image(systemName: Symbol.activation)
            .font(Theme.TextRole.label.font.weight(.bold))
            .foregroundStyle(Theme.background)
            .frame(width: Self.size, height: Self.size)
            .background(Theme.text, in: .circle)
            .overlay { Circle().strokeBorder(Theme.background, lineWidth: 2) }
            .overlay(alignment: .bottom) {
                Text(name)
                    .font(Theme.TextRole.label.font.weight(.semibold))
                    .foregroundStyle(Theme.background)
                    .padding(.horizontal, Theme.Space.s)
                    .padding(.vertical, Theme.Space.xs)
                    .background(Theme.text, in: .rect(cornerRadius: Theme.Radius.small))
                    .fixedSize()
                    .alignmentGuide(.bottom) { $0[.top] - Theme.Space.xs }
            }
            .dynamicTypeSize(.large)
            .allowsHitTesting(false)
            .accessibilityElement()
            .accessibilityLabel("Activare: \(name)")
    }
}

extension CLLocationCoordinate2D {
    init(_ point: GeoPoint) {
        self.init(latitude: point.latitude, longitude: point.longitude)
    }
}

extension VenueZone {
    var color: Color { requiresTicket ? Theme.ticketed : Theme.open }
    var accessText: String { requiresTicket ? "cu bilet" : "acces liber" }

    /// Pictograma locului. Zonele cu bilet poartă pe hartă pictograma biletului, deci aceasta apare la celelalte.
    var symbol: String {
        switch kind {
        case .stage: Symbol.stage
        case .bar: Symbol.bar
        case .stand: Symbol.stand
        case .attraction: Symbol.attraction
        case .promenade: Symbol.promenade
        }
    }
}

/// Legenda accesului: aceleași două contururi ca pe hartă, plin pentru „Cu bilet” și întrerupt pentru promenadă.
private struct MapLegend: View {
    private static let swatch = CGSize(width: 22, height: 16)

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: Theme.Space.xl) { entries }
            VStack(alignment: .leading, spacing: Theme.Space.s) { entries }
        }
        .textRole(.body)
        .foregroundStyle(Theme.text)
        .accessibilityElement(children: .combine)
    }

    @ViewBuilder private var entries: some View {
        entry("Cu bilet", requiresTicket: true)
        entry("Promenadă, acces liber", requiresTicket: false)
    }

    private func entry(_ text: String, requiresTicket: Bool) -> some View {
        let color = requiresTicket ? Theme.ticketed : Theme.open
        return HStack(spacing: Theme.Space.s) {
            Rectangle()
                .fill(color.opacity(requiresTicket ? 0.24 : 0.13))
                .strokeBorder(color, style: StrokeStyle(lineWidth: 1.5, dash: requiresTicket ? [] : [4, 3]))
                .frame(width: Self.swatch.width, height: Self.swatch.height)
            if requiresTicket {
                Image(systemName: Symbol.ticket).imageScale(.small).foregroundStyle(color)
            }
            Text(text).lineLimit(1)
        }
    }
}

// MARK: - Activările din apropiere

/// Activarea anunțată, sub hartă. Apare și fără permisiunea de notificări.
private struct ActivationRow: View {
    let found: NearbyActivations.Announcement
    let close: () -> Void

    var body: some View {
        MapCard(title: found.activation.name, closeLabel: "Închide activarea", close: close) {
            Text("Activare a unui partener, la \(ActivationNotifier.distanceText(found.distance)) de tine.")
                .textRole(.body)
                .foregroundStyle(Theme.secondaryText)
        }
    }
}

/// Acordul pentru notificări, separat de localizare. Apare doar cât nu a fost cerut niciodată.
private struct NotificationPermissionRow: View {
    let request: () async -> Void

    var body: some View {
        ListRow(
            title: "Activări lângă tine",
            subtitle: "Te anunțăm când ești lângă o activare a unui partener. Nu pleacă nimic de pe telefon.",
            titleRole: .heading, symbol: Symbol.notifications
        ) {
            Button("Permite") { Task { await request() } }.buttonStyle(.link)
        }
    }
}

// MARK: - Punctele de control

/// Arată, pas cu pas, drumul unei poziții până în panou: unde e telefonul, dacă zona e confirmată și dacă
/// serverul a aflat. Panoul live arată aceleași trei puncte.
private struct CheckpointView: View {
    let checkpoint: LocationEngine.Checkpoint

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { context in
            let age = checkpoint.deliveredAt.map { max(0, Int(context.date.timeIntervalSince($0))) }
            let isFresh = age.map { $0 <= 90 } ?? false
            HStack(alignment: .top, spacing: Theme.Space.s) {
                step("Aici", checkpoint.place, isDone: true)
                step("Confirmat", checkpoint.isConfirmed ? "numărat" : "se verifică", isDone: checkpoint.isConfirmed)
                step(
                    "Server", checkpoint.waiting > 0 ? "\(checkpoint.waiting) așteaptă" : age.map { "acum \($0) s" } ?? "încă nimic",
                    isDone: isFresh && checkpoint.waiting == 0
                )
            }
        }
    }

    private func step(_ title: String, _ detail: String, isDone: Bool) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Label(title, systemImage: isDone ? Symbol.done : Symbol.pending)
                .font(Theme.TextRole.label.font.weight(.semibold))
                .foregroundStyle(isDone ? Theme.open : Theme.secondaryText)
            Text(detail)
                .font(Theme.TextRole.label.font.monospacedDigit())
                .foregroundStyle(Theme.text)
                .lineLimit(2)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
        .accessibilityValue(isDone ? "gata" : "în lucru")
    }
}

// MARK: - Localizarea

private struct LocationStatusRow: View {
    let action: () -> Void
    @Environment(LocationPermission.self) private var permission
    @Environment(LocationEngine.self) private var engine: LocationEngine?

    var body: some View {
        ListRow(
            title: title, subtitle: detail, titleRole: .heading,
            symbol: permission.access.showsPosition ? Symbol.location : Symbol.locationOff,
            symbolTint: permission.access.showsPosition ? Theme.position : Theme.text,
            showsDisclosure: true, action: action)
    }

    private var title: String {
        if permission.access.showsPosition, let engine, engine.isInside {
            return engine.zoneName.map { "Ești în \($0)" } ?? "Ești pe promenadă"
        }
        return switch permission.access {
        case .notAsked: "Vezi unde ești pe hartă"
        case .whileUsing: "Localizare: când folosești aplicația"
        case .always: "Localizare: întotdeauna"
        case .refused, .restricted: "Localizarea e oprită"
        }
    }

    private var detail: String {
        if permission.access.showsPosition, permission.isApproximate { return "Aproximativă, zonele nu se pot distinge" }
        return switch permission.access {
        case .notAsked: "Pornește localizarea, în doi pași"
        case .whileUsing: "Poți trece la „Întotdeauna”"
        case .always: "O poți opri oricând"
        case .refused, .restricted: "Harta, biletul și programul merg la fel"
        }
    }
}
