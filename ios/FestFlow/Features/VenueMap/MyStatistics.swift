import SwiftUI

/// Cât timp a petrecut vizitatorul în fiecare zonă, în total sau pe zile.
struct MyStatistics: View {
    let venue: AppModel.VenueData
    @Binding var selectedZoneID: VenueZone.ID?
    @State private var dayID: VisitorStatistics.Day.ID?

    var body: some View {
        let entries = venue.statistics.timePerZone(dayID: dayID)
        let total = venue.statistics.timeInVenue(dayID: dayID)

        VStack(alignment: .leading, spacing: 16) {
            Text("Statisticile mele").font(.title3.bold())

            if venue.statistics.days.isEmpty {
                Text("Încă nu ai timp înregistrat. Apare aici după prima vizită.")
                    .foregroundStyle(Theme.secondaryText)
            } else {
                Picker("Ziua", selection: $dayID.animation(.easeOut(duration: 0.3))) {
                    Text("Total").tag(VisitorStatistics.Day.ID?.none)
                    ForEach(venue.statistics.days) { Text($0.date.shortDayText).tag(Optional($0.id)) }
                }
                .pickerStyle(.segmented)

                HStack {
                    Text("Timp în incintă")
                    Spacer()
                    Text(total.durationText)
                        .monospacedDigit()
                        .contentTransition(.numericText())
                }
                .font(.body.bold())
                .accessibilityElement(children: .ignore)
                .accessibilityLabel("Timp în incintă, \(total.spokenDuration)")

                if entries.isEmpty {
                    Text("Nicio zonă vizitată în această zi.")
                        .foregroundStyle(Theme.secondaryText)
                }

                VStack(spacing: 4) {
                    ForEach(entries, id: \.zoneID) { entry in
                        if let zone = venue.zone(entry.zoneID) {
                            row(zone, entry.duration, longest: entries[0].duration)
                        }
                    }
                }
            }
        }
    }

    private func row(_ zone: VenueZone, _ duration: TimeInterval, longest: TimeInterval) -> some View {
        Button { selectedZoneID = selectedZoneID == zone.id ? nil : zone.id } label: {
            VStack(spacing: 7) {
                HStack {
                    Text(zone.name).fontWeight(zone.id == selectedZoneID ? .semibold : .regular)
                    Spacer()
                    Text(duration.durationText).monospacedDigit()
                }
                Capsule()
                    .fill(Theme.line)
                    .frame(height: 6)
                    .overlay(alignment: .leading) {
                        GeometryReader { proxy in
                            Capsule()
                                .fill(zone.color)
                                .frame(width: max(6, proxy.size.width * duration / longest))
                        }
                    }
            }
            .padding(.vertical, 7)
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(zone.name), \(duration.spokenDuration)")
        .accessibilityHint("Arată zona pe hartă")
        .accessibilityAddTraits(zone.id == selectedZoneID ? [.isButton, .isSelected] : .isButton)
    }
}
