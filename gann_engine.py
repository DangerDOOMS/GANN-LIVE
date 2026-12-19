<!DOCTYPE html>
<html lang="en" class="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>W.D. GANN CYCLE — 100 NSE F&O Live Terminal</title>
  <script src="https://tailwindcss.com"></script>
  <link href="https://googleapis.com" rel="stylesheet" />
  <script>
    tailwind.config = {
      darkMode: 'class',
      theme: {
        extend: {
          fontFamily: { sans: ['Inter', 'sans-serif'], mono: ['JetBrains Mono', 'monospace'] },
          colors: { terminal: { bg: '#0b0f19', card: '#111827', surface: '#161f32', border: '#1f2d47' } }
        }
      }
    };
  </script>
  <style>
    body { background-color: #0b0f19; color: #e2e8f0; }
    .table-wrap { overflow-x: auto; max-height: 68vh; }
    th { position: sticky; top: 0; z-index: 20; background: #131c2e; white-space: nowrap; }
    td { white-space: nowrap; vertical-align: top; }
    .sticky-col { position: sticky; left: 0; z-index: 10; background: #111827; }
    th.sticky-col { z-index: 30; background: #131c2e; }
  </style>
</head>
<body class="min-h-screen flex flex-col">

<!-- Chart Modal -->
<div id="chart-modal" class="hidden fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-3">
  <div class="bg-terminal-card border border-terminal-border rounded-2xl max-w-4xl w-full p-5 space-y-4 shadow-2xl">
    <div class="flex justify-between items-center border-b border-terminal-border pb-3">
      <div>
        <h3 id="modal-title" class="text-lg font-extrabold text-white">STOCK CHART</h3>
        <p id="modal-sub" class="text-xs font-mono text-slate-400"></p>
      </div>
      <button onclick="closeChart()" class="px-3 py-1.5 rounded-lg bg-rose-600/20 text-rose-300 border border-rose-500/40 text-xs font-bold">✕ Close</button>
    </div>
    <canvas id="gann-canvas" width="860" height="360" class="w-full bg-[#090d16] rounded-xl border border-terminal-border"></canvas>
    <div id="modal-levels" class="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs font-mono"></div>
  </div>
</div>

<!-- Custom Stock Modal -->
<div id="custom-modal" class="hidden fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-3">
  <div class="bg-terminal-card border border-terminal-border rounded-2xl max-w-md w-full p-5 space-y-4">
    <div class="flex justify-between items-center border-b border-terminal-border pb-2">
      <h3 class="text-base font-extrabold text-white">➕ Add Custom Stock / Manual Swing</h3>
      <button onclick="document.getElementById('custom-modal').classList.add('hidden')" class="text-slate-400 hover:text-white text-sm">✕</button>
    </div>
    <div class="space-y-3 text-xs">
      <div>
        <label class="text-slate-400 block mb-1">Stock Symbol (e.g. RELIANCE or NIFTY)</label>
        <input id="cust-sym" type="text" placeholder="SYMBOL" class="w-full bg-terminal-surface border border-terminal-border rounded-lg px-3 py-2 text-white uppercase" />
      </div>
      <div class="grid grid-cols-2 gap-2">
        <div>
          <label class="text-slate-400 block mb-1">Swing Type</label>
          <select id="cust-side" class="w-full bg-terminal-surface border border-terminal-border rounded-lg px-3 py-2 text-white">
            <option value="LOW">Bottom to Top (Swing Low)</option>
            <option value="HIGH">Top to Bottom (Swing High)</option>
          </select>
        </div>
        <div>
          <label class="text-slate-400 block mb-1">Current Price (LTP ₹)</label>
          <input id="cust-ltp" type="number" step="0.05" placeholder="1500" class="w-full bg-terminal-surface border border-terminal-border rounded-lg px-3 py-2 text-white" />
        </div>
      </div>
      <div class="grid grid-cols-2 gap-2">
        <div>
          <label class="text-slate-400 block mb-1">Base Swing Date</label>
          <input id="cust-date" type="date" class="w-full bg-terminal-surface border border-terminal-border rounded-lg px-3 py-2 text-white" />
        </div>
        <div>
          <label class="text-slate-400 block mb-1">Base Swing Price (₹)</label>
          <input id="cust-price" type="number" step="0.05" placeholder="1420" class="w-full bg-terminal-surface border border-terminal-border rounded-lg px-3 py-2 text-white" />
        </div>
      </div>
      <button onclick="addCustomStock()" class="w-full py-2.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 font-bold text-white">Calculate & Add to Terminal</button>
    </div>
  </div>
</div>

<header class="sticky top-0 z-40 bg-[#0b0f19]/95 backdrop-blur border-b border-terminal-border px-4 py-3">
  <div class="max-w-[1600px] mx-auto flex flex-wrap items-center justify-between gap-3">
    <div class="flex items-center gap-3">
      <div class="w-9 h-9 rounded-lg bg-gradient-to-br from-amber-500 to-indigo-600 flex items-center justify-center font-bold text-white">G9</div>
      <div>
        <div class="flex items-center gap-2 flex-wrap">
          <h1 class="text-lg font-extrabold text-white">W.D. GANN CYCLE</h1>
          <span id="stock-count-badge" class="px-2 py-0.5 text-[10px] font-bold rounded-full bg-amber-500/20 text-amber-300 border border-amber-500/30">100 NSE F&O</span>
          <span class="inline-flex items-center gap-1.5 px-2.5 py-0.5 text-[11px] font-semibold rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
            <span class="w-2 h-2 rounded-full bg-emerald-400 animate-ping"></span> LIVE GITHUB NSE FEED
          </span>
        </div>
        <p id="last-updated" class="text-xs text-slate-400 font-mono">Loading live NSE F&O data...</p>
      </div>
    </div>

    <div class="flex flex-wrap items-center gap-2">
      <input id="search-input" type="text" placeholder="Search stock..." class="bg-terminal-surface border border-terminal-border rounded-lg px-3 py-1.5 text-xs text-white focus:outline-none focus:border-indigo-500" />
      <select id="sector-filter" class="bg-terminal-surface border border-terminal-border rounded-lg px-3 py-1.5 text-xs text-white">
        <option value="ALL">All 8 Sectors</option>
        <option>Banking & Finance</option>
        <option>IT & Tech</option>
        <option>Energy & Power</option>
        <option>Auto & Mobility</option>
        <option>Pharma & Healthcare</option>
        <option>Metals & Mining</option>
        <option>FMCG & Consumer</option>
        <option>Telecom & Infra</option>
      </select>
      <select id="sort-select" class="bg-terminal-surface border border-terminal-border rounded-lg px-3 py-1.5 text-xs text-amber-300 font-semibold">
        <option value="STARS_DESC">Sort: ⭐⭐⭐⭐⭐ High to Low</option>
        <option value="DATE_ASC">Sort: Exact Next Date (Asc ↑)</option>
        <option value="DATE_DESC">Sort: Exact Next Date (Desc ↓)</option>
        <option value="PRICE_ASC">Sort: Price LTP (Low to High ↑)</option>
        <option value="PRICE_DESC">Sort: Price LTP (High to Low ↓)</option>
      </select>
      <button onclick="document.getElementById('custom-modal').classList.remove('hidden')" class="px-3 py-1.5 rounded-lg bg-emerald-600/20 border border-emerald-500/40 text-emerald-300 text-xs font-bold">+ Custom Stock</button>
      <button onclick="resetOverrides()" class="px-2.5 py-1.5 rounded-lg bg-rose-600/20 border border-rose-500/40 text-rose-300 text-xs font-semibold">Reset Edits</button>
      <button onclick="loadData()" class="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white">Refresh</button>
    </div>
  </div>
</header>

<main class="max-w-[1600px] w-full mx-auto px-4 py-5 space-y-5">
  <div class="flex flex-wrap gap-2 border-b border-terminal-border pb-3">
    <button onclick="switchTab('PRIORITY')" id="tab-PRIORITY" class="tab-btn px-3.5 py-2 rounded-lg text-xs font-bold bg-indigo-600 text-white">PRIORITY DASHBOARD</button>
    <button onclick="switchTab('COMMON_TF')" id="tab-COMMON_TF" class="tab-btn px-3.5 py-2 rounded-lg text-xs font-bold bg-terminal-surface text-amber-300">🔥 D+W+M COMMON</button>
    <button onclick="switchTab('SQUARED')" id="tab-SQUARED" class="tab-btn px-3.5 py-2 rounded-lg text-xs font-bold bg-terminal-surface text-purple-300">⚡ PRICE-TIME SQUARED</button>
    <button onclick="switchTab('FLIP')" id="tab-FLIP" class="tab-btn px-3.5 py-2 rounded-lg text-xs font-bold bg-terminal-surface text-cyan-300">🔄 POST-CYCLE FLIP</button>
    <button onclick="switchTab('DAILY')" id="tab-DAILY" class="tab-btn px-3.5 py-2 rounded-lg text-xs font-bold bg-terminal-surface text-slate-300">MASTER: DAILY</button>
    <button onclick="switchTab('WEEKLY')" id="tab-WEEKLY" class="tab-btn px-3.5 py-2 rounded-lg text-xs font-bold bg-terminal-surface text-slate-300">MASTER: WEEKLY</button>
    <button onclick="switchTab('MONTHLY')" id="tab-MONTHLY" class="tab-btn px-3.5 py-2 rounded-lg text-xs font-bold bg-terminal-surface text-slate-300">MASTER: MONTHLY</button>
    <button onclick="switchTab('SECTORS')" id="tab-SECTORS" class="tab-btn px-3.5 py-2 rounded-lg text-xs font-bold bg-terminal-surface text-slate-300">8 SECTORS</button>
  </div>

  <div id="content-area"></div>
</main>

<script>
let GLOBAL_DATA = null;
let CURRENT_TAB = 'PRIORITY';
const OVERRIDE_KEY = 'gann_manual_overrides_v1';
const CUSTOM_KEY = 'gann_custom_stocks_v1';

function calcManualGann(basePrice, baseDateStr, ltp, sideType) {
  const bp = parseFloat(basePrice);
  const r = Math.sqrt(Math.max(1, bp));
  const degs =;
  const levels = {
    buy_above: +((r + 0.25) ** 2).toFixed(2),
    sell_below: +(Math.max(0.05, (r - 0.25) ** 2)).toFixed(2)
  };
  degs.forEach(d => {
    levels['up_' + d] = +((r + d / 180) ** 2).toFixed(2);
    levels['dn_' + d] = +(Math.max(0.05, (r - d / 180) ** 2)).toFixed(2);
  });

  const baseDt = new Date(baseDateStr);
  const today = new Date();
