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
