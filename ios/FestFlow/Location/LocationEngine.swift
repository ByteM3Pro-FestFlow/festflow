import CoreLocation
import LocationCore
import MapKit
import Network
import Observation
import OSLog
import SyncQueue
import UIKit

/// Urmărirea localizării, în trei trepte, ca să consume baterie doar când datele contează (docs/05):
/// - departe: schimbările mari de poziție, doar cu bilet, pentru pragurile de distanță și ora sosirii;
/// - aproape: cercul din jurul incintei, supravegheat de sistem;
/// - în incintă: poziții continue, din care ies vizitele.
///
/// În afara zilelor de eveniment nu pornește nimic, iar în afara incintei nu se înregistrează poziții.
@Observable
final class LocationEngine: NSObject {
    /// Zona confirmată în care este vizitatorul, pentru ecranul cu harta.
    private(set) var zoneName: String?
    private(set) var isInside = false
    /// Nil cât nu se urmărește nimic: fără permisiune, în afara serilor sau înainte de prima poziție.
    private(set) var checkpoint: Checkpoint?

    /// Cele trei lucruri care trebuie să se potrivească pentru ca telefonul să apară corect în panou.
    struct Checkpoint: Equatable {
        /// Unde cade ultima poziție, încă neconfirmată.
        var place: String
        /// Aceeași zonă este și confirmată, deci numărată.
        var isConfirmed = false
        /// Când a primit serverul ultimul eveniment.
        var deliveredAt: Date?
        /// Câte evenimente așteaptă pe telefon.
        var waiting = 0
    }

    /// Starea care trebuie să supraviețuiască opririi aplicației.
    private struct Saved: Codable {
        var plan: TrackingPlan?
        var clock = EventClock.real
        var visits = VisitTracker()
        var approach = ApproachTracker()
        /// Opțională: starea scrisă de o versiune mai veche nu o are.
        var nearby: NearbyActivations?
        /// Opțională din același motiv.
        var interests: InterestNudges?
        /// Opțională din același motiv.
        var approachZones: ApproachZoneTracker?
    }

    /// Ce se știe acum despre aglomerație, pentru activările de interes: încărcarea zonelor și cozile de la standuri.
    struct CrowdSample: Sendable {
        var loads: [Zone.ID: Double]
        var asOf: Date
        var queues: [QueueReading]
    }

    /// Ce îi trebuie motorului ca să anunțe o activare de interes mai liberă. Totul rămâne pe telefon.
    struct InterestSource {
        /// Identificatorul telefonului, doar pentru întârzierea proprie lui.
        var deviceID: String
        /// Alegerile vizitatorului pentru seara dată.
        var interests: (String) -> [InterestNudges.Interest]
        /// Recitește aglomerația de la server; nil dacă nu a răspuns niciodată.
        var crowd: () async -> CrowdSample?
        var onNudge: (InterestNudges.Nudge) -> Void
    }

    /// Cât în afara cercului se mai urmărește continuu, ca o plecare să fie confirmată.
    private static let circleMargin = 100.0
    /// O oră a serii trece, la viteza cea mai mare din demo, în 50 de secunde, deci mai rar decât se citește ceasul.
    private static let restartJump: TimeInterval = 3600
    private static let backwardJump: TimeInterval = 120
    /// Un telefon care stă pe loc sub o locație simulată (Simulator, iPhone-ul mutat pe hartă) primește poziția
    /// o singură dată. După atâta liniște, motorul o cere din nou, ca ultima poziție bună să nu se învechească.
    /// Cât o ieșire își așteaptă a doua poziție, o cere repede: zona se schimbă în câteva secunde și în Simulator.
    /// Pe un telefon cu GPS adevărat pozițiile vin cam o dată pe secundă, deci nu se ajunge aici.
    private static let quietBeforeAsking: TimeInterval = 20
    private static let quietBeforeAskingWhenLeaving: TimeInterval = 2.5
    /// După ce telefonul și-a anunțat din nou locul fiindcă serverul nu îl arăta, următoarea încercare așteaptă
    /// de fiecare dată dublu, ca o neînțelegere care nu trece să nu umple serverul de intrări.
    private static let announceDelay: TimeInterval = 60
    private static let longestAnnounceDelay: TimeInterval = 600

    @ObservationIgnored private let service: any TrackingService
    @ObservationIgnored private let store: any EventStore
    @ObservationIgnored private let sender: EventSender
    /// Ține evenimentele până ajung pe disc: o scriere eșuată se reîncearcă, nu se pierde.
    @ObservationIgnored private let writer: EventWriter
    /// Serverul a răspuns că nu mai cunoaște telefonul.
    @ObservationIgnored private let forgotten: AsyncStream<Void>
    @ObservationIgnored private let stateURL: URL
    @ObservationIgnored private let hasTicket: () -> Bool
    /// Serverul a primit evenimente noi, deci statisticile de pe ecran se pot reciti.
    @ObservationIgnored private let onDelivery: () async -> Void
    /// Activările de pe hartă și cine află când vizitatorul ajunge lângă una. Rămâne pe telefon.
    @ObservationIgnored private let activations: [Activation]
    @ObservationIgnored private let onNearby: (NearbyActivations.Announcement) -> Void
    /// Nil când activările de interes sunt oprite.
    @ObservationIgnored private let interestSource: InterestSource?
    /// Zonele de apropiere din hartă; goală cât setarea `APPROACH_ZONES_ENABLED` e oprită.
    @ObservationIgnored private let approachZones: [ApproachZone]
    /// Ultima poziție precisă, pentru verificările de interes dintre două poziții.
    @ObservationIgnored private var lastPreciseFix: LocationFix?
    @ObservationIgnored private let log = Logger(subsystem: "FestFlow", category: "localizare")

    @ObservationIgnored private let manager = CLLocationManager()
    @ObservationIgnored private let network = NWPathMonitor()
    @ObservationIgnored private var saved: Saved
    @ObservationIgnored private var planLoadedAt: Date?
    @ObservationIgnored private var isForeground = false
    /// Sistemul spune că telefonul este în cercul din jurul incintei. Trezește aplicația și din fundal,
    /// dar poate întârzia, de aceea contează și ultima poziție.
    @ObservationIgnored private var isInMonitoredCircle = false
    @ObservationIgnored private var lastPoint: GeoPoint?
    @ObservationIgnored private var lastAdvance: Date?
    /// Când a dat sistemul ultima poziție, bună sau nu.
    @ObservationIgnored private var lastReceived: Date?
    @ObservationIgnored private var deliveredAt: Date?
    @ObservationIgnored private var maintenance: Task<Void, Never>?
    @ObservationIgnored private var updates: Task<Void, Never>?
    @ObservationIgnored private var writing: Task<Void, Never>?
    @ObservationIgnored private var regionEvents: Task<Void, Never>?
    @ObservationIgnored private var circleChange: Task<Void, Never>?
    /// Sistemul admite un singur `CLMonitor` deschis cu același nume; al doilea oprește aplicația.
    /// De aceea se creează o singură dată și trăiește cât motorul.
    @ObservationIgnored private lazy var circleMonitor = Task { await CLMonitor("FestFlow") }
    @ObservationIgnored private var monitoredCircle: Venue.Circle?
    /// Ce a lăsat pornit un proces anterior nu se știe: prima hotărâre se aplică oricum, ca supravegherea
    /// rămasă din altă zi să fie oprită.
    @ObservationIgnored private var isCircleDecided = false
    @ObservationIgnored private var isMonitoringDistance: Bool?
    @ObservationIgnored private var lastSave: Date?
    /// Ce a confirmat telefonul și serverul nu arăta la ultima verificare, și de câte ori la rând.
    @ObservationIgnored private var doubt: (places: Set<Zone.ID>, count: Int)?
    @ObservationIgnored private var announceNotBefore = Date.distantPast
    @ObservationIgnored private var announceDelay = LocationEngine.announceDelay
    /// `CLServiceSession`, de la iOS 18. Fără ea, accesul „Întotdeauna” nu ține supravegherea în fundal.
    @ObservationIgnored private var alwaysSession: (any Sendable)?

    init(
        service: any TrackingService, store: any EventStore, stateURL: URL,
        hasTicket: @escaping () -> Bool, onDelivery: @escaping () async -> Void,
        activations: [Activation] = [], onNearby: @escaping (NearbyActivations.Announcement) -> Void = { _ in },
        interests: InterestSource? = nil, approachZones: [ApproachZone] = []
    ) {
        interestSource = interests
        self.approachZones = approachZones
        self.service = service
        self.store = store
        self.stateURL = stateURL
        self.hasTicket = hasTicket
        self.onDelivery = onDelivery
        self.activations = activations
        self.onNearby = onNearby
        let (forgotten, signal) = AsyncStream.makeStream(of: Void.self)
        self.forgotten = forgotten
        sender = EventSender(store: store) {
            let outcome = await service.deliver($0)
            if outcome == .unknownDevice { signal.yield() }
            return outcome
        }
        writer = EventWriter(store: store)
        saved = (try? Data(contentsOf: stateURL)).flatMap { try? JSONDecoder().decode(Saved.self, from: $0) } ?? Saved()
        super.init()
        manager.delegate = self
    }

    /// Se apelează la fiecare pornire, și când sistemul trezește aplicația în fundal.
    func start() {
        guard maintenance == nil else { return }
        showPlace()
        network.pathUpdateHandler = { [weak self] path in
            guard path.status == .satisfied else { return }
            Task { @MainActor in self?.flush() }
        }
        network.start(queue: .global(qos: .utility))
        // Trezită în fundal, aplicația are câteva secunde: pornește cu ce știe, nu așteaptă rețeaua.
        apply()
        Task { [weak self, forgotten] in
            for await _ in forgotten { self?.announceAgain(because: "serverul nu mai cunoaște telefonul") }
        }
        maintenance = Task { [weak self] in
            while !Task.isCancelled {
                guard let self else { return }
                await self.refresh()
                self.apply()
                self.flush()
                await self.compareWithServer()
                await self.sampleCrowd()
                try? await Task.sleep(for: .seconds(self.isForeground ? 10 : 30))
            }
        }
    }

    func setForeground(_ isForeground: Bool) {
        self.isForeground = isForeground
        apply()
    }

    /// Permisiunea sau biletul s-au schimbat.
    func reconsider() { apply() }

    // MARK: Ce trebuie să meargă acum

    private func refresh() async {
        if saved.plan == nil || planLoadedAt.map({ Date.now.timeIntervalSince($0) > 600 }) ?? true,
            let plan = try? await service.trackingPlan() {
            planLoadedAt = .now
            saved.plan = plan
        }
        // Fără răspuns rămâne ultimul ceas cunoscut.
        if let clock = try? await service.eventClock() { follow(clock) }
        save()
    }

    /// O pauză sau altă viteză mută ora serii cu puțin. Un salt mare înseamnă altă rulare a demo-ului, iar serverul
    /// nu mai știe ce a fost înainte: telefonul își anunță din nou locul.
    ///
    /// Și un pas înapoi mai mic spune același lucru, dacă seara curgea și curge la fel: o pauză sau altă viteză
    /// nu dau ora înapoi fără să schimbe mersul ceasului. Restul cazurilor le prinde `compareWithServer`.
    private func follow(_ clock: EventClock) {
        let now = Date.now
        let jump = clock.eventTime(at: now).timeIntervalSince(saved.clock.eventTime(at: now))
        let flowsAsBefore = clock.isRunning && saved.clock.isRunning && clock.speed == saved.clock.speed
        saved.clock = clock
        guard abs(jump) > Self.restartJump || flowsAsBefore && jump < -Self.backwardJump else { return }
        // Altă rulare a serii: activările se pot anunța din nou.
        saved.nearby = nil
        saved.interests = nil
        announceAgain(because: "ora serii a sărit")
    }

    /// Serverul nu mai știe unde este telefonul: vizitele se anunță din nou, de la locul de acum.
    private func announceAgain(because reason: String) {
        log.notice("Locul se anunță din nou: \(reason, privacy: .public)")
        saved.visits.restart()
        saved.approach.restart()
        saved.approachZones?.restart()
        doubt = nil
        showPlace()
        save()
    }

    /// Plasa de siguranță pentru orice pierdere pe care telefonul nu o vede: seara golită și repornită aproape
    /// de aceeași oră, o bază de date refăcută, un eveniment refuzat. Când coada e goală și serverul nu arată,
    /// la două verificări la rând, ce a confirmat telefonul, locul se anunță din nou.
    private func compareWithServer() async {
        guard let plan = saved.plan, let evening, saved.clock.isRunning, saved.visits.isInside(plan.venue) else {
            doubt = nil
            return
        }
        let mine = saved.visits.confirmed
        await writing?.value
        // Cât mai e ceva de trimis, serverul are voie să fie în urmă. Fără răspuns nu se trage nicio concluzie.
        guard await writer.count == 0, (try? await sender.flush()) == true,
            let theirs = try? await service.presence(eventID: plan.eventID, evening: evening.id)
        else { return }
        // Între timp telefonul a confirmat altceva: răspunsul nu mai e despre același lucru.
        guard saved.visits.confirmed == mine else {
            doubt = nil
            return
        }
        // Între două zone telefonul nu are zonă confirmată, iar serverul o poate arăta încă pe cea veche.
        let zone = saved.visits.currentZone(in: plan.venue)?.id
        if theirs.isInVenue, zone == nil || zone == theirs.zoneID {
            doubt = nil
            announceDelay = Self.announceDelay
            return
        }
        let count = (doubt?.places == mine ? doubt?.count ?? 0 : 0) + 1
        doubt = (mine, count)
        guard count >= 2, Date.now >= announceNotBefore else { return }
        announceNotBefore = .now.addingTimeInterval(announceDelay)
        announceDelay = min(announceDelay * 2, Self.longestAnnounceDelay)
        announceAgain(because: "serverul nu arată ce a confirmat telefonul")
    }

    private var evening: TrackingPlan.Evening? { saved.plan?.evening(at: saved.clock.eventTime(at: .now)) }

    private func apply() {
        let status = manager.authorizationStatus
        let isAllowed = status == .authorizedAlways || status == .authorizedWhenInUse
        guard let plan = saved.plan, evening != nil, isAllowed, manager.accuracyAuthorization == .fullAccuracy else {
            stopUpdates()
            setMonitoringDistance(false)
            monitor(nil)
            alwaysSession = nil
            checkpoint = nil
            return
        }
        // Doar dacă accesul există deja: altfel sesiunea ar arăta singură cererea de permisiune.
        if #available(iOS 18, *), status == .authorizedAlways, alwaysSession == nil {
            alwaysSession = CLServiceSession(authorization: .always)
        }
        setMonitoringDistance(status == .authorizedAlways && hasTicket())
        monitor(status == .authorizedAlways ? plan.venue.circle : nil)
        let isNear = isInMonitoredCircle || saved.visits.isInside(plan.venue)
            || lastPoint.map { plan.venue.circle.contains($0, margin: Self.circleMargin) } == true
        // Lângă incintă pozițiile continuă și cu ecranul stins; departe, doar cât aplicația e deschisă.
        if manager.allowsBackgroundLocationUpdates != isNear { manager.allowsBackgroundLocationUpdates = isNear }
        isForeground || isNear ? startUpdates() : stopUpdates()
    }

    private func setMonitoringDistance(_ isOn: Bool) {
        guard isOn != isMonitoringDistance else { return }
        isMonitoringDistance = isOn
        isOn ? manager.startMonitoringSignificantLocationChanges() : manager.stopMonitoringSignificantLocationChanges()
    }

    private func monitor(_ circle: Venue.Circle?) {
        guard circle != monitoredCircle || !isCircleDecided else { return }
        isCircleDecided = true
        monitoredCircle = circle
        if circle == nil { isInMonitoredCircle = false }
        let monitor = circleMonitor
        let onChange: @MainActor (Bool) -> Void = { [weak self] isNear in
            // Un semnal sosit după ce cercul a fost scos nu mai spune nimic.
            guard let self, self.monitoredCircle != nil else { return }
            self.isInMonitoredCircle = isNear
            self.apply()
        }
        // Schimbările se aplică una după alta, în ordinea în care au fost cerute.
        circleChange = Task { [previous = circleChange] in
            await previous?.value
            await Self.setCircle(circle, in: await monitor.value, onKnown: onChange)
        }
        if regionEvents == nil {
            regionEvents = Task { await Self.listen(to: await monitor.value, onChange: onChange) }
        }
    }

    /// Pune, schimbă sau scoate cercul supravegheat. Păstrează ce știe sistemul, inclusiv după ce a repornit aplicația.
    private nonisolated static func setCircle(
        _ circle: Venue.Circle?, in monitor: CLMonitor, onKnown: @escaping @MainActor (Bool) -> Void
    ) async {
        let identifier = "perimetru"
        guard let circle else {
            await monitor.remove(identifier)
            return
        }
        // Adăugată din nou, condiția ar porni de la zero și ar uita că telefonul e deja înăuntru.
        let known = await monitor.record(for: identifier)
        let condition = known?.condition as? CLMonitor.CircularGeographicCondition
        if condition?.center.latitude != circle.center.latitude || condition?.center.longitude != circle.center.longitude
            || condition?.radius != circle.radius {
            await monitor.add(
                CLMonitor.CircularGeographicCondition(
                    center: .init(latitude: circle.center.latitude, longitude: circle.center.longitude),
                    radius: circle.radius),
                identifier: identifier
            )
        } else if let known {
            await onKnown(known.lastEvent.state == .satisfied)
        }
    }

    private nonisolated static func listen(to monitor: CLMonitor, onChange: @escaping @MainActor (Bool) -> Void) async {
        do {
            for try await event in await monitor.events {
                await onChange(event.state == .satisfied)
            }
        } catch {
            Logger(subsystem: "FestFlow", category: "localizare")
                .error("Supravegherea perimetrului s-a oprit: \(error.localizedDescription, privacy: .public)")
        }
    }

    // MARK: Pozițiile

    private func startUpdates() {
        guard updates == nil else { return }
        manager.desiredAccuracy = kCLLocationAccuracyNearestTenMeters
        manager.activityType = .other
        // `CLLocationUpdate.liveUpdates` lasă sistemul să suspende aplicația când telefonul stă pe loc, iar
        // serverul ar crede că omul de la masă a plecat. Aici aplicația rămâne trează cât e în incintă.
        manager.pausesLocationUpdatesAutomatically = false
        manager.startUpdatingLocation()
        // Un telefon care stă pe loc poate să nu mai primească poziții, dar timpul lui în zonă trece.
        updates = Task { [weak self] in
            while !Task.isCancelled {
                // Cu seara accelerată, bătaia e destul de deasă cât punctele să rămână la 1–2 minute ale serii.
                try? await Task.sleep(for: .seconds((self?.saved.clock.speed ?? 1) > 1 ? 1 : 10))
                if !Task.isCancelled { self?.tick() }
            }
        }
    }

    private func stopUpdates() {
        guard updates != nil else { return }
        manager.stopUpdatingLocation()
        updates?.cancel()
        updates = nil
    }

    private func receive(_ location: CLLocation) {
        guard let plan = saved.plan, let evening else { return }
        // La pornire, sistemul dă întâi ultima poziție cunoscută, care poate fi de ieri.
        guard abs(location.timestamp.timeIntervalSinceNow) < 30 else { return }
        lastReceived = .now
        // O poziție luată chiar înaintea ultimei bătăi de ceas ar părea veche și s-ar pierde.
        let at = max(location.timestamp, lastAdvance?.addingTimeInterval(0.001) ?? .distantPast)
        let point = GeoPoint(latitude: location.coordinate.latitude, longitude: location.coordinate.longitude)
        let fix = LocationFix(point: point, horizontalAccuracy: location.horizontalAccuracy, timestamp: at)
        lastAdvance = at
        lastPoint = point
        record(saved.visits.observe(fix, in: plan.venue, clock: saved.clock))
        nearby(fix, plan: plan, evening: evening)
        lastPreciseFix = fix.horizontalAccuracy >= 0 && fix.horizontalAccuracy <= LocationFix.maximumAccuracy ? fix : nil
        nudge(plan: plan, evening: evening)
        saveSoon()
        showPlace()
        approach(location, at: point, plan: plan, evening: evening)
        // Intrarea în cerc sau plecarea din el schimbă ce trebuie să meargă mai departe.
        apply()
    }

    private func tick() {
        guard let plan = saved.plan, evening != nil else { return }
        let now = Date.now
        lastAdvance = now
        record(saved.visits.tick(at: now, in: plan.venue, clock: saved.clock))
        let quiet = saved.visits.isLeaving ? Self.quietBeforeAskingWhenLeaving : Self.quietBeforeAsking
        if updates != nil, lastReceived.map({ now.timeIntervalSince($0) >= quiet }) ?? true {
            lastReceived = now
            manager.stopUpdatingLocation()
            manager.startUpdatingLocation()
        }
        saveSoon()
        apply()
    }

    /// În incintă, cu poziție precisă, la cel mult 60 m de o activare: o singură dată pe seară pentru fiecare
    /// și cel mult una la 10 minute ale serii (docs/07). Serverul nu află nimic.
    private func nearby(_ fix: LocationFix, plan: TrackingPlan, evening: TrackingPlan.Evening) {
        guard FeatureFlags.nearbyActivations, !activations.isEmpty else { return }
        var rule = saved.nearby ?? NearbyActivations()
        let found = rule.observe(
            fix.point, accuracy: fix.horizontalAccuracy, isInside: saved.visits.isInside(plan.venue),
            at: saved.clock.eventTime(at: fix.timestamp), evening: evening.id, among: activations)
        saved.nearby = rule
        guard let found else { return }
        // Pe disc imediat: după o repornire, aceeași activare nu se mai anunță.
        save()
        log.info("Activare în apropiere: \(found.activation.id, privacy: .public)")
        onNearby(found)
    }

    /// La fiecare citire a aglomerației: o ține minte și verifică din nou activările de interes. Fără interese
    /// alese nu cere nimic de la server.
    private func sampleCrowd() async {
        guard FeatureFlags.interestNudges, let interestSource, let plan = saved.plan, let evening,
            !interestSource.interests(evening.id).isEmpty, let sample = await interestSource.crowd()
        else { return }
        var rule = saved.interests ?? InterestNudges()
        rule.record(loads: sample.loads, asOf: sample.asOf, evening: evening.id)
        rule.record(queues: sample.queues, at: saved.clock.eventTime(at: .now), evening: evening.id)
        saved.interests = rule
        nudge(plan: plan, evening: evening)
    }

    /// O activare aleasă de vizitator e mai liberă și destul de aproape (`InterestNudges`). Poziția e ultima precisă,
    /// nu mai veche de două minute; fără ea nu se anunță nimic. Liniștea de 10 minute e comună cu activările
    /// din apropiere, în ambele sensuri.
    private func nudge(plan: TrackingPlan, evening: TrackingPlan.Evening) {
        guard FeatureFlags.interestNudges, let interestSource else { return }
        let interests = interestSource.interests(evening.id)
        guard !interests.isEmpty else { return }
        let now = Date.now
        let point = lastPreciseFix.flatMap { now.timeIntervalSince($0.timestamp) <= 120 ? $0.point : nil }
        let eventTime = saved.clock.eventTime(at: now)
        var rule = saved.interests ?? InterestNudges()
        let found = rule.observe(
            point, isInside: saved.visits.isInside(plan.venue), at: eventTime, evening: evening.id,
            deviceID: interestSource.deviceID, interests: interests, lastAnnouncement: saved.nearby?.lastAnnouncement)
        saved.interests = rule
        guard let found else { return }
        var nearby = saved.nearby ?? NearbyActivations()
        nearby.noteAnnouncement(at: eventTime, evening: evening.id)
        saved.nearby = nearby
        // Pe disc imediat: după o repornire, aceeași activare nu se mai anunță.
        save()
        log.info("Activare de interes mai liberă: \(found.activation.id, privacy: .public)")
        interestSource.onNudge(found)
    }

    /// Seara de acum, pentru lista de activări: id-ul și orele între care se alege intervalul.
    var tonight: TrackingPlan.Evening? { evening }

    /// Ultima poziție văzută de motor, altfel ultima pe care o știe sistemul. Doar de citit, pentru notificarea
    /// de demo; regulile obișnuite nu trec pe aici.
    var lastKnownPosition: GeoPoint? {
        lastPoint ?? manager.location.map { GeoPoint(latitude: $0.coordinate.latitude, longitude: $0.coordinate.longitude) }
    }

    /// Centrul incintei, cât planul de urmărire e cunoscut.
    var venueCenter: GeoPoint? { saved.plan?.venue.circle.center }

    /// Doar cu bilet, și doar pe drumul spre incintă: după ce telefonul a fost înăuntru, în seara aceea nu mai
    /// pleacă niciun prag, nici la plecarea acasă.
    ///
    /// Pe ultima parte a drumului, sub cel mai mic prag, evenimentul poartă și zona de apropiere în care este
    /// telefonul, potrivită aici, pe telefon. Intrarea într-o zonă încă neanunțată în seara aceasta trimite un
    /// `approach` și fără prag nou. Pleacă doar id-ul zonei, niciodată poziția.
    private func approach(
        _ location: CLLocation, at point: GeoPoint, plan: TrackingPlan, evening: TrackingPlan.Evening
    ) {
        if saved.visits.isInside(plan.venue) || plan.venue.perimeter.polygon.contains(point) {
            let before = saved.approach
            saved.approach.arrive(evening: evening.id)
            if saved.approach != before { save() }
            return
        }
        guard hasTicket() else { return }
        let crossed = saved.approach.observe(
            point, destination: plan.destination, thresholds: plan.approachThresholds, evening: evening.id)
        var zoneID: String?
        if !approachZones.isEmpty {
            var zones = saved.approachZones ?? ApproachZoneTracker()
            zoneID = zones.zone(
                forApproachAt: point, accuracy: location.horizontalAccuracy,
                distance: point.distance(to: plan.destination), thresholds: plan.approachThresholds,
                crossedThreshold: crossed != nil, isOnTheWay: saved.approach.isOnTheWay, zones: approachZones,
                evening: evening.id)
            saved.approachZones = zones
        }
        guard crossed != nil || zoneID != nil else { return }
        let distance = crossed ?? point.distance(to: plan.destination)
        save()
        let at = location.timestamp
        Task {
            let eta = await Self.travelTime(from: location.coordinate, to: .init(plan.destination))
            record([.approach(at: at, distance: distance, eta: eta, zoneID: zoneID)])
        }
    }

    /// Timpul de drum după Apple Maps; nil fără internet, când îl estimează serverul.
    private static func travelTime(
        from origin: CLLocationCoordinate2D, to destination: CLLocationCoordinate2D
    ) async -> TimeInterval? {
        let request = MKDirections.Request()
        request.source = MKMapItem(placemark: MKPlacemark(coordinate: origin))
        request.destination = MKMapItem(placemark: MKPlacemark(coordinate: destination))
        request.transportType = .automobile
        return try? await MKDirections(request: request).calculateETA().expectedTravelTime
    }

    // MARK: Coada

    private func record(_ events: [TrackedEvent]) {
        guard !events.isEmpty else { return }
        showPlace()
        let items = events.compactMap { event -> QueuedEvent? in
            let id = UUID()
            guard let payload = try? service.payload(id: id, for: event) else { return nil }
            return QueuedEvent(id: id, recordedAt: event.date, payload: payload)
        }
        persist(items)
        flush()
    }

    private func save() { persist([]) }

    /// Ultimul moment dinăuntru trebuie să ajungă pe disc: dacă aplicația e oprită, cu el se încheie vizita.
    /// Cel mult o dată pe minut al serii și o dată pe secundă reală, doar cât telefonul are o vizită în curs.
    private func saveSoon() {
        let interval = max(1, 60 / max(saved.clock.speed, 1))
        guard !saved.visits.confirmed.isEmpty, lastSave.map({ Date.now.timeIntervalSince($0) >= interval }) ?? true
        else { return }
        save()
    }

    /// Evenimentul se scrie înaintea stării: dacă aplicația e oprită între ele, o intrare se repetă, ceea ce
    /// serverul înțelege; invers, s-ar pierde. Scrierile merg una după alta, ca starea veche să nu o acopere pe cea nouă.
    /// Un eveniment care nu s-a putut scrie rămâne în `writer` și se reîncearcă la fiecare scriere următoare.
    private func persist(_ items: [QueuedEvent]) {
        let state = saved
        lastSave = .now
        writing = Task { [previous = writing] in
            await previous?.value
            guard await writer.write(items) else {
                log.error("Coada nu se poate scrie; evenimentele așteaptă în memorie")
                return
            }
            do {
                try FileManager.default.createDirectory(
                    at: stateURL.deletingLastPathComponent(), withIntermediateDirectories: true)
                try JSONEncoder().encode(state)
                    .write(to: stateURL, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
            } catch {
                log.error("Coada nu se poate scrie: \(error.localizedDescription, privacy: .public)")
            }
        }
    }

    private func flush() {
        // Sistemul lasă aplicației câteva secunde ca să termine de trimis, și după ieșirea din incintă.
        let time = BackgroundTime(name: "Trimiterea cozii")
        Task { [writing] in
            await writing?.value
            let hadEvents = (try? await store.pending(limit: 1).isEmpty) == false
            let isEmpty = (try? await sender.flush()) ?? false
            if hadEvents, isEmpty { deliveredAt = .now }
            await showQueue()
            if hadEvents, isEmpty, isForeground { await onDelivery() }
            time.end()
        }
    }

    private func showPlace() {
        guard let venue = saved.plan?.venue else { return }
        isInside = saved.visits.isInside(venue)
        zoneName = saved.visits.currentZone(in: venue)?.name
        guard let lastPoint else { return }
        let place = venue.place(containing: lastPoint)
        let confirmed = saved.visits.currentZone(in: venue) ?? (isInside ? venue.perimeter : nil)
        var checkpoint = checkpoint ?? Checkpoint(place: "")
        checkpoint.place = place.map { $0.id == venue.perimeter.id ? "Promenadă" : $0.name } ?? "În afara incintei"
        checkpoint.isConfirmed = place?.id == confirmed?.id
        checkpoint.deliveredAt = deliveredAt
        if checkpoint != self.checkpoint { self.checkpoint = checkpoint }
    }

    private func showQueue() async {
        let waiting = ((try? await store.pending(limit: 1000).count) ?? 0) + (await writer.count)
        guard checkpoint != nil else { return }
        checkpoint?.waiting = waiting
        checkpoint?.deliveredAt = deliveredAt
    }
}

extension LocationEngine: CLLocationManagerDelegate {
    /// Pozițiile continue din incintă și schimbările mari de poziție, cât telefonul e departe.
    func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        for location in locations { receive(location) }
    }

    func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) { apply() }

    func locationManager(_ manager: CLLocationManager, didFailWithError error: any Error) {
        log.error("Localizarea a eșuat: \(error.localizedDescription, privacy: .public)")
    }
}

/// Câteva secunde în plus când aplicația trece în fundal. Dacă se termină, ce nu a plecat rămâne pe disc.
private final class BackgroundTime {
    private var id = UIBackgroundTaskIdentifier.invalid

    init(name: String) {
        id = UIApplication.shared.beginBackgroundTask(withName: name) { [self] in end() }
    }

    func end() {
        guard id != .invalid else { return }
        UIApplication.shared.endBackgroundTask(id)
        id = .invalid
    }
}

extension TrackedEvent {
    var date: Date {
        switch self {
        case .enter(_, let at, _), .exit(_, let at, _), .point(let at, _), .approach(let at, _, _, _): at
        }
    }
}
