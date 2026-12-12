/// Cât de plină este o zonă, în patru trepte, din încărcarea ei (oameni estimați împărțiți la capacitate).
/// Pragurile de 80 % și 100 % sunt cele din panoul web (`web/src/lib/incarcare.ts`); sub 80 %, panoul
/// colorează treptat, iar aici jumătatea capacității desparte „liber” de „se umple”.
public enum CrowdLevel: Int, Hashable, Sendable, Codable, CaseIterable, Comparable {
    case free, filling, nearlyFull, full

    /// De aici zona „se umple”.
    public static let fillingLoad = 0.5
    /// De aici zona este „aproape plină”, ca în panou.
    public static let nearlyFullLoad = 0.8
    /// De aici zona este peste capacitate.
    public static let fullLoad = 1.0

    public init(load: Double) {
        self = load >= Self.fullLoad ? .full : load >= Self.nearlyFullLoad ? .nearlyFull
            : load >= Self.fillingLoad ? .filling : .free
    }

    public static func < (lhs: CrowdLevel, rhs: CrowdLevel) -> Bool { lhs.rawValue < rhs.rawValue }
}

/// Ce se știe despre încărcarea unei zone când se compară zonele între ele.
public enum ZoneLoad: Hashable, Sendable {
    /// Oameni estimați împărțiți la capacitate.
    case known(Double)
    /// Serverul ascunde cifra: în zonă sunt sub 10 telefoane, deci aproape nimeni.
    case hidden
    /// Zona nu are capacitate sau serverul nu a spus nimic despre ea.
    case unknown
}

/// Cât de aglomerată este o zonă față de cea mai aglomerată zonă de acum: asta îi trebuie vizitatorului ca
/// să vadă unde ar ajunge mai repede. Capacitățile hărții demo sunt mari față de publicul serii, deci cu
/// praguri fixe aproape toate zonele ar rămâne „liber” toată seara. Avertismentele absolute (80 % și 100 %,
/// ca în panou) rămân deasupra comparației.
public enum RelativeCrowdLevel: Int, Hashable, Sendable, CaseIterable, Comparable {
    /// Cifra e ascunsă: sub 10 telefoane, deci liber.
    case nearlyEmpty
    case free
    case moderate
    case busy
    /// Zona cu cea mai mare încărcare de acum.
    case busiest
    case nearlyFull
    case full

    /// Sub această parte din încărcarea celei mai aglomerate zone, zona este „liberă”.
    public static let moderateShare = 1.0 / 3
    /// De la această parte în sus, zona este „aglomerată”.
    public static let busyShare = 2.0 / 3
    /// Sub această încărcare a celei mai aglomerate zone nu se compară nimic: tot festivalul e liber.
    public static let comparableLoad = 0.05

    /// Liber într-un cuvânt, cu sau fără cifră.
    public var isFree: Bool { self <= .free }

    public static func < (lhs: RelativeCrowdLevel, rhs: RelativeCrowdLevel) -> Bool { lhs.rawValue < rhs.rawValue }

    /// Treapta fiecărei zone, din încărcările tuturor. O zonă necunoscută lipsește din rezultat.
    ///
    /// Partea zonei = încărcarea ei / cea mai mare încărcare de acum. Sub o treime: liber; sub două treimi:
    /// moderat; altfel aglomerat, iar zona cu încărcarea cea mai mare (toate, la egalitate) este „cea mai
    /// aglomerată acum”. De la 80 % din capacitate zona este „aproape plină”, de la 100 % „plină”, orice ar
    /// spune comparația. Cât cea mai mare încărcare e sub 5 %, toate zonele sunt libere.
    public static func levels<ID: Hashable>(of loads: [ID: ZoneLoad]) -> [ID: RelativeCrowdLevel] {
        let busiest = loads.values.compactMap { if case .known(let load) = $0 { load } else { nil } }.max() ?? 0
        let compares = busiest >= comparableLoad
        return loads.compactMapValues { state in
            switch state {
            case .unknown: return nil
            case .hidden: return .nearlyEmpty
            case .known(let load):
                if load >= CrowdLevel.fullLoad { return .full }
                if load >= CrowdLevel.nearlyFullLoad { return .nearlyFull }
                guard compares else { return .free }
                if load >= busiest { return .busiest }
                let share = load / busiest
                return share < moderateShare ? .free : share < busyShare ? .moderate : .busy
            }
        }
    }
}
