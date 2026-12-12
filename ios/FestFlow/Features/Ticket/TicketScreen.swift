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
        NavigationStack {
            ScrollView {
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
                .screenGutter()
                .padding(.top, Theme.Space.s)
                .padding(.bottom, Theme.Space.xl)
            }
            .scrollDismissesKeyboard(.interactively)
            .screenTitle("Bilet", isSampleData: model.isSampleData)
        }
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

    private static var illustrationSize: CGFloat { 150 }
    private static var fieldHeight: CGFloat { 50 }

    private var trimmedCode: String { code.trimmingCharacters(in: .whitespaces) }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            intro
            scanArea.padding(.top, Theme.Space.l)

            SectionTitle("Cod de pe bilet")
            codeField
            codeNote.padding(.top, Theme.Space.s)

            // Sub scanare și cod, ca la prima vedere să se vadă ambele căi: biletul pe care îl ai și cel pe care
            // îl poți cumpăra.
            if let showDiscover {
                SectionTitle("Nu ai încă bilet?")
                ListRow(
                    title: "Cumpără un bilet", subtitle: "Alege festivalul din aplicație.", titleRole: .heading,
                    symbol: Symbol.festivals, symbolTint: Theme.brand, showsDisclosure: true, action: showDiscover
                )
                .rowCard()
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

    /// Starea goală: desenul, ce lipsește și ce se poate face.
    private var intro: some View {
        VStack(spacing: Theme.Space.s) {
            Artwork(name: Illustration.noTicket, contentMode: .fit)
                .frame(width: Self.illustrationSize, height: Self.illustrationSize)
                .padding(.bottom, Theme.Space.s)
            Text("Încă nu ai bilet pe telefon")
                .textRole(.title)
                .accessibilityAddTraits(.isHeader)
            Text("Scanează codul QR de pe bilet sau scrie codul de sub el.")
                .textRole(.body)
                .foregroundStyle(Theme.secondaryText)
        }
        .multilineTextAlignment(.center)
        .frame(maxWidth: .infinity)
        .padding(.top, Theme.Space.l)
    }

    @ViewBuilder
    private var scanArea: some View {
        switch camera {
        case nil, .ready:
            Button(action: scan) { Label("Scanează biletul", systemImage: Symbol.scan) }
                .buttonStyle(.primary)
        case .cameraRefused:
            VStack(alignment: .leading, spacing: Theme.Space.xs) {
                Label("Camera e oprită", systemImage: Symbol.cameraOff).textRole(.heading)
                Text("Pornește accesul la cameră din Configurări sau scrie codul mai jos.")
                    .textRole(.body)
                    .foregroundStyle(Theme.secondaryText)
                Button("Deschide Configurări") {
                    if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
                }
                .buttonStyle(.secondary(isSmall: true))
                .padding(.top, Theme.Space.xs)
            }
            .card()
        case .unsupported:
            VStack(alignment: .leading, spacing: Theme.Space.xs) {
                Label("Scrie codul", systemImage: Symbol.cameraOff).textRole(.heading)
                Text("Scanarea nu merge pe acest dispozitiv. Codul e sub QR-ul de pe bilet.")
                    .textRole(.body)
                    .foregroundStyle(Theme.secondaryText)
            }
            .card()
        }
    }

    /// Câmpul și acțiunea lui, „Adaugă”, în același contur.
    private var codeField: some View {
        HStack(spacing: Theme.Space.s) {
            TextField("Codul de sub QR", text: $code)
                .font(Theme.TextRole.lead.font)
                .textInputAutocapitalization(.characters)
                .autocorrectionDisabled()
                .submitLabel(.done)
                .focused($isCodeFocused)
                .onSubmit { register(code) }
                .onChange(of: code) { message = nil }
                .accessibilityLabel("Cod de pe bilet")
            Button("Adaugă") { register(code) }
                .buttonStyle(.link(isLoading: isRegistering))
                .fixedSize()
                .disabled(isRegistering || trimmedCode.isEmpty)
                .accessibilityLabel(isRegistering ? "Se verifică biletul" : "Adaugă biletul")
        }
        .padding(.leading, Theme.Space.l)
        .padding(.trailing, Theme.Space.xs)
        .frame(minHeight: Self.fieldHeight)
        .background(Theme.surface, in: .rect(cornerRadius: Theme.Radius.control))
        .overlay {
            RoundedRectangle(cornerRadius: Theme.Radius.control)
                .strokeBorder(message == nil ? Theme.outline : Theme.error)
        }
    }

    @ViewBuilder
    private var codeNote: some View {
        if let message {
            Label(message, systemImage: Symbol.warning)
                .textRole(.body)
                .foregroundStyle(Theme.error)
        } else if model.isOffline {
            Text("Pentru demo, folosește \(Text(SampleFestivalService.ticketCode).fontWeight(.semibold).foregroundStyle(Theme.text)).")
                .textRole(.body)
                .foregroundStyle(Theme.secondaryText)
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

// MARK: - Cu bilet

private struct RegisteredTicketView: View {
    let ticket: Ticket
    let showLineUp: () -> Void
    @Environment(AppModel.self) private var model
    @State private var isConfirmingRemoval = false

    /// Latura codului QR. Marginea albă din jur e `Theme.Space.xl`, peste cele patru module cerute de standard.
    private static var codeSize: CGFloat { 148 }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            pass
            if let problem = model.ticketProblem {
                Label(problem, systemImage: Symbol.warning)
                    .textRole(.body)
                    .foregroundStyle(Theme.error)
                    .padding(.top, Theme.Space.m)
            }
            nextFavourite
            removal.padding(.top, Theme.Space.s)
        }
        .task(id: ticket) { await model.loadEvent() }
    }

    /// Biletul, ca un singur obiect: numele festivalului pe litera de afiș, datele și locul, apoi codul QR pe alb,
    /// tipul și codul biletului.
    private var pass: some View {
        VStack(spacing: 0) {
            VStack(alignment: .leading, spacing: Theme.Space.m) {
                WrappedPoster(ticket.eventName, role: .title)
                if let event = model.event.value, let first = event.nights.first, let last = event.nights.last {
                    // Când data și locul nu mai încap alături, trec unul sub altul, întregi, în loc să rupă cuvintele.
                    ViewThatFits(in: .horizontal) {
                        HStack {
                            Text(festivalDateRange(from: first.date, to: last.date)).monospacedDigit()
                            Spacer(minLength: Theme.Space.m)
                            Text(event.venue)
                        }
                        VStack(alignment: .leading, spacing: Theme.Space.xs) {
                            Text(festivalDateRange(from: first.date, to: last.date)).monospacedDigit()
                            Text(event.venue)
                        }
                    }
                    .textRole(.heading)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding([.top, .horizontal], Theme.Space.xl)
            .padding(.bottom, Theme.Space.l)

            TicketPerforation()

            VStack(spacing: Theme.Space.m) {
                QRCodeView(text: ticket.code)
                    .frame(width: Self.codeSize, height: Self.codeSize)
                    .padding(Theme.Space.xl)
                    .background(Theme.codeBackground, in: .rect(cornerRadius: Theme.Radius.inner))
                VStack(spacing: 0) {
                    // Tipul biletului, când a fost cumpărat din aplicație; un cod adăugat de mână nu-l spune.
                    Text(ticket.offerName ?? "Cu bilet").textRole(.heading)
                    Text(ticket.code)
                        .textRole(.time)
                        .opacity(0.72)
                        .textSelection(.enabled)
                }
                .multilineTextAlignment(.center)
            }
            .frame(maxWidth: .infinity)
            .padding(.top, Theme.Space.l)
            .padding([.bottom, .horizontal], Theme.Space.xl)
        }
        .foregroundStyle(Theme.onBrand)
        .background(
            LinearGradient(colors: [Theme.brand, Theme.brandEnd], startPoint: .topLeading, endPoint: .bottomTrailing),
            in: .rect(cornerRadius: Theme.Radius.card)
        )
        .accessibilityElement(children: .contain)
    }

    /// Primul favorit după oră, nu după preferință: spune când trebuie să fii acolo. Fără favoriți, îndemnul de a alege.
    @ViewBuilder
    private var nextFavourite: some View {
        if let night = model.event.value?.nights.first(where: { $0.performances.contains { model.isFavourite($0.artist) } }),
           let set = night.performances.first(where: { model.isFavourite($0.artist) }) {
            SectionTitle("Primul tău favorit")
            ListRow(
                title: set.artist.name, subtitle: "seara de \(night.date.weekdayName), \(set.start.clockText)",
                titleRole: .heading, symbol: Symbol.favouriteOn, symbolTint: Theme.brand, showsDisclosure: true,
                action: showLineUp
            )
            .rowCard()
            .accessibilityHint("Deschide programul")
        } else if model.favouriteIDs.isEmpty || model.event.value != nil {
            Button("Alege artiștii favoriți", action: showLineUp)
                .buttonStyle(.primary)
                .padding(.top, Theme.Space.xl)
        } else if case .failed(let message) = model.event {
            // Are favoriți, dar programul nu a venit: îndemnul de a alege ar părea că s-au pierdut.
            LoadFailureView(title: "Programul nu s-a încărcat", message: message) { await model.loadEvent() }
        } else {
            LoadingView(label: "Se încarcă programul") {
                VStack(alignment: .leading, spacing: Theme.Space.s) {
                    LoadingLine(width: 140).padding(.top, Theme.Space.xl)
                    LoadingCard(showsButton: false)
                }
            }
        }
    }

    private var removal: some View {
        Button("Elimină biletul de pe telefon") { isConfirmingRemoval = true }
            .buttonStyle(.destructiveLink)
            .frame(maxWidth: .infinity)
            .confirmationDialog(
                "Elimini biletul?", isPresented: $isConfirmingRemoval, titleVisibility: .visible
            ) {
                Button("Elimină biletul", role: .destructive) { model.removeTicket() }
                Button("Renunță", role: .cancel) {}
            } message: {
                Text("Se șterge de pe telefon împreună cu lista de favoriți. Îl poți adăuga din nou cu același cod.")
            }
    }
}

// MARK: - Litera de afiș pe mai multe rânduri

/// Numele festivalului cu litera de afiș, pe rânduri strânse. Un `Text` obișnuit le-ar lăsa rarefiate, iar
/// `StackedPoster` pune fiecare cuvânt pe rândul lui. Aici cuvintele se rup unde se termină rândul, la orice
/// mărime a textului.
private struct WrappedPoster: View {
    let text: String
    let role: Theme.PosterRole
    @Environment(\.posterScale) private var scale

    init(_ text: String, role: Theme.PosterRole) {
        self.text = text
        self.role = role
    }

    var body: some View {
        WordRows(lineSpacing: -role.size * scale * Theme.Poster.lineTightening, wordSpacing: Theme.Space.s) {
            ForEach(Array(text.split(separator: " ").enumerated()), id: \.offset) { _, word in
                Text(word)
                    .poster(role)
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
