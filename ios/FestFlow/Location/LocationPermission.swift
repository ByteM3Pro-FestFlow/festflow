import CoreLocation
import Observation

/// Unde a ajuns vizitatorul cu permisiunea de localizare.
enum LocationAccess: Equatable {
    case notAsked
    /// „În timpul utilizării”. iOS arată cererea pentru „Întotdeauna” o singură dată; apoi rămân Setările.
    case whileUsing(canAskForAlways: Bool)
    case always
    case refused
    /// Blocată de controlul parental sau de administratorul telefonului.
    case restricted

    init(status: CLAuthorizationStatus, hasAskedForAlways: Bool) {
        switch status {
        case .notDetermined: self = .notAsked
        case .authorizedWhenInUse: self = .whileUsing(canAskForAlways: !hasAskedForAlways)
        case .authorizedAlways: self = .always
        case .restricted: self = .restricted
        case .denied: self = .refused
        @unknown default: self = .refused
        }
    }

    var showsPosition: Bool {
        switch self {
        case .whileUsing, .always: true
        case .notAsked, .refused, .restricted: false
        }
    }
}

/// Cere permisiunea în doi pași, fiecare pornit de vizitator. Nu citește poziția.
@Observable
final class LocationPermission: NSObject, CLLocationManagerDelegate {
    private(set) var access: LocationAccess
    /// Vizitatorul a ales „locație aproximativă”: zonele de 30–40 m nu se mai disting.
    private(set) var isApproximate: Bool

    @ObservationIgnored private let manager = CLLocationManager()
    @ObservationIgnored private let defaults: UserDefaults
    private static let askedForAlwaysKey = "askedForAlwaysLocation"

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        access = LocationAccess(
            status: manager.authorizationStatus,
            hasAskedForAlways: defaults.bool(forKey: Self.askedForAlwaysKey)
        )
        isApproximate = manager.accuracyAuthorization == .reducedAccuracy
        super.init()
        manager.delegate = self
    }

    func requestWhileUsing() {
        guard access == .notAsked else { return }
        manager.requestWhenInUseAuthorization()
    }

    func requestAlways() {
        guard access == .whileUsing(canAskForAlways: true) else { return }
        // Dacă vizitatorul păstrează „În timpul utilizării”, iOS nu anunță nimic, deci notăm înainte.
        defaults.set(true, forKey: Self.askedForAlwaysKey)
        manager.requestAlwaysAuthorization()
        refresh()
    }

    func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        // După „Permite o dată” sau o resetare, statusul revine la „neîntrebat” și cererea se poate arăta din nou.
        if manager.authorizationStatus == .notDetermined {
            defaults.removeObject(forKey: Self.askedForAlwaysKey)
        }
        refresh()
    }

    private func refresh() {
        access = LocationAccess(
            status: manager.authorizationStatus,
            hasAskedForAlways: defaults.bool(forKey: Self.askedForAlwaysKey)
        )
        isApproximate = manager.accuracyAuthorization == .reducedAccuracy
    }
}
