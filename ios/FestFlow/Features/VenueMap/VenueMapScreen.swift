import LocationCore
import MapKit
import SwiftUI

struct VenueMapScreen: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        Group {
            switch model.venue {
            case .failed(let message): LoadFailureView(message: message) { await model.loadVenue() }
            // Aceeași ramură cât se încarcă și după, ca explicația localizării deschisă între timp să rămână deschisă.
            case .loading, .loaded: VenueContent(venue: model.venue.value)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Theme.background)
        .foregroundStyle(Theme.text)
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
    @State private var selectedZoneID: VenueZone.ID?
    @State private var isExplainingLocation = false

    var body: some View {
        VStack(spacing: 0) {
            ScreenHeader(title: "Harta", isSampleData: model.isSampleData)
                .padding(.horizontal, Theme.gutter)
                .padding(.top, Theme.Space.m)
                .padding(.bottom, Theme.Space.s)
            if let venue {
                VenueMap(
                    layout: venue.layout, selectedZoneID: $selectedZoneID, showsPosition: permission.access.showsPosition,
                    activation: notifier?.announcement?.activation
                )
            } else {
                Theme.line
                    .loadingPlaceholder()
                    .accessibilityElement()
                    .accessibilityLabel("Se încarcă harta")
            }
            panel
        }
        .sheet(isPresented: $isExplainingLocation) { LocationPermissionView() }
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

    private var panel: some View {
        VStack(alignment: .leading, spacing: 14) {
            if let zone = selectedZoneID.flatMap({ venue?.zone($0) }) {
                selected(zone)
            } else if let notifier, let found = notifier.announcement {
                ActivationRow(found: found) { notifier.dismiss() }
            } else {
                MapLegend()
            }
            Rectangle().fill(Theme.line).frame(height: 1)
            LocationStatusRow { isExplainingLocation = true }
            if let notifier, notifier.authorization == .notAsked {
                NotificationPermissionRow { await notifier.requestAuthorization() }
            }
            if FeatureFlags.trackingCheckpoint, let checkpoint = engine?.checkpoint {
                CheckpointView(checkpoint: checkpoint)
            }
        }
        .padding(.horizontal, Theme.gutter)
        .padding(.vertical, 14)
        .background(Theme.background)
    }

    private func selected(_ zone: VenueZone) -> some View {
        // Fără statistici încărcate nu știm dacă a fost aici, deci spunem doar accesul.
        let visit = model.statistics.value.map { statistics in
            statistics.timePerZone().first { $0.zoneID == zone.id }
                .map { " Ai stat aici \($0.duration.durationText)." } ?? " Încă n-ai fost aici."
        }
        return HStack(alignment: .top, spacing: Theme.Space.m) {
            VStack(alignment: .leading, spacing: 2) {
                Text(zone.name)
                    .poster(44)
                    .foregroundStyle(zone.color)
                    .lineLimit(2)
                    .minimumScaleFactor(0.6)
                Text("\(zone.requiresTicket ? "Cu bilet" : "Acces liber").\(visit ?? "")")
                    .font(.callout)
                    .foregroundStyle(Theme.secondaryText)
            }
            .accessibilityElement(children: .combine)
            Spacer(minLength: 0)
            Button { selectedZoneID = nil } label: {
                Image(systemName: "xmark").font(.body.weight(.bold)).frame(width: 44, height: 44).contentShape(.rect)
            }
            .buttonStyle(PressableStyle())
            .accessibilityLabel("Închide zona")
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
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var camera: MapCameraPosition
    private let placements: [VenueZone.ID: ZoneMarker.NamePlacement]

    init(
        layout: VenueLayout, selectedZoneID: Binding<VenueZone.ID?>, showsPosition: Bool, activation: Activation?
    ) {
        self.layout = layout
        self.activation = activation
        placements = Self.placements(of: layout.zones)
        self.showsPosition = showsPosition
        _selectedZoneID = selectedZoneID
        _camera = State(initialValue: Self.overview(of: layout))
    }

    var body: some View {
        Map(position: $camera) {
            // Promenada: tot ce e în perimetru și nu e zonă.
            if let perimeter = layout.perimeter {
                MapPolygon(coordinates: perimeter.vertices.map(CLLocationCoordinate2D.init))
                    .foregroundStyle(Theme.open.opacity(0.08))
                    .stroke(Theme.open.opacity(0.8), style: StrokeStyle(lineWidth: 1.5, dash: [5, 5]))
            }
            ForEach(layout.zones) { zone in
                MapPolygon(coordinates: zone.zone.polygon.vertices.map(CLLocationCoordinate2D.init))
                    .foregroundStyle(zone.color.opacity(zone.id == selectedZoneID ? 0.55 : 0.28))
                    .stroke(zone.color, lineWidth: zone.id == selectedZoneID ? 3 : 1.5)
                if let label = zone.zone.polygon.labelPoint {
                    Annotation(zone.name, coordinate: CLLocationCoordinate2D(label), anchor: .center) {
                        Button { selectedZoneID = selectedZoneID == zone.id ? nil : zone.id } label: {
                            ZoneMarker(zone: zone, placement: placements[zone.id] ?? .below)
                        }
                        .buttonStyle(PressableStyle())
                        .accessibilityLabel("\(zone.name), \(zone.accessText)")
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
            withAnimation(.easeOut(duration: 0.4)) {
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

    /// Numele stă sub simbol; dacă acolo e simbolul altei zone, trece deasupra, iar dacă nici acolo nu are loc,
    /// apare doar la apăsare.
    private static func placements(of zones: [VenueZone]) -> [VenueZone.ID: ZoneMarker.NamePlacement] {
        let centers = zones.compactMap { zone in zone.zone.polygon.labelPoint.map { (zone.id, $0) } }
        func isBlocked(_ id: VenueZone.ID, _ center: GeoPoint, above: Bool) -> Bool {
            centers.contains { otherID, other in
                let aside = center.distance(to: GeoPoint(latitude: center.latitude, longitude: other.longitude))
                let along = center.distance(to: GeoPoint(latitude: other.latitude, longitude: center.longitude))
                return otherID != id && (other.latitude > center.latitude) == above && aside < 50 && along < 68
            }
        }
        return Dictionary(uniqueKeysWithValues: centers.map { id, center in
            (id, !isBlocked(id, center, above: false) ? .below : !isBlocked(id, center, above: true) ? .above : .hidden)
        })
    }

    private static func overview(of layout: VenueLayout) -> MapCameraPosition {
        region(around: layout.perimeter?.vertices ?? layout.zones.flatMap(\.zone.polygon.vertices), margin: 1.06)
    }

    private static func region(around vertices: [GeoPoint], margin: Double) -> MapCameraPosition {
        let points = vertices.map { MKMapPoint(CLLocationCoordinate2D($0)) }
        guard let first = points.first else { return .automatic }
        let rect = points.reduce(MKMapRect(origin: first, size: .init())) {
            $0.union(MKMapRect(origin: $1, size: .init()))
        }
        return .rect(rect.insetBy(dx: -rect.width * (margin - 1) / 2, dy: -rect.height * (margin - 1) / 2))
    }
}

/// Simbolul și numele zonei, pe harta însăși. Textul nu crește cu setarea de text mare, ca să nu iasă
/// din poligon; VoiceOver citește numele și accesul.
private struct ZoneMarker: View {
    enum NamePlacement { case below, above, hidden }

    let zone: VenueZone
    let placement: NamePlacement
    static let badgeSize: CGFloat = 20

    var body: some View {
        // Simbolul rămâne fix în centrul zonei, oriunde ar sta numele.
        let isAbove = placement == .above
        Image(systemName: zone.symbol)
            .font(.system(size: 10, weight: .bold))
            .foregroundStyle(Theme.onAccent)
            .frame(width: Self.badgeSize, height: Self.badgeSize)
            .background(zone.color, in: VenueZone.accessShape(requiresTicket: zone.requiresTicket, size: Self.badgeSize))
            .overlay(alignment: isAbove ? .bottom : .top) {
                // Pornește de pe simbol și îl ocolește cu înălțimea lui.
                if placement != .hidden { name.offset(y: isAbove ? -21 : 21) }
            }
            .frame(width: 44, height: 44)
            .contentShape(.rect)
    }

    private var name: some View {
        Text(zone.name)
            .font(.system(size: 13, weight: .heavy).width(.compressed))
            .textCase(.uppercase)
            .foregroundStyle(Theme.text)
            .multilineTextAlignment(.center)
            .lineLimit(2)
            .frame(width: 68)
            .fixedSize(horizontal: false, vertical: true)
    }
}

/// Unde e vizitatorul. Punctul obișnuit al hărții ar sta ascuns sub simbolul zonei, deci inelul îl înconjoară,
/// iar eticheta stă deasupra.
private struct PositionMarker: View {
    var body: some View {
        Circle()
            .fill(Theme.position.opacity(0.25))
            .stroke(Theme.position, lineWidth: 4)
            .overlay { Circle().fill(Theme.position).frame(width: 12, height: 12) }
            .frame(width: 38, height: 38)
            .overlay(alignment: .top) {
                Text("Tu")
                    .font(.system(size: 15, weight: .heavy))
                    .foregroundStyle(Theme.onAccent)
                    .padding(.horizontal, 10)
                    .frame(height: 26)
                    .background(Theme.position, in: .capsule)
                    .fixedSize()
                    .offset(y: -30)
            }
            // Apăsarea trece la zona de dedesubt.
            .allowsHitTesting(false)
            .accessibilityElement()
            .accessibilityLabel("Ești aici")
    }
}

/// Activarea anunțată: aceeași formă ca poziția vizitatorului, în culoarea textului, ca să nu se confunde cu zonele.
private struct ActivationMarker: View {
    let name: String

    var body: some View {
        Image(systemName: "megaphone.fill")
            .font(.system(size: 15, weight: .bold))
            .foregroundStyle(Theme.background)
            .frame(width: 34, height: 34)
            .background(Theme.text, in: .circle)
            .overlay { Circle().stroke(Theme.background, lineWidth: 2) }
            .overlay(alignment: .bottom) {
                Text(name)
                    .font(.system(size: 15, weight: .heavy).width(.compressed))
                    .textCase(.uppercase)
                    .foregroundStyle(Theme.background)
                    .padding(.horizontal, 10)
                    .frame(height: 26)
                    .background(Theme.text, in: .capsule)
                    .fixedSize()
                    .offset(y: 30)
            }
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

    /// Forma simbolului: pătrat pentru zonele cu bilet, cerc pentru cele libere. Violetul și turcoazul au aproape
    /// aceeași luminozitate, deci fără formă cine nu deosebește culorile nu vede accesul. Colțul crește cu mărimea,
    /// ca simbolul din legendă să aibă aceeași formă cu cel de pe hartă.
    static func accessShape(requiresTicket: Bool, size: CGFloat) -> AnyShape {
        requiresTicket
            ? AnyShape(RoundedRectangle(cornerRadius: Theme.Radius.inset * size / ZoneMarker.badgeSize))
            : AnyShape(Circle())
    }

    var symbol: String {
        switch kind {
        case .stage: "music.mic"
        case .bar: "wineglass"
        case .stand: "bag"
        case .attraction: "sparkles"
        case .promenade: "figure.walk"
        }
    }
}

private struct MapLegend: View {
    /// Simbolul crește cu textul, ca să rămână lângă el ca mărime.
    @ScaledMetric(relativeTo: .callout) private var symbolSize: CGFloat = 12

    var body: some View {
        HStack(spacing: 18) {
            entry("Cu bilet", requiresTicket: true)
            entry("Acces liber, promenadă", requiresTicket: false)
        }
        .font(.callout)
        .accessibilityElement(children: .combine)
    }

    private func entry(_ text: String, requiresTicket: Bool) -> some View {
        HStack(spacing: 7) {
            VenueZone.accessShape(requiresTicket: requiresTicket, size: symbolSize)
                .fill(requiresTicket ? Theme.ticketed : Theme.open)
                .frame(width: symbolSize, height: symbolSize)
            Text(text)
        }
    }
}

// MARK: - Activările din apropiere

/// Activarea anunțată, sub hartă. Apare și fără permisiunea de notificări.
private struct ActivationRow: View {
    let found: NearbyActivations.Announcement
    let close: () -> Void

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            VStack(alignment: .leading, spacing: 2) {
                Text(found.activation.name)
                    .poster(44)
                    .lineLimit(2)
                    .minimumScaleFactor(0.6)
                Text("Activare a unui partener, la \(ActivationNotifier.distanceText(found.distance)) de tine.")
                    .font(.callout)
                    .foregroundStyle(Theme.secondaryText)
            }
            .accessibilityElement(children: .combine)
            Spacer(minLength: 0)
            Button(action: close) {
                Image(systemName: "xmark").font(.body.weight(.bold)).frame(width: 44, height: 44).contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Închide activarea")
        }
    }
}

/// Acordul pentru notificări, separat de localizare. Apare doar cât nu a fost cerut niciodată.
private struct NotificationPermissionRow: View {
    let request: () async -> Void

    var body: some View {
        HStack(spacing: 14) {
            Image(systemName: "bell.badge")
                .font(.title3)
                .foregroundStyle(Theme.secondaryText)
            VStack(alignment: .leading, spacing: 2) {
                Text("Activări lângă tine").font(.body.weight(.semibold))
                Text("Te anunțăm când ești lângă o activare a unui partener. Nu pleacă nimic de pe telefon.")
                    .font(.callout)
                    .foregroundStyle(Theme.secondaryText)
            }
            .multilineTextAlignment(.leading)
            Spacer(minLength: 0)
            Button("Permite") { Task { await request() } }
                .font(.body.weight(.semibold))
                .foregroundStyle(Theme.ticketed)
                .frame(minWidth: 44, minHeight: 44)
                .contentShape(.rect)
                .buttonStyle(.plain)
        }
        .frame(minHeight: 44)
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
            HStack(alignment: .top, spacing: 10) {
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
            Label(title, systemImage: isDone ? "checkmark.circle.fill" : "circle.dotted")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(isDone ? Theme.open : Theme.secondaryText)
            Text(detail)
                .font(.footnote.monospacedDigit())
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
        Button(action: action) {
            HStack(spacing: 14) {
                Image(systemName: permission.access.showsPosition ? "location.fill" : "location.slash")
                    .font(.title3)
                    .foregroundStyle(permission.access.showsPosition ? Theme.open : Theme.secondaryText)
                VStack(alignment: .leading, spacing: 2) {
                    Text(title).font(.body.weight(.semibold))
                    Text(detail)
                        .font(.callout)
                        .foregroundStyle(Theme.secondaryText)
                }
                .multilineTextAlignment(.leading)
                Spacer(minLength: 0)
                Image(systemName: "chevron.right")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(Theme.secondaryText)
            }
            .frame(minHeight: 44)
            .contentShape(.rect)
        }
        .buttonStyle(PressableStyle())
    }

    private var title: String {
        if permission.access.showsPosition, let engine, engine.isInside {
            return engine.zoneName.map { "Ești în \($0)" } ?? "Ești pe promenadă"
        }
        return switch permission.access {
        case .notAsked: "Vezi unde ești pe hartă"
        case .whileUsing: "Localizare: în timpul utilizării"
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
