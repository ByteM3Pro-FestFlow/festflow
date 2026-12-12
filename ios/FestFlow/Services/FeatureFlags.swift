/// Ce nu e gata stă aici, oprit.
enum FeatureFlags {
    /// Urmărirea în zone și trimiterea evenimentelor. Oprită, aplicația cere permisiunea și arată
    /// poziția pe hartă, dar nu înregistrează și nu trimite nimic. Fără server este oprită oricum.
    static let zoneTracking = true

    /// Cele trei puncte de control de sub hartă, pentru demo și depanare. De oprit într-o versiune publică.
    static let trackingCheckpoint = true

    /// Adevărat doar în aplicația „FestFlow Demo” (ținta `FestFlowDemo`): pornește plină, cu datele din ea,
    /// și nu caută niciun server.
    static let isDemoApp: Bool = {
        #if FESTFLOW_DEMO
        true
        #else
        false
        #endif
    }()
}
