import Foundation
import HTTPTypes
import OpenAPIRuntime
import OpenAPIURLSession

extension Client {
    /// Clientul generat, legat de adresa și de tokenul din configurare.
    public init(configuration: APIConfiguration) {
        let session = URLSessionConfiguration.default
        // Pe rețeaua de festival e mai bine o eroare clară decât un minut de așteptare.
        session.timeoutIntervalForRequest = 15
        session.waitsForConnectivity = false
        self.init(
            serverURL: configuration.baseURL,
            transport: URLSessionTransport(configuration: .init(session: URLSession(configuration: session))),
            middlewares: [BearerTokenMiddleware(token: configuration.token)]
        )
    }
}

/// Pune tokenul fix la fiecare cerere, cum cere `contracts/README.md`.
public struct BearerTokenMiddleware: ClientMiddleware {
    private let token: String?

    public init(token: String?) {
        self.token = token
    }

    public func intercept(
        _ request: HTTPRequest,
        body: HTTPBody?,
        baseURL: URL,
        operationID: String,
        next: @Sendable (HTTPRequest, HTTPBody?, URL) async throws -> (HTTPResponse, HTTPBody?)
    ) async throws -> (HTTPResponse, HTTPBody?) {
        var request = request
        if let token { request.headerFields[.authorization] = "Bearer \(token)" }
        return try await next(request, body, baseURL)
    }
}
