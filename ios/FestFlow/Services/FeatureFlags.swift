import Foundation

/// Ce nu e gata stă aici, oprit.
enum FeatureFlags {
    /// Urmărirea în zone și trimiterea evenimentelor. Oprită, aplicația cere permisiunea și arată
    /// poziția pe hartă, dar nu înregistrează și nu trimite nimic. Fără server este oprită oricum.
    static let zoneTracking = true

    /// Cele trei puncte de control de sub hartă, pentru demo și depanare. De oprit într-o versiune publică.
    static let trackingCheckpoint = true

    /// Notificarea locală când vizitatorul este lângă o activare a unui partener. Hotărârea se ia pe telefon,
    /// din pozițiile pe care le vede motorul de localizare, deci merge doar cu `zoneTracking`.
    static let nearbyActivations = true

    /// „Mă interesează” pe activări și anunțul când una e mai liberă. Hotărârea se ia pe telefon, din aglomerația
    /// agregată a serverului și din poziția văzută de motorul de localizare, deci merge doar cu `nearbyActivations`.
    static let interestNudges = true

    /// Doar pentru demo: la semnalul trimis de puntea de pe Mac (`scripts/iphone-bridge.py`), aplicația arată
    /// pe loc notificarea despre cea mai apropiată activare, oricât de departe ar fi și fără limitele regulii
    /// obișnuite. Merge doar cu `nearbyActivations`. De oprit într-o versiune publică.
    static let demoNotification = true

    /// Adevărat doar în aplicația „FestFlow Demo” (ținta `FestFlowDemo`): pornește plină, cu datele din ea,
    /// și nu caută niciun server.
    static let isDemoApp: Bool = {
        #if FESTFLOW_DEMO
        true
        #else
        false
        #endif
    }()

    /// Zonele de apropiere: pe ultima parte a drumului, evenimentul `approach` poartă și id-ul zonei din hartă în
    /// care este telefonul. Se pornește din configurare (`APPROACH_ZONES_ENABLED = YES`) sau, în Debug, cu
    /// `-FFApproachZones YES`. Oprite implicit: serverul respinge câmpul cât nu îl cunoaște.
    static let approachZones: Bool = {
        #if DEBUG
        if DebugLaunch.approachZones { return true }
        #endif
        return (Bundle.main.object(forInfoDictionaryKey: "FFApproachZonesEnabled") as? String) == "YES"
    }()

    /// Catalogul de festivaluri și cumpărarea biletului din aplicație. Plata este simulată. Cât e oprit,
    /// fila „Festivaluri” dispare și biletul se adaugă doar cu codul.
    static let ticketShop = true
}
