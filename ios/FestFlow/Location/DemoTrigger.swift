import Foundation
import OSLog

/// Semnalul de demo trimis de puntea de pe Mac prin cablu (`scripts/iphone-bridge.py`): o notificare Darwin,
/// fără conținut. Aplicația o primește cât rulează, în față sau în fundal cu localizarea pornită.
/// Există doar cu `FeatureFlags.demoNotification`.
enum DemoTrigger {
    nonisolated static let name = "com.andreinita.festflow.demo.activare"

    private static var handler: (() -> Void)?

    /// O singură dată, la pornire. `handler` rulează pe actorul principal, la fiecare semnal.
    static func observe(_ handler: @escaping () -> Void) {
        guard Self.handler == nil else { return }
        Self.handler = handler
        CFNotificationCenterAddObserver(
            CFNotificationCenterGetDarwinNotifyCenter(), nil, demoTriggerReceived, name as CFString, nil,
            .deliverImmediately)
    }

    fileprivate static func fire() {
        Logger(subsystem: "FestFlow", category: "activari").info("Semnal de demo primit.")
        handler?()
    }
}

/// Funcție C, fără context: sistemul o cheamă pe firul lui, deci trece pe actorul principal.
private nonisolated func demoTriggerReceived(
    _: CFNotificationCenter?, _: UnsafeMutableRawPointer?, _: CFNotificationName?, _: UnsafeRawPointer?,
    _: CFDictionary?
) {
    Task { @MainActor in DemoTrigger.fire() }
}
