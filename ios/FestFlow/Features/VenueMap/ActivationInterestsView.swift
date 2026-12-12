import LocationCore
import SwiftUI

// Activările care îl interesează pe vizitator: rândul de sub hartă care deschide lista, lista și rândul care
// apare când una e mai liberă. Ecranul hărții are doar trei legături spre ele.

/// Deschide lista de activări. Apare doar când există alegeri de făcut: cu server și cu urmărirea pornită.
struct InterestsEntryRow: View {
    let action: () -> Void
    @Environment(ActivationInterests.self) private var interests: ActivationInterests?

    var body: some View {
        if let interests {
            ListRow(
                title: "Activări care te interesează", subtitle: detail(interests.choices.count), titleRole: .heading,
                symbol: interests.choices.isEmpty ? Symbol.favourite : Symbol.favouriteOn,
                symbolTint: interests.choices.isEmpty ? Theme.text : Theme.brand,
                showsDisclosure: true, action: action)
            #if DEBUG
            .onAppear {
                guard DebugLaunch.interestID != nil, !DebugLaunch.hasShownInterests else { return }
                DebugLaunch.hasShownInterests = true
                action()
            }
            #endif
        }
    }

    private func detail(_ count: Int) -> String {
        switch count {
        case 0: "Alege-le și te anunțăm când e mai liber"
        case 1: "Una aleasă pentru seara asta"
        default: "\(count) alese pentru seara asta"
        }
    }
}

/// O activare aleasă e mai liberă acum. Apare sub hartă și fără permisiunea de notificări.
struct InterestNudgeRow: View {
    let nudge: InterestNudges.Nudge
    let close: () -> Void

    var body: some View {
        MapCard(title: nudge.activation.name, closeLabel: "Închide activarea", close: close) {
            Text("E mai liber acum, la cam \(nudge.walkMinutes) min de mers. Ai ales-o la „Mă interesează”. Orientativ.")
                .textRole(.body)
                .foregroundStyle(Theme.secondaryText)
        }
    }
}

/// Lista activărilor partenerilor, cu „Mă interesează” și intervalul în care vizitatorul ar vrea să meargă.
struct ActivationInterestsView: View {
    @Environment(AppModel.self) private var model
    @Environment(LocationEngine.self) private var engine: LocationEngine?
    @Environment(ActivationNotifier.self) private var notifier: ActivationNotifier?
    @Environment(ActivationInterests.self) private var interests: ActivationInterests?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(alignment: .firstTextBaseline) {
                Text("Activări")
                    .textRole(.screen)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: Theme.Space.m)
                Button("Gata") { dismiss() }.buttonStyle(.link)
            }
            Text(
                "Alege ce te interesează și, dacă vrei, când ai merge. Te anunțăm când e mai liber și ești destul de aproape."
                    + " Alegerile rămân pe telefon. Orientativ\(model.isSampleData ? ", date simulate" : "")."
            )
            .textRole(.body)
            .foregroundStyle(Theme.secondaryText)
            .padding(.bottom, Theme.Space.m)
            if let interests, let notifier, let evening = engine?.tonight {
                let steps = ActivationInterests.steps(from: evening.start, to: evening.end)
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 0) {
                        ForEach(notifier.places.sorted { $0.activation.name < $1.activation.name }) { place in
                            ActivationInterestRow(
                                place: place, zoneName: zoneName(of: place), crowd: crowdText(for: place),
                                steps: steps, interests: interests)
                            Separator()
                        }
                    }
                }
                .scrollIndicators(.hidden)
                .task { open(interests, evening: evening, steps: steps) }
            } else {
                Text("Activările se pot alege în serile evenimentului, cu aplicația legată la server.")
                    .textRole(.lead)
                Spacer()
            }
        }
        .padding(.horizontal, Theme.gutter)
        .padding(.top, Theme.Space.l)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(Theme.background)
        .foregroundStyle(Theme.text)
        .task { await model.refreshCrowding() }
    }

    private func open(_ interests: ActivationInterests, evening: TrackingPlan.Evening, steps: [Date]) {
        interests.open(evening: evening.id)
        #if DEBUG
        // `-FFInterests <id>`: activarea marcată, cu o oră de la a doua oră a serii, pentru capturi.
        if let id = DebugLaunch.interestID, steps.count > 8, !interests.isInterested(in: id) {
            interests.setInterested(true, in: id)
            interests.setWindow(steps[4]...steps[8], for: id)
        }
        #endif
    }

    private func zoneName(of place: ActivationPlace) -> String {
        place.zoneID.flatMap { model.venue.value?.zone($0)?.name } ?? "Promenadă"
    }

    /// Coada de la stand, când serverul o dă; altfel treapta zonei, când e cunoscută.
    private func crowdText(for place: ActivationPlace) -> String? {
        if let queue = model.queues[place.id], queue.isFresh { return Self.queueText(queue) }
        guard let level = place.zoneID.flatMap({ model.crowding?.level(of: $0) }) else { return nil }
        return "Zona: \(Optional(level).name.lowercased())"
    }

    /// „4 la coadă · cam 3 min”
    static func queueText(_ queue: QueueReading) -> String {
        let people = queue.waiting == 0 ? "Fără coadă" : "\(queue.waiting) la coadă"
        guard let seconds = queue.waitSeconds, queue.waiting > 0 else { return people }
        return "\(people) · cam \(max(1, Int((Double(seconds) / 60).rounded()))) min"
    }
}

private struct ActivationInterestRow: View {
    let place: ActivationPlace
    let zoneName: String
    let crowd: String?
    /// Orele din care se alege intervalul, din sfert în sfert de oră.
    let steps: [Date]
    let interests: ActivationInterests

    private var choice: ActivationInterests.Choice? { interests.choices[place.id] }

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            Toggle(isOn: Binding(
                get: { choice != nil }, set: { interests.setInterested($0, in: place.id) }
            )) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(place.activation.name)
                        .textRole(.heading)
                        .lineLimit(2)
                        .foregroundStyle(choice == nil ? Theme.text : Theme.brand)
                    Text(detail)
                        .textRole(.body)
                        .foregroundStyle(Theme.secondaryText)
                    Text("Mă interesează").font(Theme.TextRole.label.font.weight(.semibold))
                }
            }
            .tint(Theme.brand)
            .accessibilityLabel("\(place.activation.name), \(detail). Mă interesează")
            if let choice, steps.count > 1 {
                Toggle("Doar într-un interval", isOn: Binding(
                    get: { choice.window != nil },
                    set: { interests.setWindow($0 ? defaultWindow : nil, for: place.id) }
                ))
                .textRole(.body)
                .tint(Theme.brand)
                if let window = choice.window {
                    HStack(spacing: Theme.Space.s) {
                        timePicker("De la", selection: window.lowerBound, among: Array(steps.dropLast())) { start in
                            let end = window.upperBound > start ? window.upperBound : later(than: start)
                            interests.setWindow(start...end, for: place.id)
                        }
                        Text("până la")
                        timePicker("Până la", selection: window.upperBound, among: steps.filter { $0 > window.lowerBound }) {
                            interests.setWindow(window.lowerBound...$0, for: place.id)
                        }
                        Spacer(minLength: 0)
                    }
                    .textRole(.body)
                } else {
                    Text("Oricând în seara asta").textRole(.body).foregroundStyle(Theme.secondaryText)
                }
            }
        }
        .padding(.vertical, Theme.Space.m)
        // Comutatorul are un contur care altfel e tăiat de marginea listei.
        .padding(.trailing, Theme.Space.xs)
    }

    private var detail: String {
        let brand = place.brand.flatMap { $0.caseInsensitiveCompare(place.activation.name) == .orderedSame ? nil : $0 }
        return ([brand, zoneName].compactMap(\.self) + [crowd].compactMap(\.self)).joined(separator: " · ")
    }

    /// Prima oră a serii, până la un ceas mai târziu.
    private var defaultWindow: ClosedRange<Date>? {
        steps.first.map { $0...later(than: $0) }
    }

    private func later(than start: Date) -> Date {
        steps.first { $0 >= start.addingTimeInterval(3600) } ?? steps.last ?? start
    }

    private func timePicker(
        _ title: String, selection: Date, among options: [Date], set: @escaping (Date) -> Void
    ) -> some View {
        Picker(title, selection: Binding(get: { selection }, set: set)) {
            ForEach(options, id: \.self) { Text($0.clockText).tag($0) }
        }
        .pickerStyle(.menu)
        .tint(Theme.brand)
        .accessibilityLabel(title)
    }
}
