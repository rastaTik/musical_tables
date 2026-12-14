import AppKit
import WebKit

@MainActor
final class HomepageCheck: NSObject, WKNavigationDelegate {
    let browser: WKWebView
    let window: NSWindow
    let origin: URL
    let scenarios = [(1440, "en"), (820, "ru"), (375, "hy")]
    private var scenario = 0
    var width: Int { scenarios[scenario].0 }
    var locale: String { scenarios[scenario].1 }
    private var phase = 0

    init(origin: URL) {
        self.origin = origin
        let config = WKWebViewConfiguration()
        config.preferences.tabFocusesLinks = true
        config.websiteDataStore = .nonPersistent()
        let frame = NSRect(x: 0, y: 0, width: 1440, height: 840)
        browser = WKWebView(frame: frame, configuration: config)
        window = NSWindow(contentRect: frame, styleMask: [.titled], backing: .buffered, defer: false)
        super.init()
        browser.navigationDelegate = self
        window.contentView = browser
        window.center()
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(browser)
    }

    func loadHomepage() {
        window.setContentSize(NSSize(width: width, height: 840))
        browser.load(URLRequest(url: origin.appendingPathComponent(locale, isDirectory: true)))
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if phase == 0 {
            window.makeKeyAndOrderFront(nil)
            window.makeFirstResponder(browser)
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + .milliseconds(150)) {
            self.checkPage()
        }
    }

    private func checkPage() {
        let check: String
        if phase == 0 {
            check = """
                const sections = [...document.querySelector('#page').children].map(node => node.className);
                assert(innerWidth === \(width), 'browser viewport width: ' + innerWidth);
                assert(sections.join('|') === 'hero-slider|section home-divisions|section home-story|section home-booking', 'homepage hierarchy');
                const cards = [...document.querySelectorAll('.division-card')];
                const links = cards.map(card => card.querySelector('a'));
                assert(cards.map(card => card.dataset.division).join() === 'catering,classes,shop', 'three ordered divisions');
                assert(cards.map(card => card.querySelector('h3').textContent).join('|') ===
                    {hy:'Քեթրինգ|Դասընթացներ|Խանութ',en:'Catering|Cooking Classes|Shop',ru:'Кейтеринг|Мастер-классы|Магазин'}[lang], 'localized headings');
                assert(links.every((link,i) => link.pathname === '/' + lang + '/' + cards[i].dataset.division), 'division destinations');
                const cateringLinks = [...document.querySelectorAll('#catering-subnav a')].map(link => link.pathname);
                assert(cateringLinks.join() === ['catering/build-your-menu','signature-boards','seasonal','weddings']
                    .map(route => '/' + lang + '/' + route).join(), 'existing catering navigation');
                assert(document.querySelector('.home-booking a').pathname === '/' + lang + '/catering/build-your-menu', 'final booking CTA');
                const rects = cards.map(card => card.getBoundingClientRect());
                assert(rects.every(rect => Math.abs(rect.width - rects[0].width) < 2), 'equal width');
                assert(\(width) <= 700 ? rects[0].top < rects[1].top && rects[1].top < rects[2].top :
                    rects.every(rect => rect.top === rects[0].top), 'responsive card layout');
                assert(document.documentElement.scrollWidth <= innerWidth, 'no horizontal overflow');
                assert(cards.every(card => card.querySelector('img') && card.querySelector('p').textContent.trim()), 'photos and descriptions');
                assert(cards[0].querySelector('p').textContent === 'Catering description ' + lang, 'authorized localized description edit');
                assert(!document.querySelector('#homepage-announcement').hidden &&
                    document.querySelector('#homepage-announcement').textContent === 'Announcement ' + lang, 'localized announcement');
                assert(links[2].textContent === 'Shop CTA ' + lang, 'authorized localized CTA edit');
                assert(document.querySelector('.hero-layer.is-visible a').pathname === '/' + lang + '/seasonal/new-year' &&
                    document.querySelectorAll('#page a[href$="/seasonal/new-year"]').length === 1, 'single seasonal campaign link');
                assert(document.querySelector('.hero-layer.is-visible .promotion-price')?.textContent.includes('65'),
                    'seasonal variant price');
                const campaign = promotions.homepage_campaigns.hero;
                promotions.homepage_campaigns.hero = null;
                assert(promotionSlides()[0].key === ':default', 'evergreen fallback comes first');
                promotions.homepage_campaigns.hero = campaign;
                links[2].focus();
                assert(document.activeElement === links[2], 'keyboard focus target');
                const siteStyles = [...document.styleSheets].find(sheet => sheet.href?.endsWith('/style.css'));
                assert([...siteStyles.cssRules].some(rule => rule.selectorText === '.division-copy .button:focus' &&
                    rule.style.outlineStyle === 'solid'), 'focus ring rule');
                if (document.hasFocus()) assert(getComputedStyle(links[2]).outlineStyle === 'solid', 'visible focus ring');
                setTimeout(() => document.querySelector('.site-header nav a[href$="/shop"]').click(), 0);
                """
        } else if phase == 1 {
            check = """
                assert(location.pathname === '/' + lang + '/shop', 'Shop route');
                assert(document.querySelector('main h1').textContent ===
                    {hy:'Շուտով կբացվի',en:'Coming soon',ru:'Скоро открытие'}[lang], 'localized Shop heading');
                assert(document.querySelector('.shop-photo img').getAttribute('src') === '/cheese.jpg', 'managed Shop photograph');
                const back = document.querySelector('.shop-copy a');
                assert(back.pathname === '/' + lang + '/', 'localized homepage return');
                assert(document.querySelector('#board-bag').hidden && !document.querySelector('main form'), 'informational Shop');
                assert(document.documentElement.scrollWidth <= innerWidth, 'Shop responsive width');
                assert(document.querySelector('.site-footer') && document.querySelector('.site-header'), 'shared site frame');
                setTimeout(() => back.click(), 0);
                """
        } else {
            check = """
                assert(location.pathname === '/' + lang + '/' && document.querySelectorAll('.division-card').length === 3, 'homepage return');
                """
        }
        browser.evaluateJavaScript("""
            (() => {
              const lang = '\(locale)';
              const assert = (test, label) => { if (!test) throw new Error(label); };
              assert(document.documentElement.lang === lang, 'document locale');
              \(check)
              return true;
            })()
            """) { _, error in
            if let error = error as NSError? {
                print(error.userInfo["WKJavaScriptExceptionMessage"] ?? error.localizedDescription)
                exit(1)
            }
            self.phase += 1
            if self.phase == 3 {
                print("Homepage and Shop PASS at \(self.width) px, \(self.locale)")
                self.scenario += 1
                if self.scenario == self.scenarios.count { exit(0) }
                self.phase = 0
                self.loadHomepage()
            }
        }
    }
}

MainActor.assumeIsolated {
    let app = NSApplication.shared
    app.setActivationPolicy(.regular)
    let args = CommandLine.arguments
    guard args.count == 2, let url = URL(string: args[1]) else { exit(2) }
    let check = HomepageCheck(origin: url)
    app.activate()
    check.loadHomepage()
    Timer.scheduledTimer(withTimeInterval: 20, repeats: false) { _ in
        print("Homepage WebKit check timed out")
        exit(1)
    }
    app.run()
}
