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

    // Records that were added with "propose price" ON and are waiting
    // for the user to set both sleeve + disc conditions manually.
    // recordId -> true
    const pendingPriceLookup = new Set();

    // ==================== PRICE SCALING ====================
    // Interpretation A: 6 tiers (Poor/Fair → Mint), 20% to 100% of new price,
    // 16 percentage points per tier.
    // tier index 0 = Poor/Fair (20%), 5 = Mint (100%).
    const PRICE_TIERS = {
        'poor':          0,
        'fair':          0,
        'good':          1,
        'good plus':     1,
        'good+':         1,
        'very good':     2,
        'vg':            2,
        'very good plus': 3,
        'vg+':           3,
        'near mint':     4,
        'nm':            4,
        'mint':          5,
        'm':             5,
    };
    const TIER_PCTS = [20, 36, 52, 68, 84, 100];

    function tierForCondition(cond) {
        if (!cond) return null;
        // Prefer quality_index if your DB provides it (assumed 0..5 or similar)
        if (cond.quality_index !== undefined && cond.quality_index !== null) {
            const qi = Number(cond.quality_index);
            if (!Number.isNaN(qi) && qi >= 0 && qi <= 5) {
                return Math.round(qi);
            }
        }
        const names = [cond.condition_name, cond.display_name]
            .filter(Boolean)
            .map(s => String(s).toLowerCase().trim());
        for (const n of names) {
            if (PRICE_TIERS[n] !== undefined) return PRICE_TIERS[n];
            // try partial
            for (const key of Object.keys(PRICE_TIERS)) {
                if (n.includes(key)) return PRICE_TIERS[key];
            }
        }
        return null;
    }

    // A record's effective tier = worse (lower) of sleeve/disc.
    // Price is derived from the LOWER of the two conditions.
    function effectiveTier(sleeveId, discId) {
        if (!sleeveId || !discId) return null;
        const sleeve = conditions.find(c => String(c.id) === String(sleeveId));
        const disc = conditions.find(c => String(c.id) === String(discId));
        const ts = tierForCondition(sleeve);
        const td = tierForCondition(disc);
        if (ts === null || td === null) return null;
        return Math.min(ts, td);
    }

    function computeProposedPrice(newPrice, tier) {
        if (newPrice === null || newPrice === undefined || tier === null) return null;
        const pct = TIER_PCTS[tier];
        if (pct === undefined) return null;
        return Math.round((Number(newPrice) * pct) / 100 * 100) / 100;
    }

    // ==================== AENT LOOKUP ====================

    // Try exact catno, then catno + '.1' (AENT stores label catno with .1 suffix)
    async function fetchAentRetailPrice(catno) {
        if (!catno) return null;
        const tries = [catno];
        if (!/\.\d+$/.test(catno)) tries.push(catno + '.1');

        for (const term of tries) {
            try {
                const resp = await fetch(
                    `${API_BASE}/api/aent/price?catno=${encodeURIComponent(term)}`,
                    { credentials: 'include', headers: { 'Content-Type': 'application/json' } }
                );
                if (!resp.ok) continue;
                const data = await resp.json();
                if (data.status === 'success' && data.results && data.results.length > 0) {
                    const r = data.results[0];
                    // Use retail (list price) as "new price"
                    if (r.retail !== null && r.retail !== undefined) return Number(r.retail);
                }
            } catch (err) {
                console.warn('AENT lookup error for', term, err);
            }
        }
        return null;
    }

    // Attempt to compute + save a proposed price for a recent record.
    // Returns true if a price was written, false otherwise.
    async function tryProposePriceForRecord(recordId) {
        const rec = recentRecords.find(r => r.id === recordId);
        if (!rec) return false;

        const tier = effectiveTier(rec.condition_sleeve_id, rec.condition_disc_id);
        if (tier === null) {
            // Conditions not complete yet — leave pending
            pendingPriceLookup.add(recordId);
            return false;
        }

        const newPrice = await fetchAentRetailPrice(rec.catalog_number);
        if (newPrice === null) {
            pendingPriceLookup.delete(recordId);
            showStatus(`No AENT match for catalog "${rec.catalog_number || '—'}" — price left blank`, 'warning');
            return false;
        }

        const proposed = computeProposedPrice(newPrice, tier);
        if (proposed === null) {
            pendingPriceLookup.delete(recordId);
            return false;
        }

        // Write to store_price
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
                renderRecent();
                showStatus(
                    `💰 Proposed price for #${recordId}: $${proposed.toFixed(2)} ` +
                    `(AENT new $${newPrice.toFixed(2)} × ${TIER_PCTS[tier]}%)`,
                    'success'
                );
                return true;
            }
        } catch (err) {
            console.error('Error saving proposed price:', err);
        }
        return false;
    }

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
            const pendingBadge = pending
                ? `<span style="color:#856404;background:#fff3cd;font-size:10px;padding:1px 5px;border-radius:4px;margin-left:4px;" title="Waiting for sleeve + disc conditions">⌛</span>`
                : '';
            return `
                <tr data-record-id="${rec.id}" style="border-bottom: 1px solid #f5f5f5;">
                    <td style="padding: 4px 6px; color: #999; font-size: 11px;">#${rec.id}${pendingBadge}</td>
                    <td style="padding: 4px 6px; max-width: 220px;">
                        <div style="font-weight: 600; color: #333; font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">
                            ${rec.artist || 'Unknown'}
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
                    <td style="padding: 4px 6px;">
                        <input type="number" step="0.01" class="recent-price" data-id="${rec.id}"
                            value="${price}"
                            placeholder="no price"
                            style="width: 80px; padding: 3px 6px; border: 1px solid #ddd; border-radius: 4px; font-size: 11px;">
                    </td>
                    <td style="padding: 4px 6px;">
                        <select class="recent-consignor" data-id="${rec.id}"
                            style="padding: 3px 6px; border: 1px solid #ddd; border-radius: 4px; font-size: 11px; min-width: 130px;">
                            ${consignorOptions(rec.consignor_id)}
                        </select>
                    </td>
                    <td style="padding: 4px 6px; text-align: center;">
                        <button class="recent-delete" data-id="${rec.id}" title="Delete record"
                            style="padding: 3px 8px; background: #dc3545; color: white; border: none; border-radius: 4px; cursor: pointer; font-size: 11px;">
                            <i class="fas fa-trash"></i>
                        </button>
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
                        <th style="text-align: center; padding: 4px 6px; font-size: 10px; color: #888; font-weight: 600;">Del</th>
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
    }

    // Called after a condition change on a recent row. If that row is
    // awaiting a price lookup AND both conditions are now set, fire it.
    async function maybeProposePrice(recordId) {
        const idNum = parseInt(recordId, 10);
        if (!pendingPriceLookup.has(idNum)) return;
        const rec = recentRecords.find(r => r.id === idNum);
        if (!rec) return;
        if (!rec.condition_sleeve_id || !rec.condition_disc_id) return;
        await tryProposePriceForRecord(idNum);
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
                showStatus(`Updated #${idNum} ${field}`, 'success');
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

    // ==================== ENTER KEY: SEARCH THEN ADD-FIRST ====================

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
                showStatus('No results found', 'warning');
            }
        } catch (err) {
            console.error('Search error:', err);
            resultsDiv.innerHTML = '<div style="text-align: center; padding: 20px; color: #dc3545;">Error searching</div>';
            searchResults = [];
            lastSearchTerm = '';
            showStatus('Error searching: ' + err.message, 'error');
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

        const usePrevConditions = document.getElementById('add-use-prev-conditions')?.checked || false;
        const proposePrice = document.getElementById('add-propose-price')?.checked || false;

        const template = recentRecords.length > 0 ? recentRecords[0] : null;

        // Conditions: only inherit when checkbox is checked; otherwise null.
        const sleeveId = usePrevConditions && template ? template.condition_sleeve_id : null;
        const discId = usePrevConditions && template ? template.condition_disc_id : null;
        const price = null;
        const consignorId = usePrevConditions && template ? template.consignor_id : null;

        const searchFormatSelect = document.getElementById('add-search-format');
        const formatName = searchFormatSelect ? searchFormatSelect.value : '';
        const matchedFormat = formats.find(f => f.name.toLowerCase() === formatName);
        const formatId = matchedFormat ? matchedFormat.id : null;

        const now = new Date().toISOString();

        const data = {
            artist: record.artist || 'Unknown',
            title: record.title || 'Unknown',
            catalog_number: record.catalog_number || '',
            image_url: record.image_url || '',
            discogs_genre_raw: record.genre_raw || '',
            condition_sleeve_id: sleeveId,
            condition_disc_id: discId,
            store_price: price,
            consignor_id: consignorId,
            format_id: formatId,
            batch_id: parseInt(purchaseId),
            status_id: 1,
            last_seen: now,
            discogs_release_id: record.discogs_id || null
        };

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

                // Reset search UI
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

                // Price proposal handling
                if (proposePrice && newId) {
                    const newRec = recentRecords.find(r => r.id === newId);
                    const hasBothConditions = newRec && newRec.condition_sleeve_id && newRec.condition_disc_id;
                    if (hasBothConditions) {
                        // Immediate lookup (inherited or already-set conditions)
                        await tryProposePriceForRecord(newId);
                    } else {
                        // Defer until user sets both conditions in Recent Additions
                        pendingPriceLookup.add(newId);
                        renderRecent();
                        showStatus(
                            `⏳ #${newId} added — set both Sleeve and Disc conditions to get the AENT-proposed price`,
                            'info'
                        );
                    }
                }

                const searchInput = document.getElementById('add-search-input');
                if (searchInput) {
                    searchInput.value = '';
                    searchInput.focus();
                }
            } else {
                showStatus('❌ Error: ' + (result.error || 'Failed to add'), 'error');
            }
        } catch (err) {
            console.error('Error adding record:', err);
            showStatus('❌ Error: ' + err.message, 'error');
        }
    };

    // ==================== STATUS ====================

    function showStatus(message, type) {
        const statusDiv = document.getElementById('add-status');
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
        setTimeout(() => {
            statusDiv.style.display = 'none';
        }, 5000);
    }

    // ==================== INIT ====================

    window.initAddRecords = async function() {
        console.log('Add Records initialized');
        await loadConditions();
        await loadConsignors();
        await loadFormats();
        loadPurchases();
        await loadRecentRecords();
        bindSearchInput();

        const searchInput = document.getElementById('add-search-input');
        if (searchInput) {
            setTimeout(() => searchInput.focus(), 100);
        }
    };
})();