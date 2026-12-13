import LocationCore
import SwiftUI

// Locurile de pe hartă: filtrul de deasupra hărții, marcajul unui loc, cardul lui și lista în care se caută.

extension AppModel.VenueData {
    /// Locurile din harta comună care cad în incinta acestui festival sau la cel mult 100 m de ea: porțile stau
    /// chiar pe marginea perimetrului. Pentru un festival din alt loc lista e goală.
    var places: [MapPlace] {
        guard let vertices = layout.perimeter?.vertices, let first = vertices.first else { return [] }
        let south = vertices.map(\.latitude).min() ?? first.latitude
        let north = vertices.map(\.latitude).max() ?? first.latitude
        let west = vertices.map(\.longitude).min() ?? first.longitude
        let east = vertices.map(\.longitude).max() ?? first.longitude
        let low = GeoPoint(latitude: south, longitude: west).offset(east: -100, north: -100)
        let high = GeoPoint(latitude: north, longitude: east).offset(east: 100, north: 100)
        return MapPlace.bundled.filter { place in
            (low.latitude...high.latitude).contains(place.location.latitude)
                && (low.longitude...high.longitude).contains(place.location.longitude)
        }
    }

    /// Unde e locul, în cuvinte: numele zonei sau, pe promenadă, zona cea mai apropiată.
    func whereabouts(of place: MapPlace) -> String {
        if let zone = place.zoneID.flatMap(zone) { return zone.name }
        let nearest = zones.compactMap { zone in
            zone.zone.polygon.labelPoint.map { (zone.name, $0.distance(to: place.location)) }
        }.min { $0.1 < $1.1 }
        return nearest.map { "Promenadă, lângă \($0.0)" } ?? "Promenadă"
    }
}

/// Filtrul de categorii de deasupra hărții: căutarea, „Toate”, apoi câte o pastilă pentru fiecare categorie.
/// Pastila aleasă are fundal plin și litere mai groase, deci se vede și fără culoare.
struct PlaceFilterBar: View {
    /// Categoriile care au măcar un loc pe hartă.
    let categories: [MapPlace.Category]
    @Binding var selection: MapPlace.Category?
    let search: () -> Void

    private static let height: CGFloat = 34

    var body: some View {
        ScrollView(.horizontal) {
            HStack(spacing: Theme.Space.s) {
                pill("Caută", symbol: Symbol.search, isSelected: false, action: search)
                    .accessibilityLabel("Caută un loc")
                pill("Toate", symbol: Symbol.allPlaces, isSelected: selection == nil) { selection = nil }
                ForEach(categories, id: \.self) { category in
                    pill(category.title, symbol: category.symbol, isSelected: selection == category) {
                        selection = selection == category ? nil : category
                    }
                }
            }
            .screenGutter()
        }
        .scrollIndicators(.hidden)
        .accessibilityElement(children: .contain)
        .accessibilityLabel("Locuri pe hartă")
        .sensoryFeedback(Theme.Haptic.selection, trigger: selection)
    }

    private func pill(_ text: String, symbol: String, isSelected: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: Theme.Space.xs) {
                Image(systemName: symbol).imageScale(.small)
                Text(text)
            }
            .font(Theme.TextRole.label.font.weight(isSelected ? .bold : .semibold))
            .foregroundStyle(isSelected ? Theme.onBrand : Theme.text)
            .padding(.horizontal, Theme.Space.m)
            .frame(minHeight: Self.height)
            .background(isSelected ? Theme.brand : Theme.surface, in: .capsule)
            .overlay { if !isSelected { Capsule().strokeBorder(Theme.line) } }
            .frame(minHeight: Theme.hitTarget)
            .contentShape(.rect)
        }
        .buttonStyle(PressableStyle())
        .dynamicTypeSize(...DynamicTypeSize.xxLarge)
        .accessibilityAddTraits(isSelected ? .isSelected : [])
    }
}

/// Marcajul unui loc pe hartă: pictograma categoriei pe un cerc în culoarea suprafeței, ca să nu se confunde cu
/// zonele, care poartă culorile accesului. De departe e mai mic, ca standurile lipite să nu stea unul peste altul.
/// Locul ales e plin și își arată numele dedesubt.
struct PlaceMarker: View {
    let place: MapPlace
    var isSelected = false
    /// Harta e departe: marcajul e mic. Locul ales rămâne mare.
    var isCompact = false

    private static let size: CGFloat = 26
    private static let compactSize: CGFloat = 18
    /// Locurile stau la câțiva metri unul de altul: o țintă de 44 pt le-ar acoperi pe cele de alături.
    private static let hitMargin: CGFloat = 5

    var body: some View {
        let size = isCompact && !isSelected ? Self.compactSize : Self.size
        Group {
            if isSelected {
                circle(size).overlay(alignment: .bottom) { name.alignmentGuide(.bottom) { $0[.top] - Theme.Space.xs } }
            } else {
                circle(size)
            }
        }
        .dynamicTypeSize(.large)
        .frame(width: size + 2 * Self.hitMargin, height: size + 2 * Self.hitMargin)
        .contentShape(.circle)
    }

    private func circle(_ size: CGFloat) -> some View {
        Image(systemName: place.category.symbol)
            .font(Theme.TextRole.label.font.weight(.semibold))
            .imageScale(size < Self.size ? .small : .medium)
            .foregroundStyle(isSelected ? Theme.background : Theme.text)
            .frame(width: size, height: size)
            .background(isSelected ? Theme.text : Theme.surfaceRaised, in: .circle)
            .overlay { Circle().strokeBorder(isSelected ? Theme.background : Theme.outline, lineWidth: isSelected ? 2 : 1) }
    }

    private var name: some View {
        Text(place.name)
            .font(Theme.TextRole.label.font.weight(.semibold))
            .foregroundStyle(Theme.background)
            .lineLimit(1)
            .padding(.horizontal, Theme.Space.s)
            .padding(.vertical, Theme.Space.xs)
            .background(Theme.text, in: .rect(cornerRadius: Theme.Radius.small))
            .fixedSize()
    }
}

/// Ce se spune despre locul ales, sub hartă: categoria, unde e și, la o activare, coada de acum.
struct PlaceCard: View {
    let place: MapPlace
    let whereabouts: String
    /// „4 la coadă · cam 3 min”, când serverul o știe.
    let queue: String?
    let close: () -> Void

    var body: some View {
        MapCard(title: place.name, closeLabel: "Închide locul", close: close) {
            // Pastila și textul stau pe un rând cât încap; la text mare, textul coboară sub pastilă.
            ViewThatFits(in: .horizontal) {
                HStack(spacing: Theme.Space.s) { details }
                VStack(alignment: .leading, spacing: Theme.Space.xs) { details }
            }
            if let queue {
                Text("\(queue). Orientativ.").textRole(.body).foregroundStyle(Theme.secondaryText)
            }
        }
    }

    @ViewBuilder private var details: some View {
        Chip(text: place.category.title, symbol: place.category.symbol)
        Text(whereabouts).textRole(.body).foregroundStyle(Theme.secondaryText).fixedSize(horizontal: false, vertical: true)
    }
}

/// Lista tuturor locurilor, pe categorii, cu căutare după nume, brand sau categorie. Un loc apăsat se alege pe hartă.
struct PlaceListView: View {
    let venue: AppModel.VenueData
    let choose: (MapPlace) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var query = ""
    @FocusState private var isSearching: Bool

    private static let fieldHeight: CGFloat = 44

    var body: some View {
        let groups = venue.places.filter { $0.matches(query) }.byCategory
        VStack(alignment: .leading, spacing: 0) {
            HStack(alignment: .firstTextBaseline) {
                Text("Locuri")
                    .textRole(.screen)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: Theme.Space.m)
                Button("Gata") { dismiss() }.buttonStyle(.link)
            }
            field.padding(.vertical, Theme.Space.s)
            if groups.isEmpty {
                Text("Niciun loc nu se potrivește cu „\(query.trimmingCharacters(in: .whitespaces))”.")
                    .textRole(.lead)
                    .foregroundStyle(Theme.secondaryText)
                    .padding(.top, Theme.Space.m)
                Spacer()
            } else {
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 0) {
                        ForEach(groups, id: \.category) { group in
                            SectionTitle(text: group.category.title) {
                                Text("\(group.places.count)").font(Theme.TextRole.time.font)
                            }
                            ForEach(group.places) { place in
                                ListRow(
                                    title: place.name, subtitle: venue.whereabouts(of: place),
                                    symbol: place.category.symbol, showsDisclosure: true
                                ) {
                                    choose(place)
                                    dismiss()
                                }
                                .accessibilityHint("Arată pe hartă")
                                Separator()
                            }
                        }
                    }
                }
                .scrollIndicators(.hidden)
                .scrollDismissesKeyboard(.immediately)
            }
        }
        .padding(.horizontal, Theme.gutter)
        .padding(.top, Theme.Space.l)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(Theme.background)
        .foregroundStyle(Theme.text)
    }

    private var field: some View {
        HStack(spacing: Theme.Space.s) {
            Image(systemName: Symbol.search).foregroundStyle(Theme.secondaryText).accessibilityHidden(true)
            TextField("Nume, brand sau categorie", text: $query)
                .font(Theme.TextRole.lead.font)
                .autocorrectionDisabled()
                .submitLabel(.search)
                .focused($isSearching)
                .accessibilityLabel("Caută un loc")
            if !query.isEmpty {
                RoundIconButton(symbol: Symbol.close, label: "Șterge căutarea") { query = "" }
            }
        }
        .padding(.leading, Theme.Space.m)
        .frame(minHeight: Self.fieldHeight)
        .background(Theme.surface, in: .rect(cornerRadius: Theme.Radius.control))
        .overlay { RoundedRectangle(cornerRadius: Theme.Radius.control).strokeBorder(Theme.outline) }
    }
}
