// Add Records page
(function() {
    'use strict';

    const API_BASE = window.location.hostname === 'localhost' 
        ? 'http://localhost:5000' 
        : 'https://www.pigstylemusic.com';

    console.log('📀 Add Records API_BASE:', API_BASE);

    let purchases = [];
    let conditions = [];
    let formats = [];
    let consignors = [];
    let searchResults = [];
    let recentRecords = [];
    let lastSearchTerm = '';

    const RECENT_LIMIT = 20;

    // ==================== PRICE SCALING ====================
    const PRICE_PCT_BY_QUALITY_INDEX = [100, 89, 77, 66, 54, 43, 31, 20];

    // Minimum profit margin the frontend enforces on proposed prices.
    // 0.30 = sell price must be at least cost / (1 - 0.30).
    const MIN_PROFIT_MARGIN = 0.30;

    // Records awaiting a price lookup (conditions not yet complete).
    const pendingPriceLookup = new Set();
    // Records currently being priced (AENT lookup in flight) — drives the spinner.
    const pricingInProgress = new Set();

    // Per-record last pricing details, so the UI can show the floor-applied
    // badge and the un-floored price without persisting anything.
    // Map<recordId, { floorApplied, scaledRetail, costFloor, finalPrice, lookup }>
    const lastPricingInfo = new Map();

    function qualityIndexForCondition(cond) {
        if (!cond) return null;
        if (cond.quality_index !== undefined && cond.quality_index !== null) {
            const qi = Number(cond.quality_index);
            if (!Number.isNaN(qi) && qi >= 0 && qi < PRICE_PCT_BY_QUALITY_INDEX.length) {
                return qi;
            }
        }
        const abbr = String(cond.abbreviation || '').trim().toUpperCase();
        const abbrMap = { 'M': 0, 'NM': 1, 'VG+': 2, 'VG': 3, 'G+': 4, 'G': 5, 'F': 6, 'P': 7 };
        if (abbrMap[abbr] !== undefined) return abbrMap[abbr];
        return null;
    }

    function effectiveQualityIndex(sleeveId, discId) {
        if (!sleeveId || !discId) return null;
        const sleeve = conditions.find(c => String(c.id) === String(sleeveId));
        const disc = conditions.find(c => String(c.id) === String(discId));
        const qs = qualityIndexForCondition(sleeve);
        const qd = qualityIndexForCondition(disc);
        if (qs === null || qd === null) return null;
        return Math.max(qs, qd);  // worse of the two
    }

    // ==================== PRICE ROUNDING ====================
    // Round to the nearest ".99" psychological price.
    //   14.37 -> 13.99   (nearest .99 is 13.99; distance .38 vs .62)
    //   14.60 -> 14.99   (nearest .99 is 14.99; distance .61 vs .39)
    //   14.50 -> 14.99   (tie -> round up)
    function roundTo99(value) {
        const v = Number(value);
        if (Number.isNaN(v) || v <= 0) return v;
        const dollars = Math.floor(v);
        const lower = dollars + 0.99;
        const upper = dollars + 1.99;
        const dLower = Math.abs(v - lower);
        const dUpper = Math.abs(v - upper);
        if (dLower < dUpper) return Math.round(lower * 100) / 100;
        // tie or upper is nearer -> round up
        return Math.round(upper * 100) / 100;
    }

    // Round to nearest .99, but never below `floor` (cost floor).
    // If the rounded value would drop below the floor, bump to the next
    // .99 at or above the floor.
    function roundTo99AboveFloor(value, floor) {
        let rounded = roundTo99(value);
        if (floor !== null && floor !== undefined && rounded < floor) {
            // next .99 >= floor
            const dollars = Math.floor(floor);
            let candidate = dollars + 0.99;
            if (candidate < floor) candidate = dollars + 1.99;
            rounded = Math.round(candidate * 100) / 100;
        }
        return rounded;
    }

    // Minimum sell price that guarantees MIN_PROFIT_MARGIN over cost.
    // Not rounded — this is the raw floor used for comparisons.
    function minSellPriceFromCost(cost) {
        if (cost === null || cost === undefined) return null;
        const c = Number(cost);
        if (Number.isNaN(c) || c <= 0) return null;
        return Math.ceil((c / (1 - MIN_PROFIT_MARGIN)) * 100) / 100;
    }

    // Compute the proposed price from AENT's two prices + the quality index.
    // Returns an object so the caller can see whether the floor applied and
    // what the un-floored price would have been.
    //
    //   newPrice  = AENT retail (advised price)
    //   costPrice = AENT wholesale (your cost)
    //   qi        = effective quality index (0 = M, 7 = P)
    //
    // Algorithm:
    //   1. scaledRetail = retail × quality%
    //   2. costFloor    = cost / (1 - 0.30), ceiled to cents
    //   3. raw          = max(scaledRetail, costFloor)
    //   4. finalPrice   = roundTo99AboveFloor(raw, costFloor)
    //   5. floorApplied = costFloor > scaledRetail (or scaledRetail is null)
    function computeProposedPrice(newPrice, costPrice, qi) {
        if (qi === null) {
            return { finalPrice: null, scaledRetail: null, costFloor: null, floorApplied: false };
        }
        const pct = PRICE_PCT_BY_QUALITY_INDEX[qi];
        if (pct === undefined) {
            return { finalPrice: null, scaledRetail: null, costFloor: null, floorApplied: false };
        }

        const scaledRetail = (newPrice !== null && newPrice !== undefined)
            ? Math.round((Number(newPrice) * pct) / 100 * 100) / 100
            : null;

        const costFloor = minSellPriceFromCost(costPrice);

        let raw;
        if (scaledRetail === null && costFloor === null) {
            return { finalPrice: null, scaledRetail: null, costFloor: null, floorApplied: false };
        } else if (scaledRetail === null) {
            raw = costFloor;
        } else if (costFloor === null) {
            raw = scaledRetail;
        } else {
            raw = Math.max(scaledRetail, costFloor);
        }

        const finalPrice = roundTo99AboveFloor(raw, costFloor);
        const floorApplied = (costFloor !== null) && (scaledRetail === null || costFloor > scaledRetail);

        return { finalPrice, scaledRetail, costFloor, floorApplied };
    }

    // ==================== AENT LOOKUP ====================

    async function fetchAentRetailPrice(catno, upc) {
        const attempts = [];
        if (upc) attempts.push({ label: `upc=${upc}`, url: `${API_BASE}/api/aent/price?upc=${encodeURIComponent(upc)}` });
        if (catno) {
            attempts.push({ label: `catno=${catno}`, url: `${API_BASE}/api/aent/price?catno=${encodeURIComponent(catno)}` });
            if (!/\.\d+$/.test(catno)) {
                attempts.push({ label: `catno=${catno}.1`, url: `${API_BASE}/api/aent/price?catno=${encodeURIComponent(catno + '.1')}` });
            }
        }

        if (attempts.length === 0) {
            console.log('🔍 AENT: no catno or upc — skipping');
            return { price: null, cost: null, reason: 'no identifiers', error: null, cacheNotLoaded: false };
        }

        let lastError = null;
        let cacheNotLoaded = false;

        for (const a of attempts) {
            try {
                console.log(`🔍 AENT lookup: GET ${a.url}`);
                const resp = await fetch(a.url, {
                    credentials: 'include',
                    headers: { 'Content-Type': 'application/json' }
                });
                if (resp.status === 409) {
                    cacheNotLoaded = true;
                    try {
                        const body = await resp.json();
                        lastError = body.error || 'AENT catalog cache not loaded';
                    } catch (e) {
                        lastError = 'AENT catalog cache not loaded';
                    }
                    console.error(`   ↳ ${lastError}`);
                    break;
                }
                if (!resp.ok) {
                    let body = '';
                    try { body = JSON.stringify(await resp.json()); } catch (e) { body = await resp.text(); }
                    lastError = `HTTP ${resp.status} ${body}`;
                    console.error(`   ↳ AENT server error: ${lastError}`);
                    continue;
                }
                const data = await resp.json();
                console.log('   ↳ response:', data);
                if (data.status === 'success' && data.results && data.results.length > 0) {
                    const r = data.results[0];
                    const retail = (r.retail !== null && r.retail !== undefined) ? Number(r.retail) : null;
                    const wholesale = (r.wholesale !== null && r.wholesale !== undefined) ? Number(r.wholesale) : null;
                    if (retail !== null || wholesale !== null) {
                        console.log(`   ✅ AENT for ${a.label}: retail $${retail}, wholesale $${wholesale}`);
                        return { price: retail, cost: wholesale, reason: null, error: null, cacheNotLoaded: false };
                    }
                }
            } catch (err) {
                lastError = err.message || String(err);
                console.error(`   ↳ AENT lookup network error: ${lastError}`);
            }
        }

        if (cacheNotLoaded) {
            return { price: null, cost: null, reason: 'cache not loaded', error: lastError, cacheNotLoaded: true };
        }
        if (lastError) {
            return { price: null, cost: null, reason: 'lookup failed', error: lastError, cacheNotLoaded: false };
        }
        console.log(`❌ AENT: no match for ${catno || '?'} / ${upc || '?'}`);
        return { price: null, cost: null, reason: 'no match', error: null, cacheNotLoaded: false };
    }

    async function tryProposePriceForRecord(recordId) {
        const rec = recentRecords.find(r => r.id === recordId);
        if (!rec) {
            console.log(`💰 proposePrice: record ${recordId} not found in recentRecords`);
            return false;
        }

        if (pricingInProgress.has(recordId)) {
            console.log(`💰 proposePrice: #${recordId} already pricing — skip`);
            return false;
        }

        console.log(`💰 proposePrice(#${recordId}):`, {
            catalog_number: rec.catalog_number,
            barcode: rec.barcode,
            condition_sleeve_id: rec.condition_sleeve_id,
            condition_disc_id: rec.condition_disc_id,
        });

        const qi = effectiveQualityIndex(rec.condition_sleeve_id, rec.condition_disc_id);
        if (qi === null) {
            console.log(`   ↳ conditions incomplete → stay pending`);
            pendingPriceLookup.add(recordId);
            renderRecent();
            return false;
        }
        console.log(`   ↳ effective quality_index = ${qi} → ${PRICE_PCT_BY_QUALITY_INDEX[qi]}% of retail`);

        // Show the spinner + status while the lookup runs
        pricingInProgress.add(recordId);
        renderRecent();
        showStatus(`⏳ Pricing #${recordId} from AENT…`, 'info', 120000);

        let lookup;
        try {
            lookup = await fetchAentRetailPrice(rec.catalog_number, rec.barcode);
        } catch (err) {
            pricingInProgress.delete(recordId);
            pendingPriceLookup.add(recordId);
            renderRecent();
            showStatus(`❌ AENT lookup error for #${recordId}: ${err.message || err}`, 'error', 10000);
            return false;
        }

        if (lookup.cacheNotLoaded) {
            pricingInProgress.delete(recordId);
            pendingPriceLookup.add(recordId);
            renderRecent();
            showStatus(`⚠️ AENT catalog not loaded — click "Refresh AENT Catalog" then try again`, 'warning', 10000);
            return false;
        }

        if (lookup.error) {
            pricingInProgress.delete(recordId);
            pendingPriceLookup.add(recordId);
            renderRecent();
            showStatus(`❌ AENT lookup failed for #${recordId}: ${lookup.error}`, 'error', 10000);
            return false;
        }

        if (lookup.price === null && lookup.cost === null) {
            pricingInProgress.delete(recordId);
            pendingPriceLookup.delete(recordId);
            renderRecent();
            showStatus(
                `No AENT match for "${rec.barcode || rec.catalog_number || '—'}" — price left blank`,
                'warning', 8000
            );
            return false;
        }

        const computed = computeProposedPrice(lookup.price, lookup.cost, qi);
        const proposed = computed.finalPrice;
        if (proposed === null) {
            pricingInProgress.delete(recordId);
            pendingPriceLookup.add(recordId);
            renderRecent();
            showStatus(`⚠️ Could not compute a proposed price for #${recordId}`, 'warning', 8000);
            return false;
        }

        // Remember the details so the UI can show the floor-applied badge
        // and the un-floored price for this record.
        lastPricingInfo.set(recordId, {
            floorApplied: computed.floorApplied,
            scaledRetail: computed.scaledRetail,
            costFloor: computed.costFloor,
            finalPrice: proposed,
            retail: lookup.price,
            cost: lookup.cost,
            qualityPct: PRICE_PCT_BY_QUALITY_INDEX[qi],
        });

        console.log(
            `   ↳ scaledRetail=${computed.scaledRetail}, costFloor=${computed.costFloor}, ` +
            `floorApplied=${computed.floorApplied}, final=${proposed}`
        );

        try {
            const resp = await fetch(`${API_BASE}/records/${recordId}`, {
                method: 'PUT',
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ store_price: proposed })
            });
            const result = await resp.json();
            if (result.status === 'success') {
                rec.store_price = proposed;
                pendingPriceLookup.delete(recordId);
                pricingInProgress.delete(recordId);
                renderRecent();

                // Build a status message that shows the final price AND
                // what it would have been without the floor.
                let msg = `💰 Proposed #${recordId}: $${proposed.toFixed(2)}`;
                if (computed.floorApplied) {
                    const unfloored = computed.scaledRetail !== null
                        ? `$${computed.scaledRetail.toFixed(2)}`
                        : 'n/a';
                    msg += ` — FLOOR APPLIED (retail-scaled would be ${unfloored}; ` +
                           `cost $${lookup.cost.toFixed(2)} → 30% floor $${computed.costFloor.toFixed(2)}, ` +
                           `rounded to .99)`;
                } else {
                    const bits = [];
                    if (lookup.price !== null) {
                        bits.push(`retail $${lookup.price.toFixed(2)} × ${computed.qualityPct}% = $${computed.scaledRetail.toFixed(2)}`);
                    }
                    if (lookup.cost !== null) {
                        bits.push(`cost $${lookup.cost.toFixed(2)} → floor $${computed.costFloor.toFixed(2)} (not applied)`);
                    }
                    if (bits.length) msg += ` (${bits.join('; ')}, rounded to .99)`;
                }
                showStatus(msg, 'success', 8000);
                return true;
            } else {
                pricingInProgress.delete(recordId);
                pendingPriceLookup.add(recordId);
                renderRecent();
                showStatus(`❌ Could not save price for #${recordId}: ${result.error || 'unknown'}`, 'error', 10000);
                return false;
            }
        } catch (err) {
            console.error('Error saving proposed price:', err);
            pricingInProgress.delete(recordId);
            pendingPriceLookup.add(recordId);
            renderRecent();
            showStatus(`❌ Could not save price for #${recordId}: ${err.message}`, 'error', 10000);
            return false;
        }
    }

    async function maybeProposePrice(recordId) {
        const idNum = parseInt(recordId, 10);
        const proposeCheckbox = document.getElementById('add-propose-price');
        const proposeOn = proposeCheckbox ? !!proposeCheckbox.checked : false;
        const rec = recentRecords.find(r => r.id === idNum);
        if (!rec) return;
        if (!rec.condition_sleeve_id || !rec.condition_disc_id) return;
        if (!pendingPriceLookup.has(idNum) && !proposeOn) return;
        await tryProposePriceForRecord(idNum);
    }

    // ==================== AENT CATALOG REFRESH ====================

    async function loadAentCatalogStatus() {
        const el = document.getElementById('add-catalog-status');
        if (!el) return;
        try {
            const resp = await fetch(`${API_BASE}/api/aent/status`, {
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' }
            });
            const data = await resp.json();
            if (data.status === 'success' && data.catalog_cached) {
                el.textContent = `catalog ${Math.round(data.size_bytes / (1024*1024))} MB, updated ${data.modified_at}`;
                el.style.color = '#28a745';
            } else {
                el.textContent = 'catalog not loaded';
                el.style.color = '#dc3545';
            }
        } catch (err) {
            el.textContent = '';
        }
    }

    window.addRefreshAentCatalog = async function() {
        const btn = document.getElementById('add-refresh-catalog-btn');
        const el = document.getElementById('add-catalog-status');
        if (btn) { btn.disabled = true; btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Downloading…'; }
        showStatus('⏳ Downloading AENT catalog (~1-3 min)…', 'info', 300000);

        try {
            const resp = await fetch(`${API_BASE}/api/aent/refresh-catalog`, {
                method: 'POST',
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' }
            });
            const data = await resp.json();
            if (data.status === 'success') {
                showStatus(`✅ AENT catalog refreshed (${Math.round(data.size_bytes / (1024*1024))} MB) at ${data.refreshed_at}`, 'success', 8000);
                await loadAentCatalogStatus();
            } else {
                showStatus(`❌ Catalog refresh failed: ${data.error || 'unknown'}`, 'error', 10000);
                if (el) { el.textContent = 'refresh failed'; el.style.color = '#dc3545'; }
            }
        } catch (err) {
            console.error('Catalog refresh error:', err);
            showStatus(`❌ Catalog refresh error: ${err.message}`, 'error', 10000);
        } finally {
            if (btn) { btn.disabled = false; btn.innerHTML = '<i class="fas fa-cloud-download-alt"></i> Refresh AENT Catalog'; }
        }
    };

    // ==================== LOADERS ====================

    async function loadPurchases() {
        try {
            const response = await fetch(`${API_BASE}/api/inventory-purchases`, {
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' }
            });
            if (!response.ok) {
                if (response.status === 401) {
                    document.getElementById('add-purchase-info').textContent = '⚠️ Please log in as admin';
                    return;
                }
                if (response.status === 403) {
                    document.getElementById('add-purchase-info').textContent = '⚠️ Admin access required';
                    return;
                }
                throw new Error(`HTTP ${response.status}`);
            }
            const data = await response.json();
            if (data.status === 'success') {
                purchases = data.purchases || [];
                const select = document.getElementById('add-purchase-select');
                const currentValue = select.value;
                select.innerHTML = '<option value="">-- Select a purchase --</option>';
                purchases.forEach(p => {
                    const opt = document.createElement('option');
                    opt.value = p.id;
                    const count = p.record_count !== undefined ? ` (${p.record_count} records)` : '';
                    opt.textContent = `#${p.id} - ${p.seller_name || 'Unknown'}${count}`;
                    select.appendChild(opt);
                });
                if (currentValue && purchases.some(p => p.id == currentValue)) {
                    select.value = currentValue;
                }
                document.getElementById('add-purchase-info').textContent = `${purchases.length} purchases loaded`;
            }
        } catch (err) {
            console.error('Failed to load purchases:', err);
            document.getElementById('add-purchase-info').textContent = 'Error loading purchases';
        }
    }

    async function loadConditions() {
        try {
            const response = await fetch(`${API_BASE}/api/conditions`, {
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' }
            });
            const data = await response.json();
            if (data.status === 'success') {
                conditions = data.conditions || [];
                console.log(`📀 Loaded ${conditions.length} conditions:`,
                    conditions.map(c => `${c.abbreviation}(qi=${c.quality_index})`).join(', '));
            }
        } catch (err) {
            console.error('Failed to load conditions:', err);
        }
    }

    async function loadFormats() {
        try {
            const response = await fetch(`${API_BASE}/api/formats`, {
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' }
            });
            const data = await response.json();
            if (data.status === 'success') {
                formats = data.formats || [];
                const select = document.getElementById('add-search-format');
                if (!select) return;
                select.innerHTML = '<option value="">All Formats</option>' + formats.map(f =>
                    `<option value="${f.name.toLowerCase()}">${f.name}</option>`
                ).join('');
                const vinylOpt = Array.from(select.options).find(o => o.value === 'vinyl');
                if (vinylOpt) select.value = 'vinyl';
            }
        } catch (err) {
            console.error('Failed to load formats:', err);
        }
    }

    async function loadConsignors() {
        try {
            const response = await fetch(`${API_BASE}/users`, {
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' }
            });
            const data = await response.json();
            if (data.status === 'success') {
                consignors = (data.users || []).filter(u => u.role === 'consignor');
            }
        } catch (err) {
            console.error('Failed to load consignors:', err);
        }
    }

    async function loadRecentRecords() {
        try {
            const url = `${API_BASE}/records?status_ids=1,2&order_by=id&order_dir=DESC&limit=${RECENT_LIMIT}`;
            const response = await fetch(url, {
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' }
            });
            const data = await response.json();
            if (data.status === 'success') {
                recentRecords = data.records || [];
                console.log(`📀 Loaded ${recentRecords.length} recent records (newest id: ${recentRecords[0]?.id ?? 'none'})`);
                renderRecent();
            } else {
                console.error('Failed to load recent records:', data.error);
            }
        } catch (err) {
            console.error('Failed to load recent records:', err);
        }
    }

    // ==================== RECENT TABLE RENDER ====================

    function conditionOptions(selectedId) {
        return conditions.map(c =>
            `<option value="${c.id}" ${String(c.id) === String(selectedId) ? 'selected' : ''}>${c.display_name || c.condition_name}</option>`
        ).join('');
    }

    function consignorOptions(selectedId) {
        const noneSel = (!selectedId || selectedId === null) ? 'selected' : '';
        return `<option value="none" ${noneSel}>None (store)</option>` +
            consignors.map(c =>
                `<option value="${c.id}" ${String(c.id) === String(selectedId) ? 'selected' : ''}>${c.username}</option>`
            ).join('');
    }

    function renderRecent() {
        const container = document.getElementById('add-recent');
        if (!container) return;

        if (!recentRecords.length) {
            container.innerHTML = '<div style="text-align: center; padding: 10px; color: #999;">No records added yet</div>';
            return;
        }

        const rows = recentRecords.map(rec => {
            const price = (rec.store_price !== null && rec.store_price !== undefined)
                ? Number(rec.store_price).toFixed(2)
                : '';
            const pending = pendingPriceLookup.has(rec.id);
            const pricing = pricingInProgress.has(rec.id);

            const pendingBadge = pending
                ? `<span style="color:#856404;background:#fff3cd;font-size:10px;padding:1px 5px;border-radius:4px;margin-left:4px;" title="Waiting for sleeve + disc conditions">⌛</span>`
                : '';

            // ✅ notes indicator dot
            const hasNotes = rec.notes && rec.notes.trim() !== '';
            const notesDot = hasNotes
                ? '<span title="Has notes" style="display:inline-block;width:6px;height:6px;background:#007bff;border-radius:50%;margin-left:4px;"></span>'
                : '';

            // Floor-applied badge + tooltip (transient: only for records
            // priced in this session, until the next reload).
            const info = lastPricingInfo.get(rec.id);
            let floorBadge = '';
            if (info && info.floorApplied) {
                const unfloored = info.scaledRetail !== null ? `$${info.scaledRetail.toFixed(2)}` : 'n/a';
                const floor = info.costFloor !== null ? `$${info.costFloor.toFixed(2)}` : 'n/a';
                const tip = `Minimum profit rule applied. ` +
                            `Without the floor the price would be ${unfloored} ` +
                            `(retail $${info.retail ?? '?'} × ${info.qualityPct}%). ` +
                            `Cost $${info.cost ?? '?'} → 30% floor ${floor}.`;
                floorBadge = `<span title="${tip}" style="display:inline-block;margin-left:4px;color:#856404;background:#fff3cd;font-size:9px;padding:1px 4px;border-radius:3px;cursor:help;">MIN</span>`;
            }

            // Price cell: spinner while pricing, otherwise the input
            let priceCell;
            if (pricing) {
                priceCell = `
                    <span style="display:inline-flex;align-items:center;gap:4px;color:#6f42c1;font-size:11px;">
                        <i class="fas fa-spinner fa-spin"></i> pricing…
                    </span>`;
            } else {
                priceCell = `
                    <input type="number" step="0.01" class="recent-price" data-id="${rec.id}"
                        value="${price}"
                        placeholder="no price"
                        style="width: 80px; padding: 3px 6px; border: 1px solid #ddd; border-radius: 4px; font-size: 11px;">${floorBadge}`;
            }

            const rowBg = pricing ? 'background:#fff8e1;' : '';

            return `
                <tr data-record-id="${rec.id}" style="border-bottom: 1px solid #f5f5f5; ${rowBg}">
                    <td style="padding: 4px 6px; color: #999; font-size: 11px;">#${rec.id}${pendingBadge}</td>
                    <td style="padding: 4px 6px; max-width: 220px;">
                        <div style="font-weight: 600; color: #333; font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">
                            ${rec.artist || 'Unknown'}${notesDot}
                        </div>
                        <div style="color: #666; font-size: 11px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">
                            ${rec.title || ''}
                        </div>
                    </td>
                    <td style="padding: 4px 6px;">
                        <select class="recent-sleeve" data-id="${rec.id}"
                            style="padding: 3px 6px; border: 1px solid #ddd; border-radius: 4px; font-size: 11px; min-width: 130px;">
                            <option value="">—</option>
                            ${conditionOptions(rec.condition_sleeve_id)}
                        </select>
                    </td>
                    <td style="padding: 4px 6px;">
                        <select class="recent-disc" data-id="${rec.id}"
                            style="padding: 3px 6px; border: 1px solid #ddd; border-radius: 4px; font-size: 11px; min-width: 130px;">
                            <option value="">—</option>
                            ${conditionOptions(rec.condition_disc_id)}
                        </select>
                    </td>
                    <td style="padding: 4px 6px;">${priceCell}</td>
                    <td style="padding: 4px 6px;">
                        <select class="recent-consignor" data-id="${rec.id}"
                            style="padding: 3px 6px; border: 1px solid #ddd; border-radius: 4px; font-size: 11px; min-width: 130px;">
                            ${consignorOptions(rec.consignor_id)}
                        </select>
                    </td>
                    <td style="padding: 4px 6px; text-align: center; white-space: nowrap;">
                        <button class="recent-notes" data-id="${rec.id}" title="Edit notes"
                            style="padding: 3px 8px; background: #007bff; color: white; border: none; border-radius: 4px; cursor: pointer; font-size: 11px;">
                            <i class="fas fa-pencil-alt"></i>
                        </button>
                        <button class="recent-delete" data-id="${rec.id}" title="Delete record"
                            style="padding: 3px 8px; background: #dc3545; color: white; border: none; border-radius: 4px; cursor: pointer; font-size: 11px;">
                            <i class="fas fa-trash"></i>
                        </button>
                    </td>
                </tr>
                <tr class="recent-notes-row" data-record-id="${rec.id}" style="display: none; background: #f8f9fa;">
                    <td colspan="7" style="padding: 8px 10px;">
                        <div style="display: flex; gap: 8px; align-items: flex-start;">
                            <textarea class="recent-notes-input" data-id="${rec.id}"
                                placeholder="Enter notes for this record…"
                                rows="2"
                                style="flex: 1; padding: 6px 8px; border: 1px solid #ddd; border-radius: 6px; font-size: 12px; resize: vertical; font-family: inherit;">${rec.notes || ''}</textarea>
                            <div style="display: flex; flex-direction: column; gap: 4px;">
                                <button class="recent-notes-save" data-id="${rec.id}"
                                    style="padding: 5px 12px; background: #28a745; color: white; border: none; border-radius: 6px; cursor: pointer; font-size: 12px;">
                                    Save
                                </button>
                                <button class="recent-notes-cancel" data-id="${rec.id}"
                                    style="padding: 5px 12px; background: #6c757d; color: white; border: none; border-radius: 6px; cursor: pointer; font-size: 12px;">
                                    Cancel
                                </button>
                            </div>
                        </div>
                    </td>
                </tr>
            `;
        }).join('');

        container.innerHTML = `
            <table style="width: 100%; border-collapse: collapse;">
                <thead>
                    <tr style="border-bottom: 1px solid #ddd; background: #f8f9fa;">
                        <th style="text-align: left; padding: 4px 6px; font-size: 10px; color: #888; font-weight: 600;">ID</th>
                        <th style="text-align: left; padding: 4px 6px; font-size: 10px; color: #888; font-weight: 600;">Artist / Title</th>
                        <th style="text-align: left; padding: 4px 6px; font-size: 10px; color: #888; font-weight: 600;">Sleeve</th>
                        <th style="text-align: left; padding: 4px 6px; font-size: 10px; color: #888; font-weight: 600;">Disc</th>
                        <th style="text-align: left; padding: 4px 6px; font-size: 10px; color: #888; font-weight: 600;">Price</th>
                        <th style="text-align: left; padding: 4px 6px; font-size: 10px; color: #888; font-weight: 600;">Consignor</th>
                        <th style="text-align: center; padding: 4px 6px; font-size: 10px; color: #888; font-weight: 600;">Actions</th>
                    </tr>
                </thead>
                <tbody>${rows}</tbody>
            </table>
        `;

        bindRecentEvents();
    }

    function bindRecentEvents() {
        const container = document.getElementById('add-recent');

        container.querySelectorAll('.recent-sleeve').forEach(el => {
            el.addEventListener('change', async () => {
                await updateRecentField(el.dataset.id, 'condition_sleeve_id', el.value || null);
                maybeProposePrice(el.dataset.id);
            });
        });
        container.querySelectorAll('.recent-disc').forEach(el => {
            el.addEventListener('change', async () => {
                await updateRecentField(el.dataset.id, 'condition_disc_id', el.value || null);
                maybeProposePrice(el.dataset.id);
            });
        });
        container.querySelectorAll('.recent-consignor').forEach(el => {
            el.addEventListener('change', () => {
                const v = el.value;
                updateRecentField(el.dataset.id, 'consignor_id', (v === 'none' || v === '') ? null : v);
            });
        });
        container.querySelectorAll('.recent-price').forEach(el => {
            el.addEventListener('change', () => {
                const v = el.value;
                updateRecentField(el.dataset.id, 'store_price', v === '' ? null : parseFloat(v));
            });
        });
        container.querySelectorAll('.recent-delete').forEach(el => {
            el.addEventListener('click', () => deleteRecentRecord(el.dataset.id));
        });

        // ===== Notes editor events =====
        container.querySelectorAll('.recent-notes').forEach(el => {
            el.addEventListener('click', () => toggleNotesRow(el.dataset.id));
        });
        container.querySelectorAll('.recent-notes-save').forEach(el => {
            el.addEventListener('click', () => saveNotes(el.dataset.id));
        });
        container.querySelectorAll('.recent-notes-cancel').forEach(el => {
            el.addEventListener('click', () => toggleNotesRow(el.dataset.id, false));
        });
    }

    // ==================== NOTES EDITOR ====================

    function toggleNotesRow(recordId, forceState) {
        const container = document.getElementById('add-recent');
        const row = container.querySelector(`.recent-notes-row[data-record-id="${recordId}"]`);
        if (!row) return;

        const currentlyVisible = row.style.display !== 'none';
        const show = (forceState === undefined) ? !currentlyVisible : forceState;
        row.style.display = show ? '' : 'none';

        if (show) {
            const textarea = row.querySelector('.recent-notes-input');
            if (textarea) {
                textarea.focus();
                textarea.setSelectionRange(textarea.value.length, textarea.value.length);
            }
        }
    }

    async function saveNotes(recordId) {
        const container = document.getElementById('add-recent');
        const row = container.querySelector(`.recent-notes-row[data-record-id="${recordId}"]`);
        if (!row) return;
        const textarea = row.querySelector('.recent-notes-input');
        if (!textarea) return;

        const notes = textarea.value;
        await updateRecentField(recordId, 'notes', notes);
        toggleNotesRow(recordId, false);
    }

    async function updateRecentField(recordId, field, value) {
        const idNum = parseInt(recordId, 10);
        const body = {};
        if (field === 'store_price') {
            if (value === null || value === undefined || value === '' || Number.isNaN(value)) {
                body[field] = null;
            } else {
                body[field] = Number(value);
            }
        } else if (field === 'consignor_id') {
            body[field] = (value === null || value === 'none') ? null : parseInt(value, 10);
        } else if (field === 'notes') {
            // ✅ notes is free-text; empty string clears it
            body[field] = (value === null || value === undefined) ? '' : String(value);
        } else {
            body[field] = value === null ? null : parseInt(value, 10);
        }

        try {
            const response = await fetch(`${API_BASE}/records/${idNum}`, {
                method: 'PUT',
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body)
            });
            const result = await response.json();
            if (result.status === 'success') {
                const rec = recentRecords.find(r => r.id === idNum);
                if (rec) {
                    if (field === 'store_price') rec.store_price = body.store_price;
                    else if (field === 'consignor_id') rec.consignor_id = body[field];
                    else rec[field] = body[field];
                }
                if (field === 'store_price') {
                    showStatus(`Updated #${idNum} price`, 'success');
                } else if (field === 'consignor_id') {
                    showStatus(`Updated #${idNum} consignor`, 'success');
                } else if (field === 'notes') {
                    showStatus(`Updated #${idNum} notes`, 'success');
                    renderRecent();   // refresh the notes dot indicator
                }
            } else {
                showStatus('Update failed: ' + (result.error || 'unknown'), 'error');
            }
        } catch (err) {
            console.error('Update error:', err);
            showStatus('Update error: ' + err.message, 'error');
        }
    }

    async function deleteRecentRecord(recordId) {
        const idNum = parseInt(recordId, 10);
        pendingPriceLookup.delete(idNum);
        pricingInProgress.delete(idNum);
        lastPricingInfo.delete(idNum);
        const rec = recentRecords.find(r => r.id === idNum);
        const label = rec ? `#${idNum} (${rec.artist || 'Unknown'} - ${rec.title || ''})` : `#${idNum}`;

        if (!confirm(`Delete ${label}?\n\nThis cannot be undone.`)) {
            return;
        }

        try {
            const response = await fetch(`${API_BASE}/records/${idNum}`, {
                method: 'DELETE',
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' }
            });
            const result = await response.json();

            if (result.status === 'success') {
                recentRecords = recentRecords.filter(r => r.id !== idNum);
                renderRecent();
                await loadRecentRecords();
                loadPurchases();
                showStatus(`🗑️ Deleted #${idNum}`, 'success');
            } else {
                showStatus('Delete failed: ' + (result.error || 'unknown'), 'error');
            }
        } catch (err) {
            console.error('Delete error:', err);
            showStatus('Delete error: ' + err.message, 'error');
        }
    }

    function bindSearchInput() {
        const searchInput = document.getElementById('add-search-input');
        if (searchInput) {
            searchInput.addEventListener('keydown', function(e) {
                if (e.key === 'Enter' || e.keyCode === 13) {
                    e.preventDefault();
                    const currentTerm = searchInput.value.trim();
                    if (searchResults.length > 0 && currentTerm === lastSearchTerm) {
                        window.addRecord(0);
                    } else {
                        window.addRecordsSearch();
                    }
                }
            });
        }

        const searchFormat = document.getElementById('add-search-format');
        if (searchFormat) {
            searchFormat.addEventListener('change', function() {
                const si = document.getElementById('add-search-input');
                if (si && si.value.trim()) {
                    window.addRecordsSearch();
                }
            });
        }
    }

    // ==================== SEARCH ====================

    window.addRecordsSearch = async function() {
        const purchaseSelect = document.getElementById('add-purchase-select');
        const purchaseId = purchaseSelect.value;

        if (!purchaseId) {
            showStatus('Please select a purchase first', 'error');
            return;
        }

        const searchInput = document.getElementById('add-search-input');
        const term = searchInput.value.trim();

        if (!term) {
            showStatus('Please enter a search term', 'error');
            return;
        }

        const formatSelect = document.getElementById('add-search-format');
        const formatFilter = formatSelect ? formatSelect.value : 'all';

        const resultsDiv = document.getElementById('add-results');
        resultsDiv.innerHTML = '<div style="text-align: center; padding: 20px; color: #888;">Searching Discogs...</div>';

        try {
            const response = await fetch(
                `${API_BASE}/api/discogs/search?q=${encodeURIComponent(term)}&format=${encodeURIComponent(formatFilter || 'all')}`,
                {
                    credentials: 'include',
                    headers: { 'Content-Type': 'application/json' }
                }
            );
            const data = await response.json();

            if (data.status === 'success' && data.results) {
                searchResults = data.results;
                lastSearchTerm = term;
                renderResults(searchResults);
                const formatLabel = formatFilter && formatFilter !== 'all' ? ` [${formatFilter}]` : '';
                showStatus(`Found ${searchResults.length} results${formatLabel} — press Enter to add the first`, 'success');
            } else {
                resultsDiv.innerHTML = '<div style="text-align: center; padding: 20px; color: #999;">No results found</div>';
                searchResults = [];
                lastSearchTerm = '';
                showStatus('No results found', 'warning', 8000);
            }
        } catch (err) {
            console.error('Search error:', err);
            resultsDiv.innerHTML = '<div style="text-align: center; padding: 20px; color: #dc3545;">Error searching</div>';
            searchResults = [];
            lastSearchTerm = '';
            showStatus('Error searching: ' + err.message, 'error', 8000);
        }
    };

    window.addRecordsClear = function() {
        document.getElementById('add-search-input').value = '';
        document.getElementById('add-results').innerHTML = '<div style="text-align: center; padding: 20px; color: #999;">Select a purchase and search Discogs</div>';
        searchResults = [];
        lastSearchTerm = '';
        showStatus('Cleared', 'info');
        const searchInput = document.getElementById('add-search-input');
        if (searchInput) searchInput.focus();
    };

    window.addReloadRecent = function() {
        loadRecentRecords();
    };

    // ==================== SEARCH RESULT RENDER ====================

    function renderResults(results) {
        const resultsDiv = document.getElementById('add-results');
        if (!results || results.length === 0) {
            resultsDiv.innerHTML = '<div style="text-align: center; padding: 20px; color: #999;">No results found</div>';
            return;
        }

        let html = '';
        results.forEach((record, idx) => {
            const artist = record.artist || 'Unknown';
            const title = record.title || 'Untitled';
            const catalog = record.catalog_number || '—';
            const image = record.image_url || '';
            const hasReleaseId = !!record.discogs_id;

            const imgHtml = image ? 
                `<img src="${image}" style="width:50px;height:50px;object-fit:cover;border-radius:4px;">` : 
                `<div style="width:50px;height:50px;background:#e0e0e0;border-radius:4px;display:flex;align-items:center;justify-content:center;font-size:20px;color:#bbb;">🎵</div>`;

            const releaseIdBadge = hasReleaseId 
                ? `<span style="background:#d4edda;color:#155724;font-size:10px;padding:1px 6px;border-radius:4px;margin-left:6px;">Discogs #${record.discogs_id}</span>`
                : `<span style="background:#fff3cd;color:#856404;font-size:10px;padding:1px 6px;border-radius:4px;margin-left:6px;">no release ID</span>`;

            html += `
                <div style="display: flex; align-items: center; gap: 10px; padding: 8px; border-bottom: 1px solid #f0f0f0;">
                    <div style="flex: 0 0 50px;">${imgHtml}</div>
                    <div style="flex: 1;">
                        <div style="font-weight: 600; color: #333; font-size: 14px;">${artist}${releaseIdBadge}</div>
                        <div style="color: #666; font-size: 13px;">${title}</div>
                        <div style="color: #999; font-size: 11px;">Catalog: ${catalog}</div>
                    </div>
                    <div style="display: flex; gap: 6px; align-items: center;">
                        <button onclick="addRecord(${idx})" style="padding: 4px 14px; background: #28a745; color: white; border: none; border-radius: 20px; cursor: pointer; font-size: 12px;">
                            <i class="fas fa-plus"></i> Add
                        </button>
                    </div>
                </div>
            `;
        });
        resultsDiv.innerHTML = html;
    }

    // ==================== ADD RECORD ====================

    window.addRecord = async function(index) {
        const record = searchResults[index];
        if (!record) {
            showStatus('Record not found', 'error');
            return;
        }

        const purchaseSelect = document.getElementById('add-purchase-select');
        const purchaseId = purchaseSelect.value;

        if (!purchaseId) {
            showStatus('Please select a purchase', 'error');
            return;
        }

        const usePrevCheckbox = document.getElementById('add-use-prev-conditions');
        const proposeCheckbox = document.getElementById('add-propose-price');
        const usePrevConditions = usePrevCheckbox ? !!usePrevCheckbox.checked : false;
        const proposePrice = proposeCheckbox ? !!proposeCheckbox.checked : false;

        const template = recentRecords.length > 0 ? recentRecords[0] : null;

        const sleeveId = (usePrevConditions && template) ? template.condition_sleeve_id : null;
        const discId = (usePrevConditions && template) ? template.condition_disc_id : null;
        const consignorId = (usePrevConditions && template) ? template.consignor_id : null;

        console.log('📀 addRecord: flags and resolved fields:', {
            usePrevConditions,
            proposePrice,
            template_id: template ? template.id : null,
            template_sleeve: template ? template.condition_sleeve_id : null,
            template_disc: template ? template.condition_disc_id : null,
            resolved_sleeve: sleeveId,
            resolved_disc: discId,
            resolved_consignor: consignorId,
            catalog_number: record.catalog_number,
            barcode: record.barcode,
        });

        const searchFormatSelect = document.getElementById('add-search-format');
        const formatName = searchFormatSelect ? searchFormatSelect.value : '';
        const matchedFormat = formats.find(f => f.name.toLowerCase() === formatName);
        const formatId = matchedFormat ? matchedFormat.id : null;

        const now = new Date().toISOString();

        const data = {
            artist: record.artist || 'Unknown',
            title: record.title || 'Unknown',
            catalog_number: record.catalog_number || '',
            barcode: record.barcode || '',
            image_url: record.image_url || '',
            discogs_genre_raw: record.genre_raw || '',
            condition_sleeve_id: sleeveId,
            condition_disc_id: discId,
            store_price: null,
            consignor_id: consignorId,
            format_id: formatId,
            batch_id: parseInt(purchaseId),
            status_id: 1,
            last_seen: now,
            discogs_release_id: record.discogs_id || null
        };

        console.log('📀 POST /records payload:', JSON.stringify(data, null, 2));

        try {
            const response = await fetch(`${API_BASE}/records`, {
                method: 'POST',
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(data)
            });
            const result = await response.json();

            if (result.status === 'success') {
                const newId = result.record?.id ?? null;
                const releaseNote = record.discogs_id ? ` (Discogs #${record.discogs_id})` : ' (no release ID)';
                showStatus(`✅ Added #${newId}: ${record.artist} - ${record.title}${releaseNote}`, 'success');
                console.log(`✅ Created record #${newId}:`, result.record);

                searchResults = [];
                lastSearchTerm = '';
                document.getElementById('add-results').innerHTML =
                    '<div style="text-align: center; padding: 20px; color: #999;">Select a purchase and search Discogs</div>';

                loadPurchases();
                setTimeout(() => {
                    const select = document.getElementById('add-purchase-select');
                    if (select) select.value = purchaseId;
                }, 100);

                await loadRecentRecords();

                if (proposePrice && newId) {
                    const newRec = recentRecords.find(r => r.id === newId);
                    const hasBothConditions = newRec && newRec.condition_sleeve_id && newRec.condition_disc_id;
                    console.log(`💰 proposePrice decision for #${newId}:`, {
                        proposePrice,
                        hasBothConditions,
                        newRec_sleeve: newRec ? newRec.condition_sleeve_id : null,
                        newRec_disc: newRec ? newRec.condition_disc_id : null,
                    });
                    if (hasBothConditions) {
                        await tryProposePriceForRecord(newId);
                    } else {
                        pendingPriceLookup.add(newId);
                        renderRecent();
                        showStatus(
                            `⏳ #${newId} added — set both Sleeve and Disc conditions to get the AENT-proposed price`,
                            'info', 8000
                        );
                    }
                }

                const searchInput = document.getElementById('add-search-input');
                if (searchInput) {
                    searchInput.value = '';
                    searchInput.focus();
                }
            } else {
                showStatus('❌ Error: ' + (result.error || 'Failed to add'), 'error', 8000);
                console.log('❌ POST /records failed:', result);
            }
        } catch (err) {
            console.error('Error adding record:', err);
            showStatus('❌ Error: ' + err.message, 'error', 8000);
        }
    };

    // ==================== STATUS ====================

    function showStatus(message, type, durationMs) {
        const statusDiv = document.getElementById('add-status');
        statusDiv.style.display = 'block';
        statusDiv.textContent = message;
        const colors = { success: '#d4edda', error: '#f8d7da', warning: '#fff3cd', info: '#cce5ff' };
        const textColors = { success: '#155724', error: '#721c24', warning: '#856404', info: '#004085' };
        statusDiv.style.background = colors[type] || '#f8f9fa';
        statusDiv.style.color = textColors[type] || '#333';
        statusDiv.style.border = `1px solid ${colors[type] || '#ddd'}`;
        const ms = (typeof durationMs === 'number' && durationMs > 0) ? durationMs : 5000;
        setTimeout(() => {
            statusDiv.style.display = 'none';
        }, ms);
    }

    // ==================== INIT ====================

    window.initAddRecords = async function() {
        console.log('Add Records initialized');
        await loadConditions();
        await loadConsignors();
        await loadFormats();
        loadPurchases();
        await loadRecentRecords();
        loadAentCatalogStatus();
        bindSearchInput();

        const searchInput = document.getElementById('add-search-input');
        if (searchInput) {
            setTimeout(() => searchInput.focus(), 100);
        }
    };
})();