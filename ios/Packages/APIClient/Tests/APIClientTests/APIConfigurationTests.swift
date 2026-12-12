import Foundation
import Testing
@testable import APIClient

@Test(arguments: ["https://api.andreinita.com", "http://127.0.0.1:8000", "http://mac.local:8000"])
func acceptsHTTPAddresses(_ address: String) throws {
    #expect(try APIConfiguration(baseURLString: address).baseURL.absoluteString == address)
}

// „https:” este exact ce rămâne dacă în xcconfig lipsește $() dintre bare.
@Test(arguments: ["", "https:", "api.andreinita.com", "ftp://api.andreinita.com"])
func rejectsBrokenAddresses(_ address: String) {
    #expect(throws: APIConfiguration.ConfigurationError.invalidBaseURL(address)) {
        try APIConfiguration(baseURLString: address)
    }
}

@Test func reportsMissingKey() {
    #expect(throws: APIConfiguration.ConfigurationError.missingBaseURL) {
        try APIConfiguration(bundle: .main)
    }
}

