// Capture the actual isolated Admin screens in native WebKit.
import AppKit
import WebKit

struct BrowserCheckError: Error {
    let step: String
}

@MainActor
final class ObservabilityBrowser {
    let origin: URL
    let folder: URL
    let correlation: String

    init(origin: URL, folder: URL, correlation: String) {
        self.origin = origin
        self.folder = folder
        self.correlation = correlation
    }

    func wait(_ view: WKWebView, _ condition: String, _ step: String, count: Int = 100) async throws {
        for _ in 0..<count {
            if !view.isLoading, (try? await view.evaluateJavaScript(condition)) as? Bool == true { return }
            try await Task.sleep(for: .milliseconds(100))
        }
        throw BrowserCheckError(step: step)
    }

    func image(_ view: WKWebView, name: String) async throws {
        let image = try await view.takeSnapshot(configuration: nil)
        guard let data = image.tiffRepresentation, let bitmap = NSBitmapImageRep(data: data),
              let png = bitmap.representation(using: .png, properties: [:]) else {
            throw BrowserCheckError(step: "screenshot conversion")
        }
        try png.write(to: folder.appendingPathComponent(name))
    }

    func actualScreen(_ locale: String, health: String, logs: String) async throws {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        let frame = NSRect(x: 0, y: 0, width: 1280, height: 1000)
        let view = WKWebView(frame: frame, configuration: configuration)
        let window = NSWindow(contentRect: frame, styleMask: [.titled, .closable], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.title = "Musical Tables · Isolated observability check"
        window.contentView = view
        window.center()
        window.makeKeyAndOrderFront(nil)
        window.orderFrontRegardless()
        defer { window.close() }
        view.load(URLRequest(url: URL(string: origin.absoluteString + "/admin/login?lang=" + locale)!))
        try await wait(view, "Boolean(document.querySelector('input[name=email]'))", "login form")
        _ = try await view.evaluateJavaScript(#"""
          (() => {
            const form = document.querySelector('form[action="/admin/login"]');
            form.elements.email.value = 'observer@example.test';
            form.elements.password.value = 'isolated observability fixture password';
            form.requestSubmit(); return true;
          })()
          """#)
        try await wait(view, #"Boolean(document.querySelector('nav a[href="/admin/system-health"]'))"#, "system menu")
        _ = try await view.evaluateJavaScript(#"document.querySelector('nav a[href="/admin/system-health"]').click(); true"#)
        try await wait(view, "document.querySelectorAll('.system-card').length >= 7 && document.body.textContent.includes('SQLite')", "live dashboard")
        try await wait(view, """
            getComputedStyle(document.querySelector('.admin-header')).backgroundColor === 'rgb(25, 56, 46)' &&
            getComputedStyle(document.querySelector('.admin-nav a')).color === 'rgb(244, 245, 241)'
            """, "green header and readable navigation")
        let heading = try await view.evaluateJavaScript("document.documentElement.lang + ':' + document.querySelector('h1').textContent") as? String
        guard heading == locale + ":" + health else { throw BrowserCheckError(step: "health translation") }
        if locale == "en" {
            _ = try await view.evaluateJavaScript("window.firstSample = document.querySelector('.system-updated time').textContent; true")
            // An offscreen CI desktop can report a hidden document even while taking snapshots.
            if (try await view.evaluateJavaScript("document.hidden")) as? Bool == true {
                _ = try await view.evaluateJavaScript("Object.defineProperty(document, 'hidden', {get: () => false}); true")
            }
            try await wait(view, "document.querySelector('.system-updated time').textContent !== window.firstSample", "15-second refresh", count: 210)
        }
        try await image(view, name: "health-" + locale + ".png")
        _ = try await view.evaluateJavaScript(#"document.querySelector('nav a[href="/admin/system-logs"]').click(); true"#)
        try await wait(view, "Boolean(document.querySelector('.system-filters'))", "log screen")
        let logTitle = try await view.evaluateJavaScript("document.querySelector('h1').textContent") as? String
        guard logTitle == logs else { throw BrowserCheckError(step: "log translation") }
        try await image(view, name: "logs-" + locale + ".png")
        _ = try await view.evaluateJavaScript("""
          (() => {
            const form = document.querySelector('.system-filters');
            form.elements.severity.value = 'info';
            form.elements.component.value = 'web';
            form.elements.request_id.value = '\(correlation)';
            form.requestSubmit(); return true;
          })()
        """)
        try await wait(view, "location.search.includes('request_id=') && document.querySelectorAll('tbody tr').length === 1 && document.body.textContent.includes('/robots.txt')", "correlated log filter")
        print("PASS \(locale) actual System Health, System Logs and request filter")
    }
}

MainActor.assumeIsolated {
    let app = NSApplication.shared
    app.setActivationPolicy(.regular)
    app.activate()
    let input = CommandLine.arguments
    guard input.count == 4, let url = URL(string: input[1]) else { exit(2) }
    let check = ObservabilityBrowser(origin: url, folder: URL(fileURLWithPath: input[2]), correlation: input[3])
    Task { @MainActor in
        do {
            try await check.actualScreen("hy", health:"Համակարգի վիճակ", logs:"Համակարգի մատյան")
            try await check.actualScreen("en", health:"System Health", logs:"System Logs")
            try await check.actualScreen("ru", health:"Состояние системы", logs:"Системный журнал")
            exit(0)
        } catch {
            print("Browser verification failed at \((error as? BrowserCheckError)?.step ?? error.localizedDescription)")
            exit(1)
        }
    }
    app.run()
}
