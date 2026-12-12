import Foundation

/// Unde se află API-ul. Adresa vine din configurarea de build, niciodată din cod.
public struct APIConfiguration: Hashable, Sendable {
    public enum ConfigurationError: Error, Equatable {
        case missingBaseURL
        case invalidBaseURL(String)
    }

    /// Cheia din Info.plist completată din `API_BASE_URL` (Config/Base.xcconfig).
    public static let infoPlistKey = "FFAPIBaseURL"

    public let baseURL: URL

    public init(baseURLString: String) throws {
        guard
            let url = URL(string: baseURLString),
            let scheme = url.scheme?.lowercased(), ["http", "https"].contains(scheme),
            let host = url.host(), !host.isEmpty
        else { throw ConfigurationError.invalidBaseURL(baseURLString) }
        baseURL = url
    }

    public init(bundle: Bundle) throws {
        guard let value = bundle.object(forInfoDictionaryKey: Self.infoPlistKey) as? String, !value.isEmpty else {
            throw ConfigurationError.missingBaseURL
        }
        try self.init(baseURLString: value)
    }
}
