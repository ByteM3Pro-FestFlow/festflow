// swift-tools-version: 6.0
import PackageDescription

// Doar generatorul, separat de aplicație: cine construiește aplicația nu îl descarcă.
// Se pornește din scripts/generate-api.sh. Versiunea e fixă, ca toți să obțină același cod.
let package = Package(
    name: "APIGenerator",
    platforms: [.macOS(.v14)],
    dependencies: [
        .package(url: "https://github.com/apple/swift-openapi-generator", exact: "1.14.4")
    ],
    targets: [.target(name: "Anchor")]
)
