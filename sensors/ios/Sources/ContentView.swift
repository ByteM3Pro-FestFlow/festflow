import SwiftUI

struct ContentView: View {
    let model: SensorModel
    @Environment(\.scenePhase) private var scenePhase
    @State private var showSettings = false
    /// Aplicația se redeschide pe fila folosită ultima dată.
    @AppStorage("screen") private var screen = Screen.count

    enum Screen: String {
        case count, sensors
    }

    var body: some View {
        TabView(selection: $screen) {
            page("Senzor") { CounterView(model: model, data: $0) }
                .tabItem { Label("Numărare", systemImage: "person.2.fill") }
                .tag(Screen.count)
            page("Ce văd senzorii") { SensorView(model: model, data: $0) }
                .tabItem { Label("Senzori", systemImage: "dot.radiowaves.left.and.right") }
                .tag(Screen.sensors)
        }
        .sheet(isPresented: $showSettings) { SettingsView(model: model) }
        .task(id: scenePhase) {
            if scenePhase == .active { await model.poll() }
        }
        .onChange(of: screen, initial: true) { model.fast = screen == .sensors }
    }

    /// Partea comună a filelor: legătura cu Pi-ul, starea senzorilor și reglajele.
    private func page<Content: View>(
        _ title: String, @ViewBuilder content: @escaping (SensorData) -> Content
    ) -> some View {
        NavigationStack {
            Group {
                if let data = model.data {
                    ScrollView {
                        VStack(spacing: 10) {
                            StatusRow(data: data, lost: model.isLost)
                            if model.isLost {
                                Warning(text: "Legătura cu Pi-ul s-a pierdut. Cifrele de mai jos sunt vechi.")
                            } else if model.keyRejected {
                                Warning(text: "Pi-ul a refuzat schimbarea. Scrie cheia în Reglaje.")
                            } else if !data.radar.ok && (!data.laser.mounted || !data.laser.ok) {
                                Warning(text: "Senzorii nu trimit date. Verifică cablajul.")
                            } else if data.uplink?.clock == "" {
                                Warning(text: "Ceasul Pi-ului nu e sincronizat: trecerile așteaptă pe Pi și nu pleacă la server.")
                            }
                            content(data)
                                .opacity(model.isLost ? 0.4 : 1)
                        }
                        .padding(.horizontal, Theme.gutter)
                        .padding(.bottom, 24)
                    }
                } else if model.isLost {
                    ContentUnavailableView {
                        Label("Nu pot ajunge la Raspberry Pi", systemImage: "wifi.exclamationmark")
                    } description: {
                        Text("Telefonul și Pi-ul trebuie să fie în aceeași rețea. Adresa încercată: \(model.address). Caut senzorul în rețea…")
                    } actions: {
                        Button("Schimbă adresa") { showSettings = true }
                            .buttonStyle(.bordered)
                    }
                } else {
                    ProgressView("Mă leg la senzor…")
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(Theme.background)
            .navigationTitle(title)
            .sampleDataToolbar(model.data?.sim == true)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Reglaje", systemImage: "slider.horizontal.3") { showSettings = true }
                }
            }
        }
    }
}

/// Fila Numărare: modul ales pe Pi și cifrele lui.
private struct CounterView: View {
    let model: SensorModel
    let data: SensorData

    var body: some View {
        VStack(spacing: 10) {
            Picker("Mod", selection: Binding(
                get: { data.cfg.mode },
                set: { new in Task { await model.set("mode", new.rawValue) } }
            )) {
                Text("Poartă").tag(SensorData.Mode.gate)
                Text("Coadă la bar").tag(SensorData.Mode.bar)
            }
            .pickerStyle(.segmented)

            if let gate = data.gate {
                GateView(gate: gate, config: data.cfg, laserMM: data.laser.mm)
            } else if let bar = data.bar {
                BarView(bar: bar, config: data.cfg)
            }
        }
    }
}

struct StatusRow: View {
    let data: SensorData
    let lost: Bool

    var body: some View {
        HStack(spacing: 6) {
            chip("Radar", ok: lost ? nil : data.radar.ok)
            if data.laser.mounted {
                chip("Laser", ok: lost ? nil : data.laser.ok)
            }
            chip("Server", ok: lost ? nil : data.uplink?.ok)
            Spacer(minLength: 0)
        }
    }

    private func chip(_ name: String, ok: Bool?) -> some View {
        HStack(spacing: 5) {
            Image(systemName: ok == nil ? "circle.dotted" : ok == true ? "checkmark.circle.fill" : "xmark.octagon.fill")
                .foregroundStyle(ok == nil ? Theme.secondaryText : ok == true ? Theme.open : Theme.error)
            Text(name)
        }
        .font(.caption)
        .foregroundStyle(Theme.secondaryText)
        .padding(.horizontal, 10)
        .padding(.vertical, 5)
        .overlay(Capsule().strokeBorder(Theme.line))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(name): \(ok == nil ? "fără informații" : ok == true ? "funcționează" : "nu răspunde")")
    }
}

struct Warning: View {
    let text: String

    var body: some View {
        Label(text, systemImage: "exclamationmark.triangle.fill")
            .font(.footnote.weight(.semibold))
            .foregroundStyle(Theme.error)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(10)
            .overlay(RoundedRectangle(cornerRadius: Theme.cornerRadius).strokeBorder(Theme.error))
    }
}
