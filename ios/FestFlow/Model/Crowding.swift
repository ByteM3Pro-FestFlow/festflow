import Foundation
import LocationCore
import SwiftUI

/// Cât de aglomerată este fiecare zonă acum, după server. Doar totaluri de grup: serverul ascunde orice
/// cifră care se sprijină pe mai puțin de 10 telefoane, iar harta arată atunci zona ca liberă.
struct Crowding: Hashable, Sendable {
    struct ZoneState: Hashable, Sendable {
        /// Nil când cifra e ascunsă sau zona nu are capacitate.
        let load: Double?
        /// Oamenii estimați; nil când serverul îi ascunde.
        let people: Int?
        /// Serverul ascunde cifra: în zonă sunt sub 10 telefoane.
        var isHidden = false

        var level: CrowdLevel? { load.map(CrowdLevel.init(load:)) }
    }

    let asOf: Date
    /// Seara este simulată, deci și cifrele.
    let isSimulated: Bool
    let zones: [VenueZone.ID: ZoneState]

    func level(of zoneID: VenueZone.ID) -> CrowdLevel? { zones[zoneID]?.level }

    /// Treapta fiecărei zone față de cea mai aglomerată de acum, pentru hartă. O zonă fără capacitate sau
    /// despre care serverul nu a spus nimic lipsește.
    var relativeLevels: [VenueZone.ID: RelativeCrowdLevel] {
        RelativeCrowdLevel.levels(of: zones.mapValues { state in
            state.isHidden ? .hidden : state.load.map(ZoneLoad.known) ?? .unknown
        })
    }
}

extension Optional where Wrapped == RelativeCrowdLevel {
    /// Cuvântul care însoțește mereu culoarea.
    var name: String {
        switch self {
        case .nearlyEmpty: "Liber, aproape nimeni"
        case .free: "Liber"
        case .moderate: "Moderat"
        case .busy: "Aglomerat"
        case .busiest: "Cea mai aglomerată acum"
        case .nearlyFull: "Aproape plin"
        case .full: "Plin"
        case nil: "Fără date"
        }
    }

    /// Pe hartă, unde e loc doar de un cuvânt sau două.
    var shortName: String {
        switch self {
        case .nearlyEmpty: "Liber"
        case .busiest: "Cea mai aglomerată"
        default: name
        }
    }

    var color: Color {
        switch self {
        case .nearlyEmpty: Theme.loadNearlyEmpty
        case .free: Theme.loadFree
        case .moderate: Theme.loadFilling
        case .busy, .busiest: Theme.loadNearlyFull
        case .nearlyFull: Theme.loadFull
        case .full: Theme.loadOverFull
        case nil: Theme.secondaryText
        }
    }

    /// Simbolul treptei, ca ea să nu se citească doar din culoare.
    var symbol: String {
        switch self {
        case .nearlyEmpty, .free: "checkmark"
        case .moderate: "equal"
        case .busy: "arrow.up.right"
        case .busiest: "flame.fill"
        case .nearlyFull: "exclamationmark"
        case .full: "xmark"
        case nil: "questionmark"
        }
    }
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
