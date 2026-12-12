import SwiftUI

struct TicketScreen: View {
    let showLineUp: () -> Void
    @Environment(AppModel.self) private var model

    var body: some View {
        NavigationStack {
            ScrollView {
                Group {
                    if let ticket = model.ticket {
                        RegisteredTicketView(ticket: ticket, showLineUp: showLineUp)
                    } else {
                        TicketEntryView()
                    }
                }
                .padding(.horizontal, Theme.gutter)
                .padding(.vertical, 12)
            }
            .scrollDismissesKeyboard(.interactively)
            .background(Theme.background)
            .foregroundStyle(Theme.text)
            .navigationTitle("Bilet")
            .sampleDataToolbar(model.isSampleData)
        }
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
        VStack(alignment: .leading, spacing: 28) {
            Text("Adaugă biletul ca să vezi programul și să-ți alegi artiștii favoriți.")
                .foregroundStyle(Theme.secondaryText)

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
                } else if model.isSampleData {
                    Text("Pentru demo, folosește \(SampleFestivalService.ticketCode).")
                        .font(.callout)
                        .foregroundStyle(Theme.secondaryText)
                }

                Button { register(code) } label: {
                    if isRegistering {
                        ProgressView().tint(Theme.onAccent).accessibilityLabel("Se verifică biletul")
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

    private var scanArea: some View {
        VStack(spacing: 14) {
            Image(systemName: "qrcode.viewfinder")
                .font(.system(size: 64, weight: .light))
                .foregroundStyle(Theme.ticketed)
                .accessibilityHidden(true)

            switch camera {
            case nil, .ready:
                Button("Scanează codul QR", action: scan)
                    .buttonStyle(PrimaryButtonStyle())
            case .cameraRefused:
                Text("Aplicația nu are acces la cameră. Îl poți porni din Setări sau poți scrie codul mai jos.")
                    .multilineTextAlignment(.center)
                Button("Deschide Setări") {
                    if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
                }
                .frame(minHeight: 44)
            case .unsupported:
                Text("Scanarea nu merge pe acest dispozitiv. Scrie codul de pe bilet mai jos.")
                    .multilineTextAlignment(.center)
            }
        }
        .font(.callout)
        .padding(20)
        .frame(maxWidth: .infinity)
        .background(Theme.surface, in: .rect(cornerRadius: Theme.cornerRadius))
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

// MARK: - Cu bilet

private struct RegisteredTicketView: View {
    let ticket: Ticket
    let showLineUp: () -> Void
    @Environment(AppModel.self) private var model
    @State private var isConfirmingRemoval = false

    var body: some View {
        content.task(id: ticket) { await model.loadEvent() }
    }

    private var content: some View {
        VStack(spacing: 24) {
            VStack(spacing: 0) {
                VStack(alignment: .leading, spacing: 6) {
                    Text(ticket.eventName)
                        .font(.title.bold())
                    if let event = model.event.value, let first = event.nights.first, let last = event.nights.last {
                        Text("\(event.venue), \(first.date.shortDayText) – \(last.date.shortDayText)")
                            .font(.body.weight(.medium))
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(22)

                TicketPerforation()

                VStack(spacing: 14) {
                    QRCodeView(text: ticket.code)
                        .frame(width: 190, height: 190)
                        .padding(14)
                        .background(Theme.codeBackground, in: .rect(cornerRadius: 10))
                    Text(ticket.code)
                        .font(.body.monospaced().weight(.medium))
                        .textSelection(.enabled)
                }
                .padding(22)
            }
            .foregroundStyle(Theme.onAccent)
            .background(Theme.ticketed, in: .rect(cornerRadius: 20))

            Button(model.favouriteIDs.isEmpty ? "Alege artiștii favoriți" : "Vezi programul", action: showLineUp)
                .buttonStyle(PrimaryButtonStyle())

            Button("Elimină biletul de pe telefon", role: .destructive) { isConfirmingRemoval = true }
                .font(.callout)
                .foregroundStyle(Theme.error)
                .frame(minHeight: 44)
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
}
