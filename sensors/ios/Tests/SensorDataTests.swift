import Foundation
import Testing
@testable import SenzorFestFlow

/// Răspunsuri `/data` produse de codul de pe Pi.
private let gateJSON = #"""
{"sim":true,"radar":{"ok":true,"fps":20.0,"fw":"","t":[{"x":900,"y":700,"s":100}]},"laser":{"ok":true,"mm":9999},"cfg":{"mode":"gate","gate_w":1100,"gate_swap":0,"hw":800,"len":4500,"spot":900,"hold":60,"svc":20},"uplink":{"ok":null,"queued":0,"sent":0,"error":"","sensor_id":"senzor-poarta-arena"},"gate":{"in":1,"out":0,"unknown":0,"total":1,"seq":1,"broken":false,"minutes":[0,0,0,0,0,0,0,0,0,1],"last":[{"at":"13:13:20","dir":"in"}],"targets":[{"x":1950,"y":700},{"x":900,"y":700}]}}
"""#

private let barJSON = #"""
{"sim":true,"radar":{"ok":true,"fps":21.0,"fw":"","t":[{"x":50,"y":1500,"s":0}]},"laser":{"ok":true,"mm":500},"cfg":{"mode":"bar","gate_w":1100,"gate_swap":0,"hw":800,"len":4500,"spot":900,"hold":60,"svc":20},"uplink":null,"bar":{"q":2,"front":true,"served":0,"avg":0.0,"wait":39,"p":[{"id":"c","x":0,"y":500,"st":"c"},{"id":"r1","x":50,"y":1500,"st":"s"}]}}
"""#

@MainActor
struct SensorDataTests {
    @Test func decodesGate() throws {
        let data = try SensorData.decode(Data(gateJSON.utf8))
        #expect(data.cfg.mode == .gate)
        #expect(data.cfg.gateW == 1100)
        #expect(data.gate?.entries == 1)
        #expect(data.gate?.last.first?.dir == .entry)
        #expect(data.uplink?.sensorId == "senzor-poarta-arena")
        #expect(data.uplink?.ok == nil)
        #expect(data.bar == nil)
        #expect(data.radar.targets == [SensorData.RawTarget(x: 900, y: 700, s: 100)])
    }

    @Test func decodesTheClockState() throws {
        let unsynced = gateJSON.replacingOccurrences(of: #""sensor_id":"senzor-poarta-arena"}"#,
                                                     with: #""sensor_id":"senzor-poarta-arena","clock":""}"#)
        #expect(try SensorData.decode(Data(unsynced.utf8)).uplink?.clock == "")
        #expect(try SensorData.decode(Data(gateJSON.utf8)).uplink?.clock == nil, "an older Pi without the field still decodes")
    }

    @Test func decodesARadarOnlyUnit() throws {
        let radarOnly = gateJSON.replacingOccurrences(of: #""laser":{"ok":true,"mm":9999}"#,
                                                      with: #""laser":{"ok":false,"mm":9999,"present":false}"#)
        #expect(try SensorData.decode(Data(radarOnly.utf8)).laser.mounted == false)
        #expect(try SensorData.decode(Data(gateJSON.utf8)).laser.mounted, "an older Pi without the field has a laser")
    }

    @Test func readsTheAnnouncedPi() {
        let pi = FoundPi.from(name: "FestFlow senzor-poarta-arena (bytem3pro)",
                              txt: ["addr": "192.168.83.246", "port": "8080", "id": "senzor-poarta-arena", "host": "bytem3pro.local"])
        #expect(pi?.address == "192.168.83.246:8080")
        #expect(pi?.sensorId == "senzor-poarta-arena")
        #expect(pi?.host == "bytem3pro.local")
        #expect(FoundPi.from(name: "x", txt: ["host": "bytem3pro.local"])?.address == "bytem3pro.local:8080",
                "without an address, the .local name and the default port")
        #expect(FoundPi.from(name: "x", txt: ["id": "senzor-poarta-vest"]) == nil, "nothing to connect to")
        #expect(PiAddress.url(pi!.address, path: "data")?.absoluteString == "http://192.168.83.246:8080/data")
    }

    @Test func connectsByItselfToAFoundPi() {
        let model = SensorModel()
        model.address = "nowhere.invalid"
        let arena = FoundPi(name: "FestFlow senzor-poarta-arena (bytem3pro)", sensorId: "senzor-poarta-arena", address: "192.168.83.246:8080")
        model.discovered([arena])
        #expect(model.address == arena.address, "not connected yet: it takes the Pi it found")
        let gate = try! SensorData.decode(Data(gateJSON.utf8))
        model.record(gate)
        let other = FoundPi(name: "FestFlow senzor-poarta-vest (alt-pi)", sensorId: "senzor-poarta-vest", address: "192.168.83.250:8080")
        model.discovered([other])
        #expect(model.address == arena.address, "connected and working: it stays")
        #expect(model.found == [other])
    }

    /// Pe telefon, „bytem3pro.local” a mers, apoi a tăcut; anunțul sosise deja, deci nu se mai schimba nimic.
    @Test func switchesToTheAnnouncedAddressWhenThePiStopsAnswering() {
        let model = SensorModel()
        model.address = "bytem3pro.local"
        model.record(try! SensorData.decode(Data(gateJSON.utf8)))
        let vest = FoundPi(name: "FestFlow senzor-poarta-vest (alt-pi)", sensorId: "senzor-poarta-vest",
                           address: "192.168.83.250:8080", host: "alt-pi.local")
        let arena = FoundPi(name: "FestFlow senzor-poarta-arena (bytem3pro)", sensorId: "senzor-poarta-arena",
                            address: "192.168.83.246:8080", host: "bytem3pro.local")
        model.discovered([vest, arena])
        #expect(model.address == "bytem3pro.local", "the name works: it stays")
        model.missed()
        #expect(model.address == "bytem3pro.local", "one broken stream is not lost yet: it reconnects")
        #expect(!model.isLost)
        model.missed()
        #expect(model.address == arena.address, "lost: the same Pi, at the address it announced, not the first one found")
        model.missed(); model.missed()
        #expect(model.address == arena.address, "the announced address is silent too: it does not jump to another gate")
    }

    @Test func decodesBar() throws {
        let data = try SensorData.decode(Data(barJSON.utf8))
        #expect(data.cfg.mode == .bar)
        #expect(data.bar?.q == 2)
        #expect(data.bar?.p.map(\.st) == [.counter, .standing])
        #expect(data.gate == nil)
        #expect(data.uplink == nil)
    }

    @Test(arguments: [
        ("192.168.1.42", "http://192.168.1.42:8080/data"),
        (" raspberrypi.local ", "http://raspberrypi.local:8080/data"),
        ("http://10.0.0.5:9000/whatever", "http://10.0.0.5:9000/data"),
    ])
    func completesTheAddress(typed: String, expected: String) {
        #expect(PiAddress.url(typed, path: "data")?.absoluteString == expected)
    }

    @Test func rejectsAnEmptyAddress() {
        #expect(PiAddress.url("   ", path: "data") == nil)
    }

    @Test func sendsSettingsAsQuery() {
        #expect(PiAddress.url("pi.local", path: "set", query: ["gate_w": "900"])?.absoluteString == "http://pi.local:8080/set?gate_w=900")
    }

    @Test func changesArePostsWithTheKey() throws {
        let url = try #require(PiAddress.url("pi.local", path: "reset"))
        let change = SensorModel.urlRequest(url, change: true, key: " k7p2-x9qm-4hdt ")
        #expect(change.httpMethod == "POST")
        #expect(change.value(forHTTPHeaderField: "X-Festflow-Key") == "k7p2-x9qm-4hdt")
        let read = SensorModel.urlRequest(url, change: false, key: "k7p2-x9qm-4hdt")
        #expect(read.httpMethod == "GET")
        #expect(read.value(forHTTPHeaderField: "X-Festflow-Key") == nil, "the key is not sent with every /data poll")
        #expect(SensorModel.urlRequest(url, change: true, key: "  ").value(forHTTPHeaderField: "X-Festflow-Key") == nil)
    }

    @Test func recordsLaserHistoryAndRadarTrail() throws {
        let model = SensorModel()
        let gate = try SensorData.decode(Data(gateJSON.utf8))
        let bar = try SensorData.decode(Data(barJSON.utf8))
        let start = Date(timeIntervalSince1970: 1_000)
        model.record(gate, at: start)
        #expect(model.laserHistory == [LaserSample(time: start, mm: nil)], "9999 means nothing in range")
        model.record(bar, at: start.addingTimeInterval(1))
        #expect(model.laserHistory.last?.mm == 500)
        model.record(bar, at: start.addingTimeInterval(21))
        #expect(model.laserHistory.count == 2, "samples older than 20 s are dropped")
        for second in 22..<40 { model.record(gate, at: start.addingTimeInterval(Double(second))) }
        #expect(model.radarTrail.count == SensorModel.trailFrames)
        #expect(model.radarTrail.last == gate.radar.targets)
    }

    @Test func pinholeProjection() {
        let cam = Pinhole(size: CGSize(width: 300, height: 260))
        #expect(abs(cam.floor(x: 0, z: 2000).x - 150) < 0.001, "straight ahead is in the middle")
        let edge = cam.floor(x: 3000 * tan(Pinhole.halfFieldOfView), z: 3000).x
        #expect(abs(edge - 300) < 0.001, "the radar's 60° edge is the image edge")
        #expect(cam.floor(x: 0, z: 1000).y > cam.floor(x: 0, z: 4000).y, "nearer floor is lower in the image")
        #expect(cam.floor(x: 0, z: 1_000_000).y - cam.horizon < 1, "far away meets the horizon")
        #expect(cam.length(1750, z: 1000) == 4 * cam.length(1750, z: 4000), "four times nearer, four times bigger")
    }
}
