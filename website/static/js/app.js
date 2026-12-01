// ================================================================
// FILE: /static/js/app.js
// Page navigation with engagement-style horizontal slide track
// for CUSTOMER tiles; admin tiles render the old hard-swap way.
//
// TILE INIT CONTRACT:
//   Most tiles still expose a global init function that app.js calls
//   after injecting the tile HTML. The mapping lives in INIT_MAP below.
//
//   EXCEPTION: 'discogs' is self-initializing. Its script listens for
//   the `pageChange` event and wires itself up. app.js does NOT call
//   an init for it.
// ================================================================

// ==================== STATE ====================
let currentUser = null;

const SLIDE_INTERVAL = 4000;
const SLIDE_GRACE    = 3000;
const SLIDE_TRANSITION_MS = 700;

const MENU_ROTATE_INTERVAL = 3000;
let menuRotateTimer   = null;
let menuRotateStopped = false;

// Merged: 'new', 'new-arrivals', 'order', 'alerts' all now live inside 'shop'
const CUSTOMER_TILES = [
    'home', 'shop', 'merch',
    'events', 'connect', 'email'
];

// Legacy page names that should redirect to the merged shop page
const LEGACY_REDIRECTS = {
    'new': 'shop',
    'new-arrivals': 'shop',
    'order': 'shop',
    'alerts': 'shop'
};

const ADMIN_TILES = [
    'admin-dashboard',
    'consignor-overview',
    'add-records', 'accounting', 'purchases', 'scan', 'discogs',
    'post-to-ebay',
    'edit-records', 'accessories', 'custom-labels', 'shipping-labels',
    'custom-checkout', 'email-subscriptions', 'record-orders', 'feedback',
    'email-list', 'online-orders', 'sticky-notes', 'stats', 'creditors',
    'users', 'print-settings', 'store-settings', 'gift-cards',
    'config-keys', 'locations-admin', 'cache-management', 'system-info', 'db-query',
    'unaccounted-records',
    'dashboard', 'login'
];

// Tiles that self-initialize via the `pageChange` event.
// app.js will NOT call an init for these.
const SELF_INIT_TILES = new Set(['discogs']);

// Per-tile init function names (global). Ignored for SELF_INIT_TILES.
const INIT_MAP = {
    'shop': 'initShop',
    'merch': 'initMerch',
    'events': 'initEvents',
    'connect': 'initConnect',
    'cart': 'initCart',
    'email': 'initEmail',
    'login': 'initLogin',
    'dashboard': 'initDashboard',
    'consignor-overview': 'initConsignorOverview',
    'add-records': 'initAddRecords',
    'accounting': 'initAccounting',
    'purchases': 'initPurchases',
    'scan': 'initScan',
    'post-to-ebay': 'initPostToEbay',
    'edit-records': 'initEditRecords',
    'accessories': 'initAccessories',
    'custom-labels': 'initCustomLabels',
    'shipping-labels': 'initShippingLabels',
    'custom-checkout': 'initCustomCheckout',
    'email-subscriptions': 'initEmailSubscriptions',
    'record-orders': 'initRecordOrders',
    'feedback': 'initFeedback',
    'sticky-notes': 'initStickyNotes',
    'stats': 'initStats',
    'creditors': 'initCreditors',
    'users': 'initUsers',
    'print-settings': 'initPrintSettings',
    'store-settings': 'initStoreSettings',
    'gift-cards': 'initGiftCards',
    'config-keys': 'initConfigKeys',
    'locations-admin': 'initLocationsAdmin',
    'cache-management': 'initCacheManagement',
    'system-info': 'initSystemInfo',
    'db-query': 'initDbQuery',
    'email-list': 'initEmailList',
    'confirmation': 'initConfirmation',
    'online-orders': 'initOnlineOrders',
    'unaccounted-records': 'initUnaccountedRecords'
};

let slideTrackEl    = null;
let slideDotsEl     = null;
let slideCache      = {};
let currentSlideName = null;
let autoSlideTimer  = null;
let autoSlideStopped = false;
let isSliding       = false;

// ==================== USER ====================
function getUser() {
    try {
        const data = localStorage.getItem('pigstyle_user');
        if (data) {
            currentUser = JSON.parse(data);
            console.log('Current user:', currentUser);
            return currentUser;
        }
    } catch {}
    return null;
}

// ==================== MENU ====================
function updateMenu() {
    const user = getUser();
    const nav = document.getElementById('menu');
    if (!nav) {
        console.error('Menu not found');
        return;
    }

    const loginBtn = nav.querySelector('.login-btn');
    console.log('Updating menu, user:', user);

    const existingAdminToggle = nav.querySelector('.admin-toggle');
    if (existingAdminToggle) existingAdminToggle.remove();

    const existingDashboard = nav.querySelector('[data-page="dashboard"]');
    if (existingDashboard) existingDashboard.remove();

    const existingConsignorOverview = nav.querySelector('[data-page="consignor-overview"]');
    if (existingConsignorOverview) existingConsignorOverview.remove();

    ADMIN_TILES.forEach(page => {
        const existing = nav.querySelector(`[data-page="${page}"]`);
        if (existing) existing.remove();
    });

    if (user && user.logged_in) {
        if (user.role === 'admin') {
            const adminToggle = document.createElement('button');
            adminToggle.className = 'admin-toggle';
            adminToggle.setAttribute('data-page', 'admin-dashboard');
            adminToggle.innerHTML = '<i class="fas fa-crown"></i>';
            adminToggle.title = 'Admin Panel';
            adminToggle.onclick = function() {
                window.showPage('admin-dashboard', this);
            };
            nav.insertBefore(adminToggle, loginBtn);
        }

        if (user.role === 'consignor') {
            const consignorBtn = document.createElement('button');
            consignorBtn.setAttribute('data-page', 'consignor-overview');
            consignorBtn.innerHTML = '<i class="fas fa-chart-pie"></i>';
            consignorBtn.title = 'My Consignment';
            consignorBtn.onclick = function() {
                window.showPage('consignor-overview', this);
            };
            nav.insertBefore(consignorBtn, loginBtn);
        }

        if (loginBtn) {
            loginBtn.innerHTML = '<i class="fas fa-sign-out-alt"></i>';
            loginBtn.title = 'Logout';
            loginBtn.onclick = function() {
                localStorage.removeItem('pigstyle_user');
                currentUser = null;
                updateMenu();
                window.showPage('home');
            };
        }
    } else {
        if (loginBtn) {
            loginBtn.innerHTML = '<i class="fas fa-sign-in-alt"></i>';
            loginBtn.title = 'Login';
            loginBtn.onclick = function() { window.showPage('login', this); };
        }
    }
}

// ==================== INIT DISPATCH HELPER ====================
// Skips entirely for tiles in SELF_INIT_TILES — those listen for
// the `pageChange` event instead.
function runTileInit(page, mode) {
    if (SELF_INIT_TILES.has(page)) {
        console.log('🔧 Skipping app.js init for self-initializing tile:', page);
        return;
    }

    const initFn = INIT_MAP[page];
    if (!initFn) return;

    if (typeof window[initFn] === 'function') {
        console.log('🔧 Initializing' + (mode ? ' (' + mode + ')' : '') + ':', page);
        try {
            window[initFn]();
        } catch (err) {
            console.error('❌ Init function ' + initFn + ' threw for page "' + page + '":', err);
        }
        return;
    }

    console.warn('⚠️ Init function "' + initFn + '" not defined yet for page "' + page +
                 '" — retrying (script may still be loading)');

    let attempts = 0;
    const maxAttempts = 20;   // 20 × 150ms ≈ 3s
    const timer = setInterval(function() {
        attempts++;
        if (typeof window[initFn] === 'function') {
            clearInterval(timer);
            console.log('🔧 Initializing (delayed, attempt ' + attempts + '):', page);
            try {
                window[initFn]();
            } catch (err) {
                console.error('❌ Init function ' + initFn + ' threw for page "' + page + '":', err);
            }
        } else if (attempts >= maxAttempts) {
            clearInterval(timer);
            console.error('❌ Gave up waiting for init function "' + initFn +
                          '" for page "' + page + '" — check that its script is loaded.');
        }
    }, 150);
}

// ==================== SLIDE TRACK SETUP ====================
function ensureSlideTrack() {
    const pageContent = document.getElementById('page-content');
    if (!pageContent) {
        console.error('❌ #page-content not found');
        return;
    }

    if (slideTrackEl && !pageContent.contains(slideTrackEl)) {
        slideTrackEl = null;
        slideDotsEl = null;
        slideCache = {};
        currentSlideName = null;
    }

    if (slideTrackEl) return;

    if (!document.getElementById('slide-track-styles')) {
        const style = document.createElement('style');
        style.id = 'slide-track-styles';
        style.textContent = `
            #page-content {
                overflow: hidden;
                position: relative;
            }
            #slides-container {
                display: flex;
                height: 100%;
                width: 100%;
                transition: transform 0.7s cubic-bezier(0.4, 0, 0.2, 1);
                will-change: transform;
            }
            #slides-container.hidden {
                display: none;
            }
            .slide {
                flex: 0 0 100%;
                width: 100%;
                height: 100%;
                overflow-y: auto;
                overflow-x: hidden;
                position: relative;
            }
            #slide-dots {
                position: absolute;
                bottom: 20px;
                left: 50%;
                transform: translateX(-50%);
                display: flex;
                gap: 10px;
                z-index: 50;
                pointer-events: auto;
            }
            #slide-dots .dot {
                width: 9px;
                height: 9px;
                border-radius: 50%;
                background: rgba(255, 255, 255, 0.25);
                cursor: pointer;
                transition: all 0.4s ease;
                -webkit-tap-highlight-color: transparent;
            }
            #slide-dots .dot:hover {
                background: rgba(255, 255, 255, 0.5);
            }
            #slide-dots .dot.active {
                background: #6d4fc6;
                box-shadow: 0 0 20px rgba(109, 79, 198, 0.5);
                width: 26px;
                border-radius: 6px;
            }
            .admin-slot {
                display: none;
            }
            .admin-slot.active {
                display: block;
                height: 100%;
                overflow-y: auto;
            }
        `;
        document.head.appendChild(style);
    }

    pageContent.innerHTML = '';

    slideTrackEl = document.createElement('div');
    slideTrackEl.id = 'slides-container';

    slideDotsEl = document.createElement('div');
    slideDotsEl.id = 'slide-dots';
    slideDotsEl.style.display = 'none';

    pageContent.appendChild(slideTrackEl);
    pageContent.appendChild(slideDotsEl);
}

// ==================== SLIDE MANAGEMENT ====================
function renderDots() {
    if (!slideDotsEl) return;
    slideDotsEl.innerHTML = '';
    const pages = Array.from(slideTrackEl.children).map(s => s.dataset.page);
    pages.forEach(page => {
        const dot = document.createElement('span');
        dot.className = 'dot';
        dot.dataset.page = page;
        dot.addEventListener('click', function(e) {
            e.stopPropagation();
            userInteractedWithMenu();
            userInteractedWithMenuRotation();
            goToSlide(page);
        });
        slideDotsEl.appendChild(dot);
    });
    updateActiveDot();
}

function updateActiveDot() {
    if (!slideDotsEl) return;
    slideDotsEl.querySelectorAll('.dot').forEach(dot => {
        dot.classList.toggle('active', dot.dataset.page === currentSlideName);
    });
}

function updateActiveNavButton() {
    const nav = document.getElementById('menu');
    if (!nav) return;
    nav.querySelectorAll('button').forEach(function(btn) {
        btn.classList.remove('active');
    });
    const target = nav.querySelector(
        `button[onclick*="showPage('${currentSlideName}'"]`
    );
    if (target) target.classList.add('active');
}

function goToSlide(page) {
    if (isSliding) return;
    if (!slideTrackEl || !slideCache[page]) return;

    const slides = Array.from(slideTrackEl.children);
    const index = slides.findIndex(s => s.dataset.page === page);
    if (index < 0) return;

    isSliding = true;
    currentSlideName = page;

    slideTrackEl.style.transform = `translateX(-${index * 100}%)`;
    updateActiveDot();
    updateActiveNavButton();

    setTimeout(() => {
        isSliding = false;
        resetAutoSlide();
    }, SLIDE_TRANSITION_MS);
}

// ==================== AUTO-SLIDE ====================
function startAutoSlide() {
    if (autoSlideStopped) return;
    stopAutoSlide();
    autoSlideTimer = setInterval(() => {
        const pages = Array.from(slideTrackEl.children).map(s => s.dataset.page);
        if (pages.length < 2) return;
        const idx = pages.indexOf(currentSlideName);
        const next = pages[(idx + 1) % pages.length];
        goToSlide(next);
    }, SLIDE_INTERVAL);
    console.log('▶️ Auto-slide started (' + SLIDE_INTERVAL + 'ms)');
}

function stopAutoSlide() {
    if (autoSlideTimer) {
        clearInterval(autoSlideTimer);
        autoSlideTimer = null;
    }
}

function resetAutoSlide() {
    if (autoSlideStopped) return;
    startAutoSlide();
}

function userInteractedWithMenu() {
    if (autoSlideStopped) return;
    autoSlideStopped = true;
    stopAutoSlide();
    console.log('⏹️ Auto-slide stopped (user interacted)');
}

// ==================== MENU AUTO-ROTATION ====================
function startMenuRotation() {
    if (menuRotateStopped) return;
    stopMenuRotation();
    menuRotateTimer = setInterval(() => {
        navigateMenu('next', true);
    }, MENU_ROTATE_INTERVAL);
    console.log('▶️ Menu rotation started (' + MENU_ROTATE_INTERVAL + 'ms)');
}

function stopMenuRotation() {
    if (menuRotateTimer) {
        clearInterval(menuRotateTimer);
        menuRotateTimer = null;
    }
}

function userInteractedWithMenuRotation() {
    if (menuRotateStopped) return;
    menuRotateStopped = true;
    stopMenuRotation();
    console.log('⏹️ Menu rotation stopped (user interacted)');
}

// ==================== RENDER: CUSTOMER TILE ====================
async function renderCustomerPage(page, btnElement) {
    ensureSlideTrack();

    if (!slideTrackEl) return;

    slideTrackEl.classList.remove('hidden');
    const existingAdminSlot = document.querySelector('.admin-slot.active');
    if (existingAdminSlot) existingAdminSlot.classList.remove('active');
    if (slideDotsEl) slideDotsEl.style.display = 'flex';

    if (Object.keys(slideCache).length === 0) {
        console.log('📥 Preloading all customer tiles...');
        try {
            const results = await Promise.all(
                CUSTOMER_TILES.map(async (p) => {
                    const r = await fetch('/tiles/' + p + '.html');
                    if (!r.ok) throw new Error('HTTP ' + r.status + ' on ' + p);
                    return { page: p, html: await r.text() };
                })
            );

            results.forEach(({ page: p, html }) => {
                const slide = document.createElement('div');
                slide.className = 'slide';
                slide.dataset.page = p;
                slide.innerHTML = html;

                slide.querySelectorAll('.flip-hint').forEach(function(hint) {
                    hint.onclick = function(e) {
                        e.stopPropagation();
                        const card = this.closest('.flip-card');
                        if (card) card.classList.toggle('flipped');
                    };
                });

                slideTrackEl.appendChild(slide);
                slideCache[p] = slide;
            });

            renderDots();
            console.log('✅ Preloaded', results.length, 'customer tiles');
        } catch (err) {
            console.error('❌ Failed to preload customer tiles:', err);
            slideTrackEl.innerHTML =
                '<div class="simple-page"><h1>Error</h1><p>Failed to load tiles</p></div>';
            return;
        }
    }

    if (!slideCache[page]) {
        console.warn('⚠️ No slide for', page, '— falling back to admin renderer');
        return renderAdminPage(page, btnElement);
    }

    goToSlide(page);

    runTileInit(page, 'customer');

    document.dispatchEvent(new CustomEvent('pageChange', {
        detail: { page, mode: 'customer' }
    }));

    if (!autoSlideStopped) {
        resetAutoSlide();
    }
}

// ==================== RENDER: ADMIN TILE ====================
async function renderAdminPage(page, btnElement) {
    userInteractedWithMenu();
    userInteractedWithMenuRotation();
    stopAutoSlide();

    const pageContent = document.getElementById('page-content');
    if (!pageContent) return;

    if (slideTrackEl && !pageContent.contains(slideTrackEl)) {
        slideTrackEl = null;
        slideDotsEl = null;
        slideCache = {};
        currentSlideName = null;
    }

    if (slideTrackEl) slideTrackEl.classList.add('hidden');
    if (slideDotsEl) slideDotsEl.style.display = 'none';

    try {
        if (page === 'admin-dashboard') {
            pageContent.innerHTML = '';
            if (typeof window.renderAdminDashboard === 'function') {
                window.renderAdminDashboard();
            } else {
                pageContent.innerHTML = '<div class="simple-page"><h1>Loading Admin Dashboard...</h1></div>';
                if (typeof window.initAdminDashboard === 'function') {
                    window.initAdminDashboard();
                }
            }
            document.dispatchEvent(new CustomEvent('pageChange', {
                detail: { page, mode: 'admin' }
            }));
            return;
        }

        let adminSlot = pageContent.querySelector('.admin-slot');
        if (!adminSlot) {
            pageContent.innerHTML = '';
            adminSlot = document.createElement('div');
            adminSlot.className = 'admin-slot';
            pageContent.appendChild(adminSlot);
        }
        adminSlot.classList.add('active');

        const response = await fetch('/tiles/' + page + '.html');
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}: ${response.statusText}`);
        }
        const html = await response.text();
        adminSlot.innerHTML = html;

        adminSlot.querySelectorAll('.flip-hint').forEach(function(hint) {
            hint.onclick = function(e) {
                e.stopPropagation();
                const card = this.closest('.flip-card');
                if (card) card.classList.toggle('flipped');
            };
        });

        // Init: app.js calls INIT_MAP for most tiles; 'discogs' is
        // in SELF_INIT_TILES and is skipped here — it listens for
        // the `pageChange` event below.
        runTileInit(page, 'admin');

        // Always dispatch pageChange AFTER the HTML is in the DOM.
        // Self-init tiles (e.g. discogs) rely on this.
        document.dispatchEvent(new CustomEvent('pageChange', {
            detail: { page, mode: 'admin' }
        }));

        if (page === 'confirmation' && typeof window.checkSquareReturn === 'function') {
            console.log('🔵 Confirmation page loaded, checking for order...');
        }

    } catch (err) {
        console.error('❌ Failed to load admin page:', page, err);
        pageContent.innerHTML = '<div class="simple-page"><h1>Error</h1><p>Failed to load page</p></div>';
    }
}

// ==================== SHOW PAGE (dispatcher) ====================
async function showPage(page, btnElement) {
    // Legacy redirect: 'new' / 'new-arrivals' / 'order' / 'alerts' now live inside 'shop'
    if (LEGACY_REDIRECTS[page]) {
        console.log(`↪️ Redirecting legacy page "${page}" -> "${LEGACY_REDIRECTS[page]}"`);
        page = LEGACY_REDIRECTS[page];
    }

    const adminOnly = ADMIN_TILES.filter(p =>
        p !== 'dashboard' && p !== 'login' && p !== 'consignor-overview'
    );

    if (adminOnly.includes(page)) {
        const user = getUser();
        if (!user || !user.logged_in) {
            showPage('login');
            return;
        }
        if (user.role !== 'admin') {
            showPage('home');
            return;
        }
    }

    document.querySelectorAll('nav button').forEach(function(btn) {
        btn.classList.remove('active');
    });
    if (btnElement) btnElement.classList.add('active');

    if (CUSTOMER_TILES.includes(page)) {
        return renderCustomerPage(page, btnElement);
    }
    return renderAdminPage(page, btnElement);
}

// ==================== NAVIGATION HELPERS ====================
function navigateMenu(direction, isAuto = false) {
    console.log('🔄 Navigating:', direction, isAuto ? '(auto)' : '');

    const nav = document.getElementById('menu');
    if (!nav) {
        console.error('❌ Menu not found');
        return;
    }

    const allButtons = nav.querySelectorAll('button');
    const pageButtons = [];

    allButtons.forEach(btn => {
        if (btn.classList.contains('admin-toggle')) return;
        if (btn.classList.contains('login-btn')) return;
        if (btn.title === 'Cart') return;

        const onclick = btn.getAttribute('onclick');
        if (onclick && onclick.includes('showPage')) {
            if (isAuto) {
                const match = onclick.match(/showPage\(['"]([^'"]+)['"]/);
                if (!match || !CUSTOMER_TILES.includes(match[1])) return;
            }
            pageButtons.push(btn);
        }
    });

    if (!isAuto) {
        const cartBtn = nav.querySelector('[title="Cart"]');
        if (cartBtn && !pageButtons.includes(cartBtn)) {
            pageButtons.push(cartBtn);
        }
    }

    if (pageButtons.length === 0) return;

    let activeIndex = 0;
    pageButtons.forEach((btn, idx) => {
        if (btn.classList.contains('active')) activeIndex = idx;
    });

    if (direction === 'next') {
        activeIndex = (activeIndex + 1) % pageButtons.length;
    } else if (direction === 'prev') {
        activeIndex = (activeIndex - 1 + pageButtons.length) % pageButtons.length;
    }

    const target = pageButtons[activeIndex];
    if (!target) return;

    if (isAuto) {
        pageButtons.forEach(b => b.classList.remove('active'));
        target.classList.add('active');

        const onclick = target.getAttribute('onclick');
        const match = onclick && onclick.match(/showPage\(['"]([^'"]+)['"]/);
        if (match) {
            showPage(match[1], target);
        }
    } else {
        target.click();
    }
}

document.addEventListener('keydown', function(e) {
    if (e.key === 'ArrowLeft' && !e.ctrlKey && !e.metaKey && !e.altKey) {
        const ae = document.activeElement;
        if (ae && (ae.tagName === 'INPUT' || ae.tagName === 'TEXTAREA' || ae.tagName === 'SELECT')) return;
        e.preventDefault();
        userInteractedWithMenu();
        userInteractedWithMenuRotation();
        navigateMenu('prev');
    } else if (e.key === 'ArrowRight' && !e.ctrlKey && !e.metaKey && !e.altKey) {
        const ae = document.activeElement;
        if (ae && (ae.tagName === 'INPUT' || ae.tagName === 'TEXTAREA' || ae.tagName === 'SELECT')) return;
        e.preventDefault();
        userInteractedWithMenu();
        userInteractedWithMenuRotation();
        navigateMenu('next');
    }
});

(function initNavStyles() {
    const styleId = 'nav-arrow-styles';
    if (document.getElementById(styleId)) return;

    const style = document.createElement('style');
    style.id = styleId;
    style.textContent = `
        #menu {
            display: flex;
            justify-content: center;
            align-items: center;
            gap: 6px;
            flex-wrap: wrap;
        }
        #menu button.login-btn {
            margin-left: 0 !important;
        }
    `;
    document.head.appendChild(style);
})();

(function initStopListeners() {
    document.addEventListener('click', function(e) {
        const btn = e.target.closest('nav button');
        if (btn) {
            userInteractedWithMenu();
            userInteractedWithMenuRotation();
        }
        if (e.target.closest('#slides-container')) {
            userInteractedWithMenu();
            userInteractedWithMenuRotation();
        }
    }, true);
})();

window.navigateMenu = navigateMenu;
window.updateMenu = updateMenu;
window.showPage = showPage;
window.getUser = getUser;
window.startMenuRotation = startMenuRotation;
window.stopMenuRotation  = stopMenuRotation;

function checkSquareReturnOnStart() {
    console.log('🔵 [APP START] Checking for Square return...');

    const urlParams = new URLSearchParams(window.location.search);
    const status = urlParams.get('status');
    const orderId = urlParams.get('order_id');
    const paymentId = urlParams.get('payment_id');

    console.log(`🔵 [APP START] status: ${status}, orderId: ${orderId}`);

    if (status === 'completed' && orderId) {
        console.log('✅ [APP START] Found completed order:', orderId);
        window.pendingOrderId = orderId;
        window.pendingPaymentId = paymentId;
        setTimeout(function() {
            showPage('confirmation');
        }, 100);
    }
}

window.checkSquareReturnOnStart = checkSquareReturnOnStart;

document.addEventListener('DOMContentLoaded', function() {
    const homeBtn = document.querySelector('nav button:first-child');
    if (homeBtn) homeBtn.classList.add('active');

    updateMenu();
    checkSquareReturnOnStart();

    if (!window.pendingOrderId) {
        showPage('home');
    }

    startMenuRotation();
});

// ================================================================
// PHOTO ALBUM — home flip card back (left tile)
// Scoped IIFE. Runs whenever the 'home' customer tile becomes active.
// ================================================================
(function initHomePhotoAlbum() {
    const IMAGE_PATH   = '/images/';
    const IMAGE_PREFIX = 'front_page_image';
    const IMAGE_EXT    = '.png';
    const MAX_IMAGES   = 30;

    let imageUrls = [];
    let currentIndex = 0;
    let albumInitialized = false;

    function imageExists(url) {
        return new Promise(function(resolve) {
            const img = new Image();
            img.onload  = function() { resolve(true); };
            img.onerror = function() { resolve(false); };
            img.src = url;
        });
    }

    async function discoverImages() {
        const found = [];
        for (let i = 1; i <= MAX_IMAGES; i++) {
            const url = IMAGE_PATH + IMAGE_PREFIX + i + IMAGE_EXT;
            const ok = await imageExists(url);
            if (ok) found.push(url);
            else break;
        }
        return found;
    }

    function updateStackClasses() {
        const stack = document.getElementById('albumStack');
        const indicator = document.getElementById('albumIndicator');
        if (!stack) return;

        const items = stack.querySelectorAll('.album-stack-item');
        const total = items.length;
        if (total === 0) return;

        items.forEach(function(item) {
            item.classList.remove('active', 'prev', 'next', 'far');
        });

        items[currentIndex].classList.add('active');
        if (indicator) indicator.textContent = (currentIndex + 1) + ' / ' + total;

        if (total === 1) return;

        const prevIndex = (currentIndex - 1 + total) % total;
        const nextIndex = (currentIndex + 1) % total;
        items[prevIndex].classList.add('prev');
        items[nextIndex].classList.add('next');

        if (total >= 3) {
            const farIndex = (currentIndex + 2) % total;
            if (farIndex !== currentIndex && farIndex !== prevIndex && farIndex !== nextIndex) {
                items[farIndex].classList.add('far');
            }
        }
    }

    function renderAlbum() {
        const stack = document.getElementById('albumStack');
        const controls = document.getElementById('albumControls');
        const prevBtn = document.getElementById('prevAlbumBtn');
        const nextBtn = document.getElementById('nextAlbumBtn');
        const indicator = document.getElementById('albumIndicator');
        if (!stack) return;

        stack.innerHTML = '';

        if (imageUrls.length === 0) {
            stack.innerHTML = '<div class="album-empty"><i class="fas fa-image"></i> No photos yet</div>';
            if (controls) controls.style.display = 'none';
            return;
        }

        imageUrls.forEach(function(src, idx) {
            const img = document.createElement('img');
            img.src = src;
            img.alt = 'PigStyle photo ' + (idx + 1);
            img.className = 'album-stack-item';
            img.dataset.index = idx;
            stack.appendChild(img);
        });

        if (controls) controls.style.display = 'flex';

        if (imageUrls.length <= 1) {
            if (prevBtn) prevBtn.disabled = true;
            if (nextBtn) nextBtn.disabled = true;
        } else {
            if (prevBtn) prevBtn.disabled = false;
            if (nextBtn) nextBtn.disabled = false;
        }

        if (prevBtn && !prevBtn.dataset.wired) {
            prevBtn.dataset.wired = '1';
            prevBtn.addEventListener('click', function(e) {
                e.stopPropagation();
                if (imageUrls.length <= 1) return;
                currentIndex = (currentIndex - 1 + imageUrls.length) % imageUrls.length;
                updateStackClasses();
            });
        }
        if (nextBtn && !nextBtn.dataset.wired) {
            nextBtn.dataset.wired = '1';
            nextBtn.addEventListener('click', function(e) {
                e.stopPropagation();
                if (imageUrls.length <= 1) return;
                currentIndex = (currentIndex + 1) % imageUrls.length;
                updateStackClasses();
            });
        }
        if (indicator && !indicator.dataset.wired) {
            indicator.dataset.wired = '1';
            indicator.addEventListener('click', function(e) {
                e.stopPropagation();
            });
        }

        updateStackClasses();
    }

    async function setupAlbum() {
        const stack = document.getElementById('albumStack');
        if (!stack) return;
        if (albumInitialized) return;
        albumInitialized = true;

        imageUrls = await discoverImages();
        currentIndex = 0;
        renderAlbum();
    }

    document.addEventListener('pageChange', function(e) {
        if (e && e.detail && e.detail.page === 'home') {
            setupAlbum();
        }
    });

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function() {
            setTimeout(setupAlbum, 300);
        });
    } else {
        setTimeout(setupAlbum, 300);
    }
})();