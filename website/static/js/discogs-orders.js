// ================================================================
// FILE: /static/js/discogs-orders.js
// Discogs Orders tile — self-initializing.
//
// Listens for the `pageChange` event dispatched by app.js after the
// tile's HTML has been injected. When the event reports page ===
// 'discogs', it wires the tile and auto-loads orders.
//
// On load, any item on an order whose status is "Shipped" or
// "Payment Received" is automatically marked as Sold on Discogs
// (records.status_id = 4), provided it's currently Active (status_id = 2).
// A popup lists everything that was auto-marked.
// ================================================================

(function() {
    'use strict';

    const API_BASE = window.location.hostname === 'localhost'
        ? 'http://localhost:5000'
        : 'https://www.pigstylemusic.com';

    // Discogs order statuses that trigger auto-mark-sold on load.
    const AUTO_SOLD_STATUSES = new Set([
        'Shipped',
        'Payment Received'
    ]);

    let discogsOrders = [];
    let discogsCurrentOrderId = null;
    let discogsMarkingIds = new Set();

    // In-flight guard so re-entering the tile while a load is already
    // running doesn't fire a second fetch.
    let discogsLoadInFlight = false;

    // Simple cache so re-entering the tile within 60s doesn't re-hit
    // the Discogs API. Auto-mark-sold is only attempted on a fresh load.
    let discogsLastLoadAt = 0;
    const DISCOGS_CACHE_MS = 60 * 1000;

    // ----------------------------------------------------------------
    // HELPERS
    // ----------------------------------------------------------------

    function getHeaders() {
        const headers = { 'Content-Type': 'application/json' };
        const token = localStorage.getItem('auth_token');
        if (token) headers['Authorization'] = `Bearer ${token}`;
        return headers;
    }

    function escapeHtml(s) {
        if (s === null || s === undefined) return '';
        return String(s)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function formatMoney(v) {
        const n = Number(v);
        if (!isFinite(n)) return '—';
        return '$' + n.toFixed(2);
    }

    function formatDate(s) {
        if (!s) return '—';
        try {
            const d = new Date(s);
            if (isNaN(d.getTime())) return s;
            return d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
        } catch (_) {
            return s;
        }
    }

    function orderBuyer(o) {
        if (!o) return '—';
        return (
            o.buyer_username ||
            o.buyer_name ||
            (o.buyer && (o.buyer.username || o.buyer.name)) ||
            '—'
        );
    }

    function orderTotal(o) {
        if (!o) return '—';
        if (o.total_amount != null) return formatMoney(o.total_amount);
        if (o.total && o.total.value != null) return formatMoney(o.total.value);
        if (typeof o.total === 'number') return formatMoney(o.total);
        return '—';
    }

    function orderDate(o) {
        if (!o) return '—';
        return formatDate(o.created_at || o.created || o.date);
    }

    function orderDateRaw(o) {
        if (!o) return '';
        return o.created_at || o.created || o.date || '';
    }

    function orderIdOf(o) {
        if (!o) return '';
        return o.order_id || o.id || '';
    }

    function itemReleaseLabel(item) {
        return (
            (item.release && item.release.description) ||
            item.title ||
            '—'
        );
    }

    function showDiscogsOrdersStatus(message, type) {
        const el = document.getElementById('discogs-orders-status-msg');
        if (!el) return;
        const colors = {
            info:    { bg: '#e7f3ff', color: '#0d47a1', border: '#b3d9ff' },
            success: { bg: '#e8f5e9', color: '#1b5e20', border: '#a5d6a7' },
            warning: { bg: '#fff8e1', color: '#7a4f01', border: '#ffe082' },
            error:   { bg: '#ffebee', color: '#b71c1c', border: '#ef9a9a' },
        };
        const c = colors[type] || colors.info;
        el.style.display = 'block';
        el.style.background = c.bg;
        el.style.color = c.color;
        el.style.border = `1px solid ${c.border}`;
        el.innerHTML = message;
        if (type === 'success' || type === 'info') {
            setTimeout(() => { el.style.display = 'none'; }, 6000);
        }
    }

    function setLoadInfo(text) {
        const el = document.getElementById('discogs-load-orders-info');
        if (el) el.textContent = text;
    }

    // ----------------------------------------------------------------
    // AUTO-MARK-SOLD POPUP
    // ----------------------------------------------------------------

    function showAutoMarkedPopup(marked) {
        if (!marked || marked.length === 0) return;

        // Build a simple modal overlay listing what was marked.
        const existing = document.getElementById('discogs-automark-popup');
        if (existing) existing.remove();

        const overlay = document.createElement('div');
        overlay.id = 'discogs-automark-popup';
        overlay.style.cssText = `
            position: fixed; inset: 0; background: rgba(0,0,0,0.45);
            z-index: 10000; display: flex; align-items: center; justify-content: center;
            padding: 20px;
        `;

        const rows = marked.map(m => `
            <tr style="border-bottom:1px solid #f0f0f0;">
                <td style="padding:6px 8px; color:#333; font-weight:600;">#${escapeHtml(String(m.record_id))}</td>
                <td style="padding:6px 8px; color:#333;">${escapeHtml(m.label)}</td>
                <td style="padding:6px 8px; color:#666;">${escapeHtml(m.order_id)}</td>
                <td style="padding:6px 8px; color:#666;">${escapeHtml(m.order_status)}</td>
            </tr>
        `).join('');

        overlay.innerHTML = `
            <div style="
                background:white; border-radius:12px; max-width:720px; width:100%;
                max-height:80vh; overflow:hidden; display:flex; flex-direction:column;
                box-shadow:0 10px 40px rgba(0,0,0,0.25);
            ">
                <div style="
                    padding:16px 20px; border-bottom:1px solid #eee;
                    display:flex; justify-content:space-between; align-items:center;
                ">
                    <div style="font-size:16px; font-weight:700; color:#1b5e20;">
                        ✓ ${marked.length} record(s) auto-marked Sold on Discogs
                    </div>
                    <button id="discogs-automark-close"
                            style="background:none; border:none; font-size:22px; cursor:pointer; color:#666; line-height:1;">
                        &times;
                    </button>
                </div>
                <div style="padding:8px 20px 4px; color:#666; font-size:13px;">
                    These items appeared on orders with status
                    <strong>Shipped</strong> or <strong>Payment Received</strong>
                    and were still Active. Their status is now <strong>Sold on Discogs</strong> (status_id = 4).
                </div>
                <div style="overflow-y:auto; padding:0 20px 20px;">
                    <table style="width:100%; border-collapse:collapse; font-size:13px;">
                        <thead>
                            <tr style="background:#f1f3f5; border-bottom:2px solid #dee2e6;">
                                <th style="padding:6px 8px; text-align:left; color:#495057;">Record</th>
                                <th style="padding:6px 8px; text-align:left; color:#495057;">Release</th>
                                <th style="padding:6px 8px; text-align:left; color:#495057;">Order</th>
                                <th style="padding:6px 8px; text-align:left; color:#495057;">Order Status</th>
                            </tr>
                        </thead>
                        <tbody>${rows}</tbody>
                    </table>
                </div>
            </div>
        `;

        document.body.appendChild(overlay);

        const close = () => overlay.remove();
        overlay.addEventListener('click', function(e) {
            if (e.target === overlay) close();
        });
        document.getElementById('discogs-automark-close').addEventListener('click', close);
        document.addEventListener('keydown', function esc(e) {
            if (e.key === 'Escape') {
                document.removeEventListener('keydown', esc);
                close();
            }
        });
    }

    // ----------------------------------------------------------------
    // AUTO-MARK-SOLD LOGIC
    // ----------------------------------------------------------------
    //
    // Walk every loaded order. For orders whose status is in
    // AUTO_SOLD_STATUSES, for each item that has a pigstyle_id and is
    // currently status_id === 2 (Active), POST to the existing
    // mark-sold-on-discogs endpoint.
    //
    // Returns the list of items successfully marked, so the caller can
    // show the popup.
    //
    async function autoMarkSoldForEligibleOrders() {
        const eligibleOrders = discogsOrders.filter(o =>
            AUTO_SOLD_STATUSES.has((o.status || '').trim())
        );

        if (eligibleOrders.length === 0) {
            console.log('🟢 [discogs] No orders with Shipped / Payment Received — nothing to auto-mark.');
            return [];
        }

        const marked = [];

        for (const order of eligibleOrders) {
            const orderId = orderIdOf(order);
            const orderStatus = order.status || '';

            // Some API responses include items inline; others require
            // a per-order fetch. Handle both.
            let items = Array.isArray(order.items) ? order.items : [];

            if (items.length === 0 && orderId) {
                try {
                    const resp = await fetch(
                        `${API_BASE}/api/discogs/orders/${encodeURIComponent(orderId)}`,
                        { credentials: 'include', headers: getHeaders() }
                    );
                    const data = await resp.json();
                    if (resp.ok && data.status === 'success' && data.order) {
                        items = data.order.items || [];
                    }
                } catch (err) {
                    console.warn(`[discogs] Could not fetch items for order ${orderId}:`, err);
                }
            }

            for (const item of items) {
                const pid = item.pigstyle_id;
                if (pid == null) continue;

                // Only mark items still Active. Anything already 3/4/5
                // (Sold / Sold on Discogs / Sold Online) is left alone.
                if (item.record_status_id !== 2) continue;

                if (discogsMarkingIds.has(pid)) continue;
                discogsMarkingIds.add(pid);

                try {
                    const resp = await fetch(`${API_BASE}/api/records/mark-sold-on-discogs`, {
                        method: 'POST',
                        credentials: 'include',
                        headers: getHeaders(),
                        body: JSON.stringify({ record_id: pid })
                    });
                    const text = await resp.text();
                    let data;
                    try { data = JSON.parse(text); } catch (_) { data = null; }

                    if (!resp.ok || !data || data.status !== 'success') {
                        throw new Error((data && data.error) || `HTTP ${resp.status} — ${text.slice(0, 200)}`);
                    }

                    marked.push({
                        record_id: pid,
                        label: itemReleaseLabel(item),
                        order_id: orderId,
                        order_status: orderStatus
                    });

                    // Keep the in-memory item in sync so the order
                    // detail view shows the new badge immediately.
                    item.record_status_id = 4;
                } catch (err) {
                    console.warn(`[discogs] Auto-mark failed for record #${pid} (order ${orderId}):`, err);
                } finally {
                    discogsMarkingIds.delete(pid);
                }
            }
        }

        return marked;
    }

    // ----------------------------------------------------------------
    // ORDERS LOAD / RENDER
    // ----------------------------------------------------------------

    function sortOrdersNewestFirst(orders) {
        // Sort by order date descending. Fall back to original order
        // when dates are missing/unparseable.
        return orders.slice().sort((a, b) => {
            const da = orderDateRaw(a);
            const db = orderDateRaw(b);
            const ta = da ? new Date(da).getTime() : NaN;
            const tb = db ? new Date(db).getTime() : NaN;
            if (isNaN(ta) && isNaN(tb)) return 0;
            if (isNaN(ta)) return 1;
            if (isNaN(tb)) return -1;
            return tb - ta;
        });
    }

    async function discogsLoadOrders() {
        console.log('📥 discogsLoadOrders() called');

        const table = document.getElementById('discogs-orders-table');
        if (!table) {
            console.warn('⚠️ #discogs-orders-table not found — tile not in DOM');
            return;
        }

        if (discogsLoadInFlight) {
            console.log('⏳ discogsLoadOrders: already in flight — skipping');
            return;
        }
        discogsLoadInFlight = true;

        table.innerHTML = '<div style="text-align:center;padding:20px;color:#999;">Loading orders...</div>';
        setLoadInfo('Fetching orders from Discogs...');

        try {
            const resp = await fetch(`${API_BASE}/api/discogs/orders?all=true`, {
                credentials: 'include',
                headers: getHeaders()
            });
            const data = await resp.json();

            if (!resp.ok || data.status !== 'success') {
                throw new Error(data.error || `HTTP ${resp.status}`);
            }

            // Newest first.
            discogsOrders = sortOrdersNewestFirst(data.orders || []);
            discogsLastLoadAt = Date.now();

            renderDiscogsOrders();
            setLoadInfo(`✅ Loaded ${discogsOrders.length} order(s).`);
            showDiscogsOrdersStatus(`✅ Loaded ${discogsOrders.length} order(s).`, 'success');

            // Auto-mark items on Shipped / Payment Received orders.
            setLoadInfo('Checking for eligible items to auto-mark…');
            let marked = [];
            try {
                marked = await autoMarkSoldForEligibleOrders();
            } catch (err) {
                console.error('[discogs] Auto-mark pass failed:', err);
            }

            if (marked.length > 0) {
                setLoadInfo(`✅ Loaded ${discogsOrders.length} order(s) · auto-marked ${marked.length} record(s) sold.`);
                showDiscogsOrdersStatus(
                    `✅ Auto-marked ${marked.length} record(s) as Sold on Discogs.`,
                    'success'
                );
                showAutoMarkedPopup(marked);
            } else {
                setLoadInfo(`✅ Loaded ${discogsOrders.length} order(s).`);
            }

        } catch (err) {
            console.error('Failed to load Discogs orders:', err);
            if (table) {
                table.innerHTML = `<div style="text-align:center;padding:20px;color:#dc3545;">Failed to load orders: ${escapeHtml(err.message)}</div>`;
            }
            setLoadInfo(`❌ ${err.message}`);
            showDiscogsOrdersStatus(`❌ ${escapeHtml(err.message)}`, 'error');
        } finally {
            discogsLoadInFlight = false;
        }
    }

    function renderDiscogsOrders() {
        const table = document.getElementById('discogs-orders-table');
        if (!table) return;

        const statusFilter = (document.getElementById('discogs-orders-status')?.value || '').trim();
        const dateFrom = document.getElementById('discogs-orders-date-from')?.value || '';
        const dateTo = document.getElementById('discogs-orders-date-to')?.value || '';
        const search = (document.getElementById('discogs-orders-search')?.value || '').trim().toLowerCase();

        // Start from a newest-first copy every render.
        let filtered = sortOrdersNewestFirst(discogsOrders);

        if (statusFilter) {
            filtered = filtered.filter(o => (o.status || '') === statusFilter);
        }
        if (dateFrom) {
            filtered = filtered.filter(o => (orderDateRaw(o) || '').slice(0, 10) >= dateFrom);
        }
        if (dateTo) {
            filtered = filtered.filter(o => (orderDateRaw(o) || '').slice(0, 10) <= dateTo);
        }
        if (search) {
            filtered = filtered.filter(o => {
                const buyer = (o.buyer_username || (o.buyer && o.buyer.username) || '').toLowerCase();
                const name = (o.buyer_name || (o.buyer && o.buyer.name) || '').toLowerCase();
                return buyer.includes(search) || name.includes(search);
            });
        }

        if (filtered.length === 0) {
            table.innerHTML = '<div style="text-align:center;padding:20px;color:#999;">No orders match the current filters.</div>';
            return;
        }

        let html = `
            <table style="width:100%; border-collapse: collapse; font-size: 13px;">
                <thead>
                    <tr style="background:#f1f3f5; border-bottom:2px solid #dee2e6;">
                        <th style="padding:8px; text-align:left; color:#495057;">Order</th>
                        <th style="padding:8px; text-align:left; color:#495057;">Buyer</th>
                        <th style="padding:8px; text-align:left; color:#495057;">Date</th>
                        <th style="padding:8px; text-align:left; color:#495057;">Status</th>
                        <th style="padding:8px; text-align:right; color:#495057;">Total</th>
                        <th style="padding:8px; text-align:center; color:#495057;">Items</th>
                        <th style="padding:8px; text-align:center; color:#495057;">Actions</th>
                    </tr>
                </thead>
                <tbody>
        `;

        for (const o of filtered) {
            const buyer = orderBuyer(o);
            const orderId = orderIdOf(o);
            const status = o.status || '—';
            const total = orderTotal(o);
            const items = (o.items || []).length;
            const created = orderDate(o);

            html += `
                <tr style="border-bottom:1px solid #f0f0f0;">
                    <td style="padding:8px; color:#333; font-weight:600;">#${escapeHtml(String(orderId))}</td>
                    <td style="padding:8px; color:#333;">${escapeHtml(buyer)}</td>
                    <td style="padding:8px; color:#666;">${escapeHtml(created)}</td>
                    <td style="padding:8px; color:#333;">${escapeHtml(status)}</td>
                    <td style="padding:8px; text-align:right; color:#0064d2; font-weight:600;">${total}</td>
                    <td style="padding:8px; text-align:center; color:#666;">${items}</td>
                    <td style="padding:8px; text-align:center;">
                        <button data-discogs-view="${escapeHtml(String(orderId))}"
                                style="padding:4px 12px; background:#667eea; color:white; border:none; border-radius:14px; cursor:pointer; font-size:12px; font-weight:600;">
                            View
                        </button>
                    </td>
                </tr>
            `;
        }

        html += '</tbody></table>';
        table.innerHTML = html;
    }

    // ----------------------------------------------------------------
    // ORDER DETAIL
    // ----------------------------------------------------------------

    async function discogsViewOrder(orderId) {
        const section = document.getElementById('discogs-order-items-section');
        const itemsEl = document.getElementById('discogs-order-items');
        const summaryEl = document.getElementById('discogs-order-summary');

        if (!section || !itemsEl) return;

        section.style.display = 'block';
        itemsEl.innerHTML = '<div style="text-align:center;padding:20px;color:#999;">Loading order items...</div>';
        if (summaryEl) summaryEl.textContent = '';

        try {
            const resp = await fetch(`${API_BASE}/api/discogs/orders/${encodeURIComponent(orderId)}`, {
                credentials: 'include',
                headers: getHeaders()
            });
            const data = await resp.json();

            if (!resp.ok || data.status !== 'success') {
                throw new Error(data.error || `HTTP ${resp.status}`);
            }

            const order = data.order || {};
            discogsCurrentOrderId = orderId;

            renderDiscogsOrderItems(order);
        } catch (err) {
            console.error('Failed to load order detail:', err);
            itemsEl.innerHTML = `<div style="text-align:center;padding:20px;color:#dc3545;">Failed to load order: ${escapeHtml(err.message)}</div>`;
        }
    }

    function markSoldButtonHtml(item) {
        const pid = item.pigstyle_id;
        const recStatus = item.record_status_id;

        if (pid == null) {
            return '<span style="color:#999; font-size:11px;">No PigStyle ID</span>';
        }

        if (recStatus === 3 || recStatus === 4 || recStatus === 5) {
            return '<span style="color:#28a745; font-size:11px; font-weight:600;">✓ Sold</span>';
        }

        if (discogsMarkingIds.has(pid)) {
            return `<button disabled
                        style="padding:4px 10px; border-radius:12px; border:1px solid #ddd;
                               background:#f8f9fa; color:#999; font-size:11px; font-weight:600; cursor:wait;">
                        <i class="fas fa-spinner fa-spin"></i>
                    </button>`;
        }

        return `<button data-discogs-mark-sold="${pid}"
                    style="padding:4px 10px; border-radius:12px; border:1px solid #dc3545;
                           background:#dc3545; color:white; font-size:11px; font-weight:700; cursor:pointer;">
                    Mark Sold
                </button>`;
    }

    function renderDiscogsOrderItems(order) {
        const itemsEl = document.getElementById('discogs-order-items');
        const summaryEl = document.getElementById('discogs-order-summary');
        if (!itemsEl) return;

        const items = order.items || [];
        const buyer = orderBuyer(order);
        const total = orderTotal(order);

        if (summaryEl) {
            summaryEl.textContent = `${buyer} · ${items.length} item(s) · ${total}`;
        }

        if (items.length === 0) {
            itemsEl.innerHTML = '<div style="text-align:center;padding:20px;color:#999;">No items on this order.</div>';
            return;
        }

        let html = `
            <table style="width:100%; border-collapse:collapse; font-size:13px;">
                <thead>
                    <tr style="background:#f1f3f5; border-bottom:2px solid #dee2e6;">
                        <th style="padding:6px; text-align:left; color:#495057;">Release</th>
                        <th style="padding:6px; text-align:left; color:#495057;">Condition</th>
                        <th style="padding:6px; text-align:right; color:#495057;">Price</th>
                        <th style="padding:6px; text-align:center; color:#495057;">PigStyle ID</th>
                        <th style="padding:6px; text-align:center; color:#495057;">Status</th>
                        <th style="padding:6px; text-align:center; color:#495057;">Action</th>
                    </tr>
                </thead>
                <tbody>
        `;

        for (const item of items) {
            const release = itemReleaseLabel(item);
            const condition = item.condition || item.media_condition || '—';
            const price = item.price != null ? formatMoney(item.price) : '—';
            const pigId = item.pigstyle_id != null ? item.pigstyle_id : '—';
            const recStatus = item.record_status_id;

            let statusBadge = '<span style="color:#999;">—</span>';
            if (recStatus === 3) {
                statusBadge = '<span style="background:#e8f5e9; color:#1b5e20; padding:2px 8px; border-radius:10px; font-size:11px; font-weight:600;">Sold</span>';
            } else if (recStatus === 4) {
                statusBadge = '<span style="background:#e8f5e9; color:#1b5e20; padding:2px 8px; border-radius:10px; font-size:11px; font-weight:600;">Sold on Discogs</span>';
            } else if (recStatus === 5) {
                statusBadge = '<span style="background:#e8f5e9; color:#1b5e20; padding:2px 8px; border-radius:10px; font-size:11px; font-weight:600;">Sold Online</span>';
            } else if (recStatus === 2) {
                statusBadge = '<span style="background:#e3f2fd; color:#0d47a1; padding:2px 8px; border-radius:10px; font-size:11px; font-weight:600;">Active</span>';
            } else if (recStatus != null) {
                statusBadge = `<span style="background:#eee; color:#333; padding:2px 8px; border-radius:10px; font-size:11px;">${escapeHtml(String(recStatus))}</span>`;
            }

            html += `
                <tr style="border-bottom:1px solid #f0f0f0;">
                    <td style="padding:6px; color:#333;">${escapeHtml(release)}</td>
                    <td style="padding:6px; color:#666;">${escapeHtml(condition)}</td>
                    <td style="padding:6px; text-align:right; color:#0064d2; font-weight:600;">${price}</td>
                    <td style="padding:6px; text-align:center; color:#666;">${escapeHtml(String(pigId))}</td>
                    <td style="padding:6px; text-align:center;">${statusBadge}</td>
                    <td style="padding:6px; text-align:center;">${markSoldButtonHtml(item)}</td>
                </tr>
            `;
        }

        html += '</tbody></table>';
        itemsEl.innerHTML = html;
    }

    function discogsShowAllOrders() {
        const section = document.getElementById('discogs-order-items-section');
        if (section) section.style.display = 'none';
        discogsCurrentOrderId = null;
    }

    function discogsOrdersApplyFilters() {
        renderDiscogsOrders();
    }

    // ----------------------------------------------------------------
    // PER-ITEM MARK SOLD (manual button)
    // ----------------------------------------------------------------

    async function discogsMarkItemSold(pigstyleId) {
        const pid = parseInt(pigstyleId, 10);
        if (!pid || discogsMarkingIds.has(pid)) return;

        discogsMarkingIds.add(pid);

        const orderId = discogsCurrentOrderId;

        try {
            const resp = await fetch(`${API_BASE}/api/records/mark-sold-on-discogs`, {
                method: 'POST',
                credentials: 'include',
                headers: getHeaders(),
                body: JSON.stringify({ record_id: pid })
            });
            const text = await resp.text();
            let data;
            try { data = JSON.parse(text); } catch (_) { data = null; }

            if (!resp.ok || !data || data.status !== 'success') {
                throw new Error((data && data.error) || `HTTP ${resp.status} — ${text.slice(0, 200)}`);
            }

            showDiscogsOrdersStatus(`✅ Record #${pid} marked as sold on Discogs.`, 'success');
        } catch (err) {
            console.error(`Mark sold failed for record #${pid}:`, err);
            showDiscogsOrdersStatus(`❌ Record #${pid}: ${escapeHtml(err.message)}`, 'error');
        } finally {
            discogsMarkingIds.delete(pid);
            if (orderId) {
                discogsViewOrder(orderId);
            }
        }
    }

    // ----------------------------------------------------------------
    // WIRING (idempotent — safe to call on every tile mount)
    // ----------------------------------------------------------------

    function wireTile() {
        if (!document._discogsTileWired) {
            document._discogsTileWired = true;

            document.addEventListener('click', function(e) {
                const viewBtn = e.target.closest('[data-discogs-view]');
                if (viewBtn) {
                    e.preventDefault();
                    const id = viewBtn.getAttribute('data-discogs-view');
                    if (id) discogsViewOrder(id);
                    return;
                }

                const markBtn = e.target.closest('[data-discogs-mark-sold]');
                if (markBtn) {
                    e.preventDefault();
                    const pid = markBtn.getAttribute('data-discogs-mark-sold');
                    if (pid) discogsMarkItemSold(pid);
                    return;
                }
            });

            document.addEventListener('keydown', function(e) {
                if (e.key === 'Enter' && e.target && e.target.id === 'discogs-orders-search') {
                    e.preventDefault();
                    discogsOrdersApplyFilters();
                }
            });
        }
    }

    // Expose inline-handler names used by the tile HTML.
    window.discogsShowAllOrders = discogsShowAllOrders;
    window.discogsOrdersApplyFilters = discogsOrdersApplyFilters;

    // ----------------------------------------------------------------
    // SELF-INIT: listen for the pageChange event that app.js fires
    // after the tile HTML has been injected.
    // ----------------------------------------------------------------

    document.addEventListener('pageChange', function(e) {
        if (!e.detail || e.detail.page !== 'discogs-orders') return;

        console.log('📦 Discogs Orders tile mounted — self-initializing');
        wireTile();

        const fresh = (Date.now() - discogsLastLoadAt) < DISCOGS_CACHE_MS;
        if (!fresh || discogsOrders.length === 0) {
            discogsLoadOrders();
        } else {
            console.log('📦 Using cached orders (' + discogsOrders.length + ')');
            renderDiscogsOrders();
            setLoadInfo(`✅ ${discogsOrders.length} order(s) (cached).`);
        }
    });

    console.log('✅ discogs-orders.js loaded');
})();