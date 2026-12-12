import LocationCore
import MapKit
import SwiftUI

struct VenueMapScreen: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        NavigationStack {
            Group {
                switch model.venue {
                case .loading: ProgressView("Se încarcă harta")
                case .failed(let message): LoadFailureView(message: message) { await model.loadVenue() }
                case .loaded(let venue): VenueContent(venue: venue)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(Theme.background)
            .foregroundStyle(Theme.text)
            .navigationTitle("Harta")
            .navigationBarTitleDisplayMode(.inline)
            .sampleDataToolbar(model.isSampleData)
        }
        .task { await model.loadVenue() }
    }
}

private struct VenueContent: View {
    let venue: AppModel.VenueData
    @Environment(LocationPermission.self) private var permission
    @State private var selectedZoneID: VenueZone.ID?
    @State private var isExplainingLocation = false

    var body: some View {
        VStack(spacing: 0) {
            VenueMap(zones: venue.zones, selectedZoneID: $selectedZoneID, showsPosition: permission.access.showsPosition)
                .frame(minHeight: 220)
                .containerRelativeFrame(.vertical) { height, _ in height * 0.42 }

            ScrollView {
                VStack(alignment: .leading, spacing: 24) {
                    MapLegend()
                    LocationStatusRow { isExplainingLocation = true }
                    MyStatistics(venue: venue, selectedZoneID: $selectedZoneID)
                }
                .padding(.horizontal, Theme.gutter)
                .padding(.vertical, 16)
            }
        }
        .sheet(isPresented: $isExplainingLocation) { LocationPermissionView() }
    }
}

// MARK: - Harta

private struct VenueMap: View {
    let zones: [VenueZone]
    @Binding var selectedZoneID: VenueZone.ID?
    let showsPosition: Bool
    @State private var camera: MapCameraPosition

    init(zones: [VenueZone], selectedZoneID: Binding<VenueZone.ID?>, showsPosition: Bool) {
        self.zones = zones
        self.showsPosition = showsPosition
        _selectedZoneID = selectedZoneID
        _camera = State(initialValue: Self.overview(of: zones))
    }

    var body: some View {
        Map(position: $camera) {
            ForEach(zones) { zone in
                MapPolygon(coordinates: zone.zone.polygon.vertices.map(CLLocationCoordinate2D.init))
                    .foregroundStyle(zone.color.opacity(zone.id == selectedZoneID ? 0.55 : 0.28))
                    .stroke(zone.color, lineWidth: zone.id == selectedZoneID ? 3 : 1.5)
                if let label = zone.zone.polygon.labelPoint {
                    Annotation(zone.name, coordinate: CLLocationCoordinate2D(label), anchor: .center) {
                        Button { selectedZoneID = selectedZoneID == zone.id ? nil : zone.id } label: {
                            ZoneMarker(zone: zone)
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel("\(zone.name), \(zone.accessText)")
                    }
                    .annotationTitles(.hidden)
                }
            }
            if showsPosition { UserAnnotation() }
        }
        .tint(Theme.position)
        .mapStyle(.standard(emphasis: .muted, pointsOfInterest: .excludingAll))
        .mapControls {
            MapCompass()
            if showsPosition { MapUserLocationButton() }
        }
        .onChange(of: selectedZoneID) { _, id in
            let target = zones.filter { $0.id == id }
            withAnimation(.easeOut(duration: 0.4)) {
                camera = Self.overview(of: target.isEmpty ? zones : target, margin: target.isEmpty ? 1.15 : 2.6)
            }
        }
    }

    private static func overview(of zones: [VenueZone], margin: Double = 1.15) -> MapCameraPosition {
        let points = zones.flatMap(\.zone.polygon.vertices).map { MKMapPoint(CLLocationCoordinate2D($0)) }
        guard let first = points.first else { return .automatic }
        let rect = points.reduce(MKMapRect(origin: first, size: .init())) {
            $0.union(MKMapRect(origin: $1, size: .init()))
        }
        return .rect(rect.insetBy(dx: -rect.width * (margin - 1) / 2, dy: -rect.height * (margin - 1) / 2))
    }
}

/// Simbolul și numele zonei, pe harta însăși. Textul nu crește cu setarea de text mare, ca să nu iasă
/// din poligon; aceleași nume sunt mai jos, în statistici, la dimensiunea aleasă.
private struct ZoneMarker: View {
    let zone: VenueZone

    var body: some View {
        // O zonă îngustă, ca promenada, nu are loc pentru nume sub simbol.
        let layout = isNarrow ? AnyLayout(HStackLayout(spacing: 4)) : AnyLayout(VStackLayout(spacing: 1))
        layout {
            Image(systemName: zone.symbol)
                .font(.system(size: 10, weight: .bold))
                .foregroundStyle(Theme.onAccent)
                .frame(width: 20, height: 20)
                .background(zone.color, in: .circle)
            Text(zone.name)
                .font(.system(size: 10, weight: .semibold))
                .foregroundStyle(Theme.text)
                .multilineTextAlignment(.center)
                .lineLimit(isNarrow ? 1 : 2)
                .frame(maxWidth: isNarrow ? nil : 56)
        }
        .fixedSize()
        .contentShape(.rect)
    }

    private var isNarrow: Bool {
        let vertices = zone.zone.polygon.vertices
        guard let south = vertices.min(by: { $0.latitude < $1.latitude }),
              let north = vertices.max(by: { $0.latitude < $1.latitude }) else { return false }
        return south.distance(to: GeoPoint(latitude: north.latitude, longitude: south.longitude)) < 60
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
    var body: some View {
        HStack(spacing: 18) {
            entry("Cu bilet", Theme.ticketed)
            entry("Acces liber", Theme.open)
        }
        .font(.callout)
        .accessibilityElement(children: .combine)
    }

    private func entry(_ text: String, _ color: Color) -> some View {
        HStack(spacing: 7) {
            Circle().fill(color).frame(width: 10, height: 10)
            Text(text)
        }
    }
}

// MARK: - Localizarea

private struct LocationStatusRow: View {
    let action: () -> Void
    @Environment(LocationPermission.self) private var permission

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
            .padding(16)
            .background(Theme.surface, in: .rect(cornerRadius: Theme.cornerRadius))
        }
        .buttonStyle(.plain)
    }

    private var title: String {
        switch permission.access {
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
