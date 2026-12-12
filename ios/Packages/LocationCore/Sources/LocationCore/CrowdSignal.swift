import Foundation

/// Coada de la un stand, cum o va da serverul pentru fiecare activare (`poi_id`, `waiting`, `wait_seconds`,
/// `level`, `trend`, `status`). Doar totaluri: câți așteaptă, nu cine.
public struct QueueReading: Hashable, Sendable, Codable {
    public enum Level: String, Hashable, Sendable, Codable { case free, moderate, busy }
    public enum Trend: String, Hashable, Sendable, Codable { case falling, steady, rising }

    /// Id-ul activării de pe hartă.
    public let poiID: Activation.ID
    /// Oamenii de la coadă.
    public let waiting: Int
    /// Așteptarea estimată, când serverul o are.
    public let waitSeconds: Int?
    public let level: Level
    public let trend: Trend
    /// Fals când serverul nu are date recente despre stand: atunci citirea nu se folosește.
    public let isFresh: Bool

    public init(poiID: Activation.ID, waiting: Int, waitSeconds: Int? = nil, level: Level, trend: Trend, isFresh: Bool) {
        self.poiID = poiID
        self.waiting = waiting
        self.waitSeconds = waitSeconds
        self.level = level
        self.trend = trend
        self.isFresh = isFresh
    }
}

/// Ce trebuie să știe regula despre aglomerația unei activări, oricare ar fi sursa: coada de la stand sau
/// încărcarea zonei. Lipsa lui înseamnă „necunoscut”, iar pe necunoscut nu se anunță nimic.
public struct CrowdSignal: Hashable, Sendable {
    public let isFree: Bool
    public let isRising: Bool

    /// Merită mers acum: e liber și nu se umple.
    public var invitesVisit: Bool { isFree && !isRising }

    public init(isFree: Bool, isRising: Bool) {
        self.isFree = isFree
        self.isRising = isRising
    }

    /// Din coada de la stand; nil dacă citirea nu e proaspătă.
    public init?(queue: QueueReading) {
        guard queue.isFresh else { return nil }
        self.init(isFree: queue.level == .free, isRising: queue.trend == .rising)
    }

    /// Cu cât trebuie să urce încărcarea zonei de-a lungul ultimelor trei citiri ca să spunem că se umple.
    /// Cât se umple festivalul, fiecare zonă urcă puțin de la o citire la alta; dacă orice creștere ar
    /// conta, anunțul nu ar pleca niciodată în prima parte a serii.
    public static let risingStep = 0.05

    /// Din încărcările zonei, de la cea mai veche: liberă la ultima citire; crește dacă ultima e cu peste
    /// `risingStep` (5 puncte procentuale) deasupra primei din ultimele trei. Cu mai puțin de trei citiri, nil.
    public init?(zoneLoads: [Double]) {
        let recent = zoneLoads.suffix(InterestNudges.trendSamples)
        guard recent.count == InterestNudges.trendSamples, let first = recent.first, let last = recent.last else { return nil }
        self.init(isFree: CrowdLevel(load: last) == .free, isRising: last - first > Self.risingStep)
    }
}
