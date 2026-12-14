const embeddedPromotions = document.querySelector('#promotion-data');
let promotions = embeddedPromotions ? JSON.parse(embeddedPromotions.textContent) : null;
let promotionsLoading = null;
let slider;
let heldSlide = '';
let userPaused = false;

const campaignText = value => boardEscape(boardText(value));
const campaignURL = item => 'seasonal/' + item.id;
const shoppingCampaigns = () => promotions?.campaigns || [];
const isCampaignPreview = () => Boolean(promotions?.preview || promotions?.preview_home);
const campaignCTA = item => boardText(item.hero.cta) || {hy: 'Պատվիրել', en: 'Order Now', ru: 'Заказать'}[language];
const homepageText = value => boardEscape(value?.[language] || value?.en || '');

function seasonalProduct(campaign, product) {
  return { ...product, id: campaign.id + '~' + product.id, campaign: campaign.id,
    available: campaign.status === 'active' && product.available };
}

function campaignCatalog(item) {
  const cards = item.products.filter(product => product.visible).map(raw => {
    const product = seasonalProduct(item, raw);
    const photo = product.photos[0];
    return '<article class="card board-card">' + boardPhoto(photo, boardText(product.name)) +
      '<div><h3>' + campaignText(product.name) + '</h3><p>' + campaignText(product.description || product.summary) + '</p>' +
      (product.available ? boardChoiceForm(product, true) : '<p>Ներկայում հասանելի չէ։</p>') + '</div></article>';
  });
  return cards.length ? grid(cards, 'campaign-products') : '<p>Ներկայում հասանելի չէ։</p>';
}

function calendarLabel(value) {
  return value ? new Date(value + 'T12:00:00').toLocaleDateString(locales[language], { dateStyle: 'medium' }) : '';
}

function campaignDates(item) {
  const status = {
    coming: 'Պատվերները շուտով կբացվեն։',
    closed: 'Պատվերներն ավարտվել են։',
    preview: 'Արշավի նախադիտում'
  }[item.status];
  const eligibleDates = item.available_fulfillment || item.fulfillment.filter(date => date > promotions.today);
  return '<div class="campaign-dates" data-campaign-dates="' + boardEscape(item.id) + '">' +
    (status ? '<p class="notice">' + status + '</p>' : '') +
    (item.order_start ? '<p><strong>Պատվերների ընդունում</strong> · ' + calendarLabel(item.order_start) +
      ' – ' + calendarLabel(item.order_end) + '</p>' : '') +
    (eligibleDates.length ? '<p><strong>Առաքման նախատեսված օրեր</strong> · ' + eligibleDates.map(calendarLabel).join(' · ') + '</p>' :
      item.status === 'active' ? '<p>Առաքման ազատ օրեր չկան։</p>' : '') +
    '</div>';
}

function renderCampaign(item) {
  if (!item) return simplePage('Սեզոնային առաջարկներ', 'Այս հավաքածուն ներկայում հասանելի չէ։', boardLink('seasonal', 'Սեզոնային առաջարկներ'));
  return '<section class="seasonal-feature"><div><a class="back-link" href="#seasonal">Սեզոնային առաջարկներ</a><h1>' +
    campaignText(item.title) + '</h1><p>' + campaignText(item.description) + '</p>' + campaignDates(item) +
    (item.status === 'active' ? '<a class="button primary" href="#seasonal-products">Պատվիրել հիմա</a>' : '') +
    '</div>' + boardPhoto(item.image, boardText(item.title)) + '</section>' +
    '<section class="section" id="seasonal-products">' + campaignCatalog(item) + '</section>';
}

function seasonalOffers() {
  const sections = shoppingCampaigns().map(item =>
    '<article class="card">' + boardPhoto(item.image, boardText(item.title)) + '<div><h3>' + campaignText(item.title) +
    '</h3><p>' + campaignText(item.description) + '</p>' + campaignDates(item) +
    boardLink(campaignURL(item), 'Դիտել ամբողջ հավաքածուն') + '</div></article>');
  return shell('LOS ANGELES', 'Սեզոնային առաջարկներ', '', sections.length ?
    grid(sections, 'campaign-list') : '<p>Այս պահին սեզոնային առաջարկներ չկան։</p>', ['catering', 'Քեթրինգ']);
}

function homepageCollections() {
  const featured = promotions?.homepage_campaigns?.featured || [];
  const campaigns = shoppingCampaigns().filter(item => featured.includes(item.id));
  if (!campaigns.length) return '';
  return '<section class="section home-featured" aria-labelledby="home-featured-title">' +
    '<h2 id="home-featured-title">Սեզոնային առաջարկներ</h2><div class="home-featured-grid">' +
    campaigns.map(item =>
      '<article class="home-campaign" data-home-campaign="' + boardEscape(item.id) + '">' +
      boardPhoto(item.image) + '<div><h3>' + homepageText(item.title) + '</h3><p>' + homepageText(item.description) + '</p>' +
      boardLink(campaignURL(item), boardEscape(campaignCTA(item)), 'primary') +
      '</div></article>'
    ).join('') + '</div></section>';
}

const divisionPhotos = { 'table.jpg': 'table-small.jpg', 'gallery-grazing.jpg': 'gallery-grazing-small.jpg', 'fruit.jpg': 'fruit-small.jpg' };
function divisionPhoto(image, eager = false) {
  const small = divisionPhotos[image];
  const src = boardEscape(image);
  return '<img src="/' + src + '"' + (small ? ' srcset="/' + small + ' 1x, /' + src + ' 2x"' : '') +
    ' alt="" ' + (eager ? 'fetchpriority="high"' : 'loading="lazy"') + ' decoding="async">';
}

function homepageDivisions() {
  const divisions = promotions?.hero?.divisions;
  if (!divisions) return;
  const grid = page.querySelector('[data-home-divisions]');
  grid.innerHTML = Object.entries({ catering: 'Քեթրինգ', classes: 'Դասընթացներ', shop: 'Խանութ' }).map(([route, title]) => {
    const division = divisions[route];
    return '<article class="division-card" data-division="' + route + '"><div class="division-photo">' +
      divisionPhoto(division.image) + '</div><div class="division-copy"><h3>' + title + '</h3><p>' +
      homepageText(division.description) + '</p>' + boardLink(route, homepageText(division.cta), 'outline') +
      '</div></article>';
  }).join('');
  localize(grid);
}

function shopPage() {
  const image = promotions?.hero?.divisions?.shop?.image || 'fruit.jpg';
  return '<section class="shop-intro"><div class="shop-copy"><p class="eyebrow">Musical Tables · Խանութ</p>' +
    '<h1>Շուտով կբացվի</h1><p>Պատրաստում ենք Musical Tables-ի խանութը։ Մինչ այդ բացահայտեք մեր քեյթրինգն ու խոհարարական դասերը։</p>' +
    boardLink('', 'Վերադառնալ գլխավոր էջ', 'gold') + '</div><div class="shop-photo">' +
    divisionPhoto(image, true) + '</div></section>';
}

function promotionSlides() {
  if (!promotions?.hero) return [];
  const item = shoppingCampaigns().find(item => item.id === promotions.homepage_campaigns?.hero);
  if (item) {
    const prices = item.products.filter(product => product.visible && product.available)
      .flatMap(product => product.variants.filter(variant => variant.available && variant.price > 0).map(variant => variant.price));
    return [{
      ...item.hero, key: item.id, image: item.hero.image || item.image,
      headline: boardText(item.hero.headline) ? item.hero.headline : item.title,
      description: boardText(item.hero.description) ? item.hero.description : item.description,
      cta: campaignCTA(item),
      deadline: item.order_end, destination: campaignURL(item), preview: item.status === 'preview',
      price: prices.length ? Math.min(...prices) : null
    }];
  }
  const hero = promotions.hero;
  return ['default', 'wedding', 'boards'].filter(key => key === 'default' || (hero[key].visible && hero[key].image))
    .map(key => ({ ...hero[key], key: ':' + key, cta: boardText(hero[key].cta) }));
}

function slideMarkup(slide, eager) {
  const photo = slide.image ? '<picture>' +
    (slide.mobile ? '<source media="(max-width: 620px)" srcset="/' + boardEscape(slide.mobile) + '">' : '') +
    '<img src="/' + boardEscape(slide.image) + '" alt="" ' + (eager ? 'fetchpriority="high"' : 'decoding="async"') + '></picture>' : '';
  const link = (text, style) => slide.preview ? '<span class="button ' + style + '" aria-disabled="true">' + text + '</span>' :
    boardLink(slide.destination, text, style);
  return photo + '<div class="hero-promotion-copy">' +
    '<p class="eyebrow">' + (campaignText(slide.label) || (slide.deadline ? 'Սեզոնային առաջարկներ' : 'Musical Tables')) + '</p>' +
    '<h1>' + campaignText(slide.headline) + '</h1><p class="promotion-description">' + campaignText(slide.description) + '</p>' +
    (slide.price != null ? '<p class="promotion-price"><span>Սկսած</span> ' + boardMoney(slide.price) + '</p>' : '') +
    '<div class="actions">' + link(boardEscape(slide.cta), 'gold') +
    (boardText(slide.secondary) ? link(campaignText(slide.secondary), 'outline-light') : '') +
    '</div>' + (slide.deadline ? '<p class="promotion-deadline">Պատվիրել մինչև ' + calendarLabel(slide.deadline) + '</p>' : '') + '</div>';
}

function mountHomepage() {
  homepageDivisions();
  const slides = promotionSlides();
  if (!slides.length) return;
  const container = page.querySelector('.editorial-hero');
  if (!container) return;
  const sliderNode = document.createElement('section');
  sliderNode.className = 'hero-slider';
  if (slides.length > 1) {
    sliderNode.classList.add('has-controls');
    sliderNode.setAttribute('aria-roledescription', translate('Կարուսել'));
  }
  sliderNode.setAttribute('aria-label', translate('Գլխավոր առաջարկներ'));
  sliderNode.innerHTML = '<div class="hero-layer"></div><div class="hero-layer" inert></div>' +
    (slides.length > 1 ? '<div class="hero-controls"><button type="button" data-slide-step="-1" aria-label="Նախորդ առաջարկը">‹</button>' +
    '<div class="hero-dots">' + slides.map((slide, index) => '<button type="button" data-slide-index="' + index +
      '" aria-label="' + campaignText(slide.headline) + '"><span></span></button>').join('') + '</div>' +
    '<button type="button" data-slide-step="1" aria-label="Հաջորդ առաջարկը">›</button>' +
    '<button type="button" class="hero-pause" data-slide-pause aria-label="Դադարեցնել սահիկները"></button>' +
    '<div class="hero-progress" aria-hidden="true"><span></span></div></div>' : '');
  container.replaceWith(sliderNode);
  sliderNode.insertAdjacentHTML('afterend', homepageCollections());
  const collections = sliderNode.nextElementSibling;
  if (collections?.querySelector('.home-campaign')) localize(collections);
  slider = startSlider(sliderNode, slides);
}

function startSlider(root, slides) {
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const narrow = matchMedia('(max-width: 620px)');
  const duration = promotions.hero.duration;
  const layers = Array.from(root.querySelectorAll('.hero-layer'));
  const bar = root.querySelector('.hero-progress span');
  const pause = root.querySelector('[data-slide-pause]');
  const dots = Array.from(root.querySelectorAll('[data-slide-index]'));
  const abort = new AbortController();
  const listen = { signal: abort.signal };
  let index = Math.max(0, slides.findIndex(slide => slide.key === heldSlide));
  let layer = 0;
  let elapsed = 0;
  let last = 0;
  let frame = 0;
  let fading = 0;
  let visible = false;
  let ready = false;
  let hovered = false;
  let startX = null;
  let motionOverride = false;
  let preload;

  function prepare(element, slide, eager) {
    element.innerHTML = slideMarkup(slide, eager);
    const photo = element.querySelector('img');
    if (photo) {
      const [x, y] = narrow.matches ? slide.mobile_focal : slide.focal;
      photo.style.objectPosition = x + '% ' + y + '%';
    }
    localize(element);
  }

  function reflect() {
    heldSlide = slides[index].key;
    dots.forEach((dot, position) => dot.setAttribute('aria-current', position === index ? 'true' : 'false'));
    if (pause) {
      const stopped = userPaused || reduced.matches && !motionOverride || !promotions.hero.autoplay && !motionOverride;
      pause.textContent = stopped ? '▶' : 'Ⅱ';
      pause.setAttribute('aria-label', translate(stopped ? 'Շարունակել սահիկները' : 'Դադարեցնել սահիկները'));
    }
    if (bar) bar.style.transform = 'scaleX(' + elapsed / duration + ')';
  }

  function blocked() {
    return !ready || !visible || hovered || document.hidden || root.contains(document.activeElement) || userPaused ||
      (reduced.matches || !promotions.hero.autoplay) && !motionOverride;
  }

  function tick(time) {
    frame = 0;
    if (slides.length < 2 || blocked() || fading) { last = 0; return; }
    if (last) elapsed += time - last;
    last = time;
    if (elapsed >= duration) {
      go(index + 1);
      return;
    }
    if (bar) bar.style.transform = 'scaleX(' + elapsed / duration + ')';
    frame = requestAnimationFrame(tick);
  }

  function updateClock() {
    if (blocked() || fading) {
      cancelAnimationFrame(frame);
      frame = last = 0;
    } else if (!frame && slides.length > 1) frame = requestAnimationFrame(tick);
  }

  function nextImage() {
    if (slides.length < 2) return;
    const next = slides[(index + 1) % slides.length];
    const src = narrow.matches && next.mobile || next.image;
    if (src) { preload = new Image(); preload.src = '/' + src; }
  }

  function go(target) {
    const next = (target + slides.length) % slides.length;
    if (next === index || fading) return;
    if (layers[layer].contains(document.activeElement)) return;
    index = next;
    elapsed = last = 0;
    const outgoing = layers[layer];
    layer = 1 - layer;
    const incoming = layers[layer];
    prepare(incoming, slides[index], false);
    incoming.inert = false;
    outgoing.inert = true;
    outgoing.classList.remove('is-visible');
    incoming.classList.add('is-visible');
    reflect();
    const complete = () => {
      fading = 0;
      outgoing.replaceChildren();
      nextImage();
      updateClock();
    };
    fading = setTimeout(complete, reduced.matches ? 0 : 700);
    updateClock();
  }

  prepare(layers[0], slides[index], true);
  layers[0].classList.add('is-visible');
  reflect();
  localize(root.querySelector('.hero-controls') || document.createElement('div'));
  const firstPhoto = layers[0].querySelector('img');
  const start = () => { ready = true; nextImage(); updateClock(); };
  if (firstPhoto && !firstPhoto.complete) {
    firstPhoto.addEventListener('load', start, { ...listen, once: true });
    firstPhoto.addEventListener('error', start, { ...listen, once: true });
  } else start();

  const observer = new IntersectionObserver(entries => {
    visible = entries[0].isIntersecting;
    updateClock();
  }, { threshold: 0.25 });
  observer.observe(root);
  root.addEventListener('pointerenter', event => { if (event.pointerType === 'mouse') { hovered = true; updateClock(); } }, listen);
  root.addEventListener('pointerleave', event => { if (event.pointerType === 'mouse') { hovered = false; updateClock(); } }, listen);
  root.addEventListener('focusin', updateClock, listen);
  root.addEventListener('focusout', () => queueMicrotask(updateClock), listen);
  root.addEventListener('click', event => {
    const button = event.target.closest('button');
    if (!button) return;
    if (button === pause) {
      if (userPaused || !motionOverride && (reduced.matches || !promotions.hero.autoplay)) {
        userPaused = false;
        motionOverride = true;
      } else userPaused = true;
      reflect();
      updateClock();
    } else if (button.dataset.slideStep) go(index + Number(button.dataset.slideStep));
    else if (button.dataset.slideIndex !== undefined) go(Number(button.dataset.slideIndex));
  }, listen);
  root.addEventListener('touchstart', event => { startX = event.changedTouches[0].clientX; }, { ...listen, passive: true });
  root.addEventListener('touchend', event => {
    const distance = event.changedTouches[0].clientX - startX;
    if (startX !== null && Math.abs(distance) > 55 && slides.length > 1) {
      go(index + (distance < 0 ? 1 : -1));
      const stopClick = event => { event.preventDefault(); event.stopPropagation(); };
      root.addEventListener('click', stopClick, { once: true, capture: true });
      setTimeout(() => root.removeEventListener('click', stopClick, true), 400);
    }
    startX = null;
  }, { ...listen, passive: true });
  document.addEventListener('visibilitychange', updateClock, listen);
  reduced.addEventListener('change', () => { reflect(); updateClock(); }, listen);
  narrow.addEventListener('change', () => {
    const photo = layers[layer].querySelector('img');
    if (photo) {
      const [x, y] = narrow.matches ? slides[index].mobile_focal : slides[index].focal;
      photo.style.objectPosition = x + '% ' + y + '%';
    }
    nextImage();
  }, listen);
  return () => {
    abort.abort();
    observer.disconnect();
    clearTimeout(fading);
    cancelAnimationFrame(frame);
  };
}

function refreshPromotions() {
  if (isCampaignPreview()) return Promise.resolve();
  promotionsLoading ||= fetch('/api/seasonal').then(async response => {
    if (!response.ok) throw new Error();
    const fresh = await response.json();
    if (JSON.stringify(fresh) === JSON.stringify(promotions)) return;
    const focused = page.contains(document.activeElement) && document.activeElement !== document.body;
    const hasView = ['home', 'seasonal', 'shop', 'cart', 'checkout'].includes(activeRoute);
    if (promotions && hasView && (focused || dialog.open || boardDrawer.open)) {
      for (const section of page.querySelectorAll('[data-campaign-dates]')) {
        const item = fresh.campaigns.find(campaign => campaign.id === section.dataset.campaignDates);
        if (!item) continue;
        const template = document.createElement('template');
        template.innerHTML = campaignDates(item);
        const updated = template.content.firstElementChild;
        localize(updated);
        if (section.innerHTML !== updated.innerHTML) section.replaceWith(updated);
      }
      return;
    }
    promotions = fresh;
    boardDates.clear();
    if (hasView && !dialog.open) route();
    if (boardDrawer.open) renderBoardDrawer();
  }).catch(() => { /* Existing published content remains usable during a transient failure. */ })
    .finally(() => { promotionsLoading = null; });
  return promotionsLoading;
}
