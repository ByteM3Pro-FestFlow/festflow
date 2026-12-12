import LocationCore
import SwiftUI

struct VenueMapScreen: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        Group {
            switch model.venue {
            case .loading: ProgressView("Se încarcă harta")
            case .failed(let message): LoadFailureView(message: message) { await model.loadVenue() }
            case .loaded(let venue): VenueContent(venue: venue)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background { ScreenBackground() }
        .foregroundStyle(Theme.text)
        .task { await model.loadVenue() }
    }
}

private struct VenueContent: View {
    let venue: AppModel.VenueData
    @Environment(AppModel.self) private var model
    @Environment(LocationEngine.self) private var engine: LocationEngine?
    @Environment(LocationPermission.self) private var permission
    @Environment(ActivationNotifier.self) private var notifier: ActivationNotifier?
    @State private var viewport = VenueMap.Viewport()
    @State private var selectedZoneID: VenueZone.ID?
    @State private var selectedPointID: VenueDetails.PointOfInterest.ID?
    @State private var category: VenueDetails.Category?
    @State private var isExplainingLocation = false

    private var details: VenueDetails { .demo }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                ScreenHeader(title: "Harta", isSampleData: model.isSampleData)
                MapLegend()
                VenueMap(
                    layout: venue.layout, details: details, category: category,
                    showsPosition: permission.access.showsPosition, activation: notifier?.announcement?.activation,
                    viewport: $viewport, selectedZoneID: $selectedZoneID, selectedPointID: $selectedPointID
                )
                if let notifier, let found = notifier.announcement {
                    ActivationRow(found: found) { notifier.dismiss() }
                }
                categories
                HStack(alignment: .top, spacing: 12) {
                    selection.frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    zoomButtons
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
            .padding(.vertical, 12)
        }
        .scrollBounceBehavior(.basedOnSize)
        .sheet(isPresented: $isExplainingLocation) { LocationPermissionView() }
    }

    private var categories: some View {
        ScrollView(.horizontal) {
            HStack(spacing: 6) {
                ForEach(VenueDetails.Category.allCases) { categoryButton($0) }
            }
            .padding(.horizontal, Theme.gutter)
        }
        .scrollIndicators(.hidden)
        .padding(.horizontal, -Theme.gutter)
    }

    private func categoryButton(_ item: VenueDetails.Category) -> some View {
        let isOn = item == category
        let total = details.points.filter { $0.category == item }.count
        return Button {
            category = isOn ? nil : item
            selectedPointID = nil
        } label: {
            HStack(spacing: 6) {
                Image(item.symbol).resizable().frame(width: 16, height: 16)
                Text(item.name)
                Text("\(total)").opacity(0.7)
            }
            .font(.text(.footnote, .medium))
            .foregroundStyle(isOn ? Theme.onAccent : Theme.text)
            .padding(.horizontal, 12)
            .frame(minHeight: 44)
            .background(isOn ? AnyShapeStyle(Theme.brandFill) : AnyShapeStyle(Theme.surface), in: .capsule)
            .overlay(Capsule().strokeBorder(Theme.text.opacity(isOn ? 0 : 0.08)))
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(isOn ? .isSelected : [])
    }

    private var zoomButtons: some View {
        HStack(spacing: 4) {
            zoomButton("Mărește harta", "plus") { viewport = viewport.zoomed(by: 1.6) }
            zoomButton("Micșorează harta", "minus") { viewport = viewport.zoomed(by: 1 / 1.6) }
            zoomButton("Arată toată harta", "arrow.up.left.and.arrow.down.right") { viewport = VenueMap.Viewport() }
        }
    }

    private func zoomButton(_ name: String, _ symbol: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol)
                .font(.footnote.weight(.semibold))
                .frame(width: 44, height: 44)
                .background(Theme.surface, in: .circle)
                .overlay(Circle().strokeBorder(Theme.text.opacity(0.08)))
        }
        .buttonStyle(.plain)
        .accessibilityLabel(name)
    }

    @ViewBuilder
    private var selection: some View {
        if let zone = selectedZoneID.flatMap(venue.zone) {
            description(zone.name, text(about: zone), color: zone.color)
        } else if let point = details.points.first(where: { $0.id == selectedPointID }) {
            let zone = point.zoneID.flatMap(venue.zone)?.name ?? "Promenada Nibiru"
            description(point.name, "\(point.category.name), \(zone).", color: Theme.text)
        } else {
            Text("Apasă pe o zonă sau pe o pictogramă pentru detalii. Hartă demo, nu planul oficial.")
                .font(.text(.footnote))
                .foregroundStyle(Theme.secondaryText)
        }
    }

    private func text(about zone: VenueZone) -> String {
        // Fără statistici încărcate nu știm dacă a fost aici, deci spunem doar accesul.
        let visit = model.statistics.value.map { statistics in
            statistics.timePerZone().first { $0.zoneID == zone.id }
                .map { " Ai stat aici \($0.duration.durationText)." } ?? " Încă n-ai fost aici."
        }
        return "\(zone.requiresTicket ? "Cu bilet" : "Acces liber").\(visit ?? "")"
    }

    private func description(_ title: String, _ text: String, color: Color) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(title)
                .poster(20, relativeTo: .title3)
                .foregroundStyle(color)
                .lineLimit(2)
                .minimumScaleFactor(0.7)
            Text(text)
                .font(.text(.footnote))
                .foregroundStyle(Theme.secondaryText)
        }
        .accessibilityElement(children: .combine)
    }
}

extension VenueZone {
    var color: Color { requiresTicket ? Theme.ticketed : Theme.open }
    var accessText: String { requiresTicket ? "cu bilet" : "acces liber" }

    /// Ține locul numelui, când acesta nu încape.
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
        HStack(spacing: 14) {
            entry("Cu bilet", Theme.ticketed)
            entry("Acces liber, promenadă", Theme.open)
            HStack(spacing: 5) {
                Image("harta-poarta").resizable().frame(width: 13, height: 13)
                Text("intrare")
            }
        }
        .font(.text(.caption))
        .foregroundStyle(Theme.secondaryText)
        .accessibilityElement(children: .combine)
    }

    private func entry(_ text: String, _ color: Color) -> some View {
        HStack(spacing: 5) {
            Circle().fill(color).frame(width: 7, height: 7)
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
                    .poster(20, relativeTo: .title3)
                    .lineLimit(2)
                    .minimumScaleFactor(0.7)
                Text("Activare a unui partener, la \(ActivationNotifier.distanceText(found.distance)) de tine.")
                    .font(.text(.callout))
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
                Text("Activări lângă tine").font(.text(.body, .semibold))
                Text("Te anunțăm când ești lângă o activare a unui partener. Nu pleacă nimic de pe telefon.")
                    .font(.text(.footnote))
                    .foregroundStyle(Theme.secondaryText)
            }
            .multilineTextAlignment(.leading)
            Spacer(minLength: 0)
            Button("Permite") { Task { await request() } }
                .font(.text(.body, .semibold))
                .foregroundStyle(Theme.brand)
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
                .font(.text(.footnote, .semibold))
                .foregroundStyle(isDone ? Theme.open : Theme.secondaryText)
            Text(detail)
                .font(.text(.footnote).monospacedDigit())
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
                    Text(title).font(.text(.body, .semibold))
                    Text(detail)
                        .font(.text(.callout))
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
        .buttonStyle(.plain)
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
