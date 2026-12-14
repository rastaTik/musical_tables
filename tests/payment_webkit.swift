// Drives the native form in macOS WebKit without injecting request headers.
import AppKit
import WebKit

@MainActor
final class PaymentCheck: NSObject, WKNavigationDelegate {
    let browser: WKWebView
    let url: URL
    private var submitted = false
    private var status = 0

    init(url: URL) {
        self.url = url
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        browser = WKWebView(frame: NSRect(x: 0, y: 0, width: 800, height: 600), configuration: configuration)
        super.init()
        browser.navigationDelegate = self
    }

    func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        if response.isForMainFrame {
            status = (response.response as? HTTPURLResponse)?.statusCode ?? 0
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if !submitted {
            guard status == 200 else { fail("Opening portal returned HTTP \(status)") }
            submitted = true
            browser.evaluateJavaScript("""
                document.querySelector('form[action*="/pay/"] button').click()
                """) { _, error in
                    if error != nil { self.fail("Deposit button could not be clicked") }
                }
            return
        }
        browser.evaluateJavaScript("document.querySelector('[data-order-status]')?.dataset.orderStatus ?? ''") { value, _ in
            let state = value as? String ?? ""
            print("WebKit final HTTP \(self.status), order state \(state.isEmpty ? "absent" : state)")
            exit(self.status == 200 && state == "awaiting_confirmation" ? 0 : 1)
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        fail("WebKit navigation failed (\((error as NSError).code))")
    }

    func fail(_ message: String) -> Never {
        print(message)
        exit(1)
    }
}

MainActor.assumeIsolated {
    let app = NSApplication.shared
    guard let input = readLine(), let url = URL(string: input) else { exit(2) }
    let check = PaymentCheck(url: url)
    check.browser.load(URLRequest(url: check.url))
    Timer.scheduledTimer(withTimeInterval: 20, repeats: false) { _ in
        MainActor.assumeIsolated { () -> Void in check.fail("WebKit timed out") }
    }
    app.run()
}
