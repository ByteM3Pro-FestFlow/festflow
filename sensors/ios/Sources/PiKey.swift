import Foundation
import Security

/// Cheia cu care aplicația schimbă reglajele Pi-ului. Stă în Keychain, nu în UserDefaults.
nonisolated enum PiKey {
    /// Antetul în care Pi-ul caută cheia (`FESTFLOW_KEY` pe Pi).
    static let header = "X-Festflow-Key"

    private static var item: [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: "festflow-senzor",
            kSecAttrAccount as String: "pi-key",
        ]
    }

    static func load() -> String {
        var query = item
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var found: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &found) == errSecSuccess,
              let data = found as? Data else { return "" }
        return String(decoding: data, as: UTF8.self)
    }

    static func save(_ key: String) {
        SecItemDelete(item as CFDictionary)
        guard !key.isEmpty else { return }
        var query = item
        query[kSecValueData as String] = Data(key.utf8)
        query[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        SecItemAdd(query as CFDictionary, nil)
    }
}
