/// Ce nu e gata stă aici, oprit.
enum FeatureFlags {
    /// Urmărirea în zone și trimiterea evenimentelor (taskul 13). Cât e oprită, aplicația
    /// cere permisiunea și arată poziția pe hartă, dar nu înregistrează și nu trimite nimic.
    static let zoneTracking = false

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
