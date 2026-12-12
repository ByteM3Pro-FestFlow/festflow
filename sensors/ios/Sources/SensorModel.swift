import Foundation
import Observation

/// Adresa Pi-ului, așa cum o scrie omul: „192.168.1.42”, „bytem3pro.local” sau un URL întreg.
nonisolated enum PiAddress {
    static let port = 8080

    static var initial: String {
        #if targetEnvironment(simulator)
        "127.0.0.1"
        #else
        "bytem3pro.local"        // Pi-ul echipei; find_pi.py îl găsește în rețea
        #endif
    }

    static func url(_ text: String, path: String, query: [String: String] = [:]) -> URL? {
        var address = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if address.isEmpty { return nil }
        if !address.contains("://") { address = "http://" + address }
        guard var parts = URLComponents(string: address), let host = parts.host, !host.isEmpty else { return nil }
        if parts.port == nil { parts.port = port }
        parts.path = "/" + path
        parts.queryItems = query.isEmpty ? nil : query.map { URLQueryItem(name: $0.key, value: $0.value) }
        return parts.url
    }
}

/// O citire a laserului; `mm` lipsește când în fața lui nu e nimic în rază.
nonisolated struct LaserSample: Equatable, Sendable {
    let time: Date
    let mm: Int?
}

/// Ține ultima stare primită de la Pi și trimite reglajele înapoi.
@Observable
final class SensorModel {
    /// VL53L0X raportează până la 2 m; peste, Pi-ul trimite 9999.
    static let laserRangeMM = 2000
    static let historySeconds: TimeInterval = 20
    static let trailFrames = 10
    /// Cât poate tăcea Pi-ul până refacem legătura. Trimite cel puțin o stare pe secundă,
    /// iar pe Wi-Fi-ul sălii un răspuns a întârziat și 2,3 s.
    nonisolated static let stallSeconds: TimeInterval = 3
    /// Încercări la rând fără date după care cifrele de pe ecran nu mai sunt actuale.
    static let lostAfter = 2

    private(set) var data: SensorData?
    private(set) var failures = 0
    /// Distanțele laserului din ultimele 20 de secunde.
    private(set) var laserHistory: [LaserSample] = []
    /// Țintele radar din ultimele cadre, cel mai nou la sfârșit.
    private(set) var radarTrail: [[SensorData.RawTarget]] = []
    /// Fila Senzori cere date mai des, ca mișcarea să se vadă lin.
    var fast = false

    var address: String = UserDefaults.standard.string(forKey: "piAddress") ?? PiAddress.initial {
        didSet {
            guard address != oldValue else { return }
            UserDefaults.standard.set(address, forKey: "piAddress")
            data = nil
            failures = 0
            streams = true
            laserHistory = []
            radarTrail = []
        }
    }

    /// Pi-ul trimite cadrele pe o conexiune deschisă (`/stream`); unul cu cod mai vechi doar răspunde la `/data`.
    private var streams = true

    /// Cheia pentru reglaje și resetare; Pi-ul o cere în `X-Festflow-Key`.
    var key: String = PiKey.load() {
        didSet {
            guard key != oldValue else { return }
            PiKey.save(key)
            keyRejected = false
        }
    }

    /// Pi-ul a refuzat ultima schimbare: cheia lipsește sau e greșită.
    private(set) var keyRejected = false

    /// Pi-urile cu senzorul găsite acum în rețea.
    private(set) var found: [FoundPi] = []
    @ObservationIgnored private lazy var finder = PiFinder { [weak self] in self?.discovered($0) }

    /// Două încercări la rând fără date: cifrele de pe ecran nu mai sunt actuale.
    var isLost: Bool { failures >= Self.lostAfter }

    func poll() async {
        finder.start()
        defer { finder.stop() }
        while !Task.isCancelled {
            if streams {
                await stream()
            } else {
                await request("data")
            }
            try? await Task.sleep(for: .milliseconds(isLost ? 1000 : streams ? 200 : fast ? 100 : 250))
        }
    }

    /// Cadrele vin pe aceeași conexiune cât timp e deschisă, fiecare cum îl vede radarul.
    /// Pe Wi-Fi-ul sălii o conexiune nouă la fiecare cerere costă 0,1–0,6 s.
    private func stream() async {
        let asked = address
        guard let url = PiAddress.url(asked, path: "stream") else {
            failures = Self.lostAfter
            discovered(found)
            return
        }
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: Self.stallSeconds)
        request.setValue("text/event-stream", forHTTPHeaderField: "Accept")
        do {
            let (bytes, response) = try await URLSession.shared.bytes(for: request)
            switch (response as? HTTPURLResponse)?.statusCode {
            case 200:
                break
            case 404:                                   // cod mai vechi pe Pi: întrebăm /data
                if asked == address { streams = false }
                return
            default:
                throw URLError(.badServerResponse)
            }
            for try await line in bytes.lines {
                guard asked == address else { return }  // între timp s-a ales alt Pi
                guard line.hasPrefix("data: ") else { continue }
                record(try SensorData.decode(Data(line.dropFirst(6).utf8)))
            }
        } catch {}
        // S-a rupt sau n-a pornit: încă o încercare nu e încă „pierdut”.
        if !Task.isCancelled, asked == address { missed() }
    }

    /// Se leagă singur la un Pi găsit în rețea: la prima pornire sau când cel de la adresa curentă tace.
    /// Se cheamă când se schimbă anunțurile și când adresa curentă nu mai răspunde.
    func discovered(_ pis: [FoundPi]) {
        found = pis
        guard data == nil || isLost,
              !pis.contains(where: { $0.address == address }) else { return }
        // Întâi același Pi: „bytem3pro.local” devine adresa IP pe care a anunțat-o el.
        let host = PiAddress.url(address, path: "data")?.host?.lowercased()
        let same = pis.first { !$0.host.isEmpty && $0.host.lowercased() == host }
        guard let pick = same ?? pis.first else { return }
        address = pick.address
    }

    /// O încercare fără date. Numele .local poate înceta să răspundă pe Wi-Fi-ul sălii,
    /// deci când legătura e pierdută aplicația încearcă adresa anunțată în rețea.
    func missed() {
        failures += 1
        if isLost { discovered(found) }
    }

    func set(_ name: String, _ value: String) async {
        await request("set", query: [name: value], change: true)
    }

    func reset() async {
        await request("reset", change: true)
    }

    /// Citirile sunt GET fără cheie; schimbările sunt POST, cu cheia în antet.
    nonisolated static func urlRequest(_ url: URL, change: Bool, key: String) -> URLRequest {
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: stallSeconds)
        guard change else { return request }
        request.httpMethod = "POST"
        let key = key.trimmingCharacters(in: .whitespacesAndNewlines)
        if !key.isEmpty { request.setValue(key, forHTTPHeaderField: PiKey.header) }
        return request
    }

    func record(_ fresh: SensorData, at now: Date = .now) {
        data = fresh
        failures = 0
        let hit = fresh.laser.ok && fresh.laser.mm < Self.laserRangeMM ? fresh.laser.mm : nil
        laserHistory.append(LaserSample(time: now, mm: hit))
        laserHistory.removeAll { now.timeIntervalSince($0.time) > Self.historySeconds }
        radarTrail.append(fresh.radar.targets)
        if radarTrail.count > Self.trailFrames {
            radarTrail.removeFirst(radarTrail.count - Self.trailFrames)
        }
    }

    private func request(_ path: String, query: [String: String] = [:], change: Bool = false) async {
        let asked = address
        guard let url = PiAddress.url(asked, path: path, query: query) else {
            failures = Self.lostAfter
            discovered(found)
            return
        }
        do {
            let request = Self.urlRequest(url, change: change, key: key)
            let (body, response) = try await URLSession.shared.data(for: request)
            let status = (response as? HTTPURLResponse)?.statusCode
            if change, status == 401 {
                if asked == address { keyRejected = true }
                return
            }
            guard status == 200 else { throw URLError(.badServerResponse) }
            let fresh = try SensorData.decode(body)
            // Un răspuns sosit după ce s-a schimbat adresa este de la alt Pi.
            guard asked == address else { return }
            if change { keyRejected = false }
            record(fresh)
        } catch {
            if !Task.isCancelled, asked == address { missed() }
        }
    }
}
