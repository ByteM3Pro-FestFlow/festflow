import Foundation

/// Ce întoarce Raspberry Pi la `/data` (vezi `sensors/festflow_sensor.py`).
nonisolated struct SensorData: Decodable, Equatable, Sendable {
    enum Mode: String, Decodable, Sendable, CaseIterable {
        case gate, bar
    }

    /// O țintă din ultimul cadru radar: `x` lateral, `y` drept înainte (mm), `s` viteza (cm/s).
    struct RawTarget: Decodable, Equatable, Sendable {
        let x, y, s: Int
    }

    struct Radar: Decodable, Equatable, Sendable {
        let ok: Bool
        let fps: Double
        let fw: String
        let targets: [RawTarget]

        enum CodingKeys: String, CodingKey {
            case ok, fps, fw
            case targets = "t"
        }
    }

    struct Laser: Decodable, Equatable, Sendable {
        let ok: Bool
        let mm: Int
        /// Lipsește la un Pi mai vechi; `false` când unitatea rulează doar cu radarul.
        let present: Bool?

        var mounted: Bool { present ?? true }
    }

    struct Config: Decodable, Equatable, Sendable {
        let mode: Mode
        let gateW, gateSwap, hw, len, spot, hold, svc: Int
    }

    struct Uplink: Decodable, Equatable, Sendable {
        let ok: Bool?
        let queued, sent: Int
        let error, sensorId: String
        /// De unde știe Pi-ul ora: "ntp", "server", sau "" cât timp ceasul nu e sigur.
        let clock: String?
    }

    enum Direction: String, Decodable, Sendable {
        case entry = "in"
        case exit = "out"
        case unknown
    }

    struct Pass: Decodable, Equatable, Sendable {
        let at: String
        let dir: Direction
    }

    struct Target: Decodable, Equatable, Sendable {
        let x, y: Int
    }

    struct Gate: Decodable, Equatable, Sendable {
        let entries, exits, unknown, total, seq: Int
        let broken: Bool
        let minutes: [Int]
        let last: [Pass]
        let targets: [Target]

        enum CodingKeys: String, CodingKey {
            case entries = "in"
            case exits = "out"
            case unknown, total, seq, broken, minutes, last, targets
        }
    }

    struct Person: Decodable, Equatable, Identifiable, Sendable {
        enum State: String, Decodable, Sendable {
            case counter = "c"
            case moving = "m"
            case standing = "s"
            case remembered = "h"
        }

        let id: String
        let x, y: Int
        let st: State
    }

    struct Bar: Decodable, Equatable, Sendable {
        let q: Int
        let front: Bool
        let served: Int
        let avg: Double
        let wait: Int
        let p: [Person]
    }

    let sim: Bool
    let radar: Radar
    let laser: Laser
    let cfg: Config
    let uplink: Uplink?
    let gate: Gate?
    let bar: Bar?

    static func decode(_ data: Data) throws -> SensorData {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return try decoder.decode(SensorData.self, from: data)
    }
}
