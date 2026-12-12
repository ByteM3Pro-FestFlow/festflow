import SwiftUI

/// Explică la ce folosește localizarea și cere permisiunea, pas cu pas.
struct LocationPermissionView: View {
    @Environment(LocationPermission.self) private var permission
    /// Nil când aplicația nu urmărește nimic: fără server sau cu funcția oprită.
    @Environment(LocationEngine.self) private var engine: LocationEngine?
    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 28) {
                    Text("Poți folosi biletul, programul și harta și fără localizare. O poți opri oricând din Setări.")
                        .foregroundStyle(Theme.secondaryText)

                    step(
                        1, "În timpul utilizării",
                        "Vezi pe hartă unde ești, cât timp aplicația e deschisă.",
                        isDone: permission.access.showsPosition
                    )
                    step(
                        2, "Întotdeauna",
                        "Timpul petrecut în zone se numără și cu telefonul în buzunar, doar în zilele evenimentului. Cu bilet activ, estimăm și când ajungi.",
                        isDone: permission.access == .always
                    )

                    VStack(alignment: .leading, spacing: Theme.Space.s) {
                        Text("Ce pleacă de pe telefon")
                            .font(.headline)
                        Text("Zonele vizitate și poziții rare din incintă, iar cu bilet activ, în ziua evenimentului, și cât de aproape ești și ora estimată a sosirii. Toate fără numele tău. Organizatorul vede doar totaluri de grup, ca să știe de câți oameni are nevoie la baruri și la intrări.")
                            .foregroundStyle(Theme.secondaryText)
                    }

                    if engine == nil {
                        Text("Versiunea aceasta doar îți arată poziția pe hartă. Nu înregistrează și nu trimite locația.")
                            .font(.callout.weight(.medium))
                    }
                }
                .padding(.horizontal, Theme.gutter)
                .padding(.vertical, Theme.Space.m)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .background(Theme.background)
            .foregroundStyle(Theme.text)
            .safeAreaInset(edge: .bottom) { actions }
            .navigationTitle("Localizarea")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Închide") { dismiss() }
                }
            }
        }
        .tint(Theme.ticketed)
    }

    private func step(_ number: Int, _ title: String, _ detail: String, isDone: Bool) -> some View {
        HStack(alignment: .top, spacing: 14) {
            Image(systemName: isDone ? "checkmark.circle.fill" : "\(number).circle")
                .font(.title2)
                .foregroundStyle(isDone ? Theme.open : Theme.secondaryText)
                .accessibilityLabel(isDone ? "Pasul \(number), acordat" : "Pasul \(number)")
            VStack(alignment: .leading, spacing: Theme.Space.xs) {
                Text(title).font(.headline)
                Text(detail).foregroundStyle(Theme.secondaryText)
            }
        }
        .accessibilityElement(children: .combine)
    }

    @ViewBuilder
    private var actions: some View {
        VStack(spacing: 10) {
            if permission.isApproximate, permission.access.showsPosition {
                note("Pornește „Localizare precisă” în Setări, altfel zonele nu se pot distinge.")
            }
            switch permission.access {
            case .notAsked:
                Button("Continuă") { permission.requestWhileUsing() }
                    .buttonStyle(PrimaryButtonStyle())
            case .whileUsing(canAskForAlways: true):
                Button("Permite „Întotdeauna”") { permission.requestAlways() }
                    .buttonStyle(PrimaryButtonStyle())
                if permission.isApproximate {
                    Button(action: openSettings) { textButtonLabel("Deschide Setări") }
                } else {
                    Button { dismiss() } label: { textButtonLabel("Rămâi la „În timpul utilizării”") }
                }
            case .whileUsing(canAskForAlways: false):
                note("Pentru „Întotdeauna”, alege „Localizare” în Setări.")
                settingsButton
            case .refused:
                note("Localizarea e oprită. O poți porni din Setări, la „Localizare”.")
                settingsButton
            case .restricted:
                note("Localizarea este blocată de restricțiile acestui telefon.")
            case .always:
                settingsButton
            }
        }
        .padding(.horizontal, Theme.gutter)
        .padding(.vertical, Theme.Space.m)
        .frame(maxWidth: .infinity)
        .background(Theme.background)
    }

    /// Înălțimea stă în etichetă, nu în jurul butonului: un `.frame` pus pe buton lărgește doar locul, nu și
    /// zona care răspunde la atingere, care rămânea cât rândul de text.
    private func textButtonLabel(_ title: LocalizedStringKey) -> some View {
        Text(title)
            .frame(minHeight: 44)
            .contentShape(.rect)
    }

    private func note(_ text: String) -> some View {
        Text(text)
            .font(.callout)
            .foregroundStyle(Theme.secondaryText)
            .multilineTextAlignment(.center)
    }

    private var settingsButton: some View {
        Button("Deschide Setări", action: openSettings)
            .buttonStyle(PrimaryButtonStyle())
    }

    private func openSettings() {
        if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
    }
}
