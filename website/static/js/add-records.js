(function() {
    'use strict';

    const API_BASE = ['localhost', '127.0.0.1'].includes(window.location.hostname)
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
    const PRICE_PCT_BY_QUALITY_INDEX = [100, 89, 77, 66, 54, 43, 31, 20];

    const pricingInProgress = new Set();
    const lastPricingInfo = new Map();

    let priceAllRunning = false;
    let lastPricingReport = [];
    let currentBatchPosition = 0;
    let currentBatchTotal = 0;

    // ==================== PRICING HELPERS ====================

    function qualityIndexForCondition(cond) {
        if (!cond) return null;

        if (cond.quality_index !== undefined && cond.quality_index !== null) {
            const qi = Number(cond.quality_index);
            if (Number.isInteger(qi) && qi >= 0 &&
                qi < PRICE_PCT_BY_QUALITY_INDEX.length) return qi;
        }

        const abbr = String(cond.abbreviation || '').trim().toUpperCase();
        const map = {
            M: 0, NM: 1, 'VG+': 2, VG: 3,
            'G+': 4, G: 5, F: 6, P: 7
        };

        return map[abbr] !== undefined ? map[abbr] : null;
    }

    function effectiveQualityIndex(sleeveId, discId) {
        if (!sleeveId || !discId) return null;

        const sleeve = conditions.find(c => String(c.id) === String(sleeveId));
        const disc = conditions.find(c => String(c.id) === String(discId));

        const qs = qualityIndexForCondition(sleeve);
        const qd = qualityIndexForCondition(disc);

        if (qs === null || qd === null) return null;
        return Math.max(qs, qd);
    }

    function roundTo99(value) {
        const v = Number(value);
        if (!Number.isFinite(v) || v <= 0) return null;

        const lower = Math.floor(v) + 0.99;
        const upper = Math.floor(v) + 1.99;

        return Math.round((Math.abs(v - lower) < Math.abs(v - upper)
            ? lower : upper) * 100) / 100;
    }

    function computeProposedPrice(retail, qi) {
        if (qi === null || qi === undefined) {
            throw new Error('Condition quality index is missing');
        }

        const pct = PRICE_PCT_BY_QUALITY_INDEX[qi];
        if (pct === undefined) throw new Error(`Invalid quality index: ${qi}`);

        const price = Number(retail);
        if (!Number.isFinite(price) || price <= 0) {
            throw new Error(`Invalid AENT retail price: ${retail}`);
        }

        const result = roundTo99(price * pct / 100);
        if (result === null) throw new Error('Could not calculate proposed price');

        return result;
    }

    function profitPct(finalPrice, cost) {
        const p = Number(finalPrice);
        const c = Number(cost);

        if (!Number.isFinite(p) || !Number.isFinite(c) || p <= 0 || c <= 0) {
            return null;
        }

        return ((p - c) / p) * 100;
    }

    // ==================== PROGRESS DISPLAY ====================

    function setPriceProgress(current, total, detail) {
        const wrap = document.getElementById('add-price-progress');
        const bar = document.getElementById('add-price-progress-bar');
        const text = document.getElementById('add-price-progress-text');

        if (!wrap || !bar || !text) return;

        if (total <= 0) {
            wrap.style.display = 'none';
            return;
        }

        wrap.style.display = 'block';
        bar.style.width = Math.round(current / total * 100) + '%';

        text.textContent = `Pricing… ${current} / ${total}` +
            (detail ? ` — ${detail}` : '');

        text.style.color = '#222';
        text.style.background = '#fff';
        text.style.fontWeight = '600';
        text.style.whiteSpace = 'normal';
        text.style.overflowWrap = 'anywhere';
        text.style.padding = '5px';
    }

    function setWorkingDetail(detail) {
        setPriceProgress(
            currentBatchPosition,
            currentBatchTotal,
            detail
        );
    }

    function setLookupStep(recordId, artist, title, message) {
        const text = document.getElementById('add-price-progress-text');

        if (text) {
            text.textContent =
                `Pricing… ${currentBatchPosition} / ${currentBatchTotal} — ` +
                `#${recordId} ${artist || 'Unknown'} - ${title || ''} | ${message}`;
            text.style.color = '#222';
            text.style.background = '#fff';
            text.style.fontWeight = '600';
            text.style.whiteSpace = 'normal';
            text.style.overflowWrap = 'anywhere';
            text.style.padding = '5px';
        }

        appendStepLog(recordId, message);
    }

    // ==================== PRICING LOG ====================

    function clearPriceLog() {
        const el = document.getElementById('add-price-log');
        if (!el) return;
        el.innerHTML = '';
        el.style.display = 'none';
    }

    function appendPriceLog(recordId, artist, title, ok, message) {
        const el = document.getElementById('add-price-log');
        if (!el) return;

        el.style.display = 'block';

        const line = document.createElement('div');
        line.style.padding = '2px 4px';
        line.style.borderBottom = '1px solid #eee';
        line.style.color = ok ? '#155724' : '#721c24';
        line.style.background = ok ? '#eaf7ee' : '#fdecea';
        line.style.whiteSpace = 'pre-wrap';
        line.style.overflowWrap = 'anywhere';

        const prefix = ok ? '✅' : '❌';
        line.textContent =
            `${prefix} #${recordId} ${artist || 'Unknown'} - ${title || ''} — ${message}`;

        el.appendChild(line);
        el.scrollTop = el.scrollHeight;
    }

    function appendStepLog(recordId, message) {
        const el = document.getElementById('add-price-log');
        if (!el) return;

        el.style.display = 'block';

        const line = document.createElement('div');
        line.style.padding = '1px 4px 1px 18px';
        line.style.color = '#555';
        line.style.background = '#f7f7f7';
        line.style.whiteSpace = 'pre-wrap';
        line.style.overflowWrap = 'anywhere';

        line.textContent = `… #${recordId} ${message}`;

        el.appendChild(line);
        el.scrollTop = el.scrollHeight;
    }

    // ==================== AENT LOOKUP ====================

    async function fetchAentRetailPrice(catno, upc, recordId, artist, title) {
        const attempts = [];
        const cleanUpc = String(upc || '').replace(/[^0-9]/g, '');
        const cleanCatno = String(catno || '').trim();
        const cleanArtist = String(artist || '').trim();
        const cleanTitle = String(title || '').trim();

        if (cleanUpc && cleanUpc.length >= 8) {
            attempts.push({
                label: `UPC ${cleanUpc}`,
                by: 'upc',
                url: `${API_BASE}/api/aent/price?upc=${encodeURIComponent(cleanUpc)}`
            });
        }

        if (cleanCatno) {
            attempts.push({
                label: `Catalog ${cleanCatno}`,
                by: 'catno',
                url: `${API_BASE}/api/aent/price?catno=${encodeURIComponent(cleanCatno)}`
            });

            if (!/\.\d+$/.test(cleanCatno)) {
                attempts.push({
                    label: `Catalog ${cleanCatno}.1`,
                    by: 'catno',
                    url: `${API_BASE}/api/aent/price?catno=${encodeURIComponent(cleanCatno + '.1')}`
                });
            }

            const noSpace = cleanCatno.replace(/[\s\-]+/g, '');
            if (noSpace !== cleanCatno && noSpace) {
                attempts.push({
                    label: `Catalog ${noSpace} (no spaces/hyphens)`,
                    by: 'catno',
                    url: `${API_BASE}/api/aent/price?catno=${encodeURIComponent(noSpace)}`
                });

                if (!/\.\d+$/.test(noSpace)) {
                    attempts.push({
                        label: `Catalog ${noSpace}.1 (no spaces/hyphens)`,
                        by: 'catno',
                        url: `${API_BASE}/api/aent/price?catno=${encodeURIComponent(noSpace + '.1')}`
                    });
                }
            }
        }

        if (cleanArtist && cleanTitle) {
            attempts.push({
                label: `Artist/Title "${cleanArtist} - ${cleanTitle}"`,
                by: 'artist_title',
                url:
                    `${API_BASE}/api/aent/price` +
                    `?artist=${encodeURIComponent(cleanArtist)}` +
                    `&title=${encodeURIComponent(cleanTitle)}`
            });
        }

        const diagnostics = [];
        const matchPath = [];

        if (!attempts.length) {
            setLookupStep(recordId, artist, title,
                'AENT: no usable barcode, catalog number, or artist/title to look up');
            return {
                success: false,
                reason: 'No identifiers available (missing barcode, catalog number, artist and title)',
                diagnostics,
                matchPath
            };
        }

        let matchedWithoutRetail = null;

        for (const attempt of attempts) {
            const detail = {
                identifier: attempt.label,
                by: attempt.by,
                url: attempt.url,
                httpStatus: null,
                response: null,
                result: null
            };

            diagnostics.push(detail);

            try {
                setLookupStep(recordId, artist, title,
                    `AENT lookup → ${attempt.label} …`);

                console.log(`🔍 AENT lookup: ${attempt.label}`);

                const resp = await fetch(attempt.url, {
                    credentials: 'include',
                    headers: { 'Content-Type': 'application/json' }
                });

                detail.httpStatus = resp.status;

                const responseText = await resp.text();
                let data;

                try {
                    data = JSON.parse(responseText);
                    detail.response = data;
                } catch (err) {
                    detail.result = `Invalid JSON: ${responseText}`;
                    matchPath.push({ attempt: attempt.label, result: 'invalid JSON' });
                    setLookupStep(recordId, artist, title,
                        `${attempt.label} → HTTP ${resp.status}, invalid JSON`);
                    continue;
                }

                if (!resp.ok) {
                    detail.result = `HTTP ${resp.status}: ${data.error || responseText}`;
                    matchPath.push({ attempt: attempt.label, result: `HTTP ${resp.status}` });
                    setLookupStep(recordId, artist, title,
                        `${attempt.label} → HTTP ${resp.status}: ${data.error || responseText}`);
                    if (resp.status === 409) {
                        return {
                            success: false,
                            reason: `AENT catalog unavailable: ${data.error || 'HTTP 409'}`,
                            diagnostics,
                            matchPath
                        };
                    }
                    continue;
                }

                if (data.status !== 'success') {
                    detail.result = data.error || `API status: ${data.status}`;
                    matchPath.push({ attempt: attempt.label, result: `API status ${data.status}` });
                    setLookupStep(recordId, artist, title,
                        `${attempt.label} → API status ${data.status}: ${data.error || ''}`);
                    continue;
                }

                if (!Array.isArray(data.results)) {
                    detail.result = 'Response is missing results array';
                    matchPath.push({ attempt: attempt.label, result: 'missing results' });
                    setLookupStep(recordId, artist, title,
                        `${attempt.label} → response missing results array`);
                    continue;
                }

                if (!data.results.length) {
                    detail.result = 'No AENT match';
                    matchPath.push({ attempt: attempt.label, result: 'no match' });
                    setLookupStep(recordId, artist, title,
                        `${attempt.label} → no AENT match`);
                    continue;
                }

                const r = data.results[0];
                const retail = r.retail == null ? null : Number(r.retail);
                const wholesale = r.wholesale == null ? null : Number(r.wholesale);

                detail.match = {
                    artist: r.artist,
                    title: r.title,
                    catno: r.catno,
                    upc: r.upc,
                    retail: r.retail,
                    wholesale: r.wholesale
                };

                if (retail === null) {
                    matchedWithoutRetail = attempt.label;
                    detail.result = 'Match found, but retail price is missing';
                    matchPath.push({ attempt: attempt.label, result: 'match, retail missing' });
                    setLookupStep(recordId, artist, title,
                        `${attempt.label} → match "${r.artist} - ${r.title}" but retail is missing`);
                    continue;
                }

                if (!Number.isFinite(retail) || retail <= 0) {
                    detail.result = `Invalid retail price: ${r.retail}`;
                    matchPath.push({ attempt: attempt.label, result: `invalid retail ${r.retail}` });
                    setLookupStep(recordId, artist, title,
                        `${attempt.label} → invalid retail price: ${r.retail}`);
                    continue;
                }

                if (wholesale !== null && !Number.isFinite(wholesale)) {
                    detail.result = `Invalid wholesale price: ${r.wholesale}`;
                    matchPath.push({ attempt: attempt.label, result: `invalid wholesale ${r.wholesale}` });
                    setLookupStep(recordId, artist, title,
                        `${attempt.label} → invalid wholesale price: ${r.wholesale}`);
                    continue;
                }

                detail.result = `MATCH via ${attempt.label}`;
                matchPath.push({
                    attempt: attempt.label,
                    result: 'MATCH',
                    aentArtist: r.artist,
                    aentTitle: r.title,
                    aentCatno: r.catno,
                    aentUpc: r.upc,
                    retail,
                    wholesale
                });

                setLookupStep(recordId, artist, title,
                    `${attempt.label} → MATCH "${r.artist} - ${r.title}" ` +
                    `(AENT catno ${r.catno}, UPC ${r.upc}) ` +
                    `retail $${retail.toFixed(2)}` +
                    (wholesale != null ? ` wholesale $${wholesale.toFixed(2)}` : ''));

                console.log('✅ AENT PRICE FOUND:', {
                    identifier: attempt.label,
                    matchedBy: attempt.by,
                    artist: r.artist,
                    title: r.title,
                    catno: r.catno,
                    upc: r.upc,
                    retail,
                    wholesale
                });

                return {
                    success: true,
                    price: retail,
                    cost: wholesale,
                    match: detail.match,
                    matchedBy: attempt.label,
                    matchedByKind: attempt.by,
                    matchPath,
                    diagnostics
                };

            } catch (err) {
                detail.result = `Request error: ${err.message || String(err)}`;
                matchPath.push({ attempt: attempt.label, result: `request error: ${err.message || String(err)}` });
                setLookupStep(recordId, artist, title,
                    `${attempt.label} → request error: ${err.message || String(err)}`);
                console.error('AENT request error:', err);
            }
        }

        const reasons = diagnostics.map(d =>
            `${d.identifier}: ${d.result || 'No result'}`
        );

        const finalReason = matchedWithoutRetail
            ? `AENT match found via ${matchedWithoutRetail}, but no retail price was returned`
            : `No usable AENT price. ${reasons.join(' | ')}`;

        setLookupStep(recordId, artist, title, finalReason);

        return {
            success: false,
            reason: finalReason,
            diagnostics,
            matchPath
        };
    }

    // ==================== PRICE ONE RECORD ====================

    async function priceOneRecord(rec) {
        const recordId = rec.id;

        const report = {
            id: recordId,
            artist: rec.artist || 'Unknown',
            title: rec.title || '',
            barcode: rec.barcode || '',
            catalog_number: rec.catalog_number || '',
            status: 'FAILED',
            reason: '',
            aentRetail: null,
            aentWholesale: null,
            proposedPrice: null,
            qualityIndex: null,
            qualityPercent: null,
            matchedBy: null,
            matchedByKind: null,
            matchPath: [],
            match: null,
            diagnostics: []
        };

        if (pricingInProgress.has(recordId)) {
            report.reason = 'Record is already being priced';
            return report;
        }

        pricingInProgress.add(recordId);
        renderRecent();

        try {
            if (!rec.condition_sleeve_id) throw new Error('Missing sleeve condition');
            if (!rec.condition_disc_id) throw new Error('Missing disc condition');

            const qi = effectiveQualityIndex(
                rec.condition_sleeve_id,
                rec.condition_disc_id
            );

            if (qi === null) {
                throw new Error('Could not determine condition quality index');
            }

            report.qualityIndex = qi;
            report.qualityPercent = PRICE_PCT_BY_QUALITY_INDEX[qi];

            appendStepLog(
                recordId,
                `condition quality index ${qi} → ${report.qualityPercent}%`
            );

            setWorkingDetail(
                `#${recordId} ${rec.artist || 'Unknown'} - ${rec.title || ''} | ` +
                `quality ${report.qualityPercent}% | looking up AENT…`
            );

            const lookup = await fetchAentRetailPrice(
                rec.catalog_number,
                rec.barcode,
                recordId,
                rec.artist,
                rec.title
            );

            report.diagnostics = lookup.diagnostics || [];
            report.matchPath = lookup.matchPath || [];

            if (lookup.success) {
                report.aentRetail = lookup.price;
                report.aentWholesale = lookup.cost;
                report.matchedBy = lookup.matchedBy;
                report.matchedByKind = lookup.matchedByKind;
                report.match = lookup.match;

                setWorkingDetail(
                    `#${recordId} ${rec.artist || 'Unknown'} - ${rec.title || ''} | ` +
                    `matched by ${lookup.matchedBy} | ` +
                    `AENT retail $${Number(lookup.price).toFixed(2)}` +
                    (lookup.cost == null ? '' : ` wholesale $${Number(lookup.cost).toFixed(2)}`) +
                    ` | calculating…`
                );
            } else {
                setWorkingDetail(
                    `#${recordId} ${rec.artist || 'Unknown'} - ${rec.title || ''} | ` +
                    `AENT NO PRICE: ${lookup.reason}`
                );

                throw new Error(lookup.reason || 'AENT lookup failed');
            }

            const proposed = computeProposedPrice(lookup.price, qi);
            report.proposedPrice = proposed;

            appendStepLog(
                recordId,
                `proposed price $${proposed.toFixed(2)} ` +
                `(${report.qualityPercent}% of retail $${Number(lookup.price).toFixed(2)})`
            );

            const pct = profitPct(proposed, lookup.cost);

            setWorkingDetail(
                `#${recordId} ${rec.artist || 'Unknown'} - ${rec.title || ''} | ` +
                `proposed $${proposed.toFixed(2)} | saving…`
            );

            const resp = await fetch(`${API_BASE}/records/${recordId}`, {
                method: 'PUT',
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ store_price: proposed })
            });

            const responseText = await resp.text();
            let result;

            try {
                result = JSON.parse(responseText);
            } catch (err) {
                throw new Error(
                    `Save returned HTTP ${resp.status}, invalid JSON: ${responseText}`
                );
            }

            if (!resp.ok) {
                throw new Error(
                    `Save failed: HTTP ${resp.status}: ${result.error || responseText}`
                );
            }

            if (result.status !== 'success') {
                throw new Error(
                    `Backend rejected price save: ${result.error || JSON.stringify(result)}`
                );
            }

            report.status = 'PRICED';
            report.reason = 'Price successfully saved';
            rec.store_price = proposed;

            lastPricingInfo.set(recordId, {
                finalPrice: proposed,
                retail: lookup.price,
                cost: lookup.cost,
                qualityPct: report.qualityPercent,
                profitPct: pct
            });

            console.log(`✅ Record #${recordId} saved at $${proposed.toFixed(2)}`);

        } catch (err) {
            report.reason = err.message || String(err);
            console.error(`❌ Pricing failed for #${recordId}:`, err);

        } finally {
            pricingInProgress.delete(recordId);
            renderRecent();
        }

        return report;
    }

    // ==================== PRICE ALL RECORDS ====================

    window.priceAllWithAent = async function() {
        if (priceAllRunning) {
            showStatus('Pricing already in progress…', 'info', 3000);
            return;
        }

        const purchaseSelect = document.getElementById('add-purchase-select');
        const purchaseId = purchaseSelect ? purchaseSelect.value : '';

        if (!purchaseId) {
            showStatus('Please select a purchase first', 'error', 6000);
            return;
        }

        priceAllRunning = true;

        const btn = document.getElementById('add-price-all-btn');

        if (btn) {
            btn.disabled = true;
            btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Pricing…';
        }

        let batchRecords = [];

        try {
            const resp = await fetch(
                `${API_BASE}/records?batch_id=${encodeURIComponent(purchaseId)}&status_ids=1,2&order_by=id&order_dir=ASC&limit=1000`,
                { credentials: 'include', headers: { 'Content-Type': 'application/json' } }
            );

            const responseText = await resp.text();
            const data = JSON.parse(responseText);

            if (!resp.ok) {
                throw new Error(`HTTP ${resp.status}: ${data.error || responseText}`);
            }

            if (data.status !== 'success') {
                throw new Error(data.error || `Backend status: ${data.status}`);
            }

            if (!Array.isArray(data.records)) {
                throw new Error('Response does not contain a records array');
            }

            batchRecords = data.records;

        } catch (err) {
            console.error('Could not load batch:', err);
            showStatus(`Could not load batch #${purchaseId}: ${err.message}`, 'error', 15000);
            priceAllRunning = false;

            if (btn) {
                btn.disabled = false;
                btn.innerHTML = '<i class="fas fa-dollar-sign"></i> Price All with AENT';
            }
            return;
        }

        if (!batchRecords.length) {
            showStatus('No records found in this batch with status IDs 1 or 2.', 'warning', 10000);
            priceAllRunning = false;

            if (btn) {
                btn.disabled = false;
                btn.innerHTML = '<i class="fas fa-dollar-sign"></i> Price All with AENT';
            }
            return;
        }

        lastPricingReport = [];
        currentBatchTotal = batchRecords.length;

        console.log(`Starting AENT pricing for ${batchRecords.length} records in batch #${purchaseId}`);

        setPriceProgress(0, currentBatchTotal, 'Starting…');
        clearPriceLog();
        appendPriceLog('—', '', '', true,
            `Batch #${purchaseId}: starting pricing of ${batchRecords.length} records`);

        try {
            for (let i = 0; i < batchRecords.length; i++) {
                const rec = batchRecords[i];

                currentBatchPosition = i + 1;

                console.group(
                    `Pricing ${currentBatchPosition}/${currentBatchTotal}: #${rec.id} ${rec.artist || ''} - ${rec.title || ''}`
                );

                setPriceProgress(
                    currentBatchPosition,
                    currentBatchTotal,
                    `Working on #${rec.id} ${rec.artist || 'Unknown'} - ${rec.title || ''}…`
                );

                let report;

                try {
                    report = await priceOneRecord(rec);
                } catch (err) {
                    report = {
                        id: rec.id,
                        artist: rec.artist || 'Unknown',
                        title: rec.title || '',
                        status: 'FAILED',
                        reason: `Unexpected exception: ${err.stack || err.message || String(err)}`,
                        diagnostics: [],
                        matchPath: [],
                        proposedPrice: null
                    };

                    console.error('Unexpected pricing exception:', err);
                }

                lastPricingReport.push(report);
                console.log('Final record result:', report);
                console.groupEnd();

                const name = `#${report.id} ${report.artist || 'Unknown'} - ${report.title || ''}`;

                if (report.status === 'PRICED') {
                    setPriceProgress(
                        currentBatchPosition,
                        currentBatchTotal,
                        `${name}: SAVED $${Number(report.proposedPrice).toFixed(2)} | ` +
                        `AENT retail $${Number(report.aentRetail).toFixed(2)} | ` +
                        `matched by ${report.matchedBy}`
                    );
                } else {
                    const aentInfo = report.aentRetail != null
                        ? ` | AENT retail $${Number(report.aentRetail).toFixed(2)}`
                        : '';

                    setPriceProgress(
                        currentBatchPosition,
                        currentBatchTotal,
                        `${name}: FAILED — ${report.reason}${aentInfo}`
                    );
                }

                if (report.status === 'PRICED') {
                    const how =
                        `matched by ${report.matchedBy}` +
                        (report.matchedByKind ? ` (${report.matchedByKind})` : '');
                    appendPriceLog(
                        report.id,
                        report.artist,
                        report.title,
                        true,
                        `SAVED $${Number(report.proposedPrice).toFixed(2)} ` +
                        `(AENT retail $${Number(report.aentRetail).toFixed(2)}, ` +
                        `quality ${report.qualityPercent}%, ${how})`
                    );
                } else {
                    const trail = (report.matchPath || [])
                        .map(p => `${p.attempt} → ${p.result}`)
                        .join(' ; ');
                    appendPriceLog(
                        report.id,
                        report.artist,
                        report.title,
                        false,
                        report.reason + (trail ? ` [tried: ${trail}]` : '')
                    );
                }
            }

        } finally {
            priceAllRunning = false;

            if (btn) {
                btn.disabled = false;
                btn.innerHTML = '<i class="fas fa-dollar-sign"></i> Price All with AENT';
            }
        }

        const successCount = lastPricingReport.filter(r => r.status === 'PRICED').length;
        const failCount = lastPricingReport.length - successCount;

        console.log(
            `Batch #${purchaseId}: ${successCount} priced, ${failCount} failed`
        );

        await loadRecentRecords();
    };

    // ==================== AENT CATALOG ====================

    async function loadAentCatalogStatus() {
        const el = document.getElementById('add-catalog-status');
        if (!el) return;

        try {
            const resp = await fetch(`${API_BASE}/api/aent/status`, {
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' }
            });

            const responseText = await resp.text();
            const data = JSON.parse(responseText);

            if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);

            if (data.status === 'success' && data.catalog_cached) {
                el.textContent =
                    `catalog ${Math.round(data.size_bytes / (1024 * 1024))} MB, updated ${data.modified_at}`;
                el.style.color = '#28a745';
            } else {
                el.textContent = data.error || 'catalog not loaded';
                el.style.color = '#dc3545';
            }

        } catch (err) {
            console.error('AENT status error:', err);
            el.textContent = `Catalog status error: ${err.message}`;
            el.style.color = '#dc3545';
        }
    }

    window.addRefreshAentCatalog = async function() {
        const btn = document.getElementById('add-refresh-catalog-btn');
        const el = document.getElementById('add-catalog-status');

        if (btn) {
            btn.disabled = true;
            btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Downloading…';
        }

        showStatus('Downloading AENT catalog…', 'info', 300000);

        try {
            const resp = await fetch(`${API_BASE}/api/aent/refresh-catalog`, {
                method: 'POST',
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' }
            });

            const responseText = await resp.text();
            const data = JSON.parse(responseText);

            if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
            if (data.status !== 'success') throw new Error(data.error || 'Catalog refresh failed');

            showStatus(
                `AENT catalog refreshed (${Math.round(data.size_bytes / (1024 * 1024))} MB)`,
                'success',
                8000
            );

            await loadAentCatalogStatus();

        } catch (err) {
            console.error('Catalog refresh error:', err);
            showStatus(`Catalog refresh error: ${err.message}`, 'error', 15000);

            if (el) {
                el.textContent = `Refresh failed: ${err.message}`;
                el.style.color = '#dc3545';
            }

        } finally {
            if (btn) {
                btn.disabled = false;
                btn.innerHTML = '<i class="fas fa-cloud-download-alt"></i> Refresh AENT Catalog';
            }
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
                    document.getElementById('add-purchase-info').textContent = 'Please log in as admin';
                    return;
                }

                if (response.status === 403) {
                    document.getElementById('add-purchase-info').textContent = 'Admin access required';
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
                    opt.textContent =
                        `#${p.id} - ${p.seller_name || 'Unknown'}${p.record_count !== undefined ? ` (${p.record_count} records)` : ''}`;
                    select.appendChild(opt);
                });

                if (currentValue && purchases.some(p => p.id == currentValue)) {
                    select.value = currentValue;
                }

                document.getElementById('add-purchase-info').textContent =
                    `${purchases.length} purchases loaded`;
            } else {
                throw new Error(data.error || 'Could not load purchases');
            }

        } catch (err) {
            console.error('Failed to load purchases:', err);
            document.getElementById('add-purchase-info').textContent =
                `Error loading purchases: ${err.message}`;
        }
    }

    async function loadConditions() {
        try {
            const response = await fetch(`${API_BASE}/api/conditions`, {
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' }
            });

            if (!response.ok) throw new Error(`HTTP ${response.status}`);

            const data = await response.json();

            if (data.status === 'success') {
                conditions = data.conditions || [];
                console.log('Loaded conditions:', conditions);
            } else {
                throw new Error(data.error || 'Could not load conditions');
            }

        } catch (err) {
            console.error('Failed to load conditions:', err);
            showStatus(`Failed to load conditions: ${err.message}`, 'error', 10000);
        }
    }

    async function loadFormats() {
        try {
            const response = await fetch(`${API_BASE}/api/formats`, {
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' }
            });

            if (!response.ok) throw new Error(`HTTP ${response.status}`);

            const data = await response.json();

            if (data.status === 'success') {
                formats = data.formats || [];

                const select = document.getElementById('add-search-format');
                if (!select) return;

                select.innerHTML = '<option value="">All Formats</option>' +
                    formats.map(f =>
                        `<option value="${f.name.toLowerCase()}">${f.name}</option>`
                    ).join('');

                const vinylOpt = Array.from(select.options).find(o => o.value === 'vinyl');
                if (vinylOpt) select.value = 'vinyl';
            } else {
                throw new Error(data.error || 'Could not load formats');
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

            if (!response.ok) throw new Error(`HTTP ${response.status}`);

            const data = await response.json();

            if (data.status === 'success') {
                consignors = (data.users || []).filter(u => u.role === 'consignor');
            } else {
                throw new Error(data.error || 'Could not load consignors');
            }

        } catch (err) {
            console.error('Failed to load consignors:', err);
        }
    }

    async function loadRecentRecords() {
        try {
            const response = await fetch(
                `${API_BASE}/records?status_ids=1,2&order_by=id&order_dir=DESC&limit=${RECENT_LIMIT}`,
                {
                    credentials: 'include',
                    headers: { 'Content-Type': 'application/json' }
                }
            );

            if (!response.ok) throw new Error(`HTTP ${response.status}`);

            const data = await response.json();

            if (data.status === 'success') {
                recentRecords = data.records || [];
                renderRecent();
            } else {
                throw new Error(data.error || 'Could not load recent records');
            }

        } catch (err) {
            console.error('Failed to load recent records:', err);
        }
    }

    // ==================== RECENT RECORDS TABLE ====================

    function conditionOptions(selectedId) {
        return conditions.map(c =>
            `<option value="${c.id}" ${String(c.id) === String(selectedId) ? 'selected' : ''}>${c.display_name || c.condition_name}</option>`
        ).join('');
    }

    function consignorOptions(selectedId) {
        const noneSelected = (!selectedId || selectedId === null) ? 'selected' : '';

        return `<option value="none" ${noneSelected}>None (store)</option>` +
            consignors.map(c =>
                `<option value="${c.id}" ${String(c.id) === String(selectedId) ? 'selected' : ''}>${c.username}</option>`
            ).join('');
    }

    function renderRecent() {
        const container = document.getElementById('add-recent');
        if (!container) return;

        if (!recentRecords.length) {
            container.innerHTML =
                '<div style="text-align:center;padding:10px;color:#999;">No records added yet</div>';
            return;
        }

        const rows = recentRecords.map(rec => {
            const price = rec.store_price != null
                ? Number(rec.store_price).toFixed(2) : '';

            const pricing = pricingInProgress.has(rec.id);
            const hasNotes = rec.notes && rec.notes.trim() !== '';

            const notesDot = hasNotes
                ? '<span title="Has notes" style="display:inline-block;width:6px;height:6px;background:#007bff;border-radius:50%;margin-left:4px;"></span>'
                : '';

            const info = lastPricingInfo.get(rec.id);
            let profitBadge = '';

            if (info && info.profitPct != null) {
                const bg = info.profitPct < 30 ? '#f8d7da' : '#d4edda';
                const fg = info.profitPct < 30 ? '#721c24' : '#155724';

                profitBadge =
                    `<span style="margin-left:4px;color:${fg};background:${bg};font-size:9px;padding:1px 4px;border-radius:3px;">${info.profitPct.toFixed(0)}%</span>`;
            }

            const priceCell = pricing
                ? '<span style="color:#6f42c1;font-size:11px;">Pricing…</span>'
                : `<input type="number" step="0.01" class="recent-price" data-id="${rec.id}" value="${price}" placeholder="no price" style="width:80px;padding:3px 6px;border:1px solid #ddd;border-radius:4px;font-size:11px;">${profitBadge}`;

            return `
                <tr data-record-id="${rec.id}" style="border-bottom:1px solid #f5f5f5;${pricing ? 'background:#fff8e1;' : ''}">
                    <td style="padding:4px 6px;color:#999;font-size:11px;">#${rec.id}</td>
                    <td style="padding:4px 6px;max-width:220px;">
                        <div style="font-weight:600;color:#333;font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${rec.artist || 'Unknown'}${notesDot}</div>
                        <div style="color:#666;font-size:11px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${rec.title || ''}</div>
                    </td>
                    <td style="padding:4px 6px;">
                        <select class="recent-sleeve" data-id="${rec.id}" style="padding:3px 6px;border:1px solid #ddd;border-radius:4px;font-size:11px;min-width:130px;">
                            <option value="">—</option>${conditionOptions(rec.condition_sleeve_id)}
                        </select>
                    </td>
                    <td style="padding:4px 6px;">
                        <select class="recent-disc" data-id="${rec.id}" style="padding:3px 6px;border:1px solid #ddd;border-radius:4px;font-size:11px;min-width:130px;">
                            <option value="">—</option>${conditionOptions(rec.condition_disc_id)}
                        </select>
                    </td>
                    <td style="padding:4px 6px;">${priceCell}</td>
                    <td style="padding:4px 6px;">
                        <select class="recent-consignor" data-id="${rec.id}" style="padding:3px 6px;border:1px solid #ddd;border-radius:4px;font-size:11px;min-width:130px;">
                            ${consignorOptions(rec.consignor_id)}
                        </select>
                    </td>
                    <td style="padding:4px 6px;text-align:center;white-space:nowrap;">
                        <button class="recent-notes" data-id="${rec.id}" title="Edit notes" style="padding:3px 8px;background:#007bff;color:white;border:0;border-radius:4px;cursor:pointer;font-size:11px;"><i class="fas fa-pencil-alt"></i></button>
                        <button class="recent-delete" data-id="${rec.id}" title="Delete record" style="padding:3px 8px;background:#dc3545;color:white;border:0;border-radius:4px;cursor:pointer;font-size:11px;"><i class="fas fa-trash"></i></button>
                    </td>
                </tr>
                <tr class="recent-notes-row" data-record-id="${rec.id}" style="display:none;background:#f8f9fa;">
                    <td colspan="7" style="padding:8px 10px;">
                        <div style="display:flex;gap:8px;align-items:flex-start;">
                            <textarea class="recent-notes-input" data-id="${rec.id}" placeholder="Enter notes for this record…" rows="2" style="flex:1;padding:6px 8px;border:1px solid #ddd;border-radius:6px;font-size:12px;resize:vertical;font-family:inherit;">${rec.notes || ''}</textarea>
                            <div style="display:flex;flex-direction:column;gap:4px;">
                                <button class="recent-notes-save" data-id="${rec.id}" style="padding:5px 12px;background:#28a745;color:white;border:0;border-radius:6px;cursor:pointer;font-size:12px;">Save</button>
                                <button class="recent-notes-cancel" data-id="${rec.id}" style="padding:5px 12px;background:#6c757d;color:white;border:0;border-radius:6px;cursor:pointer;font-size:12px;">Cancel</button>
                            </div>
                        </div>
                    </td>
                </tr>
            `;
        }).join('');

        container.innerHTML = `
            <table style="width:100%;border-collapse:collapse;">
                <thead>
                    <tr style="border-bottom:1px solid #ddd;background:#f8f9fa;">
                        <th style="text-align:left;padding:4px 6px;font-size:10px;color:#888;">ID</th>
                        <th style="text-align:left;padding:4px 6px;font-size:10px;color:#888;">Artist / Title</th>
                        <th style="text-align:left;padding:4px 6px;font-size:10px;color:#888;">Sleeve</th>
                        <th style="text-align:left;padding:4px 6px;font-size:10px;color:#888;">Disc</th>
                        <th style="text-align:left;padding:4px 6px;font-size:10px;color:#888;">Price</th>
                        <th style="text-align:left;padding:4px 6px;font-size:10px;color:#888;">Consignor</th>
                        <th style="text-align:center;padding:4px 6px;font-size:10px;color:#888;">Actions</th>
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
            el.addEventListener('change', () =>
                updateRecentField(el.dataset.id, 'condition_sleeve_id', el.value || null)
            );
        });

        container.querySelectorAll('.recent-disc').forEach(el => {
            el.addEventListener('change', () =>
                updateRecentField(el.dataset.id, 'condition_disc_id', el.value || null)
            );
        });

        container.querySelectorAll('.recent-consignor').forEach(el => {
            el.addEventListener('change', () => {
                const v = el.value;
                updateRecentField(
                    el.dataset.id,
                    'consignor_id',
                    v === 'none' || v === '' ? null : v
                );
            });
        });

        container.querySelectorAll('.recent-price').forEach(el => {
            el.addEventListener('change', () => {
                const v = el.value;
                updateRecentField(
                    el.dataset.id,
                    'store_price',
                    v === '' ? null : parseFloat(v)
                );
            });
        });

        container.querySelectorAll('.recent-delete').forEach(el => {
            el.addEventListener('click', () => deleteRecentRecord(el.dataset.id));
        });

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

    // ==================== NOTES ====================

    function toggleNotesRow(recordId, forceState) {
        const container = document.getElementById('add-recent');
        const row = container.querySelector(
            `.recent-notes-row[data-record-id="${recordId}"]`
        );

        if (!row) return;

        const visible = row.style.display !== 'none';
        const show = forceState === undefined ? !visible : forceState;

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
        const row = container.querySelector(
            `.recent-notes-row[data-record-id="${recordId}"]`
        );

        if (!row) return;

        const textarea = row.querySelector('.recent-notes-input');
        if (!textarea) return;

        await updateRecentField(recordId, 'notes', textarea.value);
        toggleNotesRow(recordId, false);
    }

    async function updateRecentField(recordId, field, value) {
        const idNum = parseInt(recordId, 10);
        const body = {};

        if (field === 'store_price') {
            body[field] = value == null || value === '' || Number.isNaN(value)
                ? null : Number(value);
        } else if (field === 'consignor_id') {
            body[field] = value == null || value === 'none'
                ? null : parseInt(value, 10);
        } else if (field === 'notes') {
            body[field] = value == null ? '' : String(value);
        } else {
            body[field] = value == null ? null : parseInt(value, 10);
        }

        try {
            const response = await fetch(`${API_BASE}/records/${idNum}`, {
                method: 'PUT',
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body)
            });

            const responseText = await response.text();
            const result = JSON.parse(responseText);

            if (!response.ok) {
                throw new Error(`HTTP ${response.status}: ${result.error || responseText}`);
            }

            if (result.status !== 'success') {
                throw new Error(result.error || 'Backend did not confirm update');
            }

            const rec = recentRecords.find(r => r.id === idNum);

            if (rec) {
                if (field === 'store_price') rec.store_price = body.store_price;
                else if (field === 'consignor_id') rec.consignor_id = body[field];
                else rec[field] = body[field];
            }

            if (field === 'notes') renderRecent();

            showStatus(`Updated #${idNum} ${field.replaceAll('_', ' ')}`, 'success');

        } catch (err) {
            console.error('Update error:', err);
            showStatus(`Update failed for #${idNum}: ${err.message}`, 'error');
        }
    }

    async function deleteRecentRecord(recordId) {
        const idNum = parseInt(recordId, 10);
        const rec = recentRecords.find(r => r.id === idNum);

        const label = rec
            ? `#${idNum} (${rec.artist || 'Unknown'} - ${rec.title || ''})`
            : `#${idNum}`;

        if (!confirm(`Delete ${label}?\n\nThis cannot be undone.`)) return;

        try {
            const response = await fetch(`${API_BASE}/records/${idNum}`, {
                method: 'DELETE',
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' }
            });

            const responseText = await response.text();
            const result = JSON.parse(responseText);

            if (!response.ok) {
                throw new Error(`HTTP ${response.status}: ${result.error || responseText}`);
            }

            if (result.status !== 'success') {
                throw new Error(result.error || 'Backend did not confirm deletion');
            }

            recentRecords = recentRecords.filter(r => r.id !== idNum);
            pricingInProgress.delete(idNum);
            lastPricingInfo.delete(idNum);

            renderRecent();
            await loadRecentRecords();
            loadPurchases();

            showStatus(`Deleted #${idNum}`, 'success');

        } catch (err) {
            console.error('Delete error:', err);
            showStatus(`Delete failed for #${idNum}: ${err.message}`, 'error');
        }
    }

    // ==================== SEARCH INPUT ====================

    function bindSearchInput() {
        const searchInput = document.getElementById('add-search-input');

        if (searchInput) {
            searchInput.addEventListener('keydown', function(e) {
                if (e.key === 'Enter' || e.keyCode === 13) {
                    e.preventDefault();

                    const term = searchInput.value.trim();

                    if (searchResults.length && term === lastSearchTerm) {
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
                const input = document.getElementById('add-search-input');
                if (input && input.value.trim()) window.addRecordsSearch();
            });
        }
    }

    // ==================== DISCOGS SEARCH ====================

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

        resultsDiv.innerHTML =
            '<div style="text-align:center;padding:20px;color:#888;">Searching Discogs...</div>';

        try {
            const response = await fetch(
                `${API_BASE}/api/discogs/search?q=${encodeURIComponent(term)}&format=${encodeURIComponent(formatFilter || 'all')}`,
                {
                    credentials: 'include',
                    headers: { 'Content-Type': 'application/json' }
                }
            );

            const responseText = await response.text();
            const data = JSON.parse(responseText);

            if (!response.ok) {
                throw new Error(`HTTP ${response.status}: ${data.error || responseText}`);
            }

            if (data.status === 'success' && data.results) {
                searchResults = data.results;
                lastSearchTerm = term;

                renderResults(searchResults);

                showStatus(
                    `Found ${searchResults.length} results — press Enter to add the first`,
                    'success'
                );
            } else {
                resultsDiv.innerHTML =
                    '<div style="text-align:center;padding:20px;color:#999;">No results found</div>';

                searchResults = [];
                lastSearchTerm = '';

                showStatus(data.error || 'No results found', 'warning', 8000);
            }

        } catch (err) {
            console.error('Search error:', err);

            resultsDiv.innerHTML =
                '<div style="text-align:center;padding:20px;color:#dc3545;">Error searching</div>';

            searchResults = [];
            lastSearchTerm = '';

            showStatus(`Error searching: ${err.message}`, 'error', 8000);
        }
    };

    window.addRecordsClear = function() {
        document.getElementById('add-search-input').value = '';

        document.getElementById('add-results').innerHTML =
            '<div style="text-align:center;padding:20px;color:#999;">Select a purchase and search Discogs</div>';

        searchResults = [];
        lastSearchTerm = '';

        showStatus('Cleared', 'info');

        const input = document.getElementById('add-search-input');
        if (input) input.focus();
    };

    window.addReloadRecent = function() {
        loadRecentRecords();
    };

    // ==================== SEARCH RESULTS ====================

    function renderResults(results) {
        const resultsDiv = document.getElementById('add-results');

        if (!results || !results.length) {
            resultsDiv.innerHTML =
                '<div style="text-align:center;padding:20px;color:#999;">No results found</div>';
            return;
        }

        let html = '';

        results.forEach((record, idx) => {
            const artist = record.artist || 'Unknown';
            const title = record.title || 'Untitled';
            const catalog = record.catalog_number || '—';
            const image = record.image_url || '';

            const imgHtml = image
                ? `<img src="${image}" style="width:50px;height:50px;object-fit:cover;border-radius:4px;">`
                : '<div style="width:50px;height:50px;background:#e0e0e0;border-radius:4px;display:flex;align-items:center;justify-content:center;">🎵</div>';

            const releaseBadge = record.discogs_id
                ? `<span style="background:#d4edda;color:#155724;font-size:10px;padding:1px 6px;border-radius:4px;margin-left:6px;">Discogs #${record.discogs_id}</span>`
                : '<span style="background:#fff3cd;color:#856404;font-size:10px;padding:1px 6px;border-radius:4px;margin-left:6px;">no release ID</span>';

            html += `
                <div style="display:flex;align-items:center;gap:10px;padding:8px;border-bottom:1px solid #f0f0f0;">
                    <div style="flex:0 0 50px;">${imgHtml}</div>
                    <div style="flex:1;">
                        <div style="font-weight:600;color:#333;font-size:14px;">${artist}${releaseBadge}</div>
                        <div style="color:#666;font-size:13px;">${title}</div>
                        <div style="color:#999;font-size:11px;">Catalog: ${catalog}</div>
                    </div>
                    <button onclick="addRecord(${idx})" style="padding:4px 14px;background:#28a745;color:white;border:0;border-radius:20px;cursor:pointer;font-size:12px;">
                        <i class="fas fa-plus"></i> Add
                    </button>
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
        const usePrevConditions = usePrevCheckbox ? !!usePrevCheckbox.checked : false;

        const template = recentRecords.length ? recentRecords[0] : null;

        const sleeveId = usePrevConditions && template
            ? template.condition_sleeve_id : null;

        const discId = usePrevConditions && template
            ? template.condition_disc_id : null;

        const consignorId = usePrevConditions && template
            ? template.consignor_id : null;

        const formatSelect = document.getElementById('add-search-format');
        const formatName = formatSelect ? formatSelect.value : '';
        const matchedFormat = formats.find(f => f.name.toLowerCase() === formatName);
        const formatId = matchedFormat ? matchedFormat.id : null;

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
            batch_id: parseInt(purchaseId, 10),
            status_id: 1,
            last_seen: new Date().toISOString(),
            discogs_release_id: record.discogs_id || null
        };

        console.log('POST /records payload:', data);

        try {
            const response = await fetch(`${API_BASE}/records`, {
                method: 'POST',
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(data)
            });

            const responseText = await response.text();
            const result = JSON.parse(responseText);

            if (!response.ok) {
                throw new Error(`HTTP ${response.status}: ${result.error || responseText}`);
            }

            if (result.status !== 'success') {
                throw new Error(result.error || 'Backend did not confirm record creation');
            }

            const newId = result.record?.id ?? null;
            const releaseNote = record.discogs_id
                ? ` (Discogs #${record.discogs_id})`
                : ' (no release ID)';

            showStatus(
                `Added #${newId}: ${record.artist} - ${record.title}${releaseNote}`,
                'success'
            );

            searchResults = [];
            lastSearchTerm = '';

            document.getElementById('add-results').innerHTML =
                '<div style="text-align:center;padding:20px;color:#999;">Select a purchase and search Discogs</div>';

            loadPurchases();

            setTimeout(() => {
                const select = document.getElementById('add-purchase-select');
                if (select) select.value = purchaseId;
            }, 100);

            await loadRecentRecords();

            const input = document.getElementById('add-search-input');
            if (input) {
                input.value = '';
                input.focus();
            }

        } catch (err) {
            console.error('Error adding record:', err);
            showStatus(`Error adding record: ${err.message}`, 'error', 10000);
        }
    };

    // ==================== STATUS ====================

    function showStatus(message, type, durationMs) {
        const statusDiv = document.getElementById('add-status');

        if (!statusDiv) {
            console.error('Status element #add-status not found:', message);
            return;
        }

        const colors = {
            success: '#d4edda',
            error: '#f8d7da',
            warning: '#fff3cd',
            info: '#cce5ff'
        };

        const textColors = {
            success: '#155724',
            error: '#721c24',
            warning: '#856404',
            info: '#004085'
        };

        statusDiv.style.display = 'block';
        statusDiv.textContent = message;
        statusDiv.style.background = colors[type] || '#f8f9fa';
        statusDiv.style.color = textColors[type] || '#333';
        statusDiv.style.border = `1px solid ${colors[type] || '#ddd'}`;

        const ms = typeof durationMs === 'number' && durationMs > 0
            ? durationMs : 5000;

        setTimeout(() => {
            statusDiv.style.display = 'none';
        }, ms);
    }

    // ==================== INITIALIZATION ====================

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
        if (searchInput) setTimeout(() => searchInput.focus(), 100);
    };

})();