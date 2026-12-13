import SwiftUI

/// Explică la ce folosește localizarea și cere permisiunea, în doi pași: „Când folosești aplicația”, apoi
/// „Întotdeauna”. Spune ce primește omul, ce se trimite și ce nu se trimite, are o singură acțiune principală,
/// care deschide fereastra sistemului, și o cale la vedere de a refuza.
struct LocationPermissionView: View {
    @Environment(LocationPermission.self) private var permission
    /// Nil când aplicația nu urmărește nimic: fără server sau cu funcția oprită.
    @Environment(LocationEngine.self) private var engine: LocationEngine?
    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: Theme.Space.s) {
                steps
                Spacer(minLength: 0)
                RoundIconButton(symbol: Symbol.close, label: "Închide") { dismiss() }
            }
            .padding(.leading, Theme.gutter)
            .padding(.trailing, Theme.gutter - Theme.Space.s)
            .padding(.top, Theme.Space.m)
            ScrollView {
                VStack(alignment: .leading, spacing: Theme.Space.l) {
                    VStack(alignment: .leading, spacing: Theme.Space.s) {
                        Text(title).textRole(.title).accessibilityAddTraits(.isHeader)
                        Text(intro).textRole(.body).foregroundStyle(Theme.secondaryText)
                    }
                    switch permission.access {
                    case .refused: settingsSteps
                    case .restricted: EmptyView()
                    case .notAsked: firstStepPoints
                    case .whileUsing, .always: secondStepPoints
                    }
                }
                .screenGutter()
                .padding(.vertical, Theme.Space.m)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            actions
        }
        .background(Theme.background)
        .foregroundStyle(Theme.text)
        .presentationBackground(Theme.background)
        .presentationDragIndicator(.visible)
    }

    // MARK: Pașii

    /// Pasul la care a ajuns vizitatorul: 1 până acordă „Când folosești aplicația”, 2 până acordă „Întotdeauna”, apoi 3.
    private var currentStep: Int {
        switch permission.access {
        case .notAsked, .refused, .restricted: 1
        case .whileUsing: 2
        case .always: 3
        }
    }

    private var steps: some View {
        HStack(spacing: Theme.Space.s) {
            step(1, "Când folosești aplicația")
            Rectangle().fill(Theme.line).frame(width: Theme.Space.l, height: 1).accessibilityHidden(true)
            step(2, "Întotdeauna")
        }
        .accessibilityElement(children: .combine)
    }

    /// Pasul curent e plin, cel acordat are bifă, cel care urmează e doar un contur: se deosebesc și fără culoare.
    private func step(_ number: Int, _ name: String) -> some View {
        let isDone = number < currentStep
        let isCurrent = number == currentStep
        return HStack(spacing: Theme.Space.xs) {
            Image(systemName: isDone ? Symbol.done : "\(number).circle\(isCurrent ? ".fill" : "")")
                .font(Theme.TextRole.lead.font)
                .foregroundStyle(isDone || isCurrent ? Theme.brand : Theme.outline)
            Text(name)
                .font(Theme.TextRole.label.font.weight(isCurrent ? .semibold : .medium))
                .foregroundStyle(isCurrent || isDone ? Theme.text : Theme.secondaryText)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
        }
        .dynamicTypeSize(...DynamicTypeSize.xLarge)
        .accessibilityLabel("Pasul \(number), \(name)\(isDone ? ", acordat" : isCurrent ? ", pasul curent" : "")")
    }

    private var title: String {
        switch permission.access {
        case .notAsked: "Vezi pe hartă unde ești"
        case .whileUsing: "Timpul se numără și cu telefonul în buzunar"
        case .always: "Localizarea e pornită"
        case .refused: "Localizarea e oprită"
        case .restricted: "Localizarea e blocată"
        }
    }

    private var intro: String {
        switch permission.access {
        case .notAsked:
            "Poți folosi biletul, programul și harta și fără localizare. O poți opri oricând din Configurări."
        case .whileUsing, .always:
            "„Întotdeauna” lucrează doar în zilele evenimentului. O poți opri oricând din Configurări."
        case .refused:
            "Harta, biletul și programul merg la fel și fără ea. Ca să vezi unde ești pe hartă, schimbă alegerea în Configurări:"
        case .restricted:
            "Localizarea este blocată de restricțiile acestui telefon. Harta, biletul și programul merg la fel și fără ea."
        }
    }

    // MARK: Ce primești, ce se trimite, ce nu se trimite

    @ViewBuilder private var firstStepPoints: some View {
        point(Symbol.received, "Ce primești", "Vezi pe hartă unde ești, cât timp aplicația e deschisă.")
        if engine == nil {
            point(
                Symbol.notSent, "Ce nu se trimite",
                "Nimic: versiunea aceasta doar îți arată poziția pe hartă. Nu înregistrează și nu trimite locația.")
        } else {
            point(
                Symbol.sent, "Ce se trimite",
                "Zonele vizitate și poziții rare din incintă, fără numele tău. Organizatorul vede doar totaluri de grup, ca să știe de câți oameni are nevoie la baruri și la intrări.")
            point(Symbol.notSent, "Ce nu se trimite", "Numele tău și traseul continuu. Nimic în afara zilelor evenimentului.")
        }
    }

    @ViewBuilder private var secondStepPoints: some View {
        point(
            Symbol.inBackground, "Ce primești",
            "Timpul petrecut în zone se numără și cu telefonul în buzunar, ca statisticile din „Al tău” să fie complete.")
        if engine == nil {
            point(
                Symbol.notSent, "Ce nu se trimite",
                "Nimic: versiunea aceasta doar îți arată poziția pe hartă. Nu înregistrează și nu trimite locația.")
        } else {
            point(
                Symbol.sent, "Ce se trimite în plus",
                "Cu bilet activ, în ziua evenimentului: cât de aproape ești, prin ce loc de pe drum treci și ora estimată a sosirii. Tot fără numele tău.")
            point(
                Symbol.notSent, "Ce nu se trimite",
                "Nimic în afara zilelor evenimentului. Organizatorul vede doar totaluri de grup, niciun om anume.")
        }
    }

    private func point(_ symbol: String, _ title: String, _ detail: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Theme.Space.m) {
            Image(systemName: symbol)
                .font(Theme.TextRole.lead.font)
                .foregroundStyle(Theme.brand)
                .frame(width: Theme.Space.xl)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 0) {
                Text(title).textRole(.heading)
                Text(detail).textRole(.body).foregroundStyle(Theme.secondaryText)
            }
        }
        .accessibilityElement(children: .combine)
    }

    /// După un refuz, fereastra sistemului nu mai apare: drumul trece prin Configurări.
    private var settingsSteps: some View {
        let lines = ["Atinge „Deschide Configurări”.", "Alege „Localizare”.", "Bifează „Când folosești aplicația”."]
        return VStack(alignment: .leading, spacing: 0) {
            ForEach(Array(lines.enumerated()), id: \.offset) { index, line in
                if index > 0 { Separator() }
                HStack(spacing: Theme.Space.m) {
                    Image(systemName: "\(index + 1).circle")
                        .font(Theme.TextRole.lead.font)
                        .foregroundStyle(Theme.secondaryText)
                        .accessibilityHidden(true)
                    Text(line).textRole(.body)
                }
                .frame(minHeight: Theme.hitTarget)
                .accessibilityElement(children: .combine)
                .accessibilityLabel("Pasul \(index + 1). \(line)")
            }
        }
        .rowCard()
    }

    // MARK: Acțiunile

    @ViewBuilder
    private var actions: some View {
        VStack(spacing: Theme.Space.xs) {
            if permission.isApproximate, permission.access.showsPosition {
                note("Pornește „Localizare precisă” în Configurări, altfel zonele nu se pot distinge.")
            }
            switch permission.access {
            case .notAsked:
                Button("Continuă") { permission.requestWhileUsing() }.buttonStyle(.primary)
                Button("Nu acum") { dismiss() }.buttonStyle(.link)
            case .whileUsing(canAskForAlways: true):
                Button("Continuă") { permission.requestAlways() }.buttonStyle(.primary)
                if permission.isApproximate {
                    Button("Deschide Configurări", action: openSettings).buttonStyle(.link)
                } else {
                    Button("Rămâi la „Când folosești aplicația”") { dismiss() }.buttonStyle(.link)
                }
            case .whileUsing(canAskForAlways: false):
                note("Pentru „Întotdeauna”, alege „Localizare” în Configurări.")
                settingsButton
                Button("Rămâi la „Când folosești aplicația”") { dismiss() }.buttonStyle(.link)
            case .refused:
                settingsButton
                Button("Continuă fără localizare") { dismiss() }.buttonStyle(.link)
            case .restricted:
                Button("Continuă fără localizare") { dismiss() }.buttonStyle(.secondary)
            case .always:
                Button(action: openSettings) { Label("Deschide Configurări", systemImage: Symbol.settings) }
                    .buttonStyle(.secondary)
            }
        }
        .screenGutter()
        .padding(.vertical, Theme.Space.m)
        .frame(maxWidth: .infinity)
        .background(Theme.background)
    }

    private func note(_ text: String) -> some View {
        Text(text)
            .textRole(.body)
            .foregroundStyle(Theme.secondaryText)
            .multilineTextAlignment(.center)
            .padding(.bottom, Theme.Space.s)
    }

    private var settingsButton: some View {
        Button(action: openSettings) { Label("Deschide Configurări", systemImage: Symbol.settings) }
            .buttonStyle(.primary)
    }

    private func openSettings() {
        if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
    }
}
