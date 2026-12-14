// Native browser acceptance for the isolated Backup Center.
import AppKit
import WebKit

struct BrowserError: Error { let step: String }

@MainActor
final class Verification {
    let origin: String
    let output: URL

    init(_ origin: String, _ output: String) {
        self.origin = origin
        self.output = URL(fileURLWithPath: output)
    }

    func wait(_ view: WKWebView, _ expression: String, _ step: String) async throws {
        for _ in 0..<100 {
            if !view.isLoading, (try? await view.evaluateJavaScript(expression)) as? Bool == true { return }
            try await Task.sleep(for: .milliseconds(100))
        }
        throw BrowserError(step: step)
    }

    func capture(_ view: WKWebView, _ file: String) async throws {
        let image = try await view.takeSnapshot(configuration: nil)
        guard let data = image.tiffRepresentation, let bitmap = NSBitmapImageRep(data: data),
              let png = bitmap.representation(using: .png, properties: [:]) else { throw BrowserError(step: "snapshot") }
        try png.write(to: output.appendingPathComponent(file))
    }

    func submit(_ view: WKWebView, _ action: String, _ marker: String) async throws {
        _ = try await view.evaluateJavaScript("""
            (() => {
                const form = document.querySelector('input[name=action][value="\(action)"]').form;
                form.elements.confirmed.checked = true; form.requestSubmit(); return true;
            })()
            """)
        try await Task.sleep(for: .milliseconds(400))
        for _ in 0..<9 {
            if !view.isLoading,
               (try? await view.evaluateJavaScript("Boolean(document.querySelector('\(marker)'))")) as? Bool == true { return }
            if !view.isLoading { view.reload() }
            try await Task.sleep(for: .milliseconds(900))
        }
        throw BrowserError(step: "native confirmed \(action)")
    }

    func locale(_ locale: String, _ backup: String, _ health: String, _ restored: String) async throws {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let frame = NSRect(x: 0, y: 0, width: 1280, height: 1040)
        let web = WKWebView(frame: frame, configuration: config)
        let window = NSWindow(contentRect: frame, styleMask: [.titled, .closable], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.title = "Musical Tables · Isolated recovery"
        window.contentView = web
        window.center()
        window.makeKeyAndOrderFront(nil)
        defer { window.close() }
        web.load(URLRequest(url: URL(string: origin + "/admin/login?lang=" + locale)!))
        try await wait(web, "Boolean(document.querySelector('input[name=email]'))", "sign-in")
        _ = try await web.evaluateJavaScript(#"""
            (() => {
              const form = document.querySelector('form[action="/admin/login"]');
              form.elements.email.value = 'system-admin@example.test';
              form.elements.password.value = 'isolated system password';
              form.requestSubmit(); return true;
            })()
            """#)
        try await wait(web, #"Boolean(document.querySelector('nav a[href="/admin/backups"]'))"#, "existing Admin menu")
        _ = try await web.evaluateJavaScript(#"document.querySelector('nav a[href="/admin/backups"]').click(); true"#)
        try await wait(web, "document.documentElement.lang === '\(locale)' && document.querySelector('h1').textContent === '\(backup)' && document.querySelector('input[name=enabled]').checked === false", "localized Backup Center and default OFF")
        if locale == "en" {
            try await submit(web, "backup", "select[name=archive]")
            try await submit(web, "restore", ".system-table tbody tr:nth-child(2)")
        }
        try await wait(web, "document.body.textContent.includes('AES-256-GCM') && document.querySelectorAll('.system-table tbody tr').length >= 2",
                       "measured backup and restore history")
        try await capture(web, "backup-\(locale).png")
        _ = try await web.evaluateJavaScript(#"document.querySelector('nav a[href="/admin/system-health"]').click(); true"#)
        try await wait(web, "document.querySelector('h1').textContent === '\(health)' && [...document.querySelectorAll('.system-card dt')].some(x => x.textContent === '\(restored)' && /^20[0-9]{2}-/.test(x.nextElementSibling.textContent))",
                       "localized health with measured verified restore")
        try await capture(web, "health-\(locale).png")
        print("PASS \(locale) actual Backup Center and System Health")
    }
}

MainActor.assumeIsolated {
    let application = NSApplication.shared
    application.setActivationPolicy(.regular)
    application.activate()
    let args = CommandLine.arguments
    guard args.count == 3 else { exit(2) }
    let browser = Verification(args[1], args[2])
    Task { @MainActor in
        do {
            try await browser.locale("en", "Backup Center", "System Health", "Last verified restore")
            try await browser.locale("hy", "Պահուստավորման կենտրոն", "Համակարգի վիճակ", "Վերջին ստուգված վերականգնումը")
            try await browser.locale("ru", "Центр резервного копирования", "Состояние системы", "Последнее проверенное восстановление")
            exit(0)
        } catch {
            print("Browser verification failed at \((error as? BrowserError)?.step ?? error.localizedDescription)")
            exit(1)
        }
    }
    application.run()
}
