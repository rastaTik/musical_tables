import AppKit
import WebKit

@MainActor
final class SeasonalEditorCheck: NSObject, WKNavigationDelegate, WKUIDelegate {
    let browser: WKWebView
    let window: NSWindow
    let args: [String: Any]
    let source: String
    var popup: WKWebView?

    init(width: Int, args: [String: Any], source: String) {
        self.args = args
        self.source = source
        let frame = NSRect(x: 0, y: 0, width: width, height: 850)
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.preferences.javaScriptCanOpenWindowsAutomatically = args["mode"] as? String == "native-preview"
        browser = WKWebView(frame: frame, configuration: config)
        window = NSWindow(contentRect: frame, styleMask: [.titled], backing: .buffered, defer: false)
        super.init()
        window.contentView = browser
        window.makeKeyAndOrderFront(nil)
        browser.navigationDelegate = self
        browser.uiDelegate = self
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        let result = WKWebView(frame: browser.frame, configuration: configuration)
        result.navigationDelegate = self
        popup = result
        return result
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        let inputs = webView === browser ? args : ["mode": "preview"]
        webView.callAsyncJavaScript(source, arguments: inputs, in: nil, in: .page) { result in
            switch result {
            case .success(let value):
                if value as? String == "WAIT" { return }
                print(value)
                exit(0)
            case .failure(let error):
                let details = (error as NSError).userInfo["WKJavaScriptExceptionMessage"] ?? error.localizedDescription
                print(details)
                exit(1)
            }
        }
    }
}

MainActor.assumeIsolated {
    let app = NSApplication.shared
    let values = CommandLine.arguments
    guard values.count == 4, let width = Int(values[2]), let url = URL(string: values[1]),
          let inputs = try? JSONSerialization.jsonObject(with: Data(values[3].utf8)) as? [String: Any],
          let source = try? String(contentsOfFile: ProcessInfo.processInfo.environment["WEBKIT_CHECK_SOURCE"]
                                  ?? "tests/seasonal_editor_browser.js", encoding: .utf8),
          let token = ProcessInfo.processInfo.environment["FIXTURE_ADMIN_SESSION"],
          let cookie = HTTPCookie(properties: [.domain: "127.0.0.1", .path: "/admin",
                                                .name: "mt_admin_session", .value: token]) else { exit(2) }
    let runner = SeasonalEditorCheck(width: width, args: inputs, source: source)
    runner.browser.configuration.websiteDataStore.httpCookieStore.setCookie(cookie) {
        runner.browser.load(URLRequest(url: url))
    }
    Timer.scheduledTimer(withTimeInterval: 20, repeats: false) { _ in
        print("WebKit timed out")
        exit(1)
    }
    app.run()
}
