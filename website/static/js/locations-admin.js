// ================================================================
// FILE: /static/js/locations-admin.js
// Locations admin - tree view, add child, add root, clear records,
// delete location, rename location, with per-location record counts
// and latest last_seen.
//
// NEW: Expandable rows. Clicking the disclosure triangle on any node
// loads and shows the records directly assigned to that location
// (id, artist, title, format name). Uses the existing
// GET /records?location_ids=<id>&status_ids=2 endpoint. No new
// backend endpoints.
//
// Also supports selecting any node (any generation) and posting the
// selected subtree(s) to eBay or Discogs by looping client-side and
// calling the EXISTING single-record endpoints:
//   POST /api/ebay/list
//   POST /api/discogs/create-listing-single
//
// Both posts include the location display string AND location_index.
//
// Records whose barcode starts with "-dupl-" are NEVER posted.
// They are filtered out in fetchPostableRecordsForLeaves().
//
// Backend endpoints used:
//   GET    /api/locations
//   POST   /api/locations
//   PUT    /api/locations/<id>              (rename)
//   PUT    /api/locations/<id>/pricing
//   POST   /api/locations/<id>/clear-records
//   DELETE /api/locations/<id>
//   GET    /records?location_ids=<id>&status_ids=2
//   POST   /api/ebay/list
//   POST   /api/discogs/create-listing-single
// ================================================================

(function() {
    'use strict';

    const API_BASE = window.location.hostname === 'localhost'
        ? 'http://localhost:5000'
        : 'https://www.pigstylemusic.com';

    function getHeaders() {
        const headers = { 'Content-Type': 'application/json' };
        const token = localStorage.getItem('auth_token');
        if (token) headers['Authorization'] = `Bearer ${token}`;
        return headers;
    }

    function showStatus(message, type) {
        const el = document.getElementById('locations-admin-status');
        if (!el) return;
        el.style.display = 'block';
        el.textContent = message;
        el.className = '';
        if (type === 'error') {
            el.style.background = '#fff5f5';
            el.style.color = '#dc3545';
            el.style.border = '1px solid #f5c2c7';
        } else if (type === 'success') {
            el.style.background = '#f0fff4';
            el.style.color = '#28a745';
            el.style.border = '1px solid #c3e6cb';
        } else {
            el.style.background = '#eef4ff';
            el.style.color = '#0d47a1';
            el.style.border = '1px solid #b8d4ff';
        }
    }

    function clearStatus() {
        const el = document.getElementById('locations-admin-status');
        if (!el) return;
        el.style.display = 'none';
        el.textContent = '';
    }

    function escapeHtml(s) {
        if (s === null || s === undefined) return '';
        return String(s)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function sleep(ms) {
        return new Promise(resolve => setTimeout(resolve, ms));
    }

    // ================================================================
    //  POST FILTER: never post -dupl- barcodes
    // ================================================================

    // A record is postable only if its barcode is empty OR does not
    // start with "-dupl-". This mirrors the duplicate-marker convention
    // used in the records table (e.g. "-dupl-220000003419").
    function isPostableRecord(rec) {
        const bc = (rec && rec.barcode ? String(rec.barcode) : '').trim();
        if (!bc) return true;                       // no barcode = fine
        return !bc.toLowerCase().startsWith('-dupl-');
    }

    // ================================================================
    //  SELECTION + EXPAND STATE
    // ================================================================

    let selectedIds = new Set();
    let currentTreeById = {};

    // locationId -> { loading: bool, error: string|null, records: [] }
    const expandedState = new Map();

    let cancelRequested = false;
    let isPosting = false;

    function collectSubtreeIds(node) {
        const ids = [];
        (function walk(n) {
            ids.push(n.id);
            n.children.forEach(walk);
        })(node);
        return ids;
    }

    function findRootsForSelected() {
        const roots = [];
        for (const id of selectedIds) {
            const node = currentTreeById[id];
            if (!node) continue;
            let covered = false;
            let p = node.parent_id;
            while (p) {
                if (selectedIds.has(p)) { covered = true; break; }
                const pn = currentTreeById[p];
                p = pn ? pn.parent_id : null;
            }
            if (!covered) roots.push(node);
        }
        return roots;
    }

    function totalSelectedRecords() {
        let total = 0;
        for (const node of findRootsForSelected()) total += node.subtree_count;
        return total;
    }

    function getSelectedLeafIds() {
        const leafIds = new Set();
        for (const root of findRootsForSelected()) {
            (function collect(n) {
                if (n.children.length === 0) leafIds.add(n.id);
                else n.children.forEach(collect);
            })(root);
        }
        return [...leafIds];
    }

    // ================================================================
    //  TREE BUILD + INDEX
    // ================================================================

    function buildTree(rows) {
        const byId = {};
        rows.forEach(r => {
            byId[r.id] = {
                id: r.id,
                name: r.name,
                display_name: r.display_name || r.name,
                parent_id: r.parent_id,
                parent_name: r.parent_name,
                record_count: r.record_count || 0,
                subtree_count: r.record_count || 0,
                latest_last_seen: r.latest_last_seen || null,
                pricing_markup_percent: r.pricing_markup_percent,
                pricing_price_step: r.pricing_price_step,
                pricing_max_markdown: r.pricing_max_markdown,
                effective_markup: r.effective_markup,
                effective_step: r.effective_step,
                effective_max_markdown: r.effective_max_markdown,
                children: []
            };
        });

        const roots = [];
        rows.forEach(r => {
            const node = byId[r.id];
            if (r.parent_id && byId[r.parent_id]) {
                byId[r.parent_id].children.push(node);
            } else {
                roots.push(node);
            }
        });

        function sortSiblings(nodes) {
            nodes.sort((a, b) =>
                a.display_name.localeCompare(b.display_name, undefined, { numeric: true })
            );
            nodes.forEach(n => sortSiblings(n.children));
        }
        sortSiblings(roots);

        function computeSubtree(nodes) {
            nodes.forEach(n => {
                computeSubtree(n.children);
                n.subtree_count = n.record_count +
                    n.children.reduce((sum, c) => sum + c.subtree_count, 0);
            });
        }
        computeSubtree(roots);

        return roots;
    }

    function countNodes(roots) {
        let total = 0;
        let leaves = 0;
        function walk(nodes) {
            nodes.forEach(n => {
                total++;
                if (n.children.length === 0) leaves++;
                walk(n.children);
            });
        }
        walk(roots);
        return { total, leaves };
    }

    function indexTree(roots) {
        const byId = {};
        function walk(nodes) {
            nodes.forEach(n => {
                byId[n.id] = n;
                walk(n.children);
            });
        }
        walk(roots);
        return byId;
    }

    // ================================================================
    //  PRICE COMPUTATION (per-location effective values)
    // ================================================================

    function computePrice(storePrice, createdAt, pricing) {
        if (!storePrice || storePrice <= 0 || !createdAt) return null;

        if (!pricing ||
            pricing.markup === null || pricing.markup === undefined ||
            pricing.step === null || pricing.step === undefined ||
            pricing.maxMarkdown === null || pricing.maxMarkdown === undefined) {
            throw new Error('Pricing config not resolved for this location');
        }

        let createdDate;
        if (typeof createdAt === 'string') {
            createdDate = new Date(createdAt.split('T')[0].split(' ')[0]);
        } else {
            createdDate = new Date(createdAt);
        }
        if (isNaN(createdDate.getTime())) return null;

        const today = new Date();
        const daysOld = Math.floor((today - createdDate) / (1000 * 60 * 60 * 24));
        const weeksOld = Math.floor(Math.max(0, daysOld) / 7);

        const floor = -Math.abs(pricing.maxMarkdown);
        let markup = pricing.markup - (weeksOld * pricing.step);
        markup = Math.max(floor, markup);

        return Math.round(storePrice * (1 + markup / 100) * 100) / 100;
    }

    function pricingForLocation(locationId) {
        if (!locationId) return null;
        const node = currentTreeById[locationId];
        if (!node) return null;
        return {
            markup: node.effective_markup,
            step: node.effective_step,
            maxMarkdown: node.effective_max_markdown,
        };
    }

    // ================================================================
    //  PRICING EDIT (per-location, inline prompt-based)
    // ================================================================

    window.locationsAdminEditPricing = async function(locationId) {
        if (isPosting) {
            showStatus('⚠️ Cannot edit pricing while posting', 'error');
            return;
        }

        const node = currentTreeById[locationId];
        if (!node) return;

        const curMarkup = node.pricing_markup_percent;
        const curStep = node.pricing_price_step;
        const curMaxMd = node.pricing_max_markdown;
        const effMarkup = node.effective_markup;
        const effStep = node.effective_step;
        const effMaxMd = node.effective_max_markdown;

        const fmtInherit = (raw, eff) => {
            const rawStr = (raw === null || raw === undefined) ? 'inherit' : raw;
            return `${rawStr} (eff: ${(eff === null || eff === undefined) ? '—' : eff})`;
        };

        const promptMarkup = prompt(
            `Initial Markup % for "${node.display_name}".\n` +
            `Leave blank to keep current. Type "clear" to reset to inherit.\n` +
            `Current: ${fmtInherit(curMarkup, effMarkup)}`,
            (curMarkup === null || curMarkup === undefined) ? '' : String(curMarkup)
        );
        if (promptMarkup === null) return;

        const promptStep = prompt(
            `Weekly Step % for "${node.display_name}".\n` +
            `Leave blank to keep current. Type "clear" to reset to inherit.\n` +
            `Current: ${fmtInherit(curStep, effStep)}`,
            (curStep === null || curStep === undefined) ? '' : String(curStep)
        );
        if (promptStep === null) return;

        const promptMax = prompt(
            `Max Markdown % for "${node.display_name}".\n` +
            `Leave blank to keep current. Type "clear" to reset to inherit.\n` +
            `Current: ${fmtInherit(curMaxMd, effMaxMd)}`,
            (curMaxMd === null || curMaxMd === undefined) ? '' : String(curMaxMd)
        );
        if (promptMax === null) return;

        const parseField = (input) => {
            const t = String(input).trim();
            if (t === '') return { mode: 'omit' };
            if (t.toLowerCase() === 'clear' || t.toLowerCase() === 'null') {
                return { mode: 'set', value: null };
            }
            const n = parseFloat(t);
            if (isNaN(n)) return { mode: 'invalid' };
            return { mode: 'set', value: n };
        };

        const m = parseField(promptMarkup);
        const s = parseField(promptStep);
        const x = parseField(promptMax);

        if (m.mode === 'invalid' || s.mode === 'invalid' || x.mode === 'invalid') {
            alert('Invalid number entered. Nothing was changed.');
            return;
        }
        if (s.mode === 'set' && s.value !== null && s.value < 0) {
            alert('Weekly Step must be >= 0. Nothing was changed.');
            return;
        }
        if (x.mode === 'set' && x.value !== null && Math.abs(x.value) > 100) {
            alert('Max Markdown must be between 0 and 100. Nothing was changed.');
            return;
        }

        const payload = {};
        if (m.mode === 'set') payload.pricing_markup_percent = m.value;
        if (s.mode === 'set') payload.pricing_price_step = s.value;
        if (x.mode === 'set') payload.pricing_max_markdown = x.value === null ? null : Math.abs(x.value);

        if (Object.keys(payload).length === 0) {
            return;
        }

        try {
            showStatus('⚙️ Saving location pricing...', 'info');
            const r = await fetch(`${API_BASE}/api/locations/${locationId}/pricing`, {
                method: 'PUT',
                credentials: 'include',
                headers: getHeaders(),
                body: JSON.stringify(payload)
            });
            let body = {};
            try { body = await r.json(); } catch (_) {}
            if (!r.ok || body.status !== 'success') {
                throw new Error(body.error || `HTTP ${r.status}`);
            }
            showStatus(`✅ Pricing updated for "${node.display_name}"`, 'success');
            await loadLocations();
        } catch (err) {
            showStatus(`❌ ${err.message}`, 'error');
        }
    };

    // ================================================================
    //  EXPAND / COLLAPSE
    // ================================================================

    window.locationsAdminToggleExpand = async function(locationId) {
        // Toggle off if already expanded
        if (expandedState.has(locationId)) {
            expandedState.delete(locationId);
            rerenderFromCache();
            return;
        }

        // Set loading state and rerender
        expandedState.set(locationId, { loading: true, error: null, records: [] });
        rerenderFromCache();

        try {
            const url = `${API_BASE}/records?status_ids=2&location_ids=${locationId}&order_by=artist&order_dir=ASC`;
            const r = await fetch(url, {
                credentials: 'include',
                headers: getHeaders()
            });

            let body = {};
            try { body = await r.json(); } catch (_) {}

            if (!r.ok || body.status !== 'success') {
                throw new Error(body.error || `HTTP ${r.status}`);
            }

            const records = (body.records || []).map(rec => ({
                id: rec.id,
                artist: rec.artist || '',
                title: rec.title || '',
                format_name: rec.format_name || '',
                location_index: rec.location_index,
                barcode: rec.barcode || ''
            }));

            expandedState.set(locationId, { loading: false, error: null, records });

            // If the record count on this node differs from what the tree
            // showed, update it so the badge reflects reality.
            const node = currentTreeById[locationId];
            if (node && records.length !== node.record_count) {
                node.record_count = records.length;
                // Note: subtree_count is stale here; we skip recomputation
                // rather than walk the tree. Next full refresh fixes it.
            }

            rerenderFromCache();
        } catch (err) {
            expandedState.set(locationId, { loading: false, error: err.message, records: [] });
            rerenderFromCache();
        }
    };

    function renderExpandedSection(node) {
        const state = expandedState.get(node.id);
        if (!state) return '';

        const indent = 48;

        if (state.loading) {
            return `
                <div style="padding: 8px 8px 8px ${indent}px; font-size: 12px; color: #666; background: #fafbfc; border-bottom: 1px solid #f0f0f0;">
                    ⏳ Loading records…
                </div>
            `;
        }

        if (state.error) {
            return `
                <div style="padding: 8px 8px 8px ${indent}px; font-size: 12px; color: #dc3545; background: #fff5f5; border-bottom: 1px solid #f0f0f0;">
                    ❌ ${escapeHtml(state.error)}
                </div>
            `;
        }

        if (state.records.length === 0) {
            return `
                <div style="padding: 8px 8px 8px ${indent}px; font-size: 12px; color: #999; background: #fafbfc; border-bottom: 1px solid #f0f0f0;">
                    No active records directly assigned to this location.
                </div>
            `;
        }

        const rows = state.records.map(rec => {
            const idx = (rec.location_index !== null && rec.location_index !== undefined)
                ? `<span style="background: #eceff1; padding: 1px 6px; border-radius: 4px; font-size: 10px; color: #455a64; font-weight: 600;">#${rec.location_index}</span>`
                : '';

            const isDupl = (rec.barcode || '').toLowerCase().startsWith('-dupl-');
            const duplBadge = isDupl
                ? `<span title="This record has a duplicate-marker barcode and will NOT be posted to eBay/Discogs"
                          style="background: #fdecea; color: #c62828; padding: 1px 6px; border-radius: 4px; font-size: 10px; font-weight: 600;">🚫 no-post</span>`
                : '';

            return `
                <tr style="border-bottom: 1px solid #f5f5f5;">
                    <td style="padding: 4px 8px; font-size: 11px; color: #666; font-family: monospace; white-space: nowrap;">
                        ${escapeHtml(rec.id)}
                    </td>
                    <td style="padding: 4px 8px; font-size: 12px; color: #333;">
                        ${escapeHtml(rec.artist)}
                    </td>
                    <td style="padding: 4px 8px; font-size: 12px; color: #333;">
                        ${escapeHtml(rec.title)}
                    </td>
                    <td style="padding: 4px 8px; font-size: 11px; color: #555; white-space: nowrap;">
                        ${escapeHtml(rec.format_name)}
                    </td>
                    <td style="padding: 4px 8px; text-align: right;">
                        ${idx}
                        ${duplBadge}
                    </td>
                </tr>
            `;
        }).join('');

        return `
            <div style="padding: 6px 8px 8px ${indent}px; background: #fafbfc; border-bottom: 1px solid #f0f0f0;">
                <table style="width: 100%; border-collapse: collapse;">
                    <thead>
                        <tr style="border-bottom: 1px solid #e0e0e0;">
                            <th style="text-align: left; padding: 4px 8px; font-size: 10px; color: #999; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px;">ID</th>
                            <th style="text-align: left; padding: 4px 8px; font-size: 10px; color: #999; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px;">Artist</th>
                            <th style="text-align: left; padding: 4px 8px; font-size: 10px; color: #999; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px;">Title</th>
                            <th style="text-align: left; padding: 4px 8px; font-size: 10px; color: #999; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px;">Format</th>
                            <th style="text-align: right; padding: 4px 8px; font-size: 10px; color: #999; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px;">Idx</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${rows}
                    </tbody>
                </table>
            </div>
        `;
    }

    // ================================================================
    //  RENDER
    // ================================================================

    function renderPricingBadge(node) {
        const rawM = node.pricing_markup_percent;
        const rawS = node.pricing_price_step;
        const rawX = node.pricing_max_markdown;

        const hasAnyRaw =
            (rawM !== null && rawM !== undefined) ||
            (rawS !== null && rawS !== undefined) ||
            (rawX !== null && rawX !== undefined);

        if (!hasAnyRaw) return '';

        const parts = [];
        if (rawM !== null && rawM !== undefined) parts.push(`+${rawM}%`);
        if (rawS !== null && rawS !== undefined) parts.push(`-${rawS}%/wk`);
        if (rawX !== null && rawX !== undefined) parts.push(`floor -${Math.abs(rawX)}%`);

        if (parts.length === 0) return '';

        return `
            <span title="Set on this location"
                  style="background: #e1f5fe; padding: 1px 8px; border-radius: 10px; font-size: 10px; color: #01579b; font-weight: 600;">
                ${escapeHtml(parts.join(' / '))}
            </span>
        `;
    }

    function renderNode(node, depth) {
        const indent = depth * 20;
        const isParent = node.children.length > 0;
        const isExpanded = expandedState.has(node.id);

        const directCount = node.record_count;
        const subtreeCount = node.subtree_count;

        const latestSeen = node.latest_last_seen
            ? String(node.latest_last_seen).split('T')[0]
            : null;

        const canDelete = directCount === 0 && node.children.length === 0;
        const deleteDisabledAttr = canDelete ? '' : 'disabled';
        const deleteTitle = canDelete
            ? 'Delete this location'
            : (directCount > 0
                ? `Cannot delete: ${directCount} record(s) assigned`
                : 'Cannot delete: has child locations');

        const deleteBg = canDelete ? '#dc3545' : '#ccc';
        const deleteCursor = canDelete ? 'pointer' : 'not-allowed';
        const deleteColor = canDelete ? 'white' : '#666';

        const ids = collectSubtreeIds(node);
        const allSelected = ids.length > 0 && ids.every(id => selectedIds.has(id));
        const anySelected = ids.some(id => selectedIds.has(id));

        // Disclosure triangle: always clickable (even on empty leaves)
        const canExpand = true;
        const triangle = canExpand
            ? `<button onclick="locationsAdminToggleExpand(${node.id})"
                       title="${isExpanded ? 'Collapse' : 'Expand and show records at this location'}"
                       style="background: transparent; border: none; cursor: pointer; padding: 0 4px; font-size: 12px; color: ${isExpanded ? '#007bff' : '#999'}; line-height: 1;">
                    ${isExpanded ? '▼' : '▶'}
               </button>`
            : '';

        let countBadge = '';
        if (isParent) {
            if (subtreeCount === 0) {
                countBadge = `
                    <span style="background: #e9ecef; padding: 1px 8px; border-radius: 10px; font-size: 10px; color: #666;">
                        0 records
                    </span>
                `;
            } else {
                const directPart = directCount > 0 ? `${directCount} here` : '';
                const subtreePart = `${subtreeCount} total`;
                countBadge = `
                    <span style="background: #e3f2fd; padding: 1px 8px; border-radius: 10px; font-size: 10px; color: #0d47a1; font-weight: 600;">
                        ${directPart ? directPart + ' · ' : ''}${subtreePart}
                    </span>
                `;
            }
        } else {
            if (directCount > 0) {
                countBadge = `
                    <span style="background: #e8f5e9; padding: 1px 8px; border-radius: 10px; font-size: 10px; color: #1b5e20; font-weight: 600;">
                        ${directCount} record${directCount === 1 ? '' : 's'}
                    </span>
                `;
            } else {
                countBadge = `
                    <span style="background: #f5f5f5; padding: 1px 8px; border-radius: 10px; font-size: 10px; color: #999;">
                        empty
                    </span>
                `;
            }
        }

        let seenBadge = '';
        if (latestSeen) {
            seenBadge = `
                <span title="Most recent last_seen for records at this location"
                      style="background: #fff3e0; padding: 1px 8px; border-radius: 10px; font-size: 10px; color: #e65100; font-weight: 600;">
                    🕒 ${escapeHtml(latestSeen)}
                </span>
            `;
        } else {
            seenBadge = `
                <span title="No last_seen recorded"
                      style="background: #f5f5f5; padding: 1px 8px; border-radius: 10px; font-size: 10px; color: #999;">
                    🕒 —
                </span>
            `;
        }

        const pricingBadge = renderPricingBadge(node);

        let html = `
            <div data-loc-id="${node.id}"
                 style="padding: 6px 8px 6px ${8 + indent}px; border-bottom: 1px solid #f0f0f0; display: flex; align-items: center; gap: 8px; background: ${anySelected ? '#f0f8ff' : 'transparent'};">
                ${triangle}
                <input type="checkbox"
                       ${allSelected ? 'checked' : ''}
                       onchange="locationsAdminToggleSelect(${node.id})"
                       style="cursor: pointer; width: 15px; height: 15px; margin: 0;">
                <span style="font-size: 14px; color: ${isParent ? '#333' : '#888'};">
                    ${isParent ? '📦' : '📍'}
                </span>
                <span style="font-weight: ${isParent ? '600' : '400'}; color: #333; font-size: 13px;">
                    ${escapeHtml(node.display_name)}
                </span>
                ${isParent ? `
                    <span style="background: #e9ecef; padding: 1px 8px; border-radius: 10px; font-size: 10px; color: #666;">
                        ${node.children.length} child${node.children.length === 1 ? '' : 'ren'}
                    </span>
                ` : ''}
                ${countBadge}
                ${seenBadge}
                ${pricingBadge}
                <span style="margin-left: auto; color: #999; font-size: 11px; font-family: monospace;">
                    id=${node.id}
                </span>
                <button onclick="locationsAdminRename(${node.id})"
                        title="Rename this location"
                        style="padding: 2px 10px; background: #17a2b8; color: white; border: none; border-radius: 4px; cursor: pointer; font-size: 11px; font-weight: 600;">
                    ✏️ Rename
                </button>
                <button onclick="locationsAdminEditPricing(${node.id})"
                        title="Edit pricing for this location (blank = keep, 'clear' = reset to inherit)"
                        style="padding: 2px 10px; background: #6f42c1; color: white; border: none; border-radius: 4px; cursor: pointer; font-size: 11px; font-weight: 600;">
                    ⚙️ Pricing
                </button>
                <button onclick="locationsAdminAddChild(${node.id})"
                        title="Add a child under this location"
                        style="padding: 2px 10px; background: #28a745; color: white; border: none; border-radius: 4px; cursor: pointer; font-size: 11px; font-weight: 600;">
                    + Child
                </button>
                <button onclick="locationsAdminClearRecords(${node.id})"
                        title="Set location_id = NULL for every record at this location and all its descendants"
                        style="padding: 2px 10px; background: #ffc107; color: #333; border: none; border-radius: 4px; cursor: pointer; font-size: 11px; font-weight: 600;">
                    Clear
                </button>
                <button onclick="${canDelete ? `locationsAdminDelete(${node.id})` : ''}"
                        ${deleteDisabledAttr}
                        title="${escapeHtml(deleteTitle)}"
                        style="padding: 2px 10px; background: ${deleteBg}; color: ${deleteColor}; border: none; border-radius: 4px; cursor: ${deleteCursor}; font-size: 11px; font-weight: 600;">
                    Delete
                </button>
            </div>
        `;

        // Expanded section for THIS node
        if (isExpanded) {
            html += renderExpandedSection(node);
        }

        // Render children
        node.children.forEach(child => {
            html += renderNode(child, depth + 1);
        });

        return html;
    }

    function updateSelectionUI() {
        const infoEl = document.getElementById('locations-admin-selection-info');
        if (infoEl) {
            const count = selectedIds.size;
            const records = totalSelectedRecords();
            infoEl.textContent = count === 0
                ? 'No locations selected'
                : `${count} location${count === 1 ? '' : 's'} selected · ${records} record${records === 1 ? '' : 's'}`;
        }

        const ebayBtn = document.getElementById('locations-admin-post-ebay');
        const discogsBtn = document.getElementById('locations-admin-post-discogs');
        const clearBtn = document.getElementById('locations-admin-clear-selection');
        const cancelBtn = document.getElementById('locations-admin-cancel-post');

        const disabled = selectedIds.size === 0;
        if (ebayBtn) {
            ebayBtn.disabled = disabled || isPosting;
            ebayBtn.style.opacity = (disabled || isPosting) ? '0.5' : '1';
            ebayBtn.style.cursor = (disabled || isPosting) ? 'not-allowed' : 'pointer';
            ebayBtn.style.display = isPosting ? 'none' : 'inline-block';
        }
        if (discogsBtn) {
            discogsBtn.disabled = disabled || isPosting;
            discogsBtn.style.opacity = (disabled || isPosting) ? '0.5' : '1';
            discogsBtn.style.cursor = (disabled || isPosting) ? 'not-allowed' : 'pointer';
            discogsBtn.style.display = isPosting ? 'none' : 'inline-block';
        }
        if (clearBtn) {
            clearBtn.disabled = disabled || isPosting;
            clearBtn.style.opacity = (disabled || isPosting) ? '0.5' : '1';
            clearBtn.style.cursor = (disabled || isPosting) ? 'not-allowed' : 'pointer';
            clearBtn.style.display = isPosting ? 'none' : 'inline-block';
        }
        if (cancelBtn) {
            cancelBtn.style.display = isPosting ? 'inline-block' : 'none';
            cancelBtn.disabled = !isPosting;
            cancelBtn.textContent = cancelRequested ? '⏹️ Cancelling…' : '⏹️ Cancel Posting';
        }
    }

    async function loadLocations() {
        const treeEl = document.getElementById('locations-admin-tree');
        if (!treeEl) return;

        treeEl.innerHTML = '<div style="text-align: center; padding: 30px; color: #999; font-size: 13px;">Loading locations...</div>';

        try {
            const response = await fetch(`${API_BASE}/api/locations`, {
                credentials: 'include',
                headers: getHeaders()
            });

            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }

            const data = await response.json();

            if (data.status !== 'success') {
                throw new Error(data.error || 'API returned non-success');
            }

            const rows = data.locations || [];
            const roots = buildTree(rows);
            currentTreeById = indexTree(roots);

            selectedIds = new Set([...selectedIds].filter(id => currentTreeById[id]));

            // Drop expand state for locations that no longer exist
            for (const id of [...expandedState.keys()]) {
                if (!currentTreeById[id]) expandedState.delete(id);
            }

            const { total, leaves } = countNodes(roots);

            const countEl = document.getElementById('locations-admin-count');
            const rootsEl = document.getElementById('locations-admin-roots');
            const leavesEl = document.getElementById('locations-admin-leaves');
            if (countEl) countEl.textContent = total;
            if (rootsEl) rootsEl.textContent = roots.length;
            if (leavesEl) leavesEl.textContent = leaves;

            if (roots.length === 0) {
                treeEl.innerHTML = '<div style="text-align: center; padding: 30px; color: #999;">No locations found.</div>';
                updateSelectionUI();
                return;
            }

            let html = '';
            roots.forEach(r => {
                html += renderNode(r, 0);
            });
            treeEl.innerHTML = html;

            updateSelectionUI();
            clearStatus();

        } catch (err) {
            console.error('Failed to load locations:', err);
            treeEl.innerHTML = `
                <div style="text-align: center; padding: 30px; color: #dc3545; font-size: 13px;">
                    ❌ Failed to load: ${escapeHtml(err.message)}
                </div>
            `;
            showStatus(`❌ ${err.message}`, 'error');
        }
    }

    async function addLocation(parentId) {
        let parentLabel = 'as a root location';
        if (parentId) {
            const parentNode = currentTreeById[parentId];
            const parentName = parentNode
                ? parentNode.display_name
                : `location #${parentId}`;
            parentLabel = `under ${parentName}`;
        }

        const name = prompt(`Enter name for new location (${parentLabel}):`);
        if (!name || !name.trim()) return;

        try {
            const response = await fetch(`${API_BASE}/api/locations`, {
                method: 'POST',
                credentials: 'include',
                headers: getHeaders(),
                body: JSON.stringify({
                    name: name.trim(),
                    parent_id: parentId || null
                })
            });

            const data = await response.json();

            if (data.status === 'success') {
                showStatus(`✅ Created "${data.location.display_name}"`, 'success');
                await loadLocations();
            } else {
                showStatus(`❌ ${data.error || 'Failed to create location'}`, 'error');
            }
        } catch (err) {
            showStatus(`❌ ${err.message}`, 'error');
        }
    }

    async function renameLocation(locationId) {
        if (isPosting) {
            showStatus('⚠️ Cannot rename while posting', 'error');
            return;
        }

        const node = currentTreeById[locationId];
        if (!node) return;

        const newName = prompt(
            `Rename "${node.display_name}".\n\n` +
            `Enter the new leaf name (not the parent prefix):`,
            node.name
        );
        if (newName === null) return;

        const trimmed = newName.trim();
        if (!trimmed) {
            showStatus('❌ Name cannot be empty', 'error');
            return;
        }
        if (trimmed === node.name) {
            return;
        }

        try {
            showStatus('✏️ Renaming location...', 'info');
            const r = await fetch(`${API_BASE}/api/locations/${locationId}`, {
                method: 'PUT',
                credentials: 'include',
                headers: getHeaders(),
                body: JSON.stringify({ name: trimmed })
            });

            let body = {};
            try { body = await r.json(); } catch (_) {}

            if (!r.ok || body.status !== 'success') {
                throw new Error(body.error || `HTTP ${r.status}`);
            }

            showStatus(`✅ Renamed to "${body.location.display_name}"`, 'success');
            await loadLocations();
        } catch (err) {
            showStatus(`❌ ${err.message}`, 'error');
        }
    }

    async function clearRecords(locationId) {
        const node = currentTreeById[locationId];
        const displayName = node ? node.display_name : `location #${locationId}`;

        if (!confirm(
            `Clear all records at "${displayName}" and all its sub-locations?\n\n` +
            `This sets location_id = NULL on those records. The records themselves are not deleted.`
        )) return;

        try {
            const response = await fetch(`${API_BASE}/api/locations/${locationId}/clear-records`, {
                method: 'POST',
                credentials: 'include',
                headers: getHeaders()
            });

            const data = await response.json();

            if (data.status === 'success') {
                showStatus(`✅ Cleared ${data.cleared} record(s) from "${displayName}"`, 'success');
                // Any location in the subtree may now be empty; clear expand cache for all
                const node = currentTreeById[locationId];
                if (node) {
                    collectSubtreeIds(node).forEach(id => expandedState.delete(id));
                }
                await loadLocations();
            } else {
                showStatus(`❌ ${data.error || 'Failed to clear records'}`, 'error');
            }
        } catch (err) {
            showStatus(`❌ ${err.message}`, 'error');
        }
    }

    async function deleteLocation(locationId) {
        const node = currentTreeById[locationId];
        const displayName = node ? node.display_name : `location #${locationId}`;

        if (node && (node.record_count > 0 || node.children.length > 0)) {
            showStatus(
                node.record_count > 0
                    ? `❌ Cannot delete "${displayName}": ${node.record_count} record(s) assigned.`
                    : `❌ Cannot delete "${displayName}": has child locations.`,
                'error'
            );
            return;
        }

        if (!confirm(`Delete "${displayName}"?`)) return;

        try {
            const response = await fetch(`${API_BASE}/api/locations/${locationId}`, {
                method: 'DELETE',
                credentials: 'include',
                headers: getHeaders()
            });

            const data = await response.json();

            if (data.status === 'success') {
                showStatus(`✅ Deleted "${displayName}"`, 'success');
                expandedState.delete(locationId);
                await loadLocations();
            } else {
                showStatus(`❌ ${data.error || 'Failed to delete location'}`, 'error');
            }
        } catch (err) {
            showStatus(`❌ ${err.message}`, 'error');
        }
    }

    // ================================================================
    //  SELECTION HANDLERS
    // ================================================================

    window.locationsAdminToggleSelect = function(locationId) {
        const node = currentTreeById[locationId];
        if (!node) return;

        const ids = collectSubtreeIds(node);
        const allSelected = ids.every(id => selectedIds.has(id));

        if (allSelected) {
            ids.forEach(id => selectedIds.delete(id));
        } else {
            ids.forEach(id => selectedIds.add(id));
        }

        rerenderFromCache();
    };

    window.locationsAdminClearSelection = function() {
        selectedIds.clear();
        rerenderFromCache();
    };

    window.locationsAdminCancelPost = function() {
        if (isPosting) {
            cancelRequested = true;
            updateSelectionUI();
            showStatus('⏹️ Cancelling… will stop after the current record finishes.', 'error');
        }
    };

    function rerenderFromCache() {
        const treeEl = document.getElementById('locations-admin-tree');
        if (!treeEl) return;
        const roots = Object.values(currentTreeById).filter(n => !n.parent_id || !currentTreeById[n.parent_id]);
        roots.sort((a, b) => a.display_name.localeCompare(b.display_name, undefined, { numeric: true }));
        let html = '';
        roots.forEach(r => { html += renderNode(r, 0); });
        treeEl.innerHTML = html;
        updateSelectionUI();
    }

    // ================================================================
    //  POST SELECTED - client-side loop, existing endpoints
    // ================================================================

    // Collects records from all leaf locations, de-duplicated by id,
    // and EXCLUDES any record whose barcode starts with "-dupl-".
    // The number of excluded records is returned alongside the list so
    // the caller can surface it in the summary.
    async function fetchPostableRecordsForLeaves(leafIds) {
        const allRecords = [];
        const seenIds = new Set();
        let skippedDupl = 0;

        for (const locId of leafIds) {
            const url = `${API_BASE}/records?status_ids=2&visible_only=true&hide_consigned=true&location_ids=${locId}`;
            const r = await fetch(url, {
                credentials: 'include',
                headers: getHeaders()
            });
            if (!r.ok) throw new Error(`Failed to fetch records for location ${locId} (HTTP ${r.status})`);
            const d = await r.json();
            if (d.status !== 'success') throw new Error(d.error || `API error for location ${locId}`);

            for (const rec of (d.records || [])) {
                if (seenIds.has(rec.id)) continue;
                if (!isPostableRecord(rec)) {
                    skippedDupl++;
                    continue;
                }
                seenIds.add(rec.id);
                allRecords.push(rec);
            }
        }

        return { records: allRecords, skippedDupl };
    }

    async function postSelectedToEbay() {
        if (isPosting) return;

        const leafIds = getSelectedLeafIds();
        if (leafIds.length === 0) {
            showStatus('⚠️ No leaf locations selected', 'error');
            return;
        }

        if (!confirm(
            `Post records from ${selectedIds.size} selected location(s) to eBay?\n\n` +
            `This will resolve to ${leafIds.length} leaf location(s).\n\n` +
            `Records with "-dupl-" barcodes will be skipped.\n\n` +
            `Continue?`
        )) return;

        const statusPrefix = '🛒 eBay:';
        isPosting = true;
        cancelRequested = false;
        updateSelectionUI();

        try {
            showStatus(`${statusPrefix} Loading records from ${leafIds.length} leaf location(s)...`, 'info');
            const { records, skippedDupl } = await fetchPostableRecordsForLeaves(leafIds);

            if (records.length === 0) {
                showStatus(
                    `${statusPrefix} No eligible records found in selected locations.` +
                    (skippedDupl > 0 ? ` (${skippedDupl} skipped: -dupl- barcode)` : ''),
                    'error'
                );
                return;
            }

            let success = 0;
            let failed = 0;
            let skipped = 0;
            const errors = [];

            for (let i = 0; i < records.length; i++) {
                if (cancelRequested) {
                    skipped = records.length - i;
                    break;
                }

                const rec = records[i];
                const pricing = pricingForLocation(rec.location_id);

                let price = null;
                try {
                    price = computePrice(rec.store_price, rec.created_at, pricing);
                } catch (err) {
                    failed++;
                    errors.push(`Record #${rec.id}: ${err.message}`);
                    continue;
                }

                if (!price) {
                    failed++;
                    errors.push(`Record #${rec.id}: cannot compute price`);
                    continue;
                }

                showStatus(
                    `${statusPrefix} ${i + 1}/${records.length} — posting #${rec.id} (${rec.artist || 'Unknown'} - ${rec.title || 'Unknown'}) @ $${price.toFixed(2)}`,
                    'info'
                );

                try {
                    const r = await fetch(`${API_BASE}/api/ebay/list`, {
                        method: 'POST',
                        credentials: 'include',
                        headers: getHeaders(),
                        body: JSON.stringify({
                            record_id: rec.id,
                            price: price,
                            quantity: 1,
                            location: rec.location_display || rec.location_name || '',
                            location_index: rec.location_index !== undefined && rec.location_index !== null
                                ? rec.location_index
                                : null
                        })
                    });

                    let body = {};
                    try { body = await r.json(); } catch (_) {}

                    if (r.ok && body.status === 'success') {
                        success++;
                    } else {
                        failed++;
                        errors.push(`Record #${rec.id}: ${body.error || body.message || `HTTP ${r.status}`}`);
                    }
                } catch (err) {
                    failed++;
                    errors.push(`Record #${rec.id}: ${err.message}`);
                }

                if (i < records.length - 1 && !cancelRequested) {
                    await sleep(1000);
                }
            }

            const cancelled = cancelRequested;
            let summary;
            if (cancelled) {
                summary = `${statusPrefix} ⏹️ Cancelled. ✅ ${success} posted, ❌ ${failed} failed, ${skipped} skipped.`;
            } else {
                summary = `${statusPrefix} done. ✅ ${success} posted, ❌ ${failed} failed.`;
            }
            if (skippedDupl > 0) {
                summary += ` 🚫 ${skippedDupl} skipped (-dupl- barcode).`;
            }

            showStatus(
                errors.length > 0
                    ? `${summary} First error: ${errors[0]}`
                    : summary,
                (failed > 0 || cancelled) ? 'error' : 'success'
            );

        } catch (err) {
            showStatus(`${statusPrefix} ❌ ${err.message}`, 'error');
        } finally {
            isPosting = false;
            cancelRequested = false;
            updateSelectionUI();
        }
    }

    async function postSelectedToDiscogs() {
        if (isPosting) return;

        const leafIds = getSelectedLeafIds();
        if (leafIds.length === 0) {
            showStatus('⚠️ No leaf locations selected', 'error');
            return;
        }

        if (!confirm(
            `Post records from ${selectedIds.size} selected location(s) to Discogs?\n\n` +
            `This will resolve to ${leafIds.length} leaf location(s).\n\n` +
            `Records with "-dupl-" barcodes will be skipped.\n\n` +
            `Continue?`
        )) return;

        const statusPrefix = '📀 Discogs:';
        isPosting = true;
        cancelRequested = false;
        updateSelectionUI();

        try {
            showStatus(`${statusPrefix} Loading records from ${leafIds.length} leaf location(s)...`, 'info');
            const { records, skippedDupl } = await fetchPostableRecordsForLeaves(leafIds);

            if (records.length === 0) {
                showStatus(
                    `${statusPrefix} No eligible records found in selected locations.` +
                    (skippedDupl > 0 ? ` (${skippedDupl} skipped: -dupl- barcode)` : ''),
                    'error'
                );
                return;
            }

            let success = 0;
            let failed = 0;
            let skipped = 0;
            const errors = [];

            for (let i = 0; i < records.length; i++) {
                if (cancelRequested) {
                    skipped = records.length - i;
                    break;
                }

                const rec = records[i];
                const pricing = pricingForLocation(rec.location_id);

                let price = null;
                try {
                    price = computePrice(rec.store_price, rec.created_at, pricing);
                } catch (err) {
                    failed++;
                    errors.push(`Record #${rec.id}: ${err.message}`);
                    continue;
                }

                if (!price) {
                    failed++;
                    errors.push(`Record #${rec.id}: cannot compute price`);
                    continue;
                }

                showStatus(
                    `${statusPrefix} ${i + 1}/${records.length} — posting #${rec.id} (${rec.artist || 'Unknown'} - ${rec.title || 'Unknown'}) @ $${price.toFixed(2)}`,
                    'info'
                );

                const payload = {
                    record: {
                        id: rec.id,
                        artist: rec.artist || 'Unknown',
                        title: rec.title || 'Unknown',
                        catalog_number: rec.catalog_number || '',
                        media_condition: rec.disc_condition_name || 'Very Good Plus (VG+)',
                        sleeve_condition: rec.sleeve_condition_name || 'Very Good Plus (VG+)',
                        price: price,
                        notes: rec.notes || '',
                        location: rec.location_display || rec.location_name || '',
                        location_index: rec.location_index !== undefined && rec.location_index !== null
                            ? rec.location_index
                            : null,
                        discogs_release_id: rec.discogs_release_id || null,
                        format_id: rec.format_id || null
                    }
                };

                try {
                    const r = await fetch(`${API_BASE}/api/discogs/create-listing-single`, {
                        method: 'POST',
                        credentials: 'include',
                        headers: getHeaders(),
                        body: JSON.stringify(payload)
                    });

                    let body = {};
                    try { body = await r.json(); } catch (_) {}

                    if (r.ok && body.success) {
                        success++;
                    } else {
                        failed++;
                        errors.push(`Record #${rec.id}: ${body.error || body.message || `HTTP ${r.status}`}`);
                    }
                } catch (err) {
                    failed++;
                    errors.push(`Record #${rec.id}: ${err.message}`);
                }

                if (i < records.length - 1 && !cancelRequested) {
                    await sleep(3000);
                }
            }

            const cancelled = cancelRequested;
            let summary;
            if (cancelled) {
                summary = `${statusPrefix} ⏹️ Cancelled. ✅ ${success} posted, ❌ ${failed} failed, ${skipped} skipped.`;
            } else {
                summary = `${statusPrefix} done. ✅ ${success} posted, ❌ ${failed} failed.`;
            }
            if (skippedDupl > 0) {
                summary += ` 🚫 ${skippedDupl} skipped (-dupl- barcode).`;
            }

            showStatus(
                errors.length > 0
                    ? `${summary} First error: ${errors[0]}`
                    : summary,
                (failed > 0 || cancelled) ? 'error' : 'success'
            );

        } catch (err) {
            showStatus(`${statusPrefix} ❌ ${err.message}`, 'error');
        } finally {
            isPosting = false;
            cancelRequested = false;
            updateSelectionUI();
        }
    }

    // ================================================================
    //  PUBLIC API
    // ================================================================

    window.locationsAdminRefresh = function() {
        loadLocations();
    };

    window.locationsAdminAddChild = function(parentId) {
        addLocation(parentId);
    };

    window.locationsAdminAddRoot = function() {
        addLocation(null);
    };

    window.locationsAdminRename = function(locationId) {
        renameLocation(locationId);
    };

    window.locationsAdminClearRecords = function(locationId) {
        clearRecords(locationId);
    };

    window.locationsAdminDelete = function(locationId) {
        deleteLocation(locationId);
    };

    window.locationsAdminPostEbay = function() {
        postSelectedToEbay();
    };

    window.locationsAdminPostDiscogs = function() {
        postSelectedToDiscogs();
    };

    window.initLocationsAdmin = async function() {
        console.log('🗺️ Locations admin initialized');
        selectedIds = new Set();
        expandedState.clear();
        cancelRequested = false;
        isPosting = false;
        loadLocations();
    };

})();