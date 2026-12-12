import SwiftUI

struct TicketScreen: View {
    let showLineUp: () -> Void
    /// Deschide fila „Festivaluri”, de unde se cumpără un bilet.
    let showDiscover: () -> Void
    @Environment(AppModel.self) private var model
    /// Crește la fiecare bilet adăugat din acest ecran. Vibrația stă aici, nu pe formular: formularul dispare
    /// chiar în clipa în care biletul ajunge pe telefon.
    @State private var addedTickets = 0

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Theme.Space.xl) {
                ScreenHeader(title: "Bilet", isSampleData: model.isSampleData)
                // Unul peste altul, nu unul sub altul: cât durează trecerea, biletul nu împinge formularul în jos.
                ZStack(alignment: .top) {
                    if let ticket = model.ticket {
                        RegisteredTicketView(ticket: ticket, showLineUp: showLineUp)
                            // Intrarea o face `appears()`, și când biletul e adăugat aici, și când vizitatorul
                            // ajunge din cumpărare într-o filă abia deschisă; o tranziție ar dubla-o.
                            .appears()
                            .transition(.asymmetric(insertion: .identity, removal: .rise))
                    } else {
                        TicketEntryView(
                            showDiscover: FeatureFlags.ticketShop ? showDiscover : nil,
                            onAdded: { addedTickets += 1 }
                        )
                        .transition(.rise)
                    }
                }
                .motion(value: model.ticket)
            }
            .padding(.horizontal, Theme.gutter)
            .padding(.vertical, Theme.Space.m)
        }
        .scrollDismissesKeyboard(.interactively)
        .background(Theme.background)
        .foregroundStyle(Theme.text)
        .sensoryFeedback(Theme.Haptic.success, trigger: addedTickets)
    }
}

// MARK: - Fără bilet

private struct TicketEntryView: View {
    /// Deschide fila „Festivaluri”; nil cât magazinul de bilete e oprit.
    let showDiscover: (() -> Void)?
    let onAdded: () -> Void
    @Environment(AppModel.self) private var model
    @Environment(\.openURL) private var openURL
    @State private var code = ""
    @State private var message: String?
    /// Crește la fiecare cod refuzat, ca vibrația să vină și când același cod greșit e încercat din nou.
    @State private var failures = 0
    @State private var isRegistering = false
    @State private var isScanning = false
    @State private var camera: ScannerAvailability?
    @FocusState private var isCodeFocused: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.xxl) {
            scanArea

            // Imediat sub scanare, ca la prima vedere să se vadă ambele căi: biletul pe care îl ai și cel pe care
            // îl poți cumpăra. Codul scris de mână e rezerva scanării și poate sta mai jos.
            if let showDiscover { BuyTicketPrompt(showDiscover: showDiscover) }

            VStack(alignment: .leading, spacing: 10) {
                Text("Cod de pe bilet").font(.headline)
                TextField("Codul de sub QR", text: $code)
                    .font(.body.monospaced())
                    .textInputAutocapitalization(.characters)
                    .autocorrectionDisabled()
                    .submitLabel(.done)
                    .focused($isCodeFocused)
                    .onSubmit { register(code) }
                    .onChange(of: code) { message = nil }
                    .padding(.horizontal, 14)
                    .frame(minHeight: 50)
                    .background(Theme.surface, in: .rect(cornerRadius: Theme.cornerRadius))
                    .overlay {
                        RoundedRectangle(cornerRadius: Theme.cornerRadius)
                            .strokeBorder(message == nil ? Theme.line : Theme.error)
                    }
                    .accessibilityLabel("Cod de pe bilet")

                if let message {
                    Label(message, systemImage: "exclamationmark.circle")
                        .font(.callout)
                        .foregroundStyle(Theme.error)
                } else if model.isOffline {
                    Text("Pentru demo, folosește \(SampleFestivalService.ticketCode).")
                        .font(.callout)
                        .foregroundStyle(Theme.secondaryText)
                }

                Button { register(code) } label: {
                    if isRegistering {
                        ProgressView().tint(Theme.text).accessibilityLabel("Se verifică biletul")
                    } else {
                        Text("Adaugă biletul")
                    }
                }
                .buttonStyle(PrimaryButtonStyle())
                .disabled(isRegistering || code.trimmingCharacters(in: .whitespaces).isEmpty)
                .padding(.top, 6)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .sensoryFeedback(Theme.Haptic.failure, trigger: failures)
        .fullScreenCover(isPresented: $isScanning) {
            TicketScannerView { scanned in
                code = scanned
                register(scanned)
            }
        }
    }

    @ViewBuilder
    private var scanArea: some View {
        switch camera {
        case nil, .ready:
            Button(action: scan) {
                VStack(alignment: .leading, spacing: 34) {
                    Image(systemName: "qrcode.viewfinder")
                        .font(.system(size: 84, weight: .light))
                        .accessibilityHidden(true)
                    StackedPoster(lines: ["Scanează", "biletul"], size: 92)
                }
                .scanTile()
            }
            .buttonStyle(PressableStyle())
            .accessibilityLabel("Scanează biletul")
        case .cameraRefused:
            VStack(alignment: .leading, spacing: 14) {
                Text("Camera e oprită").poster(52, relativeTo: .largeTitle)
                Text("Pornește accesul la cameră din Setări sau scrie codul mai jos.").font(.body.weight(.medium))
                Button("Deschide Setări") {
                    if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
                }
                .font(.headline)
                .frame(minHeight: 44)
            }
            .scanTile()
        case .unsupported:
            VStack(alignment: .leading, spacing: 14) {
                Text("Scrie codul").poster(64, relativeTo: .largeTitle)
                Text("Scanarea nu merge pe acest dispozitiv. Codul e sub QR-ul de pe bilet.").font(.body.weight(.medium))
            }
            .scanTile()
        }
    }

    private func scan() {
        Task {
            let availability = await ScannerAvailability.prepare()
            camera = availability
            switch availability {
            case .ready: isScanning = true
            case .cameraRefused: break
            case .unsupported: isCodeFocused = true
            }
        }
    }

    private func register(_ code: String) {
        guard !isRegistering, !code.trimmingCharacters(in: .whitespaces).isEmpty else { return }
        isRegistering = true
        isCodeFocused = false
        Task {
            defer { isRegistering = false }
            do {
                try await model.registerTicket(code: code)
                onAdded()
            } catch {
                message = error.localizedDescription
                failures += 1
                AccessibilityNotification.Announcement(error.localizedDescription).post()
            }
        }
    }
}

extension View {
    fileprivate func scanTile() -> some View {
        foregroundStyle(Theme.onAccent)
            .padding(Theme.Space.xl)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.ticketed, in: .rect(cornerRadius: Theme.Radius.card))
    }
}

/// Pentru cine ajunge aici fără bilet: îl trimite la festivaluri, de unde și-l poate cumpăra.
private struct BuyTicketPrompt: View {
    let showDiscover: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            Text("Nu ai încă bilet?")
                .font(.headline)
                .accessibilityAddTraits(.isHeader)
            Text("Alege festivalul și ia-ți biletul din aplicație.")
                .font(.callout)
                .foregroundStyle(Theme.secondaryText)
            Button("Cumpără un bilet", action: showDiscover)
                .buttonStyle(SecondaryButtonStyle())
                .padding(.top, Theme.Space.xs)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

// MARK: - Cu bilet

private struct RegisteredTicketView: View {
    let ticket: Ticket
    let showLineUp: () -> Void
    @Environment(AppModel.self) private var model
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var isConfirmingRemoval = false

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.xl) {
            pass
            if let problem = model.ticketProblem {
                Label(problem, systemImage: "exclamationmark.circle")
                    .font(.callout)
                    .foregroundStyle(Theme.error)
            }
            nextFavourite
            removal
        }
        .task(id: ticket) { await model.loadEvent() }
    }

    private var pass: some View {
        VStack(spacing: 0) {
            VStack(alignment: .leading, spacing: 14) {
                StackedPoster(lines: ticket.eventName.split(separator: " ").map(String.init), size: 74)
                if let event = model.event.value, let first = event.nights.first, let last = event.nights.last {
                    // Când data și locul nu mai încap alături, trec unul sub altul, întregi, în loc să rupă cuvintele.
                    ViewThatFits(in: .horizontal) {
                        HStack {
                            Text(festivalDateRange(from: first.date, to: last.date))
                            Spacer()
                            Text(event.venue)
                        }
                        VStack(alignment: .leading, spacing: Theme.Space.xs) {
                            Text(festivalDateRange(from: first.date, to: last.date))
                            Text(event.venue)
                        }
                    }
                    .font(.headline)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 20)
            .padding(.vertical, 18)

            TicketPerforation()

            codeRowLayout {
                QRCodeView(text: ticket.code)
                    .frame(width: 132, height: 132)
                    .padding(Theme.Space.s)
                    .background(Theme.codeBackground, in: .rect(cornerRadius: Theme.Radius.inset))
                VStack(alignment: .leading, spacing: Theme.Space.xs) {
                    // Tipul biletului, când a fost cumpărat din aplicație; un cod adăugat de mână nu-l spune.
                    WrappedPoster(ticket.offerName ?? "Cu bilet", size: 34)
                    Text(ticket.code)
                        .font(.footnote.monospaced().weight(.semibold))
                        .textSelection(.enabled)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(20)
        }
        .foregroundStyle(Theme.onAccent)
        .background(Theme.ticketed, in: .rect(cornerRadius: Theme.Radius.card))
    }

    /// Lângă QR, codul biletului ar ajunge la mărimile de accesibilitate rupt pe trei rânduri: acolo trece sub QR,
    /// cu toată lățimea biletului.
    private var codeRowLayout: AnyLayout {
        typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: Theme.Space.l))
            : AnyLayout(HStackLayout(alignment: .bottom, spacing: Theme.Space.l))
    }

    /// Primul favorit după oră, nu după preferință: spune când trebuie să fii acolo. Fără favoriți, îndemnul de a alege.
    @ViewBuilder
    private var nextFavourite: some View {
        if let night = model.event.value?.nights.first(where: { $0.performances.contains { model.isFavourite($0.artist) } }),
           let set = night.performances.first(where: { model.isFavourite($0.artist) }) {
            Button(action: showLineUp) {
                HStack(spacing: Theme.Space.m) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Primul tău favorit").font(.headline).foregroundStyle(Theme.secondaryText)
                        Text(set.artist.name).poster(54, relativeTo: .largeTitle).multilineTextAlignment(.leading)
                        Text("seara de \(night.date.weekdayName), \(set.start.clockText)")
                            .font(.body.monospacedDigit())
                    }
                    Spacer(minLength: 0)
                    Image(systemName: "chevron.right")
                        .font(.title3.weight(.bold))
                        .foregroundStyle(Theme.secondaryText)
                }
            }
            .buttonStyle(PressableStyle())
            .accessibilityElement(children: .combine)
            .accessibilityHint("Deschide programul")
        } else if model.favouriteIDs.isEmpty || model.event.value != nil {
            Button("Alege artiștii favoriți", action: showLineUp).buttonStyle(PrimaryButtonStyle())
        } else if case .failed(let message) = model.event {
            // Are favoriți, dar programul nu a venit: îndemnul de a alege ar părea că s-au pierdut.
            LoadFailureView(message: message) { await model.loadEvent() }
        } else {
            ProgressView("Se încarcă programul").frame(maxWidth: .infinity)
        }
    }

    private var removal: some View {
        Button("Elimină biletul de pe telefon", role: .destructive) { isConfirmingRemoval = true }
            .font(.callout)
            .foregroundStyle(Theme.secondaryText)
            .frame(maxWidth: .infinity, minHeight: 44)
            .confirmationDialog(
                "Elimini biletul?", isPresented: $isConfirmingRemoval, titleVisibility: .visible
            ) {
                Button("Elimină biletul", role: .destructive) { model.removeTicket() }
                Button("Păstrează", role: .cancel) {}
            } message: {
                Text("Se șterge de pe telefon împreună cu lista de favoriți. Îl poți adăuga din nou cu același cod.")
            }
    }
}

// MARK: - Litera de afiș pe mai multe rânduri

/// Tipul biletului cu litera de afiș, pe rânduri la fel de strânse ca numele festivalului de deasupra. Un `Text`
/// obișnuit le-ar lăsa rarefiate; `StackedPoster` pune fiecare cuvânt pe rândul lui și ar lăsa „+” singur în
/// „General Access + Camping”. Aici cuvintele se rup unde se termină rândul, la orice mărime a textului.
private struct WrappedPoster: View {
    let text: String
    let size: CGFloat
    @Environment(\.posterScale) private var scale

    init(_ text: String, size: CGFloat) {
        self.text = text
        self.size = size
    }

    var body: some View {
        WordRows(lineSpacing: -size * scale * Theme.Poster.lineTightening, wordSpacing: Theme.Space.s) {
            ForEach(Array(text.split(separator: " ").enumerated()), id: \.offset) { _, word in
                Text(word)
                    .poster(size)
                    .lineLimit(1)
                    // Doar un cuvânt mai lat decât tot rândul se strânge, cât să nu fie tăiat.
                    .minimumScaleFactor(0.7)
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(text)
    }
}

/// Așază cuvintele unul după altul și trece pe rândul următor când nu mai încap.
private struct WordRows: Layout {
    let lineSpacing: CGFloat
    let wordSpacing: CGFloat

    private struct Row {
        var items: [(index: Int, size: CGSize)] = []
        var width: CGFloat = 0
        var height: CGFloat = 0
    }

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let rows = rows(of: subviews, width: proposal.width)
        let height = rows.map(\.height).reduce(0, +) + lineSpacing * CGFloat(max(rows.count - 1, 0))
        return CGSize(width: rows.map(\.width).max() ?? 0, height: max(height, 0))
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var y = bounds.minY
        for row in rows(of: subviews, width: bounds.width) {
            var x = bounds.minX
            for item in row.items {
                subviews[item.index].place(at: CGPoint(x: x, y: y), proposal: ProposedViewSize(item.size))
                x += item.size.width + wordSpacing
            }
            y += row.height + lineSpacing
        }
    }

    private func rows(of subviews: Subviews, width: CGFloat?) -> [Row] {
        let available = width ?? .infinity
        var rows: [Row] = []
        var row = Row()
        for index in subviews.indices {
            var size = subviews[index].sizeThatFits(.unspecified)
            if size.width > available {
                size = subviews[index].sizeThatFits(ProposedViewSize(width: available, height: nil))
            }
            if !row.items.isEmpty, row.width + wordSpacing + size.width > available {
                rows.append(row)
                row = Row()
            }
            row.width += (row.items.isEmpty ? 0 : wordSpacing) + size.width
            row.height = max(row.height, size.height)
            row.items.append((index, size))
        }
        if !row.items.isEmpty { rows.append(row) }
        return rows
    }
}
