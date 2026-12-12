import SwiftUI

struct SettingsView: View {
    let model: SensorModel
    @Environment(\.dismiss) private var dismiss
    @State private var address = ""
    @State private var key = ""
    @State private var confirmReset = false

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("192.168.1.42", text: $address)
                        .keyboardType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .onSubmit { model.address = address }
                } header: {
                    Text("Adresa Raspberry Pi")
                } footer: {
                    Text(model.data != nil && !model.isLost ? "Conectat." : "Pi-ul nu răspunde la această adresă.")
                }

                Section {
                    if model.found.isEmpty {
                        Label("Caut senzori în rețea…", systemImage: "antenna.radiowaves.left.and.right")
                            .foregroundStyle(Theme.secondaryText)
                    }
                    ForEach(model.found) { pi in
                        Button {
                            model.address = pi.address
                            address = pi.address
                        } label: {
                            HStack {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(pi.sensorId.isEmpty ? pi.name : pi.sensorId)
                                        .foregroundStyle(Theme.text)
                                    Text(pi.address)
                                        .font(.caption)
                                        .foregroundStyle(Theme.secondaryText)
                                }
                                Spacer()
                                if pi.address == model.address {
                                    Image(systemName: "checkmark")
                                        .foregroundStyle(Theme.open)
                                }
                            }
                        }
                        .accessibilityLabel("\(pi.sensorId), \(pi.address)\(pi.address == model.address ? ", ales" : "")")
                    }
                } header: {
                    Text("Găsite în rețea")
                } footer: {
                    Text("Aplicația se leagă singură la senzorul găsit când adresa de mai sus nu răspunde.")
                }

                Section {
                    SecureField("xxxx-xxxx-xxxx", text: $key)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .onChange(of: key) { model.key = key }
                } header: {
                    Text("Cheia pentru reglaje")
                } footer: {
                    if model.keyRejected {
                        Text("Pi-ul a refuzat schimbarea: cheia lipsește sau e greșită.")
                            .foregroundStyle(Theme.error)
                    } else {
                        Text("Fără ea poți doar citi. Pe Pi: sudo grep FESTFLOW_KEY /etc/festflow-sensor.env")
                    }
                }

                if let config = model.data?.cfg {
                    if config.mode == .gate { gate(config) } else { bar(config) }

                    Section {
                        Button("Resetează contoarele", role: .destructive) { confirmReset = true }
                    }
                }
            }
            .navigationTitle("Reglaje")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Gata") {
                        model.address = address
                        dismiss()
                    }
                }
            }
            .confirmationDialog("Ștergi cifrele numărate până acum?", isPresented: $confirmReset, titleVisibility: .visible) {
                Button("Resetează", role: .destructive) { Task { await model.reset() } }
            }
        }
        .onAppear {
            address = model.address
            key = model.key
        }
    }

    private func gate(_ config: SensorData.Config) -> some View {
        Section("Poartă") {
            slider("Lățimea trecerii", "gate_w", config.gateW, 300...1900, 50, metres)
            Toggle("Inversează intrare / ieșire", isOn: Binding(
                get: { config.gateSwap != 0 },
                set: { on in Task { await model.set("gate_swap", on ? "1" : "0") } }
            ))
        }
    }

    private func bar(_ config: SensorData.Config) -> some View {
        Section("Coadă la bar") {
            slider("Lățimea culoarului", "hw", config.hw, 200...2000, 50) { metres($0 * 2) }
            slider("Lungimea cozii urmărite", "len", config.len, 1000...6000, 250, metres)
            slider("Distanța până la tejghea", "spot", config.spot, 200...1200, 50, metres)
            slider("Reține omul oprit", "hold", config.hold, 10...300, 10) { "\($0) s" }
            slider("Timp pe comandă (estimat)", "svc", config.svc, 5...120, 5) { "\($0) s" }
        }
    }

    private func slider(
        _ title: String, _ key: String, _ value: Int, _ range: ClosedRange<Int>, _ step: Int,
        _ format: @escaping (Int) -> String
    ) -> some View {
        SettingSlider(title: title, value: value, range: range, step: step, format: format) { new in
            await model.set(key, String(new))
        }
    }

    private func metres(_ mm: Int) -> String {
        Format.metres(mm)
    }
}

/// Valoarea se trimite la Pi când se ia degetul de pe glisor.
private struct SettingSlider: View {
    let title: String
    let value: Int
    let range: ClosedRange<Int>
    let step: Int
    let format: (Int) -> String
    let commit: (Int) async -> Void

    @State private var draft: Double?

    var body: some View {
        let shown = Int(draft ?? Double(value))
        VStack(alignment: .leading) {
            LabeledContent(title, value: format(shown))
            Slider(
                value: Binding(get: { Double(shown) }, set: { draft = $0 }),
                in: Double(range.lowerBound)...Double(range.upperBound),
                step: Double(step)
            ) { editing in
                guard !editing, let new = draft else { return }
                Task {
                    await commit(Int(new))
                    draft = nil
                }
            }
            .accessibilityLabel(title)
        }
    }
}
