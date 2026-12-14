// Exercise the native administrator forms with isolated authenticator fixtures.
import AppKit
import WebKit

struct SecurityFailure: Error, CustomStringConvertible {
    let description: String
    init(_ text: String) { description = text }
}

@MainActor
final class SecurityBrowser {
    let origin: URL

    init(_ origin: URL) { self.origin = origin }

    func evaluate(_ view: WKWebView, _ source: String) async throws -> Any? {
        try await view.evaluateJavaScript(source)
    }

    func wait(_ view: WKWebView, _ condition: String, _ name: String) async throws {
        for _ in 0..<100 {
            if !view.isLoading, (try? await evaluate(view, condition)) as? Bool == true { return }
            try await Task.sleep(for: .milliseconds(100))
        }
        throw SecurityFailure(name)
    }

    func form(_ view: WKWebView, _ selector: String, fields: [String:String] = [:]) async throws {
        let encoded = String(data: try JSONSerialization.data(withJSONObject: fields), encoding: .utf8)!
        _ = try await evaluate(view, """
          (() => {
            const form = \(selector);
            for (const [name, value] of Object.entries(\(encoded))) form.elements[name].value = value;
            form.requestSubmit();
            return true;
          })()
          """)
    }

    func fixtureValue(_ name: String, _ locale: String) async throws -> String {
        let url = URL(string: origin.absoluteString + "/fixture/" + name + "?lang=" + locale)!
        let (bytes, response) = try await URLSession.shared.data(from: url)
        guard (response as? HTTPURLResponse)?.statusCode == 200,
              let code = String(data: bytes, encoding: .utf8) else { throw SecurityFailure("fixture factor") }
        return code
    }

    func factor(_ locale: String) async throws -> String {
        try await fixtureValue("factor", locale)
    }

    func signIn(_ view: WKWebView, _ locale: String, _ factor: String = "") async throws {
        try await wait(view, "location.pathname === '/admin/login' && Boolean(document.querySelector('input[name=email]'))", "login form")
        try await form(view, #"document.querySelector('form[action="/admin/login"]')"#, fields: [
            "email":"browser-" + locale + "@example.test",
            "password":"isolated security browser password",
            "factor":factor,
        ])
    }

    func securityForm(_ action: String) -> String {
        #"document.querySelector('input[name=action][value="# + "\"" + action + "\"" + #"]').form"#
    }

    func openCenter(_ view: WKWebView) async throws {
        try await wait(view, #"Boolean(document.querySelector('nav a[href="/admin/security"]'))"#, "Security nav link")
        _ = try await evaluate(view, #"document.querySelector('nav a[href="/admin/security"]').click(); true"#)
        try await wait(view, "location.pathname === '/admin/security'", "Security Center")
    }

    func logout(_ view: WKWebView) async throws {
        try await form(view, #"document.querySelector('form[action="/admin/logout"]')"#)
        try await wait(view, "location.pathname === '/admin/login'", "logout")
    }

    func run(_ locale: String, _ title: String) async throws {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let view = WKWebView(frame: NSRect(x: 0, y: 0, width: 920, height: 740), configuration: config)
        let uri = URL(string: origin.absoluteString + "/admin/login?lang=" + locale)!
        view.load(URLRequest(url: uri))
        try await signIn(view, locale)
        try await openCenter(view)
        let localized = try await evaluate(view, "document.documentElement.lang + ':' + document.querySelector('h1').textContent") as? String
        guard localized == locale + ":" + title else { throw SecurityFailure("localized heading") }
        try await form(view, securityForm("revoke_others"))
        try await wait(view, "Boolean(document.querySelector('input[value=enroll]'))", "session revocation")
        try await form(view, securityForm("enroll"))
        try await wait(view, #"document.querySelector('img[src="/admin/security/qr"]')?.naturalWidth > 0"#, "local QR")
        try await form(view, securityForm("activate"), fields:["factor":try await factor(locale)])
        try await wait(view, "document.querySelectorAll('li code').length === 10", "one-time recovery codes")
        guard let code = try await evaluate(view, "document.querySelector('li code').textContent") as? String else {
            throw SecurityFailure("recovery display")
        }
        view.load(URLRequest(url: origin.appendingPathComponent("admin/security")))
        try await wait(view, "location.pathname === '/admin/security' && document.querySelectorAll('li code').length === 0", "codes hidden on reload")
        try await logout(view)
        try await signIn(view, locale, code)
        try await openCenter(view)
        try await logout(view)
        try await signIn(view, locale, code)
        try await wait(view, "location.pathname === '/admin/login' && Boolean(document.querySelector('[role=alert]'))", "used code rejected")
        try await signIn(view, locale, try await factor(locale))
        try await openCenter(view)
        try await form(view, securityForm("reauth"), fields:["password":"isolated security browser password",
                                                               "factor":try await factor(locale)])
        try await wait(view, #"Boolean(document.querySelector('[data-security-event="reauthenticated"]'))"#, "step-up")
        print("PASS \(locale) Security Center, local QR, activation, recovery replay rejection, TOTP and step-up")
        if locale == "en" {
            let path = try await fixtureValue("reset", locale)
            view.load(URLRequest(url: URL(string: origin.absoluteString + path)!))
            try await wait(view, #"Boolean(document.querySelector('form[action="/admin/reset-password"]'))"#, "password reset")
            let password = "isolated browser reset password"
            try await form(view, #"document.querySelector('form[action="/admin/reset-password"]')"#,
                           fields:["password":password, "confirm":password])
            try await wait(view, "location.search === '?reset=done'", "reset form retained Origin")
            try await form(view, #"document.querySelector('form[action="/admin/login"]')"#,
                           fields:["email":"browser-en@example.test", "password":password])
            try await wait(view, "document.querySelector('[role=alert]')?.textContent.includes('code') === true", "reset preserves MFA")
            print("PASS native password reset changed the password while preserving the existing MFA requirement")
        }
    }
}

MainActor.assumeIsolated {
    let app = NSApplication.shared
    guard CommandLine.arguments.count == 2, let origin = URL(string: CommandLine.arguments[1]) else { exit(2) }
    let fixture = SecurityBrowser(origin)
    Task { @MainActor in
        do {
            for (locale, title) in [("hy","Անվտանգության կենտրոն"),("en","Security Center"),("ru","Центр безопасности")] {
                try await fixture.run(locale, title)
            }
            exit(0)
        } catch {
            print("Security browser check failed: \(type(of: error))")
            if let check = error as? SecurityFailure { print(check.description) }
            exit(1)
        }
    }
    app.run()
}
