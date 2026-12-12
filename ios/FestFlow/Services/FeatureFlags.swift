/// Ce nu e gata stă aici, oprit.
enum FeatureFlags {
    /// Urmărirea în zone și trimiterea evenimentelor (taskul 13). Cât e oprită, aplicația
    /// cere permisiunea și arată poziția pe hartă, dar nu înregistrează și nu trimite nimic.
    static let zoneTracking = false

    /// Catalogul de festivaluri și cumpărarea biletului din aplicație. Plata este simulată. Cât e oprit,
    /// fila „Festivaluri” dispare și biletul se adaugă doar cu codul.
    static let ticketShop = true
}
