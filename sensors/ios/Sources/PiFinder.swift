import Foundation
import Network

/// Un Pi cu senzorul FestFlow, găsit în rețea prin Bonjour (`_festflow-senzor._tcp`).
nonisolated struct FoundPi: Equatable, Hashable, Sendable, Identifiable {
    /// Numele anunțat, de exemplu „FestFlow senzor-poarta-arena (bytem3pro)”.
    let name: String
    let sensorId: String
    /// Ce se scrie în Reglaje: „192.168.83.246:8080”.
    let address: String
    /// Numele .local al Pi-ului, „bytem3pro.local”: același Pi, scris altfel în Reglaje.
    var host = ""

    var id: String { name }

    /// Din TXT-ul anunțat de Pi: `addr`, `port`, `id`, `host`. Fără `addr`, rămâne numele .local.
    static func from(name: String, txt: [String: String]) -> FoundPi? {
        let port = txt["port"].flatMap(Int.init) ?? PiAddress.port
        guard let host = [txt["addr"], txt["host"]].compactMap({ $0 }).first(where: { !$0.isEmpty }) else {
            return nil
        }
        return FoundPi(name: name, sensorId: txt["id"] ?? "", address: "\(host):\(port)", host: txt["host"] ?? "")
    }
}

/// Caută Pi-urile cu senzorul în rețeaua locală, cât timp aplicația e deschisă.
final class PiFinder {
    static let serviceType = "_festflow-senzor._tcp"

    private var browser: NWBrowser?
    private let onChange: ([FoundPi]) -> Void

    init(onChange: @escaping ([FoundPi]) -> Void) {
        self.onChange = onChange
    }

    func start() {
        guard browser == nil else { return }
        let browser = NWBrowser(for: .bonjourWithTXTRecord(type: Self.serviceType, domain: "local."), using: .tcp)
        browser.browseResultsChangedHandler = { [weak self] results, _ in
            let found = results.compactMap { result -> FoundPi? in
                guard case let .service(name, _, _, _) = result.endpoint,
                      case let .bonjour(txt) = result.metadata else { return nil }
                return FoundPi.from(name: name, txt: txt.dictionary)
            }
            .sorted { $0.name < $1.name }
            MainActor.assumeIsolated { self?.onChange(found) }
        }
        browser.stateUpdateHandler = { [weak self] state in
            // Fără acces la rețeaua locală sau la Wi-Fi: încercăm din nou la următoarea pornire.
            if case .failed = state {
                MainActor.assumeIsolated { self?.stop() }
            }
        }
        browser.start(queue: .main)
        self.browser = browser
    }

    func stop() {
        browser?.cancel()
        browser = nil
    }
}
