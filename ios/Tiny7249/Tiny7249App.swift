import SwiftUI

@main
struct Tiny7249App: App {
    var body: some Scene {
        WindowGroup {
            ContentView()
                .statusBar(hidden: true)
                .ignoresSafeArea()
        }
    }
}

struct ServerEntry: Codable, Identifiable {
    var id: UUID = UUID()
    var name: String
    var url: String
}

func normalizeServerURL(_ raw: String) -> String? {
    var s = raw.trimmingCharacters(in: .whitespacesAndNewlines)
    if s.isEmpty { return nil }
    if !s.contains("://") { s = "http://" + s }
    guard let u = URL(string: s), u.host != nil else { return nil }
    return s
}
