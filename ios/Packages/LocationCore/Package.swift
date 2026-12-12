// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "LocationCore",
    platforms: [.iOS(.v17), .macOS(.v14)],
    products: [
        .library(name: "LocationCore", targets: ["LocationCore"])
    ],
    targets: [
        .target(name: "LocationCore"),
        .testTarget(name: "LocationCoreTests", dependencies: ["LocationCore"]),
    ]
)
