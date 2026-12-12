// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "SyncQueue",
    platforms: [.iOS(.v17), .macOS(.v14)],
    products: [
        .library(name: "SyncQueue", targets: ["SyncQueue"])
    ],
    targets: [
        .target(name: "SyncQueue"),
        .testTarget(name: "SyncQueueTests", dependencies: ["SyncQueue"]),
    ]
)
