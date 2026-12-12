import SwiftUI

// Mișcarea și vibrațiile aplicației, într-un singur loc. Ecranele nu își scriu propriile durate, arcuri sau
// tranziții: le iau de aici, deci o altă direcție vizuală înseamnă alte valori în acest fișier.
//
// Regulile vin din ghidurile Apple (Human Interface Guidelines: Motion, Playing haptics, Accessibility):
// mișcarea are un rost, e scurtă și precisă, nu ține omul în loc și nu e singurul fel în care se transmite
// ceva. Cu „Reducere mișcare” pornit, tot ce se mișcă devine o estompare scurtă; piesele de mai jos fac asta
// singure, ca ecranele să nu aibă de verificat nimic.

extension Theme {
    /// Duratele și arcurile.
    nonisolated enum Motion {
        /// Răspunsul la o atingere: un buton apăsat, o stea bifată.
        static let quick = Animation.easeOut(duration: 0.18)
        /// Schimbări de stare într-un ecran: o selecție, un conținut care îl înlocuiește pe altul.
        static let standard = Animation.snappy(duration: 0.3)
        /// Momente rare, care merită observate: biletul tocmai cumpărat.
        static let emphasized = Animation.spring(duration: 0.55, bounce: 0.25)
        /// Ce rămâne cu „Reducere mișcare”: o estompare, fără deplasare și fără arc.
        static let reduced = Animation.easeOut(duration: 0.2)

        /// Intrarea elementelor unui ecran, unul după altul.
        static let entrance = Animation.easeOut(duration: 0.35)
        /// Decalajul dintre două elemente care intră pe rând.
        static let stagger: Double = 0.05
        /// După atâtea elemente, restul intră odată: lista nu se lasă așteptată.
        static let staggerLimit = 6
        /// De unde urcă un element care intră.
        static let entranceOffset: CGFloat = 14

        /// Cât se micșorează un buton sau un card apăsat.
        static let pressedScale: CGFloat = 0.97
        /// Cât se estompează un buton sau un card apăsat.
        static let pressedOpacity: Double = 0.8
        /// Cât se estompează un card care nu poate fi apăsat acum.
        static let disabledOpacity: Double = 0.5

        /// Animația potrivită pentru setarea „Reducere mișcare”, pentru schimbările pornite din cod:
        /// `withAnimation(Theme.Motion.resolved(reduced: reduceMotion)) { … }`.
        static func resolved(_ animation: Animation = standard, reduced: Bool) -> Animation {
            reduced ? self.reduced : animation
        }

        /// Pulsul unui conținut care încă se încarcă.
        static let pulse = Animation.easeInOut(duration: 0.9).repeatForever(autoreverses: true)
        static let pulseOpacity: Double = 0.45
    }

    /// Vibrațiile, după sensul lor din ghidurile Apple. Se pun cu `.sensoryFeedback(Theme.Haptic.…, trigger:)`.
    nonisolated enum Haptic {
        /// O valoare care se schimbă: seara aleasă, tipul de bilet, o stea.
        static var selection: SensoryFeedback { .selection }
        /// O acțiune importantă s-a încheiat cu bine: biletul a fost cumpărat sau adăugat.
        static var success: SensoryFeedback { .success }
        /// Ceva nu a mers: codul e greșit, comanda nu a trecut.
        static var failure: SensoryFeedback { .error }
        /// Un element care se așază la locul lui: un favorit mutat în listă.
        static var settle: SensoryFeedback { .impact(flexibility: .rigid) }
    }
}

extension View {
    /// Animă schimbările care țin de `value`, cu estompare în loc de mișcare când omul a cerut mai puțină.
    /// Nu se pune în jurul conținutului care sosește la pornire: ar anima și așezarea lui în pagină,
    /// cu text care se rearanjează sub ochi. Acolo se folosește `appears(order:)` pe elemente.
    func motion<Value: Equatable>(_ animation: Animation = Theme.Motion.standard, value: Value) -> some View {
        modifier(MotionModifier(animation: animation, value: value))
    }

    /// Intrarea unui element la apariția ecranului: urcă puțin și se limpezește. `order` îl decalează față de
    /// cele dinainte. Se întâmplă o singură dată, nu la fiecare întoarcere în ecran.
    func appears(order: Int = 0) -> some View {
        modifier(Appearing(order: order))
    }

    /// Pentru conținutul care ține locul celui adevărat cât se încarcă: forme gri care pulsează ușor.
    func loadingPlaceholder() -> some View {
        modifier(LoadingPlaceholder())
    }

    /// Starea apăsată a unui buton scris de mână: se micșorează puțin și se estompează.
    func pressed(_ isPressed: Bool) -> some View {
        modifier(Pressed(isPressed: isPressed))
    }
}

private struct MotionModifier<Value: Equatable>: ViewModifier {
    let animation: Animation
    let value: Value
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func body(content: Content) -> some View {
        content.animation(Theme.Motion.resolved(animation, reduced: reduceMotion), value: value)
    }
}

private struct Appearing: ViewModifier {
    let order: Int
    @State private var isVisible = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func body(content: Content) -> some View {
        content
            .opacity(isVisible ? 1 : 0)
            .offset(y: isVisible || reduceMotion ? 0 : Theme.Motion.entranceOffset)
            .onAppear {
                guard !isVisible else { return }
                let delay = Double(min(order, Theme.Motion.staggerLimit)) * Theme.Motion.stagger
                withAnimation(Theme.Motion.resolved(Theme.Motion.entrance, reduced: reduceMotion).delay(delay)) { isVisible = true }
            }
    }
}

private struct LoadingPlaceholder: ViewModifier {
    @State private var isDimmed = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func body(content: Content) -> some View {
        content
            .redacted(reason: .placeholder)
            .opacity(isDimmed ? Theme.Motion.pulseOpacity : 1)
            .accessibilityHidden(true)
            .onAppear {
                // Un puls care se repetă la nesfârșit este exact mișcarea pe care setarea o oprește.
                guard !reduceMotion else { return }
                withAnimation(Theme.Motion.pulse) { isDimmed = true }
            }
    }
}

private struct Pressed: ViewModifier {
    let isPressed: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func body(content: Content) -> some View {
        content
            .scaleEffect(isPressed && !reduceMotion ? Theme.Motion.pressedScale : 1)
            .opacity(isPressed ? Theme.Motion.pressedOpacity : 1)
            .animation(Theme.Motion.quick, value: isPressed)
    }
}

/// Un card sau un rând întreg care se apasă: aceeași stare apăsată ca la butoane, fără alt decor.
struct PressableStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .contentShape(.rect)
            .pressed(configuration.isPressed)
            // Un card care nu răspunde trebuie să și arate așa.
            .opacity(isEnabled ? 1 : Theme.Motion.disabledOpacity)
    }
}

extension AnyTransition {
    /// Un conținut care îl înlocuiește pe altul: urcă puțin și se limpezește. Cu „Reducere mișcare”, doar estompare.
    static var rise: AnyTransition { AnyTransition(RiseTransition()) }
    /// Un element mic care apare pe loc: o bifă, o etichetă. Cu „Reducere mișcare”, doar estompare.
    static var pop: AnyTransition { AnyTransition(PopTransition()) }
}

private struct RiseTransition: Transition {
    func body(content: Content, phase: TransitionPhase) -> some View {
        content.modifier(TransitionEffect(isIdentity: phase.isIdentity, offset: Theme.Motion.entranceOffset, scale: 1))
    }
}

private struct PopTransition: Transition {
    func body(content: Content, phase: TransitionPhase) -> some View {
        content.modifier(TransitionEffect(isIdentity: phase.isIdentity, offset: 0, scale: 0.6))
    }
}

private struct TransitionEffect: ViewModifier {
    let isIdentity: Bool
    let offset: CGFloat
    let scale: CGFloat
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func body(content: Content) -> some View {
        content
            .opacity(isIdentity ? 1 : 0)
            .offset(y: isIdentity || reduceMotion ? 0 : offset)
            .scaleEffect(isIdentity || reduceMotion ? 1 : scale)
    }
}
