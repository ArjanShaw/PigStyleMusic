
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
    const pricingInProgress = new Set();
    const lastPricingInfo = new Map();
    let priceAllRunning = false;
    let lastPricingReport = [];

    function qualityIndexForCondition(cond) {
        if (!cond) return null;

        if (cond.quality_index !== undefined && cond.quality_index !== null) {
            const qi = Number(cond.quality_index);
            if (Number.isInteger(qi) && qi >= 0 &&
                qi < PRICE_PCT_BY_QUALITY_INDEX.length) {
                return qi;
            }
        }

        const abbr = String(cond.abbreviation || '').trim().toUpperCase();
        const abbrMap = {
            'M': 0, 'NM': 1, 'VG+': 2, 'VG': 3,
            'G+': 4, 'G': 5, 'F': 6, 'P': 7
        };

        return abbrMap[abbr] !== undefined ? abbrMap[abbr] : null;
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

        const dollars = Math.floor(v);
        const lower = dollars + 0.99;
        const upper = dollars + 1.99;

        const dLower = Math.abs(v - lower);
        const dUpper = Math.abs(v - upper);

        if (dLower < dUpper) return Math.round(lower * 100) / 100;

        return Math.round(upper * 100) / 100;
    }

    function computeProposedPrice(newPrice, qi) {
        if (qi === null || qi === undefined) {
            throw new Error('Cannot calculate price: condition quality index is missing');
        }

        const pct = PRICE_PCT_BY_QUALITY_INDEX[qi];

        if (pct === undefined) {
            throw new Error(`Invalid quality index: ${qi}`);
        }

        if (newPrice === null || newPrice === undefined || newPrice === '') {
            throw new Error('AENT did not provide a retail price');
        }

        const retail = Number(newPrice);

        if (!Number.isFinite(retail) || retail <= 0) {
            throw new Error(`Invalid AENT retail price: ${newPrice}`);
        }

        const scaled = Math.round(retail * pct) / 100;
        const rounded = roundTo99(scaled);

        if (rounded === null) {
            throw new Error(`Calculated price is invalid: ${scaled}`);
        }

        return rounded;
    }

    function profitPct(finalPrice, cost) {
        if (finalPrice === null || finalPrice === undefined ||
            cost === null || cost === undefined) return null;

        const c = Number(cost);
        const p = Number(finalPrice);

        if (!Number.isFinite(c) || !Number.isFinite(p) || c <= 0 || p <= 0) {
            return null;
        }

        return ((p - c) / p) * 100;
    }

    // ==================== AENT LOOKUP ====================

    async function fetchAentRetailPrice(catno, upc) {
        const attempts = [];
        const cleanUpc = String(upc || '').trim();
        const cleanCatno = String(catno || '').trim();

        if (cleanUpc) {
            attempts.push({
                label: `UPC ${cleanUpc}`,
                url: `${API_BASE}/api/aent/price?upc=${encodeURIComponent(cleanUpc)}`
            });
        }

        if (cleanCatno) {
            attempts.push({
                label: `Catalog ${cleanCatno}`,
                url: `${API_BASE}/api/aent/price?catno=${encodeURIComponent(cleanCatno)}`
            });

            if (!/\.\d+$/.test(cleanCatno)) {
                attempts.push({
                    label: `Catalog ${cleanCatno}.1`,
                    url: `${API_BASE}/api/aent/price?catno=${encodeURIComponent(cleanCatno + '.1')}`
                });
            }
        }

        const diagnostics = [];

        if (attempts.length === 0) {
            return {
                success: false,
                reason: 'Missing identifiers: record has no UPC/barcode or catalog number',
                diagnostics
            };
        }

        let matchedWithoutRetail = null;

        for (const attempt of attempts) {
            const detail = {
                identifier: attempt.label,
                url: attempt.url,
                httpStatus: null,
                response: null,
                result: null
            };

            diagnostics.push(detail);

            try {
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
                    detail.response = responseText;
                    detail.result = 'Invalid JSON response';
                    console.error(`❌ ${attempt.label}: invalid JSON`, responseText);
                    continue;
                }

                if (!resp.ok) {
                    detail.result = `HTTP ${resp.status}: ${data.error || responseText}`;
                    console.error(`❌ ${attempt.label}: ${detail.result}`);

                    if (resp.status === 409) {
                        return {
                            success: false,
                            reason: `AENT catalog unavailable: ${data.error || 'HTTP 409'}`,
                            diagnostics
                        };
                    }

                    continue;
                }

                if (data.status !== 'success') {
                    detail.result = `API returned status "${data.status}": ${data.error || 'No error detail'}`;
                    console.error(`❌ ${attempt.label}: ${detail.result}`);
                    continue;
                }

                if (!Array.isArray(data.results)) {
                    detail.result = 'API response is missing the results array';
                    console.error(`❌ ${attempt.label}: ${detail.result}`);
                    continue;
                }

                if (data.results.length === 0) {
                    detail.result = 'No AENT match';
                    console.log(`No match: ${attempt.label}`);
                    continue;
                }

                const r = data.results[0];
                const retail = r.retail === null || r.retail === undefined
                    ? null : Number(r.retail);
                const wholesale = r.wholesale === null || r.wholesale === undefined
                    ? null : Number(r.wholesale);

                detail.match = {
                    artist: r.artist,
                    title: r.title,
                    catno: r.catno,
                    upc: r.upc,
                    retail: r.retail,
                    wholesale: r.wholesale
                };

                if (retail !== null && (!Number.isFinite(retail) || retail <= 0)) {
                    detail.result = `AENT returned invalid retail price: ${r.retail}`;
                    console.error(`❌ ${attempt.label}: ${detail.result}`);
                    continue;
                }

                if (retail === null) {
                    matchedWithoutRetail = {
                        identifier: attempt.label,
                        match: detail.match
                    };
                    detail.result = 'AENT match found, but retail price is missing';
                    console.warn(`⚠️ ${attempt.label}: match has no retail price`);
                    continue;
                }

                if (wholesale !== null && !Number.isFinite(wholesale)) {
                    detail.result = `AENT returned invalid wholesale price: ${r.wholesale}`;
                    console.error(`❌ ${attempt.label}: ${detail.result}`);
                    continue;
                }

                detail.result = 'MATCH: retail price found';

                console.log(`✅ AENT match via ${attempt.label}`, {
                    artist: r.artist,
                    title: r.title,
                    catno: r.catno,
                    retail,
                    wholesale
                });

                return {
                    success: true,
                    price: retail,
                    cost: wholesale,
                    match: detail.match,
                    matchedBy: attempt.label,
                    diagnostics
                };

            } catch (err) {
                detail.result = `Network/request error: ${err.message || String(err)}`;
                console.error(`❌ ${attempt.label}:`, err);
            }
        }

        if (matchedWithoutRetail) {
            return {
                success: false,
                reason: `AENT match found via ${matchedWithoutRetail.identifier}, but it has no retail price`,
                match: matchedWithoutRetail.match,
                diagnostics
            };
        }

        const reasons = diagnostics.map(d =>
            `${d.identifier}: ${d.result || 'No result'}`
        );

        return {
            success: false,
            reason: reasons.length
                ? `No usable AENT price. ${reasons.join(' | ')}`
                : 'No AENT lookup attempts were made',
            diagnostics
        };
    }

    // ==================== PER-RECORD PRICING ====================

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
            if (!rec.condition_sleeve_id) {
                throw new Error('Missing sleeve condition');
            }

            if (!rec.condition_disc_id) {
                throw new Error('Missing disc condition');
            }

            const qi = effectiveQualityIndex(
                rec.condition_sleeve_id,
                rec.condition_disc_id
            );

            if (qi === null) {
                throw new Error(
                    'Could not determine quality index from sleeve/disc conditions. ' +
                    'Check condition IDs and quality_index values.'
                );
            }

            report.qualityIndex = qi;
            report.qualityPercent = PRICE_PCT_BY_QUALITY_INDEX[qi];

            const lookup = await fetchAentRetailPrice(
                rec.catalog_number,
                rec.barcode
            );

            report.diagnostics = lookup.diagnostics || [];

            if (!lookup.success) {
                throw new Error(lookup.reason || 'AENT lookup failed without a reason');
            }

            report.aentRetail = lookup.price;
            report.aentWholesale = lookup.cost;
            report.matchedBy = lookup.matchedBy;
            report.match = lookup.match;

            const proposed = computeProposedPrice(lookup.price, qi);
            report.proposedPrice = proposed;

            const pct = profitPct(proposed, lookup.cost);

            console.log(`💰 Record #${recordId}: proposed price $${proposed.toFixed(2)}`);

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
                    `Save returned HTTP ${resp.status}, but response was not valid JSON: ${responseText}`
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
            console.error(`❌ Pricing failed for record #${recordId}:`, err);
        } finally {
            pricingInProgress.delete(recordId);
            renderRecent();
        }

        return report;
    }

    // ==================== PRICING REPORT ====================

    function renderPricingReport(reports, purchaseId) {
        let panel = document.getElementById('add-pricing-report');

        if (!panel) {
            panel = document.createElement('div');
            panel.id = 'add-pricing-report';

            const progress = document.getElementById('add-price-progress');
            if (progress && progress.parentNode) {
                progress.parentNode.insertBefore(panel, progress.nextSibling);
            } else {
                const status = document.getElementById('add-status');
                if (status && status.parentNode) {
                    status.parentNode.insertBefore(panel, status.nextSibling);
                } else {
                    document.body.appendChild(panel);
                }
            }
        }

        const priced = reports.filter(r => r.status === 'PRICED').length;
        const failed = reports.length - priced;

        const rows = reports.map(r => {
            const detail = r.status === 'PRICED'
                ? `AENT retail $${Number(r.aentRetail).toFixed(2)}; ` +
                  `quality ${r.qualityPercent}%; saved $${Number(r.proposedPrice).toFixed(2)}`
                : r.reason;

            const match = r.match
                ? `${r.match.artist || ''} - ${r.match.title || ''} (${r.match.catno || ''})`
                : '';

            const attempts = (r.diagnostics || []).map(d =>
                `${d.identifier}: HTTP ${d.httpStatus === null ? '—' : d.httpStatus}; ${d.result || ''}`
            ).join('\n');

            return `
                <tr style="border-bottom:1px solid #ddd;">
                    <td style="padding:6px;">#${r.id}</td>
                    <td style="padding:6px;">${escapeHtml(r.artist)} - ${escapeHtml(r.title)}</td>
                    <td style="padding:6px;color:${r.status === 'PRICED' ? '#155724' : '#721c24'};font-weight:bold;">
                        ${r.status}
                    </td>
                    <td style="padding:6px;">${r.proposedPrice !== null ? '$' + Number(r.proposedPrice).toFixed(2) : '—'}</td>
                    <td style="padding:6px;white-space:pre-wrap;min-width:250px;">
                        ${escapeHtml(detail)}
                        ${match ? `<div style="color:#666;font-size:11px;margin-top:4px;">Match: ${escapeHtml(match)}</div>` : ''}
                        ${attempts ? `<details style="margin-top:5px;"><summary>Lookup attempts</summary><pre style="white-space:pre-wrap;font-size:10px;">${escapeHtml(attempts)}</pre></details>` : ''}
                    </td>
                </tr>
            `;
        }).join('');

        panel.innerHTML = `
            <div style="border:1px solid #ccc;border-radius:6px;padding:12px;margin:12px 0;background:#fff;">
                <div style="font-weight:bold;font-size:15px;margin-bottom:8px;">
                    Batch #${purchaseId} pricing report
                </div>
                <div style="margin-bottom:10px;">
                    <span style="color:#155724;font-weight:bold;">${priced} priced</span>
                    &nbsp;|&nbsp;
                    <span style="color:#721c24;font-weight:bold;">${failed} failed</span>
                    &nbsp;|&nbsp;
                    ${reports.length} total records
                </div>
                <div style="overflow-x:auto;">
                    <table style="width:100%;border-collapse:collapse;font-size:12px;">
                        <thead>
                            <tr style="background:#f1f1f1;text-align:left;">
                                <th style="padding:6px;">ID</th>
                                <th style="padding:6px;">Record</th>
                                <th style="padding:6px;">Result</th>
                                <th style="padding:6px;">Price</th>
                                <th style="padding:6px;">Explanation</th>
                            </tr>
                        </thead>
                        <tbody>${rows}</tbody>
                    </table>
                </div>
                <button type="button" id="add-pricing-copy-report"
                    style="margin-top:10px;padding:7px 12px;cursor:pointer;">
                    Copy full diagnostic report
                </button>
            </div>
        `;

        const copyButton = document.getElementById('add-pricing-copy-report');

        if (copyButton) {
            copyButton.addEventListener('click', async () => {
                const text = reports.map(r => {
                    const lines = [
                        `#${r.id} ${r.artist} - ${r.title}`,
                        `Result: ${r.status}`,
                        `Reason: ${r.reason}`,
                        `UPC: ${r.barcode || '(missing)'}`,
                        `Catalog: ${r.catalog_number || '(missing)'}`,
                        `AENT retail: ${r.aentRetail ?? '(none)'}`,
                        `AENT wholesale: ${r.aentWholesale ?? '(none)'}`,
                        `Quality index: ${r.qualityIndex ?? '(none)'}`,
                        `Quality percentage: ${r.qualityPercent ?? '(none)'}`,
                        `Proposed price: ${r.proposedPrice ?? '(none)'}`,
                        `Matched by: ${r.matchedBy || '(none)'}`,
                        `Match: ${JSON.stringify(r.match || null)}`,
                        'Lookup attempts:'
                    ];

                    (r.diagnostics || []).forEach(d => {
                        lines.push(
                            `  ${d.identifier}: HTTP ${d.httpStatus}; ${d.result}; ` +
                            `response=${JSON.stringify(d.response)}`
                        );
                    });

                    return lines.join('\n');
                }).join('\n\n------------------------------\n\n');

                try {
                    await navigator.clipboard.writeText(text);
                    showStatus('Full pricing report copied to clipboard', 'success', 5000);
                } catch (err) {
                    console.error('Clipboard copy failed:', err);
                    console.log('FULL PRICING REPORT:\n' + text);
                    showStatus('Clipboard unavailable. Full report is in the browser console.', 'warning', 8000);
                }
            });
        }

        console.group(`AENT pricing report — batch #${purchaseId}`);
        console.table(reports.map(r => ({
            id: r.id,
            artist: r.artist,
            title: r.title,
            status: r.status,
            price: r.proposedPrice,
            reason: r.reason
        })));
        reports.forEach(r => {
            if (r.status !== 'PRICED') {
                console.group(`Failed record #${r.id}`);
                console.error(r.reason);
                console.log('Lookup diagnostics:', r.diagnostics);
                console.groupEnd();
            }
        });
        console.groupEnd();
    }

    function escapeHtml(value) {
        return String(value === null || value === undefined ? '' : value)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    // ==================== PRICE ALL (BATCH) ====================

    function setPriceProgress(current, total) {
        const wrap = document.getElementById('add-price-progress');
        const bar = document.getElementById('add-price-progress-bar');
        const text = document.getElementById('add-price-progress-text');

        if (!wrap || !bar || !text) return;

        if (total <= 0) {
            wrap.style.display = 'none';
            return;
        }

        wrap.style.display = 'block';
        const pct = Math.round((current / total) * 100);
        bar.style.width = pct + '%';
        text.textContent = `Pricing… ${current} / ${total}`;
    }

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

        const reportPanel = document.getElementById('add-pricing-report');
        if (reportPanel) reportPanel.remove();

        showStatus(`⏳ Loading batch #${purchaseId}…`, 'info', 30000);

        let batchRecords = [];

        try {
            const resp = await fetch(
                `${API_BASE}/records?batch_id=${encodeURIComponent(purchaseId)}&status_ids=1,2&order_by=id&order_dir=ASC&limit=1000`,
                {
                    credentials: 'include',
                    headers: { 'Content-Type': 'application/json' }
                }
            );

            const responseText = await resp.text();
            let data;

            try {
                data = JSON.parse(responseText);
            } catch (err) {
                throw new Error(
                    `Batch request returned HTTP ${resp.status} with invalid JSON: ${responseText}`
                );
            }

            if (!resp.ok) {
                throw new Error(
                    `Batch request failed: HTTP ${resp.status}: ${data.error || responseText}`
                );
            }

            if (data.status !== 'success') {
                throw new Error(data.error || `Backend returned status ${data.status}`);
            }

            if (!Array.isArray(data.records)) {
                throw new Error('Backend response does not contain a records array');
            }

            batchRecords = data.records;

        } catch (err) {
            console.error('Could not load batch:', err);
            showStatus(`❌ Could not load batch #${purchaseId}: ${err.message}`, 'error', 15000);
            priceAllRunning = false;

            if (btn) {
                btn.disabled = false;
                btn.innerHTML = '<i class="fas fa-dollar-sign"></i> Price All with AENT';
            }

            return;
        }

        if (batchRecords.length === 0) {
            showStatus(`Batch #${purchaseId} contains no records matching status IDs 1 or 2.`, 'warning', 10000);
            priceAllRunning = false;

            if (btn) {
                btn.disabled = false;
                btn.innerHTML = '<i class="fas fa-dollar-sign"></i> Price All with AENT';
            }

            return;
        }

        console.log(`Starting AENT pricing for all ${batchRecords.length} records in batch #${purchaseId}`);

        lastPricingReport = [];
        setPriceProgress(0, batchRecords.length);

        showStatus(
            `⏳ Pricing all ${batchRecords.length} records in batch #${purchaseId}…`,
            'info',
            300000
        );

        try {
            for (let i = 0; i < batchRecords.length; i++) {
                const rec = batchRecords[i];

                setPriceProgress(i, batchRecords.length);

                console.group(`Pricing record ${i + 1}/${batchRecords.length}: #${rec.id}`);

                let report;

                try {
                    report = await priceOneRecord(rec);
                } catch (err) {
                    // Defensive catch: even an unexpected programming error
                    // must produce a visible report entry.
                    report = {
                        id: rec.id,
                        artist: rec.artist || 'Unknown',
                        title: rec.title || '',
                        status: 'FAILED',
                        reason: `Unexpected pricing exception: ${err.stack || err.message || String(err)}`,
                        diagnostics: [],
                        proposedPrice: null
                    };

                    console.error('Unexpected pricing exception:', err);
                }

                lastPricingReport.push(report);

                console.log('Record result:', report);
                console.groupEnd();

                setPriceProgress(i + 1, batchRecords.length);
            }

        } finally {
            setPriceProgress(batchRecords.length, batchRecords.length);
            setTimeout(() => setPriceProgress(0, 0), 1500);

            priceAllRunning = false;

            if (btn) {
                btn.disabled = false;
                btn.innerHTML = '<i class="fas fa-dollar-sign"></i> Price All with AENT';
            }
        }

        const successCount = lastPricingReport.filter(r => r.status === 'PRICED').length;
        const failCount = lastPricingReport.length - successCount;

        renderPricingReport(lastPricingReport, purchaseId);

        let msg = `💰 Priced ${successCount} of ${lastPricingReport.length} record(s) in batch #${purchaseId}`;

        if (failCount > 0) {
            msg += ` — ${failCount} failed. See the detailed pricing report below.`;
        }

        showStatus(msg, failCount > 0 ? 'warning' : 'success', 15000);

        // Refresh records after pricing so displayed prices match the database.
        await loadRecentRecords();
    };

    // ==================== AENT CATALOG REFRESH ====================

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

            if (!resp.ok) {
                throw new Error(`HTTP ${resp.status}: ${data.error || responseText}`);
            }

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

        showStatus('⏳ Downloading AENT catalog (~1-3 min)…', 'info', 300000);

        try {
            const resp = await fetch(`${API_BASE}/api/aent/refresh-catalog`, {
                method: 'POST',
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' }
            });

            const responseText = await resp.text();
            const data = JSON.parse(responseText);

            if (!resp.ok) {
                throw new Error(`HTTP ${resp.status}: ${data.error || responseText}`);
            }

            if (data.status !== 'success') {
                throw new Error(data.error || 'Unknown catalog refresh error');
            }

            showStatus(
                `✅ AENT catalog refreshed (${Math.round(data.size_bytes / (1024 * 1024))} MB) at ${data.refreshed_at}`,
                'success',
                8000
            );

            await loadAentCatalogStatus();

        } catch (err) {
            console.error('Catalog refresh error:', err);
            showStatus(`❌ Catalog refresh error: ${err.message}`, 'error', 15000);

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

                    const count = p.record_count !== undefined
                        ? ` (${p.record_count} records)` : '';

                    opt.textContent = `#${p.id} - ${p.seller_name || 'Unknown'}${count}`;
                    select.appendChild(opt);
                });

                if (currentValue && purchases.some(p => p.id == currentValue)) {
                    select.value = currentValue;
                }

                document.getElementById('add-purchase-info').textContent =
                    `${purchases.length} purchases loaded`;
            } else {
                throw new Error(data.error || 'Backend did not return success');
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

                console.log(`📀 Loaded ${conditions.length} conditions:`,
                    conditions.map(c => `${c.abbreviation}(qi=${c.quality_index})`).join(', '));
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

                select.innerHTML = '<option value="">All Formats</option>' + formats.map(f =>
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
                throw new Error(data.error || 'Could not load users');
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

            if (!response.ok) throw new Error(`HTTP ${response.status}`);

            const data = await response.json();

            if (data.status === 'success') {
                recentRecords = data.records || [];

                console.log(
                    `📀 Loaded ${recentRecords.length} recent records (newest id: ${recentRecords[0]?.id ?? 'none'})`
                );

                renderRecent();
            } else {
                throw new Error(data.error || 'Could not load recent records');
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
            container.innerHTML =
                '<div style="text-align: center; padding: 10px; color: #999;">No records added yet</div>';
            return;
        }

        const rows = recentRecords.map(rec => {
            const price = (rec.store_price !== null && rec.store_price !== undefined)
                ? Number(rec.store_price).toFixed(2)
                : '';

            const pricing = pricingInProgress.has(rec.id);

            const hasNotes = rec.notes && rec.notes.trim() !== '';
            const notesDot = hasNotes
                ? '<span title="Has notes" style="display:inline-block;width:6px;height:6px;background:#007bff;border-radius:50%;margin-left:4px;"></span>'
                : '';

            const info = lastPricingInfo.get(rec.id);
            let profitBadge = '';

            if (info && info.profitPct !== null && info.profitPct !== undefined) {
                const cls = info.profitPct < 30 ? '#f8d7da' : '#d4edda';
                const fg = info.profitPct < 30 ? '#721c24' : '#155724';

                profitBadge =
                    `<span style="display:inline-block;margin-left:4px;color:${fg};background:${cls};font-size:9px;padding:1px 4px;border-radius:3px;">${info.profitPct.toFixed(0)}%</span>`;
            }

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
                        style="width: 80px; padding: 3px 6px; border: 1px solid #ddd; border-radius: 4px; font-size: 11px;">${profitBadge}`;
            }

            const rowBg = pricing ? 'background:#fff8e1;' : '';

            return `
                <tr data-record-id="${rec.id}" style="border-bottom: 1px solid #f5f5f5; ${rowBg}">
                    <td style="padding: 4px 6px; color: #999; font-size: 11px;">#${rec.id}</td>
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
            });
        });

        container.querySelectorAll('.recent-disc').forEach(el => {
            el.addEventListener('change', async () => {
                await updateRecentField(el.dataset.id, 'condition_disc_id', el.value || null);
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

            const responseText = await response.text();
            const result = JSON.parse(responseText);

            if (!response.ok) {
                throw new Error(`HTTP ${response.status}: ${result.error || responseText}`);
            }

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
                    renderRecent();
                }
            } else {
                throw new Error(result.error || 'Backend did not confirm update');
            }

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

            if (result.status === 'success') {
                recentRecords = recentRecords.filter(r => r.id !== idNum);
                pricingInProgress.delete(idNum);
                lastPricingInfo.delete(idNum);

                renderRecent();
                await loadRecentRecords();
                loadPurchases();

                showStatus(`🗑️ Deleted #${idNum}`, 'success');
            } else {
                throw new Error(result.error || 'Backend did not confirm deletion');
            }

        } catch (err) {
            console.error('Delete error:', err);
            showStatus(`Delete failed for #${idNum}: ${err.message}`, 'error');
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
        resultsDiv.innerHTML =
            '<div style="text-align: center; padding: 20px; color: #888;">Searching Discogs...</div>';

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

                const formatLabel =
                    formatFilter && formatFilter !== 'all' ? ` [${formatFilter}]` : '';

                showStatus(
                    `Found ${searchResults.length} results${formatLabel} — press Enter to add the first`,
                    'success'
                );
            } else {
                resultsDiv.innerHTML =
                    '<div style="text-align: center; padding: 20px; color: #999;">No results found</div>';

                searchResults = [];
                lastSearchTerm = '';

                showStatus(data.error || 'No results found', 'warning', 8000);
            }

        } catch (err) {
            console.error('Search error:', err);

            resultsDiv.innerHTML =
                '<div style="text-align: center; padding: 20px; color: #dc3545;">Error searching</div>';

            searchResults = [];
            lastSearchTerm = '';

            showStatus('Error searching: ' + err.message, 'error', 8000);
        }
    };

    window.addRecordsClear = function() {
        document.getElementById('add-search-input').value = '';

        document.getElementById('add-results').innerHTML =
            '<div style="text-align: center; padding: 20px; color: #999;">Select a purchase and search Discogs</div>';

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
            resultsDiv.innerHTML =
                '<div style="text-align: center; padding: 20px; color: #999;">No results found</div>';
            return;
        }

        let html = '';

        results.forEach((record, idx) => {
            const artist = record.artist || 'Unknown';
            const title = record.title || 'Untitled';
            const catalog = record.catalog_number || '—';
            const image = record.image_url || '';
            const hasReleaseId = !!record.discogs_id;

            const imgHtml = image
                ? `<img src="${image}" style="width:50px;height:50px;object-fit:cover;border-radius:4px;">`
                : `<div style="width:50px;height:50px;background:#e0e0e0;border-radius:4px;display:flex;align-items:center;justify-content:center;font-size:20px;color:#bbb;">🎵</div>`;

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
        const usePrevConditions = usePrevCheckbox ? !!usePrevCheckbox.checked : false;

        const template = recentRecords.length > 0 ? recentRecords[0] : null;

        const sleeveId = (usePrevConditions && template) ? template.condition_sleeve_id : null;
        const discId = (usePrevConditions && template) ? template.condition_disc_id : null;
        const consignorId = (usePrevConditions && template) ? template.consignor_id : null;

        console.log('📀 addRecord: flags and resolved fields:', {
            usePrevConditions,
            template_id: template ? template.id : null,
            template_sleeve: template ? template.condition_sleeve_id : null,
            template_disc: template ? template.condition_disc_id : null,
            resolved_sleeve: sleeveId,
            resolved_disc: discId,
            resolved_consignor: consignorId,
            catalog_number: record.catalog_number,
            barcode: record.barcode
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

            const responseText = await response.text();
            const result = JSON.parse(responseText);

            if (!response.ok) {
                throw new Error(`HTTP ${response.status}: ${result.error || responseText}`);
            }

            if (result.status === 'success') {
                const newId = result.record?.id ?? null;
                const releaseNote = record.discogs_id
                    ? ` (Discogs #${record.discogs_id})`
                    : ' (no release ID)';

                showStatus(
                    `✅ Added #${newId}: ${record.artist} - ${record.title}${releaseNote}`,
                    'success'
                );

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

                const searchInput = document.getElementById('add-search-input');

                if (searchInput) {
                    searchInput.value = '';
                    searchInput.focus();
                }

            } else {
                throw new Error(result.error || 'Backend did not confirm record creation');
            }

        } catch (err) {
            console.error('Error adding record:', err);
            showStatus('❌ Error adding record: ' + err.message, 'error', 10000);
        }
    };

    // ==================== STATUS ====================

    function showStatus(message, type, durationMs) {
        const statusDiv = document.getElementById('add-status');

        if (!statusDiv) {
            console.error('Status element #add-status not found:', message);
            return;
        }

        statusDiv.style.display = 'block';
        statusDiv.textContent = message;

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

        statusDiv.style.background = colors[type] || '#f8f9fa';
        statusDiv.style.color = textColors[type] || '#333';
        statusDiv.style.border = `1px solid ${colors[type] || '#ddd'}`;

        const ms = (typeof durationMs === 'number' && durationMs > 0)
            ? durationMs : 5000;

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
