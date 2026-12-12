import SwiftUI

struct TicketScreen: View {
    let showLineUp: () -> Void
    /// Deschide fila „Festivaluri”, de unde se cumpără un bilet.
    let showDiscover: () -> Void
    @Environment(AppModel.self) private var model

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Theme.Space.xl) {
                ScreenHeader(title: "Bilet", isSampleData: model.isSampleData)
                if let ticket = model.ticket {
                    RegisteredTicketView(ticket: ticket, showLineUp: showLineUp)
                } else {
                    TicketEntryView()
                    if FeatureFlags.ticketShop {
                        // Aceeași distanță ca între scanare și cod, ca să se citească drept a treia cale, nu ca parte din cod.
                        BuyTicketPrompt(showDiscover: showDiscover).padding(.top, Theme.Space.s)
                    }
                }
            }
            .padding(.horizontal, Theme.gutter)
            .padding(.vertical, Theme.Space.m)
        }
        .scrollDismissesKeyboard(.interactively)
        .background(Theme.background)
        .foregroundStyle(Theme.text)
    }
}

// MARK: - Fără bilet

private struct TicketEntryView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.openURL) private var openURL
    @State private var code = ""
    @State private var message: String?
    @State private var isRegistering = false
    @State private var isScanning = false
    @State private var camera: ScannerAvailability?
    @FocusState private var isCodeFocused: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.xxl) {
            scanArea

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
            .buttonStyle(.plain)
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
            } catch {
                message = error.localizedDescription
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
                    HStack {
                        Text(festivalDateRange(from: first.date, to: last.date))
                        Spacer()
                        Text(event.venue)
                    }
                    .font(.headline)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 20)
            .padding(.vertical, 18)

            TicketPerforation()

            HStack(alignment: .bottom, spacing: Theme.Space.l) {
                QRCodeView(text: ticket.code)
                    .frame(width: 132, height: 132)
                    .padding(Theme.Space.s)
                    .background(Theme.codeBackground, in: .rect(cornerRadius: Theme.Radius.inset))
                VStack(alignment: .leading, spacing: Theme.Space.xs) {
                    // Tipul biletului, când a fost cumpărat din aplicație; un cod adăugat de mână nu-l spune.
                    Text(ticket.offerName ?? "Cu bilet")
                        .poster(34)
                        .lineLimit(3)
                        .minimumScaleFactor(0.7)
                    Text(ticket.code)
                        .font(.footnote.monospaced().weight(.semibold))
                        .textSelection(.enabled)
                }
                Spacer(minLength: 0)
            }
            .padding(20)
        }
        .foregroundStyle(Theme.onAccent)
        .background(Theme.ticketed, in: .rect(cornerRadius: Theme.Radius.card))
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
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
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
