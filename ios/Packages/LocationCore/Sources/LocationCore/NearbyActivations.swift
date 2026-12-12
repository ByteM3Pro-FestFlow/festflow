import Foundation

/// O activare a unui partener, ca punct pe hartă.
public struct Activation: Hashable, Sendable, Codable, Identifiable {
    public let id: String
    public let name: String
    public let location: GeoPoint

    public init(id: String, name: String, location: GeoPoint) {
        self.id = id
        self.name = name
        self.location = location
    }
}

/// Hotărăște când se anunță o activare din apropiere (docs/07, „Varianta de demo: notificarea pleacă de pe telefon”).
/// Timpul este cel al evenimentului, ca la vizite: o seară accelerată în demo respectă aceleași praguri.
public struct NearbyActivations: Hashable, Sendable, Codable {
    /// Cât de aproape trebuie să fie vizitatorul, în metri.
    public static let radius = 60.0
    /// Cel mult o notificare la atâtea secunde din ora serii.
    public static let quietTime: TimeInterval = 600
    /// Ora serii se mișcă puțin la o pauză sau la altă viteză; un pas înapoi mai mare înseamnă o seară repornită.
    static let restartStep: TimeInterval = 120

    public struct Announcement: Hashable, Sendable {
        public let activation: Activation
        /// Distanța până la activare, în metri.
        public let distance: Double

        public init(activation: Activation, distance: Double) {
            self.activation = activation
            self.distance = distance
        }
    }

    private var evening: String?
    private var announced: Set<Activation.ID> = []
    /// Ora serii la care s-a anunțat ultima dată ceva, de aici sau din `InterestNudges`: cele două împart liniștea.
    public private(set) var lastAnnouncement: Date?
    /// Cea mai târzie oră a serii văzută, ca să se observe o seară repornită.
    private var latest: Date?

    public init() {}

    /// Seara a fost repornită: tot ce s-a anunțat se poate anunța din nou.
    public mutating func restart() {
        self = NearbyActivations()
    }

    /// Cea mai apropiată activare încă neanunțată, la cel mult 60 m, dacă vizitatorul este în incintă, poziția
    /// este precisă și au trecut 10 minute ale serii de la anunțul dinainte. O activare anunțată nu se repetă
    /// în aceeași seară.
    public mutating func observe(
        _ point: GeoPoint, accuracy: Double, isInside: Bool, at eventTime: Date, evening: String,
        among activations: [Activation]
    ) -> Announcement? {
        follow(eventTime, evening: evening)
        guard isInside, accuracy >= 0, accuracy <= LocationFix.maximumAccuracy else { return nil }
        if let lastAnnouncement, eventTime.timeIntervalSince(lastAnnouncement) < Self.quietTime { return nil }
        let nearest = activations
            .filter { !announced.contains($0.id) }
            .map { Announcement(activation: $0, distance: point.distance(to: $0.location)) }
            .filter { $0.distance <= Self.radius }
            .min { $0.distance < $1.distance }
        guard let nearest else { return nil }
        announced.insert(nearest.activation.id)
        lastAnnouncement = eventTime
        return nearest
    }

    /// Vizitatorul a fost anunțat despre altceva (o activare care îl interesează): liniștea de 10 minute pornește
    /// și pentru activările din apropiere.
    public mutating func noteAnnouncement(at eventTime: Date, evening: String) {
        follow(eventTime, evening: evening)
        lastAnnouncement = max(lastAnnouncement ?? eventTime, eventTime)
    }

    private mutating func follow(_ eventTime: Date, evening: String) {
        if self.evening != evening || latest.map({ eventTime < $0.addingTimeInterval(-Self.restartStep) }) ?? false {
            restart()
            self.evening = evening
        }
        latest = max(latest ?? eventTime, eventTime)
    }
}
