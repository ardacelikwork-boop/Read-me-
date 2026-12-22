/*
 * Ardora V9.1 DRAFT custom pixel (Shopify admin > Settings > Customer events > Add custom pixel).
 * NOT installed. MEASUREMENT_ID is empty on purpose, and the pixel does nothing while it is empty.
 *
 * It sends ONE event that Shopify's Google & YouTube app does not know: ardora:ritual_added (theme "Build your ritual").
 * Page views, product views, add to cart, checkout and purchase belong to the app. Do not add them here:
 * the same sale would be counted twice.
 * No personal data is sent, only the number of products. Nothing is sent without analytics consent.
 */
const MEASUREMENT_ID = '';

let allowed = Boolean(init.customerPrivacy && init.customerPrivacy.analyticsProcessingAllowed);
api.customerPrivacy.subscribe('visitorConsentCollected', (event) => {
  allowed = Boolean(event.customerPrivacy.analyticsProcessingAllowed);
});

let loaded = false;
function gtag() {
  window.dataLayer.push(arguments);
}
function load() {
  if (loaded) return;
  loaded = true;
  window.dataLayer = window.dataLayer || [];
  const script = document.createElement('script');
  script.async = true;
  script.src = 'https://www.googletagmanager.com/gtag/js?id=' + encodeURIComponent(MEASUREMENT_ID);
  document.head.appendChild(script);
  gtag('js', new Date());
  gtag('config', MEASUREMENT_ID, { send_page_view: false });
}

analytics.subscribe('ardora:ritual_added', (event) => {
  if (!/^G-[A-Z0-9]{6,}$/.test(MEASUREMENT_ID) || !allowed) return;
  // Any script on the page can publish custom events, so only a small whole number is accepted.
  const count = Number(event.customData && event.customData.item_count);
  if (!Number.isInteger(count) || count < 1 || count > 20) return;
  load();
  gtag('event', 'ardora_ritual_added', { item_count: count });
});
