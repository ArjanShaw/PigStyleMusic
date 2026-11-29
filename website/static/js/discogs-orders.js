// ================================================================
// FILE: /static/js/discogs-orders.js
// Discogs Orders tile — self-contained, loads orders on demand
// ================================================================

(function() {
    'use strict';

    const API_BASE = window.location.hostname === 'localhost'
        ? 'http://localhost:5000'
        : 'https://www.pigstylemusic.com';

    // Orders-related state
    let discogsOrders = [];
    let discogsCurrentOrderId = null;

    // Shipping label modal state
    let discogsSelectedLabelPosition = 'LT';
    let discogsPendingLabelOrder = null;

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

    // ----------------------------------------------------------------
    // FIELD NORMALIZERS
    // Backend returns flat snake_case fields (buyer_username, buyer_name,
    // total_amount, created_at, order_id). These helpers also tolerate
    // a nested raw-Discogs shape if anything ever passes it through.
    // ----------------------------------------------------------------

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

    // ----------------------------------------------------------------
    // STATUS MESSAGE
    // ----------------------------------------------------------------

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
            discogsPendingLabelOrder = order;

            renderDiscogsOrderItems(order);
        } catch (err) {
            console.error('Failed to load order detail:', err);
            itemsEl.innerHTML = `<div style="text-align:center;padding:20px;color:#dc3545;">Failed to load order: ${escapeHtml(err.message)}</div>`;
        }
    };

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
            if (recStatus === 3 || recStatus === 4) {
                statusBadge = '<span style="background:#e8f5e9; color:#1b5e20; padding:2px 8px; border-radius:10px; font-size:11px; font-weight:600;">Sold</span>';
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
    // BULK MARK PAID ORDERS SOLD — scrollable confirmation modal
    // ----------------------------------------------------------------

    let discogsMarkSoldItems = [];

    window.discogsBulkMarkPaidOrdersSold = function() {
        discogsMarkSoldItems = [];
        discogsOrders.forEach(order => {
            if ((order.status || '') === 'Payment Received') {
                (order.items || []).forEach(item => {
                    // Only include records that are still Active (status_id 2).
                    // The backend skips anything already sold (3/4) and reports
                    // anything missing as not_found, so filtering here keeps the
                    // preview honest about what will actually be marked.
                    if (item.record_status_id !== 2) return;

                    discogsMarkSoldItems.push({
                        buyer: orderBuyer(order),
                        release: item.release?.description || item.title || '—',
                        condition: item.condition || item.media_condition || '—',
                        pigstyle_id: item.pigstyle_id,
                    });
                });
            }
        });

        const modal = document.getElementById('discogs-marksold-modal');
        const summaryEl = document.getElementById('discogs-marksold-summary');
        const listEl = document.getElementById('discogs-marksold-list');

        if (!modal || !summaryEl || !listEl) {
            alert(`Found ${discogsMarkSoldItems.length} item(s) to mark as sold.`);
            return;
        }

        if (discogsMarkSoldItems.length === 0) {
            showDiscogsOrdersStatus(
                '⚠️ No Active records found in Payment Received orders — everything is already sold or missing.',
                'warning'
            );
            return;
        }

        summaryEl.innerHTML = `<strong>${discogsMarkSoldItems.length}</strong> item(s) will be marked as <strong>Sold</strong> on Discogs.`;

        let html = '';
        discogsMarkSoldItems.forEach(it => {
            html += `
                <div style="padding:6px 4px; border-bottom:1px solid #f0f0f0;">
                    <div style="font-weight:600; color:#333;">${escapeHtml(it.release)}</div>
                    <div style="color:#666; font-size:12px;">
                        ${escapeHtml(it.buyer)} · ${escapeHtml(it.condition)} · PigStyle ID: ${escapeHtml(String(it.pigstyle_id ?? '—'))}
                    </div>
                </div>
            `;
        });
        listEl.innerHTML = html;

        modal.style.display = 'flex';
    };

    window.discogsCloseMarkSoldModal = function() {
        const modal = document.getElementById('discogs-marksold-modal');
        if (modal) modal.style.display = 'none';
    };

    window.discogsConfirmMarkSold = async function() {
        const confirmBtn = document.getElementById('discogs-marksold-confirm');
        if (confirmBtn) {
            confirmBtn.disabled = true;
            confirmBtn.textContent = '⏳ Marking...';
        }

        showDiscogsOrdersStatus('⏳ Marking paid orders as sold...', 'info');

        let httpStatus = null;
        let rawBody = null;

        try {
            const resp = await fetch(`${API_BASE}/api/discogs/bulk-mark-paid-orders-sold`, {
                method: 'POST',
                credentials: 'include',
                headers: getHeaders()
            });
            httpStatus = resp.status;

            // Read raw text first — never lose the server's actual response
            rawBody = await resp.text();

            if (!resp.ok) {
                throw new Error(`HTTP ${httpStatus} — body: ${rawBody || '<empty>'}`);
            }

            let data;
            try {
                data = JSON.parse(rawBody);
            } catch (parseErr) {
                throw new Error(`Non-JSON response (HTTP ${httpStatus}) — body: ${rawBody || '<empty>'}`);
            }

            if (data.status !== 'success') {
                throw new Error(
                    `API returned status="${data.status}" — body: ${rawBody}`
                );
            }

            // No || 0 fallbacks — if these are missing or non-numeric, fail loudly
            if (typeof data.marked !== 'number') {
                throw new Error(`API response missing numeric "marked" field — body: ${rawBody}`);
            }

            if (data.marked === 0) {
                throw new Error(`API returned success but marked=0 — body: ${rawBody}`);
            }

            const skipped = data.skipped !== undefined ? data.skipped : null;
            const notFound = data.not_found !== undefined ? data.not_found : null;

            let msg = `✅ Marked ${data.marked} record(s) as sold.`;
            if (skipped !== null) msg += ` Skipped ${skipped}.`;
            if (notFound !== null) msg += ` Not found ${notFound}.`;
            showDiscogsOrdersStatus(msg, 'success');

            window.discogsCloseMarkSoldModal();
            window.discogsLoadOrders();
        } catch (err) {
            console.error('❌ Bulk mark sold FAILED:', err);
            console.error('   HTTP status:', httpStatus);
            console.error('   Raw body:', rawBody);

            showDiscogsOrdersStatus(
                `❌ ${escapeHtml(err.message)}<br><small style="opacity:0.8;">See browser console for full details.</small>`,
                'error'
            );

            // Re-throw so it appears as an unhandled exception in devtools
            setTimeout(() => { throw err; }, 0);

            if (confirmBtn) {
                confirmBtn.disabled = false;
                confirmBtn.textContent = 'Confirm & Mark Sold';
            }
        }
    };

    // ----------------------------------------------------------------
    // SHIPPING LABEL MODAL
    // ----------------------------------------------------------------

    window.discogsPrintShippingLabel = function() {
        const modal = document.getElementById('discogs-shipping-modal');
        if (!modal) return;

        const order = discogsPendingLabelOrder;
        if (!order) {
            showDiscogsOrdersStatus('⚠️ Open an order before generating a shipping label.', 'warning');
            return;
        }

        const orderIdEl = document.getElementById('discogs-label-order-id');
        const buyerEl   = document.getElementById('discogs-label-buyer');
        const itemsEl   = document.getElementById('discogs-label-items');

        const orderId = orderIdOf(order) || discogsCurrentOrderId || '—';
        const buyer = orderBuyer(order);
        const items = (order.items || []).length;

        if (orderIdEl) orderIdEl.textContent = orderId;
        if (buyerEl) buyerEl.textContent = buyer;
        if (itemsEl) itemsEl.textContent = `${items} item(s)`;

        modal.style.display = 'flex';
    };

    window.discogsCloseShippingModal = function() {
        const modal = document.getElementById('discogs-shipping-modal');
        if (modal) modal.style.display = 'none';
    };

    window.discogsSelectLabelPosition = function(pos) {
        discogsSelectedLabelPosition = pos;
        ['LT', 'RT', 'LB', 'RB'].forEach(p => {
            const btn = document.getElementById(`discogs-pos-${p}`);
            if (!btn) return;
            if (p === pos) {
                btn.style.border = '2px solid #007bff';
                btn.style.background = '#e7f3ff';
            } else {
                btn.style.border = '2px solid #ddd';
                btn.style.background = 'white';
            }
        });
    };

    window.discogsPrintLabel = function() {
        const fileInput = document.getElementById('discogs-label-pdf');
        if (!fileInput || !fileInput.files || fileInput.files.length === 0) {
            alert('Please upload a PDF label first.');
            return;
        }

        alert(`Label position: ${discogsSelectedLabelPosition}\nFile: ${fileInput.files[0].name}\n\n(Print pipeline to be wired up server-side.)`);
    };

    // ----------------------------------------------------------------
    // WIRING — event delegation, survives re-renders and load order
    // ----------------------------------------------------------------

    function wireTile() {
        if (document._discogsTileWired) return;
        document._discogsTileWired = true;

        document.addEventListener('click', function(e) {
            // Load Orders
            const loadBtn = e.target.closest('#discogs-load-orders-btn');
            if (loadBtn) {
                e.preventDefault();
                console.log('📥 Load Orders button clicked');
                window.discogsLoadOrders();
                return;
            }

            // View order row button
            const viewBtn = e.target.closest('[data-discogs-view]');
            if (viewBtn) {
                e.preventDefault();
                const id = viewBtn.getAttribute('data-discogs-view');
                if (id) window.discogsViewOrder(id);
                return;
            }

            // Shipping modal backdrop
            const shipModal = document.getElementById('discogs-shipping-modal');
            if (shipModal && e.target === shipModal) {
                window.discogsCloseShippingModal();
            }

            // Mark Sold modal backdrop
            const markModal = document.getElementById('discogs-marksold-modal');
            if (markModal && e.target === markModal) {
                window.discogsCloseMarkSoldModal();
            }
        });

        // Enter key in search box applies filters; Escape closes modals
        document.addEventListener('keydown', function(e) {
            if (e.key === 'Enter' && e.target && e.target.id === 'discogs-orders-search') {
                e.preventDefault();
                window.discogsOrdersApplyFilters();
            }
            if (e.key === 'Escape') {
                const shipModal = document.getElementById('discogs-shipping-modal');
                if (shipModal && shipModal.style.display === 'flex') {
                    window.discogsCloseShippingModal();
                }
                const markModal = document.getElementById('discogs-marksold-modal');
                if (markModal && markModal.style.display === 'flex') {
                    window.discogsCloseMarkSoldModal();
                }
            }
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', wireTile);
    } else {
        wireTile();
    }

    // app.js calls window.initDiscogsHub when the tile renders.
    window.initDiscogsHub = function() {
        console.log('📦 Discogs tile init');
        wireTile();
        // Do not auto-load; user clicks the button.
    };

    // Alias so other code paths can call it too.
    window.initDiscogsOrders = function() {
        console.log('📦 Discogs Orders tile initialized (auto-load)');
        wireTile();
        window.discogsLoadOrders();
    };

    console.log('✅ discogs-orders.js loaded');
})();