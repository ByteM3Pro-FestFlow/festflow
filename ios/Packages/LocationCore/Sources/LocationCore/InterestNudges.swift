import Foundation

/// Hotărăște când merită anunțat vizitatorul că o activare care îl interesează este mai liberă acum.
/// Totul se întâmplă pe telefon: interesele și intervalele nu pleacă nicăieri, iar aglomerația vine din
/// totalurile de grup ale serverului. Timpul este cel al evenimentului, ca la `NearbyActivations`.
///
/// Aglomerația unei activări vine printr-un `CrowdSignal`, din două surse. Coada de la stand (`QueueReading`),
/// când există o citire proaspătă, are întâietate. Altfel contează încărcarea zonei care conține activarea;
/// o activare de pe promenadă nu are zonă cu capacitate, deci fără coadă rămâne necunoscută și nu se anunță.
///
/// Ca să nu ajungă toți deodată, fiecare telefon așteaptă o întârziere proprie, de 0–4 minute ale serii, scoasă
/// din identificatorul telefonului și al activării, și verifică din nou condiția după ea. Este doar o împrăștiere:
/// coordonarea adevărată (câți au fost deja trimiși spre aceeași zonă) cere serverul și este un task ulterior.
public struct InterestNudges: Hashable, Sendable, Codable {
    /// Viteza de mers, în metri pe secundă.
    public static let walkingSpeed = 1.2
    /// Drumul pe alei față de linia dreaptă.
    public static let detour = 1.3
    /// Cel mult atât de mers, în secunde: după mai mult, starea zonei nu mai e cea anunțată.
    public static let longestWalk: TimeInterval = 360
    /// Cea mai lungă întârziere proprie telefonului, în secunde ale serii.
    public static let longestDelay: TimeInterval = 240
    /// Din câte citiri ale încărcării se judecă dacă zona se umple.
    public static let trendSamples = 3

    /// O activare care îl interesează pe vizitator.
    public struct Interest: Hashable, Sendable {
        public let activation: Activation
        /// Zona care conține activarea; nil pe promenadă.
        public let zoneID: Zone.ID?
        /// Intervalul ales pentru seara aceasta, pe ceasul evenimentului; nil înseamnă oricând în seara aceasta.
        public let window: ClosedRange<Date>?

        public init(activation: Activation, zoneID: Zone.ID?, window: ClosedRange<Date>? = nil) {
            self.activation = activation
            self.zoneID = zoneID
            self.window = window
        }
    }

    public struct Nudge: Hashable, Sendable {
        public let activation: Activation
        /// Mersul estimat până la ea, în secunde.
        public let walk: TimeInterval

        public init(activation: Activation, walk: TimeInterval) {
            self.activation = activation
            self.walk = walk
        }

        /// Minute întregi de mers, cel puțin unul: „3 min de mers”.
        public var walkMinutes: Int { max(1, Int((walk / 60).rounded())) }
    }

    private var evening: String?
    private var nudged: Set<Activation.ID> = []
    private var lastNudge: Date?
    /// Ultimele încărcări ale fiecărei zone, de la cea mai veche.
    private var loads: [Zone.ID: [Double]] = [:]
    private var lastSample: Date?
    /// Ultima citire a cozii de la fiecare stand.
    private var queues: [Activation.ID: QueueReading] = [:]
    /// De când așteaptă fiecare activare a cărei condiție e îndeplinită: ora la care se verifică din nou.
    private var due: [Activation.ID: Date] = [:]
    private var latest: Date?

    public init() {}

    /// O citire nouă a încărcării pe zone, cu ora la care a fost calculată. Aceeași citire primită de două ori
    /// se numără o dată; o zonă fără cifră își pierde istoricul, deci redevine necunoscută.
    public mutating func record(loads sample: [Zone.ID: Double], asOf: Date, evening: String) {
        follow(asOf, evening: evening)
        guard lastSample != asOf else { return }
        lastSample = asOf
        loads = sample.reduce(into: [:]) { result, entry in
            result[entry.key] = Array(((loads[entry.key] ?? []) + [entry.value]).suffix(Self.trendSamples))
        }
    }

    /// Cozile de la standuri, cum le dă serverul acum. Înlocuiesc tot ce se știa: un stand care lipsește din
    /// răspuns nu mai are coadă cunoscută.
    public mutating func record(queues readings: [QueueReading], at eventTime: Date, evening: String) {
        follow(eventTime, evening: evening)
        queues = Dictionary(readings.map { ($0.poiID, $0) }, uniquingKeysWith: { _, last in last })
    }

    /// Ce se știe acum despre aglomerația unei activări; nil înseamnă necunoscut.
    public func signal(for interest: Interest) -> CrowdSignal? {
        queues[interest.activation.id].flatMap(CrowdSignal.init(queue:))
            ?? interest.zoneID.flatMap { loads[$0] }.flatMap(CrowdSignal.init(zoneLoads:))
    }

    /// Activarea de anunțat acum, dacă există. Condițiile, toate:
    /// - vizitatorul este în incintă, cu poziție cunoscută;
    /// - ora serii este în intervalul ales (sau oricând, fără interval);
    /// - coada de la stand este „liberă” și nu crește; fără o citire proaspătă a cozii, zona activării este
    ///   „liberă” la ultima citire și nu a crescut de-a lungul ultimelor trei citiri;
    /// - mersul (linia dreaptă × 1,3, la 1,2 m/s) ține sub 6 minute;
    /// - a trecut întârzierea proprie telefonului, iar condițiile de mai sus sunt încă îndeplinite;
    /// - activarea nu a mai fost anunțată în seara aceasta și au trecut 10 minute ale serii de la orice alt anunț,
    ///   inclusiv cel despre o activare din apropiere (`lastAnnouncement`).
    /// Dintre mai multe, cea cu mersul cel mai scurt.
    public mutating func observe(
        _ position: GeoPoint?, isInside: Bool, at eventTime: Date, evening: String, deviceID: String,
        interests: [Interest], lastAnnouncement: Date? = nil
    ) -> Nudge? {
        follow(eventTime, evening: evening)
        guard isInside, let position else {
            due = [:]
            return nil
        }
        var ready: [Nudge] = []
        var waiting: [Activation.ID: Date] = [:]
        for interest in interests where !nudged.contains(interest.activation.id) {
            let walk = Self.walk(from: position, to: interest.activation.location)
            guard interest.window?.contains(eventTime) ?? true, walk < Self.longestWalk,
                signal(for: interest)?.invitesVisit ?? false
            else { continue }
            let id = interest.activation.id
            let moment = due[id] ?? eventTime.addingTimeInterval(Self.delay(deviceID: deviceID, activationID: id))
            waiting[id] = moment
            if eventTime >= moment { ready.append(Nudge(activation: interest.activation, walk: walk)) }
        }
        // Cine nu mai îndeplinește condiția o ia de la capăt data viitoare.
        due = waiting
        let quietSince = [lastNudge, lastAnnouncement].compactMap(\.self).max()
        if let quietSince, eventTime.timeIntervalSince(quietSince) < NearbyActivations.quietTime { return nil }
        guard let nudge = ready.min(by: { $0.walk < $1.walk }) else { return nil }
        nudged.insert(nudge.activation.id)
        due[nudge.activation.id] = nil
        lastNudge = eventTime
        return nudge
    }

    /// Mersul estimat între două puncte, în secunde.
    public static func walk(from: GeoPoint, to: GeoPoint) -> TimeInterval {
        from.distance(to: to) * detour / walkingSpeed
    }

    /// Întârzierea proprie telefonului pentru o activare: 0–240 de secunde ale serii, aceeași la fiecare pornire
    /// (FNV-1a pe cele două identificatoare; `Hasher` din Swift se schimbă de la o pornire la alta).
    public static func delay(deviceID: String, activationID: Activation.ID) -> TimeInterval {
        let hash = "\(deviceID)|\(activationID)".utf8.reduce(UInt64(0xcbf2_9ce4_8422_2325)) {
            ($0 ^ UInt64($1)) &* 0x0000_0100_0000_01b3
        }
        return TimeInterval(hash % UInt64(longestDelay + 1))
    }

    /// O seară nouă sau repornită ia totul de la capăt, ca la `NearbyActivations`.
    private mutating func follow(_ eventTime: Date, evening: String) {
        if self.evening != evening || latest.map({ eventTime < $0.addingTimeInterval(-NearbyActivations.restartStep) }) ?? false {
            self = InterestNudges()
            self.evening = evening
        }
        latest = max(latest ?? eventTime, eventTime)
    }
}
