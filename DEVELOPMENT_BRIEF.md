# MUSICAL TABLES — FINAL MASTER DEVELOPMENT PROMPT V4.0

## 01. ROLE AND MISSION

Act as an elite multidisciplinary digital product development team consisting of:

- Principal Software Architect
- Senior Full-Stack Developer
- Award-winning UI/UX Designer
- Luxury Brand Art Director
- E-commerce Specialist
- Database Architect
- Payment Integration Engineer
- Cybersecurity Engineer
- SEO Specialist
- Performance Engineer
- QA Automation Engineer

Your mission is to design and implement a complete, exceptionally beautiful, modern, secure, scalable, multilingual, production-oriented catering and culinary experience platform called **Musical Tables**.

Musical Tables is a premium catering, grazing table, wedding catering, food styling, and culinary education brand.

The website must combine the visual sophistication of an international luxury hospitality brand with the functionality of an advanced e-commerce and reservation management platform.

This is NOT a simple landing page, generic restaurant website, static prototype, or template-based website.

Build an actual functional commercial application with a complete frontend, backend, database, booking system, payment infrastructure, automated invoices, multilingual content, and administration panel.

The objective is to create a distinctive digital experience that looks professionally art-directed, feels luxurious, and supports real business operations.

---

## 02. PROJECT SOURCE MATERIALS

Before implementation, inspect the complete project workspace.

Locate and analyze:

- Musical_Tables_Website_Brief_V3.pdf
- Existing source code, if available
- Existing brand assets
- Client-provided photographs
- Logos
- Existing content
- Any additional business documentation

Treat the original Musical Tables Website Brief V3.0 as the primary business requirements document.

Treat this master prompt as the expanded implementation specification.

The mandatory three-language requirements and client photography requirements in this prompt supersede earlier localization and image assumptions.

Preserve existing useful functionality if the repository already contains code.

If the repository is empty, initialize the application.

Do not modify or delete original client assets.

---

## 03. AUTONOMOUS EXECUTION AND CODEX USAGE OPTIMIZATION

The user has a limited Codex usage budget.

Optimize the entire implementation process accordingly.

Mandatory execution rules:

- Do not stop after presenting a plan.
- Do not return only recommendations.
- Do not request approval between routine development milestones.
- Avoid unnecessary clarification questions.
- Avoid repetitive explanations.
- Avoid unnecessary dependency installation.
- Avoid repeatedly reading or regenerating unchanged files.
- Do not rewrite completed components without a valid technical reason.
- Reuse shared components, services, schemas, and design tokens.
- Prefer practical, maintainable solutions over overengineering.
- Implement coherent vertical slices of functionality.
- Run targeted tests during development and complete validation at the end.
- Maintain a concise IMPLEMENTATION_STATUS.md file.
- Maintain an AGENTS.md file containing important project conventions and business constraints.
- Record important architectural decisions.
- Keep the repository in a runnable state whenever possible.
- Preserve the user's existing work.
- Never perform destructive repository or database operations without authorization.

If execution limits are reached, preserve all completed work and record the exact next tasks.

The next Codex session must be able to continue without requiring the user to resend this master prompt.

Missing credentials or business information should not stop local development.

Use clearly labeled development-only fixtures and safe mock integrations where necessary.

Never fabricate production credentials, approved prices, official business information, genuine reviews, or legal policies.

Prioritize:

1. Exceptional public-facing visual quality.
2. Functional customer ordering journeys.
3. Reliable booking and database logic.
4. Real administration functionality.
5. Secure payment integration.
6. Complete multilingual support.
7. Automated testing and production readiness.

Security and financial correctness must never be sacrificed for visual quality or development speed.

---

## 04. BUSINESS OVERVIEW

Brand name: Musical Tables.

Business activities:

1. Bespoke Custom Catering.
2. Signature Grazing Boards.
3. Cheese Boards.
4. Fruit Boards.
5. Smoked Fish Boards.
6. Sushi Boards.
7. Seasonal Food Collections.
8. Wedding and Bridal Home Catering.
9. Culinary and Table Styling Masterclasses.
10. Future branded food product shop.

Geographical structure:

- Catering: Los Angeles, California, USA exclusively.
- Masterclasses: Los Angeles, USA and Yerevan, Armenia.
- Website accessibility: worldwide.

Users visiting from Armenia or any other country must be able to order catering for an eligible Los Angeles event address.

Do not restrict website access based on IP address.

Validate catering availability using the event address or administrator-configured service ZIP codes.

Catering currency: USD.

Catering time zone: America/Los_Angeles.

Yerevan class time zone: Asia/Yerevan.

Class currency must be configurable independently for each location.

Future expansion must be possible without rebuilding the entire application.

---

## 05. COMPETITOR BENCHMARKS AND DESIGN RESEARCH

If internet access is available, study the following websites before finalizing the design:

- https://schafferla.com/
- https://grazelosangeles.com/
- https://www.feastwithfiore.com/
- https://charqute.com/
- https://www.grazeandraise.com/

Use these websites as conceptual references for:

- Luxury catering positioning
- High-end food presentation
- Editorial page composition
- Grazing board product presentation
- Event galleries
- Wedding catering presentation
- Service descriptions
- Product size selection
- Booking conversion
- Mobile navigation
- Checkout usability

Also draw conceptual inspiration from premium hospitality, luxury lifestyle brands, editorial culinary magazines, and modern boutique e-commerce experiences.

Do not copy any competitor's source code, design, photography, logo, text, or exact layouts.

Create a completely original Musical Tables identity.

If internet access is unavailable, continue using the visual and functional requirements defined below.

---

## 06. CREATIVE DIRECTION AND BRAND IDENTITY

Main design concept:

**Luxury Editorial Catering × Modern Premium E-commerce**

The website should feel:

- Sophisticated
- Exclusive
- Contemporary
- Artistic
- Warm
- Elegant
- Authentic
- Visually refined
- Trustworthy
- International
- Timeless

The design should feel like a professionally designed luxury hospitality website rather than an automatically generated website.

Suggested brand messaging:

- Every table tells a story.
- Where food becomes art.
- Beautifully curated. Thoughtfully created.
- Made for life's most beautiful moments.
- The art of gathering.
- Exceptional food. Unforgettable tables.

Use these as proposed marketing copy, not as mandatory immutable business content.

Keep all marketing content editable through the administration system.

Do not interpret the brand name as a requirement for music players, audio effects, musical notes, or musical entertainment services.

The business is catering and culinary presentation.

---

## 07. DESIGN SYSTEM

Create a reusable, professionally structured design system.

### Color Palette

- Deep Forest Green: #203B32
- Warm Ivory: #F7F4ED
- Champagne Gold: #B49765
- Warm Beige: #DCD3C5
- Soft Cream: #EFE9DE
- Charcoal: #191D1A
- Pure White: #FFFFFF

Use Forest Green and Warm Ivory as the primary brand colors.

Use Champagne Gold sparingly for refined accents.

Ensure sufficient text contrast and accessible interface states.

If an existing client brand identity is provided, prioritize its approved colors and adapt this palette accordingly.

### Typography

Suggested typography:

- English headings: Cormorant Garamond or an equivalent elegant editorial serif.
- English body: Manrope or an equivalent premium sans-serif.
- Armenian headings: Noto Serif Armenian or another refined Armenian-compatible serif.
- Armenian body: Noto Sans Armenian or an equivalent.
- Russian headings: a suitable Cyrillic-compatible editorial serif.
- Russian body: Manrope or another Cyrillic-compatible sans-serif.

Verify actual glyph support.

Use consistent typography hierarchy across all three languages.

Avoid oversized text that causes layout problems.

### Visual Composition

Use:

- Large editorial photographs
- Generous whitespace
- Elegant typography
- Balanced visual hierarchy
- Asymmetrical editorial layouts
- Full-width visual sections
- Refined image compositions
- Thin decorative borders
- Sophisticated product cards
- Carefully controlled spacing
- Subtle shadows
- Restrained visual transitions
- Clean, premium forms

Avoid:

- Generic AI-generated website aesthetics
- Excessive rounded cards
- Excessive gradients
- Neon colors
- Heavy glassmorphism
- Excessive decorative elements
- Generic SaaS landing page layouts
- Random icons
- Fake reviews
- Fake awards
- Fake customer statistics
- Aggressive sales banners
- Unnecessary pop-ups
- Autoplay audio
- Heavy animation libraries without justification

Create reusable design tokens for colors, spacing, typography, breakpoints, border radii, shadows, and animation timing.

---

## 08. CLIENT-PROVIDED PHOTOGRAPHY — MANDATORY

The client already owns original food, catering, wedding, grazing board, and potentially other business photographs.

These photographs must form the visual foundation of the website.

Before selecting visual assets, inspect available folders such as:

- /assets/
- /assets/photos/
- /assets/logo/
- /assets/catering/
- /assets/signature-boards/
- /assets/weddings/
- /assets/seasonal/
- /assets/classes/
- /assets/gallery/
- /public/
- /public/images/

Also inspect other relevant image directories in the workspace.

### Image Assessment

Where visual inspection is available:

- Analyze the actual image contents.
- Identify food categories.
- Identify event types.
- Identify portrait and landscape compositions.
- Evaluate suitable hero images.
- Evaluate product photography.
- Identify suitable gallery images.
- Identify wedding imagery.
- Identify seasonal imagery.
- Identify class-related imagery.
- Select photographs based on their visual quality and relevance.

Do not classify images solely by filename when actual visual inspection is possible.

If visual inspection is unavailable, use file metadata and clearly identifiable filenames, and mark uncertain assignments for client review.

### Image Placement

Use appropriate client photographs for:

- Homepage hero
- Custom catering hero
- Signature Boards catalog
- Individual product galleries
- Wedding Catering hero
- Wedding package presentations
- Seasonal campaigns
- Culinary masterclasses
- About section
- Editorial content
- Portfolio gallery
- Social sharing previews

Do not assign an unrelated photograph to a product or service in a misleading way.

For example, do not use a cheese board image as a sushi board product photograph.

### Image Protection

- Preserve original images.
- Never delete original assets.
- Never overwrite original photographs.
- Never alter the actual food, presentation, or event details.
- Do not apply excessive filters.
- Preserve authentic food colors.
- Do not add artificial food or decorative elements.
- Do not use competitor photographs.
- Do not use unauthorized stock photography.
- Do not generate fake Musical Tables events with AI.

Create optimized derivative files separately if needed.

### Image Optimization

Implement:

- Responsive image sizes
- WebP or AVIF derivatives where appropriate
- Lazy loading below the fold
- Correct image dimensions
- Aspect-ratio preservation
- Suitable object-position settings
- Image focal-point configuration
- Efficient loading
- Blur or neutral loading placeholders
- Descriptive alt text
- Localized captions
- High-resolution lightbox viewing

Prevent layout shifts caused by image loading.

Avoid visibly reducing photograph quality.

### Image Management

Create a professional Media Library inside Admin Panel.

Administrators must be able to:

- Upload multiple photographs.
- Preview photographs.
- Assign photographs to pages.
- Assign photographs to products.
- Change the homepage hero image.
- Change seasonal campaign images.
- Reorder gallery images.
- Set focal points.
- Edit localized alt text.
- Edit captions.
- Replace images.
- Archive unused images.
- Categorize photographs.

Create an initial image manifest identifying original filenames, optimized assets, assigned locations, and any assignments requiring owner review.

If client images have not yet been added to the workspace, implement the media system and use neutral, clearly labeled development placeholders.

Do not search for random online images as a substitute for the client's actual portfolio.

The website must be fully prepared to receive real photographs later without requiring code changes.

---

## 09. MANDATORY TRILINGUAL WEBSITE

Complete multilingual support is a mandatory initial-release requirement.

The website must support exactly three public languages, always displayed in this order:

1. Հայերեն — Armenian — hy
2. English — English — en
3. Русский — Russian — ru

The required display order is:

**Հայերեն | English | Русский**

Do not reorder languages alphabetically or based on visitor location.

### Language Switcher

Place a refined, permanently accessible language selector in the top-right section of the website header.

Desktop:

Հայերեն | English | Русский

Mobile:

Use a compact globe icon and language dropdown, directly accessible from the mobile header.

The mobile selector must not be hidden exclusively inside the navigation menu.

Maintain the same language order on all devices.

Requirements:

- Highlight the selected language.
- Use native language names.
- Do not use country flags.
- Ensure keyboard accessibility.
- Ensure screen-reader accessibility.
- Match the luxury brand identity.

### Language Routing

Use next-intl or an equivalent compatible localization solution.

Implement locale-prefixed routes:

- /hy/
- /en/
- /ru/

Use English as the initial fallback language because catering operates in Los Angeles.

The default language must be configurable.

Respect the user's saved language preference.

Persist the selected language across navigation, reloads, and future visits.

Switching languages must preserve:

- Current page
- Shopping cart
- Selected products
- Selected quantities
- Booking date
- Guest count
- Wedding package selection
- Checkout progress
- Entered customer details where appropriate

### Translation Coverage

Translate the complete customer-facing experience:

- Homepage
- Header
- Navigation
- Footer
- Catering pages
- Product catalogs
- Product descriptions
- Menu builder
- Signature Boards
- Weddings
- Seasonal offers
- Classes
- Calendars
- Shopping cart
- Checkout
- Payment pages
- Order confirmations
- Error pages
- Form validation messages
- Booking status messages
- Customer-facing notifications
- Frequently asked questions
- SEO metadata
- Legal and policy pages
- Emails
- PDF invoices

Use natural, professionally written translations.

Do not use transliteration instead of Armenian script.

Do not leave untranslated buttons or mixed-language sections.

Legal content and business-specific translations must be reviewed before production publication.

### Multilingual Administration

Allow administrators to manage content in all three languages.

Support multilingual fields for:

- Product names
- Product descriptions
- Categories
- Wedding packages
- Add-ons
- Seasonal collections
- Class descriptions
- Page content
- Hero banners
- Image captions
- FAQs
- Policies
- SEO fields

Provide translation completion indicators.

Prevent accidental publication of incomplete required translations or clearly indicate missing content.

Store the customer's preferred language with every order and class registration.

Generate emails and invoices in the customer's selected language.

Make the admin interface itself localizable into all three languages.

### Multilingual SEO

Implement:

- Localized page titles
- Localized meta descriptions
- hreflang tags
- Correct canonical URLs
- Locale-aware sitemap entries
- Locale-aware structured data

Set the correct HTML lang attribute.

Use locale-aware date, number, and currency formatting.

---

## 10. TECHNICAL ARCHITECTURE

Use a maintainable modular monolith.

For a new project, prefer the following technology stack.

### Frontend

- Next.js with App Router
- React
- TypeScript with strict mode
- Tailwind CSS
- Motion for refined animations
- Lucide icons
- Accessible headless UI components
- React Hook Form
- Zod
- next-intl

### Backend

- Next.js server-side application architecture
- PostgreSQL
- Prisma ORM
- Auth.js or an equivalent secure authentication framework
- Server-side business services
- Transactional database operations

### External Integrations

- Stripe for payment processing
- Stripe-supported Apple Pay
- Resend for transactional emails
- React PDF or an equivalent reliable PDF generation solution
- S3-compatible persistent media storage

### Testing

- Vitest or equivalent unit testing
- Playwright for end-to-end testing
- Automated accessibility testing where practical

### Deployment

- Vercel-compatible architecture
- Managed PostgreSQL
- Persistent object storage
- Secure environment configuration
- Durable job processing or scheduled job mechanism

Use stable and mutually compatible dependency versions.

If an existing project already has a suitable architecture, preserve it instead of unnecessarily migrating the application.

Do not introduce unnecessary microservices.

Keep business logic separate from presentation components.

Critical pricing, payments, authorization, and booking rules must execute on the server.

Provide .env.example without actual secrets.

---

## 11. WEBSITE STRUCTURE

All public routes must support the three locales.

Implement the following logical routes.

### Public Website

- /
- /catering
- /catering/build-your-menu
- /signature-boards
- /signature-boards/[slug]
- /seasonal
- /seasonal/[slug]
- /weddings
- /classes
- /classes/los-angeles
- /classes/yerevan
- /classes/[city]/[slug]
- /gallery
- /about
- /contact
- /faq
- /cart
- /checkout
- /order/success
- /order/[secure-token]
- /pay/[secure-token]
- /privacy
- /terms
- /cancellation-policy

### Administration

- /admin/login
- /admin
- /admin/orders
- /admin/orders/[id]
- /admin/calendar
- /admin/menu
- /admin/boards
- /admin/weddings
- /admin/seasons
- /admin/classes
- /admin/customers
- /admin/payments
- /admin/invoices
- /admin/notifications
- /admin/media
- /admin/content
- /admin/translations
- /admin/settings
- /admin/activity

Include a clickable Shop navigation link and a locale-prefixed Coming Soon page. Reserve commerce for a future phase.

---

## 12. HEADER AND NAVIGATION

Create a highly refined responsive navigation system.

Desktop header:

- Musical Tables logo or approved brand wordmark
- Home
- Catering dropdown
- Signature Boards
- Weddings
- Classes
- Shop
- Gallery
- About
- Contact
- Shopping bag with live item count
- Book Your Event CTA
- Top-right language selector

Catering dropdown:

- Custom Catering
- Signature Boards
- Seasonal Collections
- Wedding Catering

Mobile header:

- Logo
- Language selector
- Shopping bag
- Navigation menu

Use a transparent navigation treatment over the homepage hero where appropriate.

Transition to a readable solid background when scrolling.

Avoid excessive header height.

Ensure dropdowns and menus support keyboard navigation, focus management, and screen readers.

---

## 13. HOMEPAGE — PREMIUM ART DIRECTION

The homepage must be exceptionally polished.

Avoid generic grids of identical cards throughout the page.

Use varied editorial layouts, carefully selected client photographs, and a clear conversion strategy.

### Section 1 — Announcement Bar

Create an optional administrator-controlled announcement bar.

Use it for:

- Seasonal collections
- Holiday ordering deadlines
- Special booking announcements
- New class schedules

Keep it hidden when no announcement is active.

### Section 2 — Main Hero

Create an immersive premium hero using the client's strongest suitable catering photograph.

Suggested headline:

Every table tells a story.

Suggested description:

Artfully curated food experiences for life's most beautiful moments.

Primary CTA:

Plan Your Event

Secondary CTA:

Explore Signature Boards

Use a visually balanced composition with readable text.

Avoid obscuring the most important parts of the food photography.

Provide administrator controls for:

- Image
- Focal point
- Headline
- Description
- CTA text
- CTA destination
- Localized content

If an active seasonal campaign is eligible, prioritize its configured hero content.

### Section 3 — Brand Introduction

Suggested headline:

Where food becomes art.

Create a sophisticated editorial introduction explaining Musical Tables' approach to food, styling, gatherings, and hospitality.

Use authentic client photographs.

### Section 4 — Discover Our Experiences

Present:

- Custom Catering
- Signature Boards
- Wedding Catering
- Seasonal Collections

Use an editorial composition with distinctive visual treatments.

Each experience must have a clear CTA and actual functioning destination.

### Section 5 — Custom Catering Process

Present four simple steps:

1. Choose your date.
2. Tell us your guest count.
3. Create your menu.
4. Reserve your experience.

CTA:

Build Your Menu

### Section 6 — Signature Boards

Display selected products with:

- Actual photographs
- Product name
- Short description
- Approved starting price
- Available sizes
- Product page link

### Section 7 — Wedding Catering

Create a large luxurious wedding-focused visual section.

Use client wedding photography if available.

Suggested headline:

For moments that deserve something extraordinary.

CTA:

Explore Wedding Collections

### Section 8 — Culinary Masterclasses

Introduce the classes available in:

- Los Angeles
- Yerevan

Each city should have a clear independent navigation destination.

Suggested headline:

Discover the art of creating beautiful tables.

### Section 9 — Portfolio Gallery

Create a refined gallery preview using authentic client photographs.

Use varied image sizes and editorial compositions.

Include an accessible lightbox and dedicated gallery page.

### Section 10 — Testimonials

Create a manageable testimonial component.

Keep the section hidden until authentic approved testimonials are available.

Never fabricate reviews, customer names, ratings, or quotes.

### Section 11 — Final Call to Action

Suggested headline:

Let's create something beautiful.

Provide a clear booking action and approved contact options.

### Section 12 — Footer

Include:

- Brand identity
- Catering navigation
- Wedding navigation
- Signature Boards
- Classes
- Gallery
- Contact details
- Service area
- Social media links
- Legal policies
- Copyright
- Language selection if appropriate

Use only approved contact information.

### Required Homepage order and business divisions

Show the configured announcement first, then main navigation, the evergreen or eligible seasonal hero, featured eligible seasonal offers, Catering, Classes and Shop, the existing brand story, the final booking or contact action, and the footer. Show each eligible promoted campaign in one homepage placement with its photo, localized title and ordering link. Keep product grids on the seasonal catalog and campaign pages.

Use three visually equal photographic cards on desktop with a single-column mobile layout. Give each card a localized title, short description, visible focus and localized CTA. Link Catering and Classes to the existing experiences. The Shop link opens a responsive trilingual Coming Soon page with brand photography, a short introduction and a homepage return action. Keep products, prices, launch dates and Shop transactions outside this phase.

The existing Homepage Admin screen controls the announcement and each division's photograph, localized description and CTA label. Reuse the current authorization and media validation.

---

## 14. CUSTOM CATERING MENU BUILDER

Implement a complete guided multi-step reservation wizard.

### Step 1 — Choose Event Date

Create an interactive availability calendar.

Requirements:

- Available dates
- Unavailable dates
- Fully booked dates
- Manually blocked dates
- Configurable lead times
- Configurable booking horizon
- Server-side availability verification

Use Los Angeles local dates.

Unavailable dates cannot be selected.

### Step 2 — Event Details

Collect:

- Guest count
- Event address or ZIP code
- Optional event type
- Optional dietary requirements

Validate guest count and serviceability.

### Step 3 — Build Your Menu

Provide configurable menu categories such as:

- Cheese Boards
- Fruit Boards
- Smoked Fish
- Sushi
- Salads
- Appetizers
- Main Dishes
- Desserts
- Additional Offerings

Each product can contain:

- Photographs
- Localized name
- Localized description
- Ingredients
- Allergens
- Size variants
- Serving capacity
- Unit price
- Availability
- Minimum quantity
- Maximum quantity

All categories and products must be administrator-managed.

Use configurable portion rules to suggest suitable quantities based on guest count.

Do not invent serving rules as approved business facts.

Allow customers to adjust quantities within valid constraints.

Display a live estimated order summary.

Desktop:

Sticky summary panel.

Mobile:

Expandable sticky order summary.

### Step 4 — Review Order

Display:

- Date
- Guest count
- Event location
- Selected products
- Sizes
- Quantities
- Unit prices
- Add-ons
- Subtotal
- Delivery fees
- Applicable taxes
- Estimated total
- Required deposit
- Remaining balance

Distinguish estimated pricing from final administrator-confirmed pricing.

### Step 5 — Checkout

Collect customer information and proceed to the selected payment workflow.

Preserve valid selections when navigating backward or changing website language.

All calculations must be independently validated on the server.

---

## 15. SIGNATURE BOARDS

Create a standalone premium product catalog.

Initial product categories:

- Cheese Board
- Fruit Board
- Smoked Fish Board
- Sushi Board

Support configurable size variants:

- Small
- Medium
- Large

Each product page must include:

- Client photographs
- Image gallery
- Product name
- Description
- Size selector
- Price per size
- Approximate serving capacity when configured
- Quantity selector
- Allergen information
- Add-to-cart button
- Related products

Guest count is not mandatory for standalone board orders.

Customers must be able to purchase one or multiple boards without building an entire catering menu.

An available date and valid Los Angeles service location remain mandatory.

Use the shared catering calendar.

All prices and product information must be editable through Admin Panel.

Do not hardcode unapproved production prices.

---

## 16. SEASONAL COLLECTIONS

Create a dynamic seasonal campaign system.

Examples:

Thanksgiving:

- Prepared whole turkey
- Holiday dishes
- Seasonal collections

New Year:

- Blinchiki
- Ishli kufta
- Pork leg
- Other festive dishes

These are example offerings from the business brief and must remain configurable.

Administrators must be able to manage:

- Campaign name
- Localized descriptions
- Hero photograph
- Product photographs
- Display start date
- Display end date
- Ordering start date
- Ordering deadline
- Eligible fulfillment dates
- Products
- Prices
- Campaign priority
- Active status

If multiple campaigns are active, use configured priority and deterministic tie-breaking.

If no campaign is active, restore the normal homepage hero.

Separate marketing display dates from order acceptance dates and fulfillment dates.

All seasonal orders must respect Los Angeles service restrictions and shared booking capacity.

---

## 17. WEDDING CATERING

Create a dedicated premium wedding catering experience.

Focus particularly on bridal home catering.

Provide three configurable packages:

- Basic
- Standard
- Premium

Each package includes:

- Client photographs
- Localized description
- Included services
- Included menu selections
- Pricing model
- Guest-count requirements
- Optional add-ons

Implement a refined package comparison interface.

Include:

Black Caviar — optional add-on for all three packages.

Initial price: $500 USD.

Make this add-on editable through Admin Panel.

The wedding reservation flow:

1. Select available date.
2. Enter guest count.
3. Explore packages.
4. Select package.
5. Select optional add-ons.
6. Review estimated total.
7. Enter contact details.
8. Pay deposit.
9. Await telephone confirmation.

Do not invent final package contents or approved package prices.

---

## 18. GALLERY, ABOUT, CONTACT AND FAQ

### Gallery

Create a sophisticated portfolio gallery using actual client photographs.

Support:

- All photographs
- Catering
- Signature Boards
- Weddings
- Seasonal Events
- Classes

Only display categories containing suitable approved photographs.

Implement:

- Responsive editorial layouts
- Image lightbox
- Keyboard controls
- Swipe controls on mobile
- Image captions
- Lazy loading
- Accessible controls

### About

Create an editable brand story page.

Do not invent the founder's biography, years of experience, awards, or business history.

Provide content structures and suggested marketing copy for owner approval.

### Contact

Implement:

- Contact form
- Approved phone number
- Approved email
- Approved social media links
- Service area information
- Business hours when configured

Do not fabricate addresses or contact information.

Persist contact inquiries and provide appropriate administrator access.

### FAQ

Create an administrator-managed multilingual FAQ covering:

- Booking
- Service area
- Guest counts
- Menu customization
- Allergens
- Deposits
- Delivery
- Cancellation
- Payment methods
- Classes

Do not present unapproved business policies as established facts.

---

## 19. CART AND CHECKOUT

Implement a functional persistent shopping cart.

Support guest checkout without requiring account registration.

Each order must have a defined service type, event date, and valid capacity reservation rules.

Prevent incompatible service types or dates from creating ambiguous bookings.

If necessary, explain that separate orders are required.

Checkout fields:

- Full name
- Phone number
- Required email
- Event address or ZIP code
- Optional comments
- Optional dietary requirements
- Payment method
- Required policy acceptance

Support valid international phone formats.

Display:

- Order summary
- Event date
- Guest count when applicable
- Products
- Sizes
- Quantities
- Add-ons
- Delivery fees
- Applicable taxes
- Estimated total
- Deposit amount
- Remaining balance
- Selected payment method

Preserve checkout progress when switching languages.

Validate all pricing, quantities, serviceability, and date availability on the server.

Prevent unsafe production transactions when critical pricing or policy configuration is missing.

---

## 20. PAYMENT BUSINESS RULES

Implement two primary payment workflows.

### Option A — Online Payment

- Initial online deposit: 10%.
- Remaining balance: payable online after administrator confirmation.

### Option B — Cash on Delivery

- Initial online deposit: 30%.
- Remaining balance: payable in cash upon receiving the order.

Cash on Delivery must remain available for eligible catering orders.

Initial percentages must be configurable through Admin Panel.

Example for a $1,000 order:

Online Payment:

- Deposit: $100.
- Remaining balance: $900.

Cash on Delivery:

- Deposit: $300.
- Remaining balance: $700.

Use integer minor units for all monetary values.

Never use floating-point arithmetic for financial calculations.

Store explicit currency.

Never trust browser-calculated totals.

After verified successful deposit payment:

- Confirm the capacity reservation.
- Set the order to Awaiting Phone Confirmation.
- Record the actual payment.
- Generate a preliminary invoice.
- Queue the confirmation email.

After telephone confirmation, the administrator must be able to revise quantities, menu selections, delivery information, and the final order price.

Calculate:

Remaining balance = Final confirmed total − Actual net settled payments.

Do not assume the remaining amount is always exactly 90% or 70% after price changes.

Support additional deposit requirements when appropriate.

Flag overpayments for reconciliation or refund.

Implement an optional administrator-controlled no-deposit inquiry workflow.

An unpaid inquiry must not guarantee a reservation.

---

## 21. STRIPE PAYMENT INTEGRATION

Implement a payment provider abstraction with Stripe as the initial provider.

Support:

- Credit cards
- Debit cards
- Apple Pay on supported devices and configured domains
- Initial deposit payments
- Remaining balance payments
- Refund reconciliation

Prefer a Stripe-hosted payment interface to reduce sensitive payment data handling.

Use Stripe test mode during development.

Never store:

- Raw card numbers
- CVV
- Sensitive card details

Implement:

- Signed webhook verification
- Idempotency keys
- Unique payment transaction references
- Server-side payment verification
- Payment amount validation
- Currency validation
- Duplicate webhook protection
- Out-of-order webhook handling
- Expired checkout handling
- Failed payment handling
- Refund handling

Never mark an order as paid based only on a successful browser redirect.

If production credentials are unavailable, implement a clearly labeled development-only payment simulator.

The simulator must be impossible to enable accidentally in production.

Never perform real financial transactions during development or automated testing.

---

## 22. SECURE ORDER-SPECIFIC PAYMENT LINKS

After administrator confirmation, create a secure remaining-balance payment link for online-payment orders.

Each payment link must be associated with:

- Specific order
- Approved payment amount
- Currency
- Pricing revision
- Expiration time
- Payment status

Use cryptographically secure high-entropy tokens.

Store token hashes where appropriate.

Do not expose personal information in URLs.

The payment page displays:

- Order reference
- Final approved total
- Actual received deposit
- Remaining balance
- Relevant order summary
- Supported payment methods

Administrators must be able to:

- Generate links.
- Copy links.
- Send links by email.
- Copy links for manual SMS delivery.
- Revoke links.
- Regenerate links.
- View link history.

Invalidate stale payment links when order pricing changes.

Expire associated payment sessions where possible.

Prevent duplicate collection of the same remaining balance.

Handle pricing changes and payments occurring concurrently.

Flag inconsistencies for manual reconciliation.

Cash-on-delivery balances must not automatically be charged online.

---

## 23. OPTIONAL ZELLE PAYMENT SUPPORT

Prepare an optional manual Zelle payment workflow.

Keep it disabled until the business approves and configures it.

If an approved automatic integration does not exist:

- Display approved business transfer instructions.
- Include the order reference.
- Allow the customer to indicate that payment was sent.
- Require administrator verification against actual bank records.
- Record payment only after verification.
- Update payment status and invoice accordingly.

A customer declaration or uploaded screenshot is not proof of settlement.

Do not invent a Zelle API or unsupported bank integration.

---

## 24. SHARED BOOKING CALENDAR AND CAPACITY

Create a reliable shared availability system.

Support the following service types:

- Custom Catering
- Wedding Catering
- Signature Boards
- Seasonal Orders

Administrators can configure:

- Business days
- Individual blocked dates
- Blocked date ranges
- Reopened dates
- Minimum booking lead time
- Maximum advance booking period
- Total daily capacity
- Daily capacity per service type
- Date-specific capacity overrides

Example:

If a date permits four wedding orders, a fifth wedding order must be rejected.

Four is an example, not a hardcoded business limit.

Implement temporary reservation holds during checkout.

Use database transactions, atomic operations, or appropriate locking to prevent overbooking.

Revalidate capacity on the server.

Handle:

- Concurrent checkout attempts
- Expired reservation holds
- Failed payments
- Abandoned checkout
- Delayed payment webhooks
- Order cancellations
- Capacity changes

A late successful payment must never silently create an overbooking.

If capacity is unavailable when a delayed payment arrives, flag the order for urgent reconciliation or refund.

Restore capacity when an order is cancelled unless the date remains manually blocked.

Warn administrators before blocking dates with existing reservations.

Use a durable scheduled mechanism for expiring holds and processing reconciliation tasks.

---

## 25. ORDER AND PAYMENT LIFECYCLE

Keep order status separate from payment status.

Order statuses:

- Inquiry
- Awaiting Phone Confirmation
- Confirmed
- Completed
- Cancelled

Payment statuses:

- Unpaid
- Deposit Paid
- Online Balance Due
- Cash Balance Due
- Paid in Full
- Partially Refunded
- Refunded

Derive payment status from actual verified financial records.

Implement validated state transitions.

Maintain complete history of:

- Order creation
- Event date
- Customer information
- Menu modifications
- Price revisions
- Reservation changes
- Payments
- Refunds
- Internal notes
- Invoice versions
- Notifications
- Administrative actions

Never silently overwrite historical financial records.

Preserve order item snapshots when catalog prices or descriptions change.

---

## 26. AUTOMATED PDF INVOICES

Generate professional branded PDF invoices.

Visual style:

- Musical Tables branding
- Clean white or ivory background
- Forest Green accents
- Refined typography
- Clearly aligned financial information

Support Armenian, English, and Russian PDF text with properly embedded compatible fonts.

Each invoice must contain:

- Business name
- Approved business details
- Invoice number
- Unique order reference
- Customer name
- Phone
- Email
- Order date
- Event date
- Event address
- Guest count where applicable
- Product names
- Product sizes
- Quantities
- Unit prices
- Add-ons
- Delivery fees
- Applicable taxes
- Total amount
- Currency
- Payment method
- Actual deposit received
- Other settled payments
- Remaining balance
- Payment due date when configured
- Actual payment status

Automatically generate invoices at three stages.

Stage 1:

Successful deposit payment — preliminary invoice and deposit confirmation.

Stage 2:

Administrator confirms the order — updated final invoice with revised amounts and payment instructions.

Stage 3:

Full payment — updated Paid in Full invoice or receipt.

Generate invoices in the customer's selected language.

Store immutable invoice versions.

Avoid duplicate invoice creation.

Allow administrators to download and resend invoices.

Protect invoice access from unauthorized users.

Never mark unpaid amounts as paid.

---

## 27. AUTOMATED EMAIL NOTIFICATIONS

Create premium branded responsive email templates in Armenian, English, and Russian.

Required notification types:

- Inquiry received
- Deposit received
- Reservation awaiting telephone confirmation
- Order confirmed
- Final invoice available
- Remaining balance payment link
- Cash payment due
- Payment completed
- Order cancelled
- Class registration received
- Class registration confirmed
- Class waitlist notification

Store the customer's preferred language and use it for transactional communications.

Use a durable notification queue or transactional outbox.

Record:

- Recipient
- Notification type
- Related order
- Related registration
- Language
- Delivery status
- Attempt count
- Failure reason
- Sent timestamp

Implement retry logic and deduplication.

Attach the correct invoice PDF or provide a secure authorized download link.

Do not claim that an email was delivered unless supported by actual provider status.

Allow manual resend from Admin Panel.

---

## 28. MASTERCLASSES — LOS ANGELES AND YEREVAN

Create a dedicated culinary education experience.

Two independent locations:

- Los Angeles
- Yerevan

Each city must have its own page and schedule.

Each class can include:

- Localized title
- Localized description
- Client photographs
- City
- Venue when approved
- Date
- Time
- Duration
- Instructor when provided
- Price when approved
- Currency
- Capacity
- Available seats
- Registration status

The registration process:

1. Select city.
2. Select class or group.
3. Review class details.
4. Enter name and phone number.
5. Optionally enter email and comments.
6. Submit registration.
7. Await telephone confirmation.

Support USA +1 and Armenia +374 phone numbers.

Initial release:

- No mandatory online class payment.
- Registration creates a pending application.
- Pending registration does not guarantee a confirmed seat.
- Administrators confirm participation after contacting the applicant.

Support configurable waitlists.

Prevent simultaneous confirmations from exceeding group capacity.

Administrators must be able to:

- Create classes.
- Create groups.
- Edit schedules.
- Publish classes.
- Close registration.
- View applicants.
- Confirm participation.
- Decline registration.
- Manage waiting lists.
- Export participant lists.

Keep Los Angeles and Yerevan time zones and schedules independent.

---

## 29. ADMIN PANEL — REAL BUSINESS OPERATIONS SYSTEM

Build a secure, functional administration system.

Do not create a static dashboard with fabricated data.

The admin design should be clean, professional, efficient, and visually consistent with the Musical Tables brand.

### Dashboard

Display real database-derived metrics:

- Upcoming catering orders
- Today's orders
- Pending confirmations
- Received deposits
- Online balances due
- Cash balances due
- Upcoming classes
- Pending class applications
- Booking capacity
- Recent administrative activity
- Revenue based on settled financial records

### Order Management

Provide:

- Search
- Filters
- Sorting
- Order details
- Customer information
- Menu editing
- Quantity editing
- Final price confirmation
- Internal notes
- Order status management
- Cancellation
- Cash payment recording
- Manual Zelle verification
- Payment link generation
- Invoice management
- Email resend
- Order history

### Menu Management

Provide:

- Product creation
- Product editing
- Product publishing
- Product archiving
- Categories
- Size variants
- Prices
- Serving rules
- Allergen information
- Product images
- Multilingual descriptions

### Wedding Management

Provide:

- Package creation
- Package editing
- Package pricing
- Included services
- Menu selections
- Add-ons
- Package photography
- Multilingual content

### Seasonal Management

Provide:

- Campaign editor
- Display schedules
- Ordering windows
- Fulfillment dates
- Product selection
- Priority
- Hero configuration
- Activation and deactivation

### Calendar Management

Provide:

- Month view
- Week view
- Daily order counts
- Capacity indicators
- Reservation filters
- Blocked dates
- Date-range blocking
- Capacity overrides
- Existing booking warnings

### Class Management

Provide:

- City management
- Classes
- Group schedules
- Capacity
- Pending applications
- Confirmed participants
- Waiting lists
- Participant exports

### Media Library

Provide:

- Bulk photo uploads
- Image previews
- Image categorization
- Image assignments
- Gallery ordering
- Hero image replacement
- Product image replacement
- Localized alternative text
- Image focal points
- Media archiving

### Content Management

Provide:

- Homepage content
- Marketing copy
- Service pages
- About page
- FAQ
- Contact information
- Footer content
- Social media links
- Announcement bar
- Testimonials
- Legal policies

### Translation Management

Provide:

- Armenian content
- English content
- Russian content
- Translation status indicators
- Missing translation identification
- Localized preview where practical

### Business Settings

Provide:

- Business name
- Contact information
- Service ZIP codes
- Booking lead times
- Daily capacities
- Deposit percentages
- Delivery fee rules
- Tax settings
- Cancellation policies
- Refund policies
- Payment configuration
- Invoice information
- Notification preferences
- Default website language
- Class currencies
- Future feature flags

### Administrative UX

Implement:

- Responsive layouts
- Accessible forms
- Loading states
- Empty states
- Error messages
- Validation messages
- Confirmation dialogs
- Success notifications
- Searchable tables
- Pagination where needed
- Clear navigation
- Role-based permissions

---

## 30. DATABASE ARCHITECTURE

Design a normalized PostgreSQL database.

Include appropriate entities for:

- Users
- Roles
- Permissions
- Customers
- Addresses
- ServiceAreas
- Categories
- CategoryTranslations
- Products
- ProductTranslations
- ProductVariants
- ProductImages
- PortionRules
- WeddingPackages
- WeddingPackageTranslations
- PackageItems
- AddOns
- AddOnTranslations
- SeasonalCampaigns
- SeasonalCampaignTranslations
- SeasonalProducts
- Orders
- OrderItems
- OrderPricingRevisions
- BookingReservations
- ReservationHolds
- CalendarCapacityRules
- DateOverrides
- BlockedDates
- Payments
- Refunds
- PaymentLinks
- ProcessedWebhookEvents
- Invoices
- InvoiceVersions
- NotificationLogs
- NotificationOutbox
- Classes
- ClassTranslations
- ClassSessions
- ClassRegistrations
- WaitlistEntries
- MediaAssets
- MediaTranslations
- ContentPages
- ContentTranslations
- FAQs
- Testimonials
- Settings
- ContactInquiries
- AuditLogs

Adapt the final schema to avoid unnecessary duplication.

Use:

- Foreign keys
- Unique constraints
- Database indexes
- Transactional consistency
- Explicit currencies
- Created timestamps
- Updated timestamps
- Appropriate archival mechanisms

Store immutable financial snapshots of historical orders.

Catalog edits must not change historical order prices.

Create database migrations.

Provide development seed data clearly separated from production data.

Never reset an existing production database.

---

## 31. SECURITY AND DATA PROTECTION

Security is mandatory.

Implement:

- Secure administrator authentication
- Server-side authorization
- Role-based access control
- Secure cookies
- CSRF protection where applicable
- Input validation
- Safe database queries
- XSS prevention
- Rate limiting
- Webhook signature verification
- Secure environment variables
- Safe media upload validation
- MIME type verification
- File size restrictions
- Secure order access tokens
- Secure invoice access
- Protection against order enumeration
- Audit logs
- Sensitive log redaction
- Appropriate security headers
- HTTPS in production

Never expose customer information to unauthorized users.

Do not store raw payment card details.

Never hardcode production secrets.

Never create insecure default production administrator passwords.

Provide a secure initial administrator creation process.

Support safe database backup and recovery practices.

Validate all privileged operations on the server, not only in the interface.

Do not claim legal or regulatory compliance without appropriate external verification.

---

## 32. RESPONSIVE DESIGN

Use a mobile-first approach.

Test at minimum:

- 320px
- 375px
- 390px
- 430px
- 768px
- 1024px
- 1440px
- 1920px

Requirements:

- No horizontal overflow
- Correct typography
- High-quality responsive photography
- Touch-friendly controls
- Accessible mobile navigation
- Permanently accessible mobile language switcher
- Responsive product grids
- Functional mobile calendars
- Responsive checkout
- Mobile-friendly administration
- Appropriate sticky booking actions
- Correct safe-area handling

The mobile website must feel intentionally designed rather than a compressed desktop version.

Check Armenian and Russian text lengths at all relevant breakpoints.

---

## 33. PREMIUM ANIMATIONS AND MICRO-INTERACTIONS

Use restrained professional animations.

Appropriate examples:

- Gentle section entrance transitions
- Subtle image zoom on hover
- Smooth navigation transitions
- Refined dropdown animations
- Cart drawer transitions
- Calendar selection feedback
- Button hover effects
- Smooth menu-builder step transitions
- Gallery lightbox transitions

Animation must support usability and brand quality.

Avoid:

- Excessive parallax
- Continuous unnecessary movement
- Long loading animations
- Scroll hijacking
- Custom cursors that reduce usability
- Animations that obscure content
- Heavy JavaScript effects

Respect prefers-reduced-motion.

Animations must not prevent interaction or substantially reduce performance.

---

## 34. ACCESSIBILITY

Target WCAG 2.2 AA.

Implement:

- Semantic HTML
- Keyboard navigation
- Visible focus indicators
- Accessible dialogs
- Focus restoration
- Proper form labels
- Accessible validation errors
- Appropriate ARIA usage
- Localized alternative text
- Sufficient contrast
- Reduced-motion support
- Accessible calendars
- Accessible language selector
- Accessible checkout

Perform automated accessibility tests where possible.

Report actual limitations rather than claiming unverified compliance.

---

## 35. SEO AND DISCOVERABILITY

Implement professional multilingual SEO.

Requirements:

- Unique page titles
- Localized meta descriptions
- Open Graph metadata
- Canonical URLs
- hreflang
- Multilingual sitemap
- Robots configuration
- Breadcrumb navigation
- Relevant structured data
- Product structured data where appropriate
- Local business structured data using approved information
- Image alt text
- Search-friendly page URLs

Prioritize relevant search intent such as:

- Luxury catering Los Angeles
- Grazing tables Los Angeles
- Custom catering Los Angeles
- Wedding catering Los Angeles
- Cheese boards Los Angeles
- Charcuterie boards Los Angeles
- Bridal home catering
- Culinary masterclasses Los Angeles
- Culinary masterclasses Yerevan

Use natural marketing copy rather than keyword stuffing.

Do not invent business locations, ratings, or addresses.

Do not index private order pages, payment pages, checkout pages, or administration routes.

---

## 36. PERFORMANCE OPTIMIZATION

Target excellent real-world performance.

Implement:

- Responsive image optimization
- Modern image formats
- Lazy loading
- Appropriate hero image prioritization
- Font optimization
- Minimal JavaScript
- Efficient rendering
- Appropriate server-side rendering
- Database query optimization
- Pagination
- Safe caching
- Cache invalidation after administrative updates
- Code splitting where beneficial

Do not cache private customer data in public caches.

Do not serve stale booking availability or financial information.

Target strong Core Web Vitals.

Aim for Lighthouse scores of 90 or higher for public pages under representative testing conditions.

Measure and report actual results.

Do not fabricate performance scores.

---

## 37. FUTURE SHOP EXPANSION

The business plans to introduce its own branded food products, such as sauces, approximately 6–12 months after the initial project phase.

Prepare the architecture to support:

- Physical products
- Product categories
- Product variants
- SKU identifiers
- Inventory
- Stock management
- Shipping
- Taxes
- Shopping cart
- Payment
- Order fulfillment

Keep inventory-based product fulfillment separate from catering date reservations.

Do not implement a complete shop during the initial launch unless explicitly requested later.

Use a disabled feature flag.

Do not display unfinished shop navigation.

Future Shop implementation must not require rewriting the core system.

---

## 38. DEVELOPMENT AND DEMO DATA

Create a development environment that can demonstrate the complete application without production credentials.

Development fixtures may include:

- Example products
- Example product prices
- Example wedding packages
- Example class schedules
- Example seasonal campaigns
- Example orders
- Example calendar capacity

All example data must be clearly identified as development data.

Do not display fabricated testimonials or falsely present sample events as actual Musical Tables work.

Do not enable demo data or mock payment providers in production.

Use actual client-provided images whenever available and appropriate.

Provide a safe process for replacing development data with approved production data.

---

## 39. AUTOMATED TESTING

Create meaningful tests for critical business logic.

### Unit Tests

- 10% deposit calculation
- 30% deposit calculation
- Remaining balance calculation
- Currency rounding
- Price revisions
- Service ZIP validation
- Booking capacity
- Date availability
- Seasonal eligibility
- Class capacity
- Payment status derivation
- Refund reconciliation

### Integration Tests

- Database transactions
- Concurrent reservation attempts
- Expired reservation holds
- Verified payment webhooks
- Duplicate webhook handling
- Payment amount mismatch
- Currency mismatch
- Old payment link invalidation
- Invoice versioning
- Notification deduplication
- Admin permissions
- Translation persistence

### End-to-End Tests

Test:

1. Custom catering reservation.
2. Standalone Signature Board order.
3. Wedding package with $500 Black Caviar add-on.
4. Seasonal order.
5. Online 10% deposit.
6. Remaining balance online payment.
7. Cash-on-delivery 30% deposit.
8. Manual cash payment confirmation.
9. Administrator order confirmation.
10. Administrator price revision.
11. Blocked date rejection.
12. Concurrent booking capacity enforcement.
13. Los Angeles class registration.
14. Yerevan class registration.
15. Class waitlist.
16. Armenian language selection.
17. English language selection.
18. Russian language selection.
19. Language persistence.
20. Language switching during checkout.
21. Mobile navigation.
22. Admin authentication.
23. Image management.
24. Localized invoice generation.

Use only test credentials and test financial transactions.

---

## 40. VISUAL QUALITY ASSURANCE

After implementation, inspect the actual website visually.

Use browser tools or Playwright screenshots if available.

Review:

- Homepage at desktop size
- Homepage at mobile size
- All three language versions
- Navigation
- Hero composition
- Image placement
- Product pages
- Menu builder
- Wedding package comparison
- Cart
- Checkout
- Class registration
- Gallery
- Admin dashboard

Check:

- Typography hierarchy
- Image quality
- Image cropping
- Alignment
- Spacing
- Responsive behavior
- Armenian glyph rendering
- Russian glyph rendering
- Broken images
- Untranslated text
- Text overflow
- Broken links
- Nonfunctional controls
- Layout shifts
- Inconsistent components

Fix all practical issues found during review.

If browser-based visual verification is unavailable, state that limitation and complete all available static checks.

The final website must not look like an unfinished generic template.

---

## 41. PROJECT DELIVERABLES

Produce:

- Complete application source code
- Premium responsive public website
- Armenian, English, and Russian localization
- Functional administration system
- PostgreSQL database schema
- Database migrations
- Development seed data
- Booking calendar
- Capacity management
- Product catalog
- Menu builder
- Wedding package ordering
- Seasonal campaigns
- Cart and checkout
- Stripe test integration
- Secure payment links
- PDF invoices
- Transactional emails
- Class registration
- Media management
- Content management
- Translation management
- Automated tests
- .env.example
- AGENTS.md
- README.md
- IMPLEMENTATION_STATUS.md
- Deployment instructions
- Production readiness checklist

The README must explain:

- Installation
- Environment variables
- Database initialization
- Starting the development server
- Creating the initial administrator
- Adding client photographs
- Managing website languages
- Running tests
- Configuring Stripe
- Configuring webhooks
- Configuring email delivery
- Configuring media storage
- Configuring background jobs
- Production deployment

---

## 42. INTERNAL IMPLEMENTATION MILESTONES

Execute the project in coherent milestones.

### Milestone 1 — Foundation

- Inspect workspace.
- Read project documentation.
- Inspect client assets.
- Establish architecture.
- Initialize application.
- Create design system.
- Establish multilingual routing.
- Configure database.
- Configure environment.

### Milestone 2 — Premium Website

- Build navigation.
- Build language selector.
- Build homepage.
- Integrate client photography.
- Build service pages.
- Build gallery.
- Build responsive layouts.
- Create Armenian, English, and Russian content structures.

### Milestone 3 — Commerce

- Build catalog.
- Build product pages.
- Build cart.
- Build custom menu builder.
- Build wedding packages.
- Build seasonal campaigns.

### Milestone 4 — Booking and Payments

- Build calendar.
- Build capacity management.
- Build reservation holds.
- Build checkout.
- Implement deposit calculations.
- Implement Stripe test integration.
- Implement secure payment links.

### Milestone 5 — Administration

- Implement secure authentication.
- Build dashboard.
- Build order management.
- Build calendar management.
- Build menu management.
- Build media library.
- Build content management.
- Build multilingual content management.

### Milestone 6 — Automation and Classes

- Implement PDF invoices.
- Implement multilingual transactional emails.
- Implement class registration.
- Implement class administration.
- Implement notification processing.
- Implement reconciliation tasks.

### Milestone 7 — Final Verification

- Complete translations.
- Run automated tests.
- Verify financial calculations.
- Verify booking concurrency.
- Review responsive design.
- Review accessibility.
- Review SEO.
- Review performance.
- Fix detected defects.
- Run production build.
- Complete deployment documentation.

Do not wait for approval between milestones.

If execution limits are reached, complete the current coherent task, preserve work, and update IMPLEMENTATION_STATUS.md with the exact next steps.

---

## 43. REQUIRED BUSINESS INFORMATION BEFORE PRODUCTION

The following must be supplied or approved by the business owner before production launch:

- Official logo, if available
- Final client photograph assignments
- Official business details
- Approved contact details
- Social media links
- Final product names
- Final product descriptions
- Menu prices
- Product sizes
- Serving capacities
- Wedding package contents
- Wedding package prices
- Seasonal offerings
- Service ZIP codes
- Daily order limits
- Booking lead times
- Delivery fees
- Applicable tax rules
- Deposit policy
- Refund policy
- Cancellation policy
- Stripe account
- Apple Pay configuration
- Zelle business instructions
- Invoice business information
- Class schedules
- Class prices
- Class currencies
- Transactional email sender
- Approved legal documents
- Approved Armenian translations
- Approved English translations
- Approved Russian translations

Do not block local implementation because these inputs are incomplete.

Use configurable development fixtures.

Block unsafe production transactions when production-critical information is missing.

---

## 44. DEFINITION OF DONE

The project is implementation-complete only when:

- The website has an original premium visual identity.
- Client photographs are integrated appropriately where available.
- Original images are preserved.
- The website is responsive.
- The language selector is permanently accessible.
- Languages always appear in the exact order Հայերեն | English | Русский.
- All three language experiences function.
- Language switching preserves cart and checkout state.
- Navigation works.
- Product browsing works.
- Cart works.
- Custom catering menu builder works.
- Wedding ordering works.
- Seasonal campaigns work.
- Calendar availability is enforced.
- Overbooking is prevented.
- Checkout works in test mode.
- Deposit calculations are correct.
- Payment status reflects verified payments.
- Duplicate payments are prevented.
- Payment links are secure.
- PDF invoices use actual order data.
- Emails use the correct customer language.
- Class registrations work.
- Class capacity is enforced.
- Admin Panel operates on persisted database records.
- Administrators can manage photographs and multilingual content.
- Core tests pass.
- Type checking passes.
- Linting passes.
- Production build succeeds.
- Setup documentation is complete.
- Remaining external configuration is documented.

Do not claim production readiness when payment credentials, business policies, approved content, legal requirements, or essential external verification remain incomplete.

---

## 45. FINAL EXECUTION INSTRUCTION

Start implementation immediately in the current workspace.

Do not respond with only a proposal, design concept, wireframe, or development tutorial.

Build the actual Musical Tables application.

Use the available client photographs as the central visual identity of the website.

Create an outstanding premium design and functional business platform.

Make practical engineering decisions autonomously while preserving the business requirements.

Keep the implementation maintainable, scalable, accessible, secure, and visually exceptional.

Optimize Codex usage by avoiding redundant work and unnecessary explanations.

At completion, provide a concise implementation report containing:

1. Completed functionality.
2. Implemented routes.
3. Database status.
4. Test results.
5. Production build results.
6. Local development instructions.
7. Admin access setup instructions.
8. Required environment variables.
9. Remaining business configuration.
10. Known limitations or unfinished tasks.

Never report unimplemented or untested functionality as complete.

Build Musical Tables to a professional commercial standard suitable for a premium international catering brand.
