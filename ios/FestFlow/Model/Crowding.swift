import Foundation
import LocationCore
import SwiftUI

/// Cât de aglomerată este fiecare zonă acum, după server. Doar totaluri de grup: serverul ascunde orice
/// cifră care se sprijină pe mai puțin de 10 telefoane, iar aplicația arată atunci „prea puțini”.
struct Crowding: Hashable, Sendable {
    struct ZoneState: Hashable, Sendable {
        /// Nil când cifra e ascunsă sau zona nu are capacitate.
        let load: Double?
        /// Oamenii estimați; nil când serverul îi ascunde.
        let people: Int?

        var level: CrowdLevel? { load.map(CrowdLevel.init(load:)) }
    }

    let asOf: Date
    /// Seara este simulată, deci și cifrele.
    let isSimulated: Bool
    let zones: [VenueZone.ID: ZoneState]

    func level(of zoneID: VenueZone.ID) -> CrowdLevel? { zones[zoneID]?.level }
}

extension Optional where Wrapped == CrowdLevel {
    /// Cuvântul care însoțește mereu culoarea.
    var name: String {
        switch self {
        case .free: "Liber"
        case .filling: "Se umple"
        case .nearlyFull: "Aproape plin"
        case .full: "Plin"
        case nil: "Prea puțini ca să arătăm"
        }
    }

    /// Pe hartă, unde e loc doar de un cuvânt.
    var shortName: String { self == nil ? "Prea puțini" : name }

    var color: Color {
        switch self {
        case .free: Theme.loadFree
        case .filling: Theme.loadFilling
        case .nearlyFull: Theme.loadNearlyFull
        case .full: Theme.loadFull
        case nil: Theme.secondaryText
        }
    }

    /// Simbolul treptei, ca ea să nu se citească doar din culoare.
    var symbol: String {
        switch self {
        case .free: "checkmark"
        case .filling: "arrow.up.right"
        case .nearlyFull: "exclamationmark"
        case .full: "xmark"
        case nil: "questionmark"
        }
    }
}
