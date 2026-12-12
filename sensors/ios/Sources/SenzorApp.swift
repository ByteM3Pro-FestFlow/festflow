import SwiftUI

@main
struct SenzorApp: App {
    @State private var model = SensorModel()

    var body: some Scene {
        WindowGroup {
            ContentView(model: model)
        }
    }
}
