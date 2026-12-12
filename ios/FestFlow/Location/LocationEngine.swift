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
    }

    /// Cât în afara cercului se mai urmărește continuu, ca o plecare să fie confirmată.
    private static let circleMargin = 100.0
    /// O oră a serii trece, la viteza cea mai mare din demo, în 50 de secunde, deci mai rar decât se citește ceasul.
    private static let restartJump: TimeInterval = 3600

    @ObservationIgnored private let service: any TrackingService
    @ObservationIgnored private let store: any EventStore
    @ObservationIgnored private let sender: EventSender
    @ObservationIgnored private let stateURL: URL
    @ObservationIgnored private let hasTicket: () -> Bool
    /// Serverul a primit evenimente noi, deci statisticile de pe ecran se pot reciti.
    @ObservationIgnored private let onDelivery: () async -> Void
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
    @ObservationIgnored private var isMonitoringDistance = false
    /// `CLServiceSession`, de la iOS 18. Fără ea, accesul „Întotdeauna” nu ține supravegherea în fundal.
    @ObservationIgnored private var alwaysSession: (any Sendable)?

    init(
        service: any TrackingService, store: any EventStore, stateURL: URL,
        hasTicket: @escaping () -> Bool, onDelivery: @escaping () async -> Void
    ) {
        self.service = service
        self.store = store
        self.stateURL = stateURL
        self.hasTicket = hasTicket
        self.onDelivery = onDelivery
        sender = EventSender(store: store) { await service.deliver($0) }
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
        maintenance = Task { [weak self] in
            while !Task.isCancelled {
                guard let self else { return }
                await self.refresh()
                self.apply()
                self.flush()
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
    private func follow(_ clock: EventClock) {
        let now = Date.now
        let jump = clock.eventTime(at: now).timeIntervalSince(saved.clock.eventTime(at: now))
        saved.clock = clock
        guard abs(jump) > Self.restartJump else { return }
        saved.visits.restart()
        saved.approach = ApproachTracker()
        showPlace()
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
        guard circle != monitoredCircle else { return }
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
                try? await Task.sleep(for: .seconds((self?.saved.clock.speed ?? 1) > 1 ? 2 : 10))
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
        // O poziție luată chiar înaintea ultimei bătăi de ceas ar părea veche și s-ar pierde.
        let at = max(location.timestamp, lastAdvance?.addingTimeInterval(0.001) ?? .distantPast)
        let point = GeoPoint(latitude: location.coordinate.latitude, longitude: location.coordinate.longitude)
        let fix = LocationFix(point: point, horizontalAccuracy: location.horizontalAccuracy, timestamp: at)
        lastAdvance = at
        lastPoint = point
        record(saved.visits.observe(fix, in: plan.venue, clock: saved.clock))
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
        apply()
    }

    /// Doar cu bilet, și doar cât telefonul e în afara incintei.
    private func approach(
        _ location: CLLocation, at point: GeoPoint, plan: TrackingPlan, evening: TrackingPlan.Evening
    ) {
        guard hasTicket(), !saved.visits.isInside(plan.venue), !plan.venue.perimeter.polygon.contains(point),
            let distance = saved.approach.observe(
                point, destination: plan.destination, thresholds: plan.approachThresholds, evening: evening.id)
        else { return }
        save()
        let at = location.timestamp
        Task {
            let eta = await Self.travelTime(from: location.coordinate, to: .init(plan.destination))
            record([.approach(at: at, distance: distance, eta: eta)])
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

    /// Evenimentul se scrie înaintea stării: dacă aplicația e oprită între ele, o intrare se repetă, ceea ce
    /// serverul înțelege; invers, s-ar pierde. Scrierile merg una după alta, ca starea veche să nu o acopere pe cea nouă.
    private func persist(_ items: [QueuedEvent]) {
        let state = saved
        writing = Task { [previous = writing] in
            await previous?.value
            do {
                for item in items { try await store.append(item) }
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
        let waiting = (try? await store.pending(limit: 1000).count) ?? 0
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
        case .enter(_, let at, _), .exit(_, let at, _), .point(let at, _), .approach(let at, _, _): at
        }
    }
}
