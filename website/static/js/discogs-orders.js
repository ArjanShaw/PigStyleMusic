// ================================================================
// FILE: /static/js/discogs-orders.js
// Discogs Orders tile — self-contained, loads orders on demand
// ================================================================

(function() {
    'use strict';

    const API_BASE = window.location.hostname === 'localhost'
        ? 'http://localhost:5000'
        : 'https://www.pigstylemusic.com';

    let discogsOrders = [];
    let discogsCurrentOrderId = null;
    let discogsMarkingIds = new Set();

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

    function orderIdOf(o) {
        if (!o) return '';
        return o.order_id || o.id || '';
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
    // ORDERS LOAD / RENDER
    // ----------------------------------------------------------------

    window.discogsLoadOrders = async function() {
        console.log('📥 discogsLoadOrders() called');

        const table = document.getElementById('discogs-orders-table');
        const btn = document.getElementById('discogs-load-orders-btn');

        if (!table) {
            console.warn('⚠️ #discogs-orders-table not found — tile not in DOM yet');
            return;
        }

        table.innerHTML = '<div style="text-align:center;padding:20px;color:#999;">Loading orders...</div>';
        if (btn) {
            btn.disabled = true;
            btn.textContent = '⏳ Loading...';
        }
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

            discogsOrders = data.orders || [];
            renderDiscogsOrders();

            setLoadInfo(`✅ Loaded ${discogsOrders.length} order(s).`);
            showDiscogsOrdersStatus(`✅ Loaded ${discogsOrders.length} order(s).`, 'success');
        } catch (err) {
            console.error('Failed to load Discogs orders:', err);
            if (table) {
                table.innerHTML = `<div style="text-align:center;padding:20px;color:#dc3545;">Failed to load orders: ${escapeHtml(err.message)}</div>`;
            }
            setLoadInfo(`❌ ${err.message}`);
            showDiscogsOrdersStatus(`❌ ${escapeHtml(err.message)}`, 'error');
        } finally {
            if (btn) {
                btn.disabled = false;
                btn.textContent = '📥 Load Orders';
            }
        }
    };

    window.discogsLoadOrdersClick = function() {
        window.discogsLoadOrders();
    };

    function renderDiscogsOrders() {
        const table = document.getElementById('discogs-orders-table');
        if (!table) return;

        const statusFilter = (document.getElementById('discogs-orders-status')?.value || '').trim();
        const dateFrom = document.getElementById('discogs-orders-date-from')?.value || '';
        const dateTo = document.getElementById('discogs-orders-date-to')?.value || '';
        const search = (document.getElementById('discogs-orders-search')?.value || '').trim().toLowerCase();

        let filtered = discogsOrders.slice();

        if (statusFilter) {
            filtered = filtered.filter(o => (o.status || '') === statusFilter);
        }
        if (dateFrom) {
            filtered = filtered.filter(o => (o.created_at || o.created || '').slice(0, 10) >= dateFrom);
        }
        if (dateTo) {
            filtered = filtered.filter(o => (o.created_at || o.created || '').slice(0, 10) <= dateTo);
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

    window.discogsViewOrder = async function(orderId) {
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
    };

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
            const release = item.release?.description || item.title || '—';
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

    window.discogsShowAllOrders = function() {
        const section = document.getElementById('discogs-order-items-section');
        if (section) section.style.display = 'none';
        discogsCurrentOrderId = null;
    };

    window.discogsOrdersApplyFilters = function() {
        renderDiscogsOrders();
    };

    // ----------------------------------------------------------------
    // PER-ITEM MARK SOLD
    // ----------------------------------------------------------------

    window.discogsMarkItemSold = async function(pigstyleId) {
        const pid = parseInt(pigstyleId, 10);
        if (!pid || discogsMarkingIds.has(pid)) return;

        discogsMarkingIds.add(pid);
        // Re-render the currently visible items table
        const currentItemsEl = document.getElementById('discogs-order-items');
        if (currentItemsEl) {
            // Cheap re-render: patch just the button cell by toggling state and
            // re-rendering the whole order via the cached order is not available,
            // so we trigger a re-render from the stored order if we have it.
        }

        // Re-fetch the order to get a fresh DOM (keeps record_status_id in sync)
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
                window.discogsViewOrder(orderId);
            }
        }
    };

    // ----------------------------------------------------------------
    // WIRING
    // ----------------------------------------------------------------

    function wireTile() {
        if (document._discogsTileWired) return;
        document._discogsTileWired = true;

        document.addEventListener('click', function(e) {
            const loadBtn = e.target.closest('#discogs-load-orders-btn');
            if (loadBtn) {
                e.preventDefault();
                window.discogsLoadOrders();
                return;
            }

            const viewBtn = e.target.closest('[data-discogs-view]');
            if (viewBtn) {
                e.preventDefault();
                const id = viewBtn.getAttribute('data-discogs-view');
                if (id) window.discogsViewOrder(id);
                return;
            }

            const markBtn = e.target.closest('[data-discogs-mark-sold]');
            if (markBtn) {
                e.preventDefault();
                const pid = markBtn.getAttribute('data-discogs-mark-sold');
                if (pid) window.discogsMarkItemSold(pid);
                return;
            }
        });

        document.addEventListener('keydown', function(e) {
            if (e.key === 'Enter' && e.target && e.target.id === 'discogs-orders-search') {
                e.preventDefault();
                window.discogsOrdersApplyFilters();
            }
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', wireTile);
    } else {
        wireTile();
    }

    window.initDiscogsHub = function() {
        console.log('📦 Discogs tile init');
        wireTile();
    };

    window.initDiscogsOrders = function() {
        console.log('📦 Discogs Orders tile initialized (auto-load)');
        wireTile();
        window.discogsLoadOrders();
    };

    console.log('✅ discogs-orders.js loaded');
})();