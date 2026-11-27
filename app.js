// =============================================================================
// Scientific Stock Operator v2.0 — Frontend Application
// =============================================================================

const PLAN_LABELS = {
    starter: 'Starter • $49/mo USD',
    professional: 'Professional • $149/mo USD',
    enterprise: 'Enterprise • $499/mo USD',
};

let currentUser = null;
let authMode = 'signin';
let latestDecision = null;
let portfolioPositions = [
    { symbol: 'NVDA', theme: 'AI / Semis', side: 'long', shares: 150, entry: 128.5, invalidation: 121.0, adv: 18000000, spread: 0.02, alignment: 'strong' },
    { symbol: 'MSFT', theme: 'AI / Cloud', side: 'long', shares: 60, entry: 420.0, invalidation: 402.0, adv: 22000000, spread: 0.02, alignment: 'strong' },
    { symbol: 'XOM', theme: 'Energy', side: 'long', shares: 220, entry: 118.0, invalidation: 112.5, adv: 14000000, spread: 0.02, alignment: 'mixed_group' },
];
let decisionJournal = JSON.parse(localStorage.getItem('sso_decision_journal') || '[]');

// DOM Layers
const layerAuth = document.getElementById('layer-auth');
const layerPaywall = document.getElementById('layer-paywall');
const layerApp = document.getElementById('layer-app');

// Auth Subviews
const viewAuthMain = document.getElementById('view-auth-main');
const viewForgot = document.getElementById('view-forgot-password');
const viewReset = document.getElementById('view-reset-password');

const tabSignin = document.getElementById('tab-signin');
const tabSignup = document.getElementById('tab-signup');
const mobileGroup = document.getElementById('mobile-group');
const authSubmitBtn = document.getElementById('auth-submit-btn');
const authForm = document.getElementById('auth-form');
const authFeedback = document.getElementById('auth-feedback');

function getAccountVault() {
    try {
        return JSON.parse(localStorage.getItem('sso_account_vault') || '{}');
    } catch (_) {
        return {};
    }
}

function saveAccountToken(email, token) {
    if (!email || !token) return;
    const vault = getAccountVault();
    vault[email.trim().toLowerCase()] = token;
    localStorage.setItem('sso_account_vault', JSON.stringify(vault));
}

function getAccountToken(email) {
    if (!email) return null;
    const vault = getAccountVault();
    return vault[email.trim().toLowerCase()] || null;
}

function showLayer(layerEl) {
    // Strictly block dashboard access if user has not completed paid Stripe subscription
    if (layerEl === layerApp && (!currentUser || !currentUser.paid)) {
        layerEl = currentUser ? layerPaywall : layerAuth;
    }
    const backBtn = document.getElementById('btn-back-to-dashboard');
    if (backBtn) {
        if (currentUser && currentUser.paid) {
            backBtn.classList.remove('hidden');
        } else {
            backBtn.classList.add('hidden');
        }
    }
    layerAuth.classList.remove('active');
    layerPaywall.classList.remove('active');
    layerApp.classList.remove('active');
    setTimeout(() => layerEl.classList.add('active'), 30);
}

function showAuthView(viewEl) {
    viewAuthMain.classList.add('hidden');
    viewForgot.classList.add('hidden');
    viewReset.classList.add('hidden');
    viewEl.classList.remove('hidden');
}

function setFeedback(el, message, type) {
    el.textContent = message;
    el.className = `feedback-banner ${type}`;
    el.classList.remove('hidden');
}

function clearFeedback(el) {
    el.classList.add('hidden');
    el.textContent = '';
}

function fmtCurrency(v) {
    return '$' + Number(v || 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function fmtPct(v) {
    return (Number(v || 0) * 100).toFixed(2) + '%';
}

// =============================================================================
// Auth: Sign In, Sign Up, Forgot Password & Update Password Flow
// =============================================================================

tabSignin.addEventListener('click', () => {
    authMode = 'signin';
    tabSignin.classList.add('active');
    tabSignup.classList.remove('active');
    mobileGroup.classList.add('hidden');
    document.getElementById('mobile').required = false;
    authSubmitBtn.textContent = 'Sign In to Platform';
    clearFeedback(authFeedback);
});

tabSignup.addEventListener('click', () => {
    authMode = 'signup';
    tabSignup.classList.add('active');
    tabSignin.classList.remove('active');
    mobileGroup.classList.remove('hidden');
    document.getElementById('mobile').required = true;
    authSubmitBtn.textContent = 'Create Account';
    clearFeedback(authFeedback);
});

authForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    clearFeedback(authFeedback);
    const email = document.getElementById('email').value.trim();
    const mobile = document.getElementById('mobile').value.trim();
    const password = document.getElementById('password').value;

    const endpoint = authMode === 'signup' ? '/api/auth/signup' : '/api/auth/signin';
    const payload =
        authMode === 'signup'
            ? { email, mobile, password }
            : { email, password, account_token: getAccountToken(email) };

    authSubmitBtn.disabled = true;
    try {
        const res = await fetch(endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) {
            setFeedback(authFeedback, data.detail || 'Authentication failed.', 'error');
            return;
        }
        if (data.account_token) saveAccountToken(data.user.email, data.account_token);
        currentUser = data.user;
        document.getElementById('header-user-email').textContent = currentUser.email;
        document.getElementById('paywall-user-email').textContent = currentUser.email;
        if (currentUser.paid && currentUser.plan && PLAN_LABELS[currentUser.plan]) {
            document.getElementById('header-plan-label').textContent = PLAN_LABELS[currentUser.plan];
            showLayer(layerApp);
        } else {
            showLayer(layerPaywall);
        }
    } catch (err) {
        setFeedback(authFeedback, 'Unable to reach authentication server.', 'error');
    } finally {
        authSubmitBtn.disabled = false;
    }
});

// Open Forgot Password View
document.getElementById('btn-open-forgot').addEventListener('click', () => {
    clearFeedback(document.getElementById('forgot-feedback'));
    document.getElementById('reset-link-card').classList.add('hidden');
    const prefill = document.getElementById('email').value.trim();
    if (prefill) document.getElementById('forgot-email').value = prefill;
    showAuthView(viewForgot);
});

document.getElementById('btn-back-to-signin-1').addEventListener('click', () => showAuthView(viewAuthMain));
document.getElementById('btn-back-to-signin-2').addEventListener('click', () => {
    window.history.replaceState({}, document.title, window.location.pathname);
    showAuthView(viewAuthMain);
});

// Request Update Password Link for Registered User Email ID
let latestResetPayload = null;
document.getElementById('forgot-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const fb = document.getElementById('forgot-feedback');
    const linkCard = document.getElementById('reset-link-card');
    clearFeedback(fb);
    linkCard.classList.add('hidden');

    const email = document.getElementById('forgot-email').value.trim();
    const btn = document.getElementById('btn-send-reset-link');
    btn.disabled = true;

    try {
        const res = await fetch('/api/auth/forgot-password', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email, account_token: getAccountToken(email) }),
        });
        const data = await res.json();
        if (!res.ok) {
            setFeedback(fb, data.detail || 'Email ID not found.', 'error');
            return;
        }
        latestResetPayload = data;
        setFeedback(fb, data.message, 'success');
        document.getElementById('generated-reset-url').value = data.reset_link;
        linkCard.classList.remove('hidden');
    } catch (err) {
        setFeedback(fb, 'Error connecting to server.', 'error');
    } finally {
        btn.disabled = false;
    }
});

document.getElementById('btn-copy-reset-link').addEventListener('click', () => {
    const input = document.getElementById('generated-reset-url');
    navigator.clipboard?.writeText(input.value);
    const btn = document.getElementById('btn-copy-reset-link');
    btn.textContent = 'Copied!';
    setTimeout(() => (btn.textContent = 'Copy'), 1500);
});

document.getElementById('btn-open-reset-form').addEventListener('click', () => {
    if (!latestResetPayload) return;
    openUpdatePasswordView(latestResetPayload.reset_token, latestResetPayload.email);
});

function openUpdatePasswordView(token, email) {
    document.getElementById('reset-token-input').value = token;
    document.getElementById('reset-email-input').value = email;
    document.getElementById('reset-email-display').textContent = email;
    document.getElementById('new-password').value = '';
    document.getElementById('confirm-password').value = '';
    document.getElementById('password-match-text').textContent = '';
    clearFeedback(document.getElementById('reset-feedback'));
    showLayer(layerAuth);
    showAuthView(viewReset);
}

// Live Password Strength & Confirmation Match Indicators
const newPwInput = document.getElementById('new-password');
const confirmPwInput = document.getElementById('confirm-password');

newPwInput.addEventListener('input', () => {
    const val = newPwInput.value;
    let score = 0;
    if (val.length >= 8) score += 35;
    if (/[A-Z]/.test(val)) score += 20;
    if (/[0-9]/.test(val)) score += 20;
    if (/[^A-Za-z0-9]/.test(val)) score += 25;

    const bar = document.querySelector('#password-strength-bar span');
    const txt = document.getElementById('password-strength-text');
    bar.style.width = `${score}%`;
    if (score < 40) {
        bar.style.background = '#ef4444';
        txt.textContent = 'Weak — use at least 8 characters.';
    } else if (score < 75) {
        bar.style.background = '#f59e0b';
        txt.textContent = 'Moderate — add uppercase or symbols for institutional security.';
    } else {
        bar.style.background = '#10b981';
        txt.textContent = 'Strong password.';
    }
    checkPasswordMatch();
});

function checkPasswordMatch() {
    const matchText = document.getElementById('password-match-text');
    if (!confirmPwInput.value) {
        matchText.textContent = '';
        return;
    }
    if (newPwInput.value === confirmPwInput.value) {
        matchText.textContent = '✓ Passwords match.';
        matchText.style.color = '#34d399';
    } else {
        matchText.textContent = '✗ Confirmation Password does not match New Password.';
        matchText.style.color = '#f87171';
    }
}
confirmPwInput.addEventListener('input', checkPasswordMatch);

// Submit New Password + Confirmation Password
document.getElementById('reset-password-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const fb = document.getElementById('reset-feedback');
    clearFeedback(fb);

    const token = document.getElementById('reset-token-input').value;
    const email = document.getElementById('reset-email-input').value;
    const new_password = newPwInput.value;
    const confirm_password = confirmPwInput.value;

    if (new_password !== confirm_password) {
        setFeedback(fb, 'New Password and Confirmation Password must match.', 'error');
        return;
    }

    const btn = document.getElementById('btn-update-password');
    btn.disabled = true;
    try {
        const res = await fetch('/api/auth/reset-password', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                token,
                email,
                new_password,
                confirm_password,
                account_token: getAccountToken(email),
            }),
        });
        const data = await res.json();
        if (!res.ok) {
            setFeedback(fb, data.detail || 'Could not update password.', 'error');
            return;
        }
        if (data.account_token) saveAccountToken(email, data.account_token);
        window.history.replaceState({}, document.title, window.location.pathname);
        tabSignin.click();
        document.getElementById('email').value = email;
        document.getElementById('password').value = '';
        showAuthView(viewAuthMain);
        setFeedback(authFeedback, data.message, 'success');
    } catch (err) {
        setFeedback(fb, 'Error updating password.', 'error');
    } finally {
        btn.disabled = false;
    }
});

// Auto-detect ?reset_token=...&email=... in URL on page load
(async function checkResetUrlOnLoad() {
    const params = new URLSearchParams(window.location.search);
    const token = params.get('reset_token');
    const email = params.get('email');
    if (!token) return;
    try {
        const res = await fetch('/api/auth/verify-reset-token', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ token }),
        });
        const data = await res.json();
        if (res.ok) {
            openUpdatePasswordView(token, data.email || email || '');
        } else {
            setFeedback(authFeedback, data.detail || 'Reset link expired or invalid.', 'error');
        }
    } catch (err) {
        setFeedback(authFeedback, 'Unable to verify reset link.', 'error');
    }
})();

// =============================================================================
// Strict Stripe Payment Verification & Paywall Controls
// =============================================================================

document.getElementById('verify-payment-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const fb = document.getElementById('verify-payment-feedback');
    clearFeedback(fb);

    if (!currentUser) {
        setFeedback(fb, 'Please sign in first to link your paid subscription.', 'error');
        showLayer(layerAuth);
        return;
    }

    const planId = document.getElementById('verify-plan-select').value;
    const sessionId = document.getElementById('verify-session-id').value.trim();
    const btn = document.getElementById('btn-verify-payment');
    btn.disabled = true;

    try {
        const res = await fetch('/api/subscription/verify', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                email: currentUser.email,
                plan_id: planId,
                stripe_session_id: sessionId,
                account_token: getAccountToken(currentUser.email),
            }),
        });
        const data = await res.json();
        if (!res.ok || !data.paid) {
            setFeedback(fb, data.detail || 'Payment verification failed. Complete Stripe checkout first.', 'error');
            return;
        }
        if (data.account_token) saveAccountToken(currentUser.email, data.account_token);
        currentUser.paid = true;
        currentUser.plan = planId;
        document.getElementById('header-plan-label').textContent = PLAN_LABELS[planId] || PLAN_LABELS.professional;
        document.getElementById('verify-session-id').value = '';
        showLayer(layerApp);
    } catch (err) {
        setFeedback(fb, 'Unable to verify Stripe payment right now.', 'error');
    } finally {
        btn.disabled = false;
    }
});

document.getElementById('btn-switch-plan').addEventListener('click', () => showLayer(layerPaywall));
document.getElementById('btn-back-to-dashboard').addEventListener('click', () => showLayer(layerApp));

function handleLogout() {
    currentUser = null;
    authForm.reset();
    clearFeedback(authFeedback);
    clearFeedback(document.getElementById('verify-payment-feedback'));
    showAuthView(viewAuthMain);
    showLayer(layerAuth);
}

document.getElementById('btn-logout').addEventListener('click', handleLogout);
document.getElementById('btn-paywall-logout').addEventListener('click', handleLogout);

// =============================================================================
// Workspace Tab Navigation
// =============================================================================

document.querySelectorAll('.nav-tab').forEach((tab) => {
    tab.addEventListener('click', () => {
        document.querySelectorAll('.nav-tab').forEach((t) => t.classList.remove('active'));
        document.querySelectorAll('.workspace-module').forEach((m) => m.classList.remove('active'));
        tab.classList.add('active');
        document.getElementById(tab.dataset.module).classList.add('active');
    });
});

// =============================================================================
// MODULE 1: TRADE DECISION ENGINE
// =============================================================================

document.getElementById('decide-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const targetVal = document.getElementById('target_price').value;
    const winVal = document.getElementById('win_rate').value;

    const payload = {
        symbol: document.getElementById('symbol').value.trim().toUpperCase(),
        side: document.getElementById('side').value,
        equity: parseFloat(document.getElementById('equity').value),
        risk_fraction: parseFloat(document.getElementById('risk_fraction').value) / 100.0,
        entry: parseFloat(document.getElementById('entry').value),
        invalidation: parseFloat(document.getElementById('invalidation').value),
        target_price: targetVal ? parseFloat(targetVal) : null,
        win_rate: winVal ? parseFloat(winVal) / 100.0 : null,
        est_costs: parseFloat(document.getElementById('est_costs').value) || 0,
        adv: parseFloat(document.getElementById('adv').value),
        spread: parseFloat(document.getElementById('spread').value),
        ownership_top10_pct: (parseFloat(document.getElementById('ownership_top10').value) || 0) / 100.0,
        stock_rs: parseFloat(document.getElementById('stock_rs').value),
        group_rs: parseFloat(document.getElementById('group_rs').value),
        regime: document.getElementById('regime').value,
        price_structure_higher_highs: document.getElementById('vs_higher_highs').checked,
        volume_confirms_direction: document.getElementById('vs_volume').checked,
        breadth_expanding: document.getElementById('vs_breadth').checked,
        volatility_elevated: document.getElementById('vs_vol_elevated').checked,
        liquidity_adequate: document.getElementById('vs_liq_ok').checked,
        news_behavior_divergence: document.getElementById('vs_news_div').checked,
        source_rank: parseInt(document.getElementById('source_rank').value, 10),
        changes_cash_flow: document.getElementById('src_cash_flow').checked,
        already_in_price: document.getElementById('src_priced_in').checked,
    };

    const resultsDiv = document.getElementById('results');
    resultsDiv.innerHTML = '<div class="results-empty">Running Risk Codex algorithms...</div>';

    try {
        const res = await fetch('/api/decide', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) {
            resultsDiv.innerHTML = `<div class="alert-item">${data.detail || 'Evaluation failed.'}</div>`;
            return;
        }
        latestDecision = { ...data, input: payload };
        document.getElementById('decide-report-actions').classList.remove('hidden');
        const addBtn = document.getElementById('btn-add-to-portfolio');
        if (addBtn) {
            addBtn.disabled = !(data.accepted && data.shares > 0);
            addBtn.style.opacity = data.accepted && data.shares > 0 ? '1' : '0.45';
        }

        const badge = data.accepted
            ? `<span class="status-badge status-accept">✓ TRADE ACCEPTED</span>`
            : `<span class="status-badge status-reject">✕ STAND ASIDE</span>`;

        const gr = data.behavioral_guardrail || { score: 0, grade: '-', flags: [] };
        const liq = data.realized_exit_preview || {};
        const exp = data.expectancy;
        const kelly = data.kelly;

        let html = `
            <div class="status-row">
                ${badge}
                <span class="guardrail-pill">Discipline Score: ${gr.score}/100 (Grade ${gr.grade})</span>
            </div>
            <div class="metric-grid">
                <div class="metric">
                    <div class="metric-label">Approved Shares (${data.symbol})</div>
                    <div class="metric-value">${data.shares.toLocaleString()}</div>
                    <div class="metric-sub">Notional: ${fmtCurrency(data.notional)} (${fmtPct(data.exposure_pct)})</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Planned Risk Loss</div>
                    <div class="metric-value">${fmtCurrency(data.planned_loss)}</div>
                    <div class="metric-sub">${fmtPct(data.planned_loss_pct)} Equity • Stop ${fmtPct(data.stop_distance_pct)}</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Market Alignment</div>
                    <div class="metric-value" style="text-transform:capitalize; font-size:1.05rem;">${data.alignment.replace('_', ' ')}</div>
                    <div class="metric-sub">${data.deteriorating ? 'Vital signs deteriorating' : 'Vital signs constructive'}</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Stressed Exit Preview</div>
                    <div class="metric-value">${(liq.stressed_days_to_exit || 0).toFixed(2)} d</div>
                    <div class="metric-sub">Haircut: ${fmtPct(liq.haircut_pct || 0)} • Stress Loss: ${fmtCurrency(data.forced_exit_stress_loss)}</div>
                </div>
            </div>
        `;

        if (exp && kelly) {
            html += `
                <div class="metric-grid-3">
                    <div class="metric">
                        <div class="metric-label">Payoff Ratio</div>
                        <div class="metric-value">${exp.payoff_ratio}R</div>
                        <div class="metric-sub">EV: ${fmtCurrency(exp.expected_value_per_share)}/sh</div>
                    </div>
                    <div class="metric">
                        <div class="metric-label">Operator ¼-Kelly</div>
                        <div class="metric-value">${fmtPct(kelly.quarter_kelly)}</div>
                        <div class="metric-sub">Survival-first cap</div>
                    </div>
                    <div class="metric">
                        <div class="metric-label">Full Kelly</div>
                        <div class="metric-value">${fmtPct(kelly.full_kelly)}</div>
                        <div class="metric-sub">Max geometric growth</div>
                    </div>
                </div>
            `;
        }

        if (data.reasons?.length) {
            html += `<div class="alerts">${data.reasons.map((r) => `<div class="alert-item">${r}</div>`).join('')}</div>`;
        }
        if (data.warnings?.length) {
            html += `<div class="alerts">${data.warnings.map((w) => `<div class="warning-item">${w}</div>`).join('')}</div>`;
        }
        if (gr.flags?.length) {
            html += `<div class="alerts">${gr.flags.map((f) => `<div class="info-item">Behavioral Guardrail: ${f}</div>`).join('')}</div>`;
        }

        resultsDiv.className = '';
        resultsDiv.innerHTML = html;

        // Record in Audit Journal
        decisionJournal.unshift({
            timestamp: data.timestamp,
            symbol: data.symbol,
            side: data.side,
            accepted: data.accepted,
            shares: data.shares,
            planned_loss: data.planned_loss,
            alignment: data.alignment,
            grade: `${gr.score} (${gr.grade})`,
        });
        if (decisionJournal.length > 100) decisionJournal.pop();
        localStorage.setItem('sso_decision_journal', JSON.stringify(decisionJournal));
        renderJournal();
    } catch (err) {
        resultsDiv.innerHTML = `<div class="alert-item">Error connecting to quantitative engine.</div>`;
    }
});

document.getElementById('btn-add-to-portfolio').addEventListener('click', () => {
    if (!latestDecision || !latestDecision.shares) return;
    portfolioPositions.push({
        symbol: latestDecision.symbol,
        theme: 'Active Trade',
        side: latestDecision.side,
        shares: latestDecision.shares,
        entry: latestDecision.input.entry,
        invalidation: latestDecision.input.invalidation,
        adv: latestDecision.input.adv,
        spread: latestDecision.input.spread,
        alignment: latestDecision.alignment,
    });
    renderPortfolioTable();
    document.querySelector('[data-module="module-portfolio"]').click();
    runPortfolioAnalysis();
});

document.getElementById('btn-export-plan').addEventListener('click', () => {
    if (!latestDecision) return;
    downloadFile(
        `trade-plan-${latestDecision.symbol}-${Date.now()}.json`,
        JSON.stringify(latestDecision, null, 2),
        'application/json'
    );
});

// =============================================================================
// MODULE 2: PORTFOLIO RISK & VAR/CVAR BOOK
// =============================================================================

function renderPortfolioTable() {
    const tbody = document.getElementById('portfolio-positions-body');
    if (!portfolioPositions.length) {
        tbody.innerHTML = '<tr><td colspan="6" class="empty-cell">No positions in book.</td></tr>';
        return;
    }
    tbody.innerHTML = portfolioPositions
        .map(
            (p, idx) => `
        <tr>
            <td><strong>${p.symbol}</strong></td>
            <td>${p.theme}</td>
            <td style="text-transform:uppercase;">${p.side}</td>
            <td>${p.shares}</td>
            <td>$${p.entry} / $${p.invalidation}</td>
            <td><button type="button" class="link-btn" onclick="removePortfolioPosition(${idx})">Remove</button></td>
        </tr>`
        )
        .join('');
}

window.removePortfolioPosition = function (idx) {
    portfolioPositions.splice(idx, 1);
    renderPortfolioTable();
};

document.getElementById('btn-manual-add-pos').addEventListener('click', () => {
    const sym = document.getElementById('add-pos-sym').value.trim().toUpperCase();
    if (!sym) return;
    portfolioPositions.push({
        symbol: sym,
        theme: document.getElementById('add-pos-theme').value.trim() || 'Core',
        side: document.getElementById('add-pos-side').value,
        shares: parseInt(document.getElementById('add-pos-shares').value, 10) || 100,
        entry: parseFloat(document.getElementById('add-pos-entry').value) || 100,
        invalidation: parseFloat(document.getElementById('add-pos-stop').value) || 95,
        adv: 5000000,
        spread: 0.02,
        alignment: 'strong',
    });
    document.getElementById('add-pos-sym').value = '';
    renderPortfolioTable();
});

async function runPortfolioAnalysis() {
    const out = document.getElementById('portfolio-results');
    out.innerHTML = '<div class="results-empty">Computing correlation VaR & CVaR...</div>';
    try {
        const res = await fetch('/api/portfolio/analyze', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                account_equity: parseFloat(document.getElementById('port-equity').value) || 250000,
                max_correlated_cluster: (parseFloat(document.getElementById('port-cluster-cap').value) || 3.0) / 100.0,
                daily_vol_pct: (parseFloat(document.getElementById('port-vol').value) || 2.2) / 100.0,
                positions: portfolioPositions,
            }),
        });
        const d = await res.json();
        const badge = d.compliant
            ? '<span class="status-badge status-accept">✓ CODEX COMPLIANT</span>'
            : '<span class="status-badge status-reject">✕ RISK VIOLATION DETECTED</span>';

        const clustersHtml = (d.cluster_breakdown || [])
            .map((c) => {
                const pctOfCap = c.cap_dollars ? Math.min(100, (c.planned_risk / c.cap_dollars) * 100) : 0;
                return `
                <div class="cluster-bar-wrap">
                    <div class="cluster-bar-head">
                        <span><strong>${c.theme}</strong> (${c.symbols.join(', ')})</span>
                        <span>${fmtCurrency(c.planned_risk)} / ${fmtCurrency(c.cap_dollars)}</span>
                    </div>
                    <div class="cluster-bar-bg">
                        <div class="cluster-bar-fill ${c.breached ? 'breached' : ''}" style="width:${pctOfCap}%"></div>
                    </div>
                </div>`;
            })
            .join('');

        out.className = '';
        out.innerHTML = `
            <div class="status-row">
                ${badge}
                <span class="guardrail-pill">Diversification: ${d.diversification_score}/100</span>
            </div>
            <div class="metric-grid-3">
                <div class="metric">
                    <div class="metric-label">Gross Exposure</div>
                    <div class="metric-value">${fmtCurrency(d.gross_exposure)}</div>
                    <div class="metric-sub">${fmtPct(d.gross_exposure_pct)} Equity</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Net Exposure</div>
                    <div class="metric-value">${fmtCurrency(d.net_exposure)}</div>
                    <div class="metric-sub">${fmtPct(d.net_exposure_pct)} Equity</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Planned Risk</div>
                    <div class="metric-value">${fmtCurrency(d.aggregate_planned_risk)}</div>
                    <div class="metric-sub">${fmtPct(d.aggregate_planned_risk_pct)} (Cap 6%)</div>
                </div>
                <div class="metric">
                    <div class="metric-label">1-Day VaR (95%)</div>
                    <div class="metric-value">${fmtCurrency(d.var_95_1d)}</div>
                </div>
                <div class="metric">
                    <div class="metric-label">1-Day VaR (99%)</div>
                    <div class="metric-value">${fmtCurrency(d.var_99_1d)}</div>
                </div>
                <div class="metric">
                    <div class="metric-label">99% CVaR (ES)</div>
                    <div class="metric-value">${fmtCurrency(d.cvar_99_1d)}</div>
                    <div class="metric-sub">Expected Shortfall</div>
                </div>
            </div>
            <div class="sub-card">
                <h3>Theme Correlation Cluster Risk</h3>
                ${clustersHtml || '<p style="color:var(--text-secondary);font-size:0.84rem;">No clusters.</p>'}
            </div>
            ${d.violations?.length ? `<div class="alerts">${d.violations.map((v) => `<div class="alert-item">${v}</div>`).join('')}</div>` : ''}
        `;
    } catch (err) {
        out.innerHTML = '<div class="alert-item">Portfolio analysis failed.</div>';
    }
}
document.getElementById('btn-run-portfolio').addEventListener('click', runPortfolioAnalysis);
renderPortfolioTable();

// =============================================================================
// MODULE 3: MONTE CARLO STRESS LAB
// =============================================================================

document.getElementById('mc-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const out = document.getElementById('mc-results');
    out.innerHTML = '<div class="results-empty">Simulating stochastic equity paths...</div>';
    try {
        const res = await fetch('/api/simulate/montecarlo', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                initial_equity: parseFloat(document.getElementById('mc-equity').value),
                win_rate: parseFloat(document.getElementById('mc-winrate').value) / 100.0,
                payoff_ratio: parseFloat(document.getElementById('mc-payoff').value),
                risk_fraction: parseFloat(document.getElementById('mc-risk').value) / 100.0,
                num_trades: parseInt(document.getElementById('mc-trades').value, 10),
                num_paths: parseInt(document.getElementById('mc-paths').value, 10),
                cost_r: parseFloat(document.getElementById('mc-cost').value) || 0,
            }),
        });
        const d = await res.json();
        drawMonteCarloChart(d);
        out.className = '';
        out.innerHTML = `
            <div class="metric-grid-3">
                <div class="metric">
                    <div class="metric-label">Median Equity</div>
                    <div class="metric-value">${fmtCurrency(d.median_ending_equity)}</div>
                    <div class="metric-sub">EV: ${d.expectancy_r}R / trade</div>
                </div>
                <div class="metric">
                    <div class="metric-label">5th Percentile</div>
                    <div class="metric-value">${fmtCurrency(d.p05_ending_equity)}</div>
                    <div class="metric-sub">Adverse tail</div>
                </div>
                <div class="metric">
                    <div class="metric-label">95th Percentile</div>
                    <div class="metric-value">${fmtCurrency(d.p95_ending_equity)}</div>
                    <div class="metric-sub">Favorable tail</div>
                </div>
                <div class="metric">
                    <div class="metric-label">95th Max DD</div>
                    <div class="metric-value">${fmtPct(d.p95_max_drawdown)}</div>
                    <div class="metric-sub">Recovery: +${fmtPct(d.recovery_required_p95)}</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Prob. of Profit</div>
                    <div class="metric-value">${fmtPct(d.prob_profit)}</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Risk of ≥20% DD</div>
                    <div class="metric-value">${fmtPct(d.prob_drawdown_20pct)}</div>
                    <div class="metric-sub">≥50% DD: ${fmtPct(d.prob_drawdown_50pct)}</div>
                </div>
            </div>
        `;
    } catch (err) {
        out.innerHTML = '<div class="alert-item">Monte Carlo simulation failed.</div>';
    }
});

function drawMonteCarloChart(d) {
    const canvas = document.getElementById('mc-canvas');
    const ctx = canvas.getContext('2d');
    const W = canvas.width;
    const H = canvas.height;
    ctx.clearRect(0, 0, W, H);

    const { p05, p25, p50, p75, p95 } = d.percentile_curves;
    const n = p50.length;
    const allVals = [...p05, ...p95];
    const minV = Math.min(...allVals) * 0.95;
    const maxV = Math.max(...allVals) * 1.05;
    const pad = { l: 55, r: 16, t: 18, b: 28 };
    const xOf = (i) => pad.l + (i / (n - 1)) * (W - pad.l - pad.r);
    const yOf = (v) => H - pad.b - ((v - minV) / Math.max(maxV - minV, 1)) * (H - pad.t - pad.b);

    // Grid lines
    ctx.strokeStyle = 'rgba(148,163,184,0.12)';
    ctx.fillStyle = '#94a3b8';
    ctx.font = '11px Inter';
    for (let g = 0; g <= 4; g++) {
        const val = minV + ((maxV - minV) * g) / 4;
        const y = yOf(val);
        ctx.beginPath();
        ctx.moveTo(pad.l, y);
        ctx.lineTo(W - pad.r, y);
        ctx.stroke();
        ctx.fillText('$' + Math.round(val / 1000) + 'k', 6, y + 4);
    }

    // 5-95% band
    ctx.fillStyle = 'rgba(59, 130, 246, 0.14)';
    ctx.beginPath();
    p95.forEach((v, i) => (i === 0 ? ctx.moveTo(xOf(i), yOf(v)) : ctx.lineTo(xOf(i), yOf(v))));
    for (let i = n - 1; i >= 0; i--) ctx.lineTo(xOf(i), yOf(p05[i]));
    ctx.closePath();
    ctx.fill();

    // 25-75% band
    ctx.fillStyle = 'rgba(59, 130, 246, 0.24)';
    ctx.beginPath();
    p75.forEach((v, i) => (i === 0 ? ctx.moveTo(xOf(i), yOf(v)) : ctx.lineTo(xOf(i), yOf(v))));
    for (let i = n - 1; i >= 0; i--) ctx.lineTo(xOf(i), yOf(p25[i]));
    ctx.closePath();
    ctx.fill();

    // Sample paths
    ctx.strokeStyle = 'rgba(148, 163, 184, 0.22)';
    ctx.lineWidth = 1;
    (d.sample_paths || []).forEach((path) => {
        ctx.beginPath();
        path.forEach((v, i) => (i === 0 ? ctx.moveTo(xOf(i), yOf(v)) : ctx.lineTo(xOf(i), yOf(v))));
        ctx.stroke();
    });

    // Median line
    ctx.strokeStyle = '#34d399';
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    p50.forEach((v, i) => (i === 0 ? ctx.moveTo(xOf(i), yOf(v)) : ctx.lineTo(xOf(i), yOf(v))));
    ctx.stroke();
}

// =============================================================================
// MODULE 4: KELLY OPTIMIZER
// =============================================================================

document.getElementById('kelly-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const out = document.getElementById('kelly-results');
    try {
        const res = await fetch('/api/optimize/kelly', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                win_rate: parseFloat(document.getElementById('kelly-winrate').value) / 100.0,
                payoff_ratio: parseFloat(document.getElementById('kelly-payoff').value),
                cost_r: parseFloat(document.getElementById('kelly-cost').value) || 0,
            }),
        });
        const d = await res.json();
        drawKellyChart(d);
        out.className = '';
        out.innerHTML = `
            <div class="metric-grid-3">
                <div class="metric">
                    <div class="metric-label">Operator ¼-Kelly</div>
                    <div class="metric-value" style="color:#34d399;">${fmtPct(d.quarter_kelly)}</div>
                    <div class="metric-sub">Recommended cap</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Half-Kelly</div>
                    <div class="metric-value">${fmtPct(d.half_kelly)}</div>
                    <div class="metric-sub">Aggressive growth</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Full Kelly</div>
                    <div class="metric-value">${fmtPct(d.full_kelly)}</div>
                    <div class="metric-sub">Max volatility peak</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Breakeven Win %</div>
                    <div class="metric-value">${fmtPct(d.breakeven_win_rate)}</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Net Expectancy</div>
                    <div class="metric-value">${d.expectancy_r}R</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Mathematical Edge</div>
                    <div class="metric-value" style="color:${d.favorable ? '#34d399' : '#f87171'};">${d.favorable ? 'POSITIVE' : 'NEGATIVE'}</div>
                </div>
            </div>
        `;
    } catch (err) {
        out.innerHTML = '<div class="alert-item">Kelly calculation failed.</div>';
    }
});

function drawKellyChart(d) {
    const canvas = document.getElementById('kelly-canvas');
    const ctx = canvas.getContext('2d');
    const W = canvas.width;
    const H = canvas.height;
    ctx.clearRect(0, 0, W, H);

    const pts = d.curve || [];
    if (!pts.length) return;
    const xs = pts.map((p) => p.risk_fraction);
    const ys = pts.map((p) => p.expected_log_growth);
    const minY = Math.min(...ys, 0);
    const maxY = Math.max(...ys, 0.005) * 1.15;
    const maxX = Math.max(...xs, 0.05);
    const pad = { l: 50, r: 16, t: 18, b: 28 };
    const xOf = (x) => pad.l + (x / maxX) * (W - pad.l - pad.r);
    const yOf = (y) => H - pad.b - ((y - minY) / Math.max(maxY - minY, 1e-6)) * (H - pad.t - pad.b);

    // Zero baseline
    ctx.strokeStyle = 'rgba(148,163,184,0.25)';
    ctx.beginPath();
    ctx.moveTo(pad.l, yOf(0));
    ctx.lineTo(W - pad.r, yOf(0));
    ctx.stroke();

    // Growth curve
    ctx.strokeStyle = '#60a5fa';
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    pts.forEach((p, i) => (i === 0 ? ctx.moveTo(xOf(p.risk_fraction), yOf(p.expected_log_growth)) : ctx.lineTo(xOf(p.risk_fraction), yOf(p.expected_log_growth))));
    ctx.stroke();

    // Quarter-Kelly marker
    const qx = xOf(d.quarter_kelly);
    ctx.strokeStyle = '#34d399';
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(qx, pad.t);
    ctx.lineTo(qx, H - pad.b);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = '#34d399';
    ctx.font = '11px Inter';
    ctx.fillText('¼-Kelly', qx + 4, pad.t + 12);
}

// =============================================================================
// MODULE 5: LIQUIDITY & VWAP IMPACT SLICER
// =============================================================================

document.getElementById('liq-urgency').addEventListener('input', (e) => {
    document.getElementById('liq-urgency-val').textContent = `${e.target.value}%`;
});

document.getElementById('liq-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const out = document.getElementById('liq-results');
    try {
        const res = await fetch('/api/liquidity/stress', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                displayed_price: parseFloat(document.getElementById('liq-price').value),
                shares: parseInt(document.getElementById('liq-shares').value, 10),
                average_daily_volume: parseFloat(document.getElementById('liq-adv').value),
                bid_ask_spread: parseFloat(document.getElementById('liq-spread').value),
                ownership_top10_pct: (parseFloat(document.getElementById('liq-own').value) || 0) / 100.0,
                max_participation: (parseFloat(document.getElementById('liq-part').value) || 10) / 100.0,
                urgency: parseFloat(document.getElementById('liq-urgency').value) / 100.0,
            }),
        });
        const d = await res.json();
        const slicesHtml = (d.vwap_stressed_slices || [])
            .map((s) => `<tr><td>Day ${s.day}</td><td>${s.shares.toLocaleString()}</td><td>${fmtPct(s.pct_order)}</td><td>${fmtCurrency(s.est_notional)}</td></tr>`)
            .join('');

        out.className = '';
        out.innerHTML = `
            <div class="metric-grid">
                <div class="metric">
                    <div class="metric-label">Paper Value</div>
                    <div class="metric-value">${fmtCurrency(d.paper_value)}</div>
                    <div class="metric-sub">${d.shares.toLocaleString()} shares</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Stressed Haircut</div>
                    <div class="metric-value" style="color:#f59e0b;">${fmtCurrency(d.stressed_haircut_dollars)}</div>
                    <div class="metric-sub">${fmtPct(d.stressed_haircut_pct)} of notional</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Normal vs Stressed Exit</div>
                    <div class="metric-value">${d.normal_days_to_exit}d / ${d.stressed_days_to_exit}d</div>
                    <div class="metric-sub">At max participation cap</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Stressed Realized Px</div>
                    <div class="metric-value">$${d.stressed_realized_price}</div>
                    <div class="metric-sub">Impact: $${d.stressed_impact_per_share}/sh</div>
                </div>
            </div>
            <div class="sub-card">
                <h3>Optimal Stressed VWAP Slice Schedule</h3>
                <table class="data-table">
                    <thead><tr><th>Session</th><th>Shares</th><th>% Order</th><th>Est. Proceeds</th></tr></thead>
                    <tbody>${slicesHtml}</tbody>
                </table>
            </div>
        `;
    } catch (err) {
        out.innerHTML = '<div class="alert-item">Liquidity simulation failed.</div>';
    }
});

// =============================================================================
// MODULE 6: DECISION AUDIT JOURNAL
// =============================================================================

function renderJournal() {
    document.getElementById('journal-count').textContent = decisionJournal.length;
    const tbody = document.getElementById('journal-body');
    if (!decisionJournal.length) {
        tbody.innerHTML = '<tr><td colspan="8" class="empty-cell">No trade evaluations recorded yet. Run the Decision Engine to populate your audit trail.</td></tr>';
        return;
    }
    tbody.innerHTML = decisionJournal
        .map(
            (r) => `
        <tr>
            <td>${r.timestamp}</td>
            <td><strong>${r.symbol}</strong></td>
            <td style="text-transform:uppercase;">${r.side}</td>
            <td><span class="status-badge ${r.accepted ? 'status-accept' : 'status-reject'}" style="padding:2px 8px;font-size:0.72rem;">${r.accepted ? 'ACCEPTED' : 'STAND ASIDE'}</span></td>
            <td>${r.shares}</td>
            <td>${fmtCurrency(r.planned_loss)}</td>
            <td style="text-transform:capitalize;">${String(r.alignment).replace('_', ' ')}</td>
            <td>${r.grade}</td>
        </tr>`
        )
        .join('');
}

function downloadFile(filename, content, mime) {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
}

document.getElementById('btn-export-journal-json').addEventListener('click', () => {
    downloadFile('sso-audit-journal.json', JSON.stringify(decisionJournal, null, 2), 'application/json');
});

document.getElementById('btn-export-journal-csv').addEventListener('click', () => {
    const header = 'timestamp,symbol,side,accepted,shares,planned_loss,alignment,grade\n';
    const rows = decisionJournal
        .map((r) => `${r.timestamp},${r.symbol},${r.side},${r.accepted},${r.shares},${r.planned_loss},${r.alignment},"${r.grade}"`)
        .join('\n');
    downloadFile('sso-audit-journal.csv', header + rows, 'text/csv');
});

document.getElementById('btn-clear-journal').addEventListener('click', () => {
    decisionJournal = [];
    localStorage.removeItem('sso_decision_journal');
    renderJournal();
});

renderJournal();
