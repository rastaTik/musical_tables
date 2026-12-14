// Drives the same storefront controls and native deposit form used by customers.
import AppKit
import WebKit

struct CheckFailure: Error, CustomStringConvertible {
    let description: String
    init(_ message: String) { description = message }
}

@MainActor
final class CheckoutBrowser {
    let origin: URL
    var store = WKWebsiteDataStore.nonPersistent()
    let day: String
    let later: String

    init(origin: URL, day: String, later: String) {
        self.origin = origin
        self.day = day
        self.later = later
    }

    func browser() -> WKWebView {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = store
        return WKWebView(frame: NSRect(x: 0, y: 0, width: 900, height: 740), configuration: configuration)
    }

    func open(_ view: WKWebView, _ path: String) {
        view.load(URLRequest(url: origin.appendingPathComponent(path)))
    }

    func js(_ view: WKWebView, _ script: String) async throws {
        _ = try await view.evaluateJavaScript("(() => { " + script + "; return true })()")
    }

    func wait(_ view: WKWebView, _ condition: String, _ label: String) async throws {
        for _ in 0..<120 {
            if !view.isLoading, (try? await view.evaluateJavaScript(condition)) as? Bool == true { return }
            try await Task.sleep(for: .milliseconds(100))
        }
        throw CheckFailure(label)
    }

    func cart(_ view: WKWebView, _ locale: String, _ date: String) async throws {
        open(view, locale + "/cart")
        try await wait(view, "location.pathname === '/" + locale + "/cart' && typeof BoardCart !== 'undefined' && typeof route === 'function'", "load cart")
        try await js(view, """
          BoardCart.update(cart => { cart.date = '\(date)';
            cart.items = [{ id: 'fixture', sku: 'cheese', variant: 'small', quantity: 2 }];
          });
          route(); refreshCartDates();
          """)
        try await wait(view, "Boolean(document.querySelector('[data-board-checkout]:not(:disabled)'))", "cart availability")
        try await js(view, "document.querySelector('[data-board-checkout]').click()")
        try await wait(view, "Boolean(document.querySelector('#booking[open] [name=email]'))", "open checkout")
        try await js(view, """
          const form = document.querySelector('#flow');
          for (const [name, val] of Object.entries({name:'Checkout fixture', email:'checkout@example.test',
              phone:'213-555-0100', address:'90012', notes:''})) {
            form.elements[name].value = val;
            form.elements[name].dispatchEvent(new Event('input', {bubbles:true}));
          }
          form.elements.accepted.click();
          """)
    }

    func submit(_ view: WKWebView, rapid: Bool = false) async throws {
        try await js(view, "document.querySelector('#next').click();" + (rapid ? "document.querySelector('#next').click();" : ""))
    }

    func run() async throws {
        let first = browser()
        try await cart(first, "en", day)
        try await submit(first, rapid: true)
        try await wait(first, "Boolean(document.querySelector('.form-error')?.textContent)", "detect lost response")
        open(first, "en/cart")
        try await wait(first, "Boolean(document.querySelector('[data-checkout-resume]'))", "reload and recover")
        try await js(first, "document.querySelector('[data-checkout-resume]').click()")
        try await wait(first, "location.pathname.includes('/order/') && Boolean(document.querySelector('[data-order-status]'))", "recovered receipt")
        let original = first.url!.path
        try await js(first, #"document.querySelector('form[action*="/pay/"] button').click()"#)
        try await wait(first, "document.querySelector('[data-order-status]')?.dataset.orderStatus === 'awaiting_confirmation'", "native mock deposit")
        try await Task.sleep(for: .seconds(2))
        first.reload()
        try await wait(first, #"Boolean(document.querySelector('a[href$=".pdf"]'))"#, "invoice linked on portal")
        print("PASS rapid submit, lost response, reload, original receipt, mock deposit and invoice")

        open(first, "hy/cart")
        try await wait(first, "Boolean(document.querySelector('[data-checkout-new]'))", "show Armenian new checkout")
        try await js(first, "document.querySelector('[data-checkout-new]').click()")
        try await wait(first, "document.querySelector('#checkout-recovery')?.hidden === true", "new checkout selection")
        try await cart(first, "hy", day)
        try await submit(first)
        try await wait(first, "location.pathname.startsWith('/hy/order/')", "intentional Armenian order")
        guard first.url!.lastPathComponent != original.split(separator:"/").last.map(String.init) else {
            throw CheckFailure("new order reused prior receipt")
        }
        print("PASS deliberate new order through Armenian checkout")

        store = WKWebsiteDataStore.nonPersistent()
        let shared = browser()
        let second = browser()
        async let left: Void = cart(shared, "ru", later)
        async let right: Void = cart(second, "ru", later)
        _ = try await (left, right)
        async let leftSubmit: Void = submit(shared)
        async let rightSubmit: Void = submit(second)
        _ = try await (leftSubmit, rightSubmit)
        try await wait(shared, "location.pathname.startsWith('/ru/order/')", "first shared-tab receipt")
        try await wait(second, "location.pathname.startsWith('/ru/order/')", "second shared-tab receipt")
        guard shared.url!.path == second.url!.path else { throw CheckFailure("tabs received different orders") }
        try await wait(shared, "!JSON.stringify(localStorage).includes(location.pathname.split('/').pop()) && !JSON.stringify(localStorage).includes('checkout@example.test')", "no secret storage")
        print("PASS simultaneous Russian checkout in two tabs and no receipt credential or contacts in local storage")

        open(shared, "en/cart")
        try await wait(shared, "Boolean(document.querySelector('[data-checkout-new]'))", "prepare expired attempt")
        try await js(shared, "document.querySelector('[data-checkout-new]').click()")
        try await wait(shared, "document.querySelector('#checkout-recovery')?.hidden === true", "new attempt before expiry")
        try await cart(shared, "en", later)
        try await js(shared, "window.fixtureExpired = false; fetch('/api/checkout?fixture=expire', {method:'POST',body:'{}'}).then(r => { window.fixtureExpired = r.ok; })")
        try await wait(shared, "window.fixtureExpired === true", "injected expiry")
        try await submit(shared)
        try await wait(shared, "Boolean(document.querySelector('.form-error')?.textContent)", "expired attempt rejected")
        try await js(shared, "document.querySelector('#close').click()")
        try await wait(shared, "document.querySelector('#checkout-recovery')?.textContent.includes('expired')", "expiry displayed")
        print("PASS expired attempt blocked and explicit new order remains available")
    }
}

MainActor.assumeIsolated {
    let app = NSApplication.shared
    let values = CommandLine.arguments
    guard values.count == 4, let origin = URL(string: values[1]) else { exit(2) }
    let fixture = CheckoutBrowser(origin: origin, day: values[2], later: values[3])
    Task { @MainActor in
        do { try await fixture.run(); exit(0) }
        catch { print("Browser check failed: \(error)"); exit(1) }
    }
    app.run()
}
