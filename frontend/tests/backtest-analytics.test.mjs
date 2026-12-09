import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import test from 'node:test';
import ts from 'typescript';

function loadTsModule(relPath) {
  const module = { exports: {} };
  const source = fs.readFileSync(new URL(relPath, import.meta.url), 'utf8');
  const js = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
    },
  }).outputText;
  vm.runInNewContext(js, { module, exports: module.exports });
  return module.exports;
}

const analytics = loadTsModule('../src/lib/backtest-analytics.ts');
const parser = loadTsModule('../src/lib/quantstats-parser.ts');

function makeDailyCurve(equities, startIso = '2026-01-01T00:00:00Z') {
  const startMs = Date.parse(startIso);
  const initial = equities[0] || 10000;
  let peak = initial;
  return equities.map((eq, idx) => {
    if (eq > peak) peak = eq;
    return {
      timestamp: new Date(startMs + idx * 86_400_000).toISOString(),
      balance: eq,
      unrealized_pnl: 0,
      equity: eq,
      return_pct: ((eq - initial) / initial) * 100,
      drawdown_pct: peak > 0 ? ((eq - peak) / peak) * 100 : 0,
    };
  });
}

test('downsampleEquityCurve preserves extrema, respects maxPoints, and validates log scale', () => {
  const raw = [];
  const startMs = Date.parse('2026-01-01T00:00:00Z');
  let peak = 10000;
  for (let i = 0; i < 1200; i++) {
    let eq = 10000 + i * 2;
    if (i === 345) eq = 18500; // global peak
    if (i === 710) eq = 6200;  // global trough / deepest dd
    if (eq > peak) peak = eq;
    raw.push({
      timestamp: new Date(startMs + i * 3_600_000).toISOString(),
      balance: eq,
      unrealized_pnl: 0,
      equity: eq,
      return_pct: ((eq - 10000) / 10000) * 100,
      drawdown_pct: ((eq - peak) / peak) * 100,
    });
  }

  const sampled = analytics.downsampleEquityCurve(raw, 120);
  assert.ok(sampled.length <= 120);
  assert.equal(sampled[0].sourceIndex, 0);
  assert.equal(sampled[sampled.length - 1].sourceIndex, 1199);
  assert.ok(sampled.some((p) => p.equity === 18500));
  assert.ok(sampled.some((p) => p.equity === 6200));
  assert.equal(analytics.canUseLogScale(sampled), true);

  // Non-positive equity disables log scale
  const zeroCurve = analytics.downsampleEquityCurve(makeDailyCurve([10000, 0, 5000]));
  assert.equal(analytics.canUseLogScale(zeroCurve), false);
});

test('computePeriodReturns switches cleanly between daily and intraday period granularity', () => {
  const dailyCurve = makeDailyCurve([10000, 10200, 10098, 10500, 10605]);
  const dailyRes = analytics.computePeriodReturns(dailyCurve);
  assert.equal(dailyRes.granularity, 'daily');
  assert.equal(dailyRes.points.length, 4);
  assert.equal(dailyRes.positiveCount, 3);
  assert.equal(dailyRes.negativeCount, 1);

  // Sub-3-day intraday curve uses period granularity
  const startMs = Date.parse('2026-01-01T00:00:00Z');
  const intraday = [10000, 10100, 10050, 10200].map((eq, idx) => ({
    timestamp: new Date(startMs + idx * 3_600_000).toISOString(),
    balance: eq,
    unrealized_pnl: 0,
    equity: eq,
    return_pct: ((eq - 10000) / 10000) * 100,
    drawdown_pct: 0,
  }));
  const intraRes = analytics.computePeriodReturns(intraday);
  assert.equal(intraRes.granularity, 'period');
  assert.equal(intraRes.points.length, 3);
});

test('computeReturnDistribution sums bin counts and orders CVaR <= VaR', () => {
  const equities = [10000];
  const steps = [0.02, -0.015, 0.01, -0.03, 0.025, -0.005, 0.015, -0.02, 0.03, -0.01];
  for (let i = 0; i < 40; i++) {
    equities.push(equities[equities.length - 1] * (1 + steps[i % steps.length]));
  }
  const periodRes = analytics.computePeriodReturns(makeDailyCurve(equities));
  const dist = analytics.computeReturnDistribution(periodRes.points, 12);

  assert.equal(dist.bins.length, 12);
  const totalCount = dist.bins.reduce((acc, b) => acc + b.count, 0);
  assert.equal(totalCount, periodRes.points.length);
  assert.ok(dist.var95 !== null && dist.cvar95 !== null);
  assert.ok(dist.cvar95 <= dist.var95);

  // Flat series yields empty bins without NaN
  const flatRes = analytics.computePeriodReturns(makeDailyCurve([10000, 10000, 10000, 10000, 10000]));
  const flatDist = analytics.computeReturnDistribution(flatRes.points, 10);
  assert.deepEqual(JSON.parse(JSON.stringify(flatDist.bins)), []);
  assert.equal(flatDist.stdDev, 0);
});

test('computeRollingMetrics handles volatile and flat series without NaN', () => {
  const equities = [10000];
  for (let i = 1; i <= 60; i++) {
    const pct = i % 3 === 0 ? -0.012 : 0.014;
    equities.push(equities[equities.length - 1] * (1 + pct));
  }
  const rolling = analytics.computeRollingMetrics(makeDailyCurve(equities), 365, 14);
  assert.equal(rolling.window, 14);
  assert.ok(rolling.points.length > 0);
  assert.ok(rolling.points.every((p) => p.sharpe !== null && Number.isFinite(p.sharpe)));
  assert.ok(rolling.points.every((p) => p.sortino !== null && Number.isFinite(p.sortino)));
  assert.ok(rolling.points.every((p) => p.volatilityPct !== null && Number.isFinite(p.volatilityPct)));

  const flatRolling = analytics.computeRollingMetrics(makeDailyCurve(new Array(20).fill(10000)), 365, 7);
  assert.ok(flatRolling.points.every((p) => p.sharpe === null && p.sortino === null && p.volatilityPct === 0));
});

test('computeMonthlyHeatmap compounds monthly and YTD returns accurately across years', () => {
  // Dec 2025 seed -> Jan 2026 (+10%) -> Feb 2026 (-5%) -> Jan 2027 (+20%)
  const points = [
    { timestamp: '2025-12-31T23:00:00Z', balance: 10000, unrealized_pnl: 0, equity: 10000, return_pct: 0, drawdown_pct: 0 },
    { timestamp: '2026-01-31T23:00:00Z', balance: 11000, unrealized_pnl: 0, equity: 11000, return_pct: 10, drawdown_pct: 0 },
    { timestamp: '2026-02-28T23:00:00Z', balance: 10450, unrealized_pnl: 0, equity: 10450, return_pct: 4.5, drawdown_pct: -5 },
    { timestamp: '2027-01-31T23:00:00Z', balance: 12540, unrealized_pnl: 0, equity: 12540, return_pct: 25.4, drawdown_pct: 0 },
  ];
  const heatmap = analytics.computeMonthlyHeatmap(points);
  assert.equal(heatmap.years.length, 2);
  assert.equal(heatmap.years[0].year, 2026);
  assert.ok(Math.abs(heatmap.years[0].months[0] - 10) < 1e-6);
  assert.ok(Math.abs(heatmap.years[0].months[1] - -5) < 1e-6);
  assert.ok(Math.abs(heatmap.years[0].ytdPct - 4.5) < 1e-6);

  assert.equal(heatmap.years[1].year, 2027);
  assert.ok(Math.abs(heatmap.years[1].months[0] - 20) < 1e-6);
  assert.ok(Math.abs(heatmap.years[1].ytdPct - 20) < 1e-6);
});

test('computeWorstDrawdowns prefers parsed QuantStats drawdowns and falls back to equity curve', () => {
  const curve = makeDailyCurve([10000, 11000, 9900, 11500, 9200]);
  const fallback = analytics.computeWorstDrawdowns(null, curve);
  assert.equal(fallback.length, 2);
  assert.ok(Math.abs(fallback[0].drawdownPct - -20) < 1e-6);
  assert.equal(fallback[0].isOngoing, true);
  assert.ok(Math.abs(fallback[1].drawdownPct - -10) < 1e-6);
  assert.equal(fallback[1].isOngoing, false);

  const parsed = parser.parseQuantStatsHtml(`
    <div id="ddinfo"><table>
      <thead><tr><th>Started</th><th>Recovered</th><th>Drawdown</th><th>Days</th></tr></thead>
      <tbody><tr><td>2026-01-01</td><td>2026-01-04</td><td>-15.50</td><td>3</td></tr></tbody>
    </table></div>
  `);
  const preferred = analytics.computeWorstDrawdowns(parsed, curve);
  assert.equal(preferred.length, 1);
  assert.equal(preferred[0].drawdownPct, -15.5);
});

test('computeTradeAnalytics summarizes streaks, sides, payoff ratio, and cumulative PnL', () => {
  const trades = [
    { position_id: '1', side: 'LONG', status: 'CLOSED', opened_at: '2026-01-01T00:00:00Z', closed_at: '2026-01-01T01:00:00Z', duration_seconds: 3600, commissions: 2, realized_pnl: 100, realized_return: 0.01 },
    { position_id: '2', side: 'LONG', status: 'CLOSED', opened_at: '2026-01-01T02:00:00Z', closed_at: '2026-01-01T03:00:00Z', duration_seconds: 3600, commissions: 2, realized_pnl: 50, realized_return: 0.005 },
    { position_id: '3', side: 'SHORT', status: 'CLOSED', opened_at: '2026-01-01T04:00:00Z', closed_at: '2026-01-01T06:00:00Z', duration_seconds: 7200, commissions: 3, realized_pnl: -60, realized_return: -0.006 },
  ];
  const res = analytics.computeTradeAnalytics(trades, [], {});
  assert.equal(res.totalTrades, 3);
  assert.equal(res.winners, 2);
  assert.equal(res.losers, 1);
  assert.equal(res.maxWinStreak, 2);
  assert.equal(res.maxLossStreak, 1);
  assert.equal(res.netRealizedPnl, 90);
  assert.equal(res.profitFactor, 2.5);
  assert.equal(res.payoffRatio, 1.25);
  assert.equal(res.longStats.count, 2);
  assert.equal(res.shortStats.count, 1);
  assert.deepEqual(
    JSON.parse(JSON.stringify(res.tradeSeries.map((t) => t.cumulativePnl))),
    [100, 150, 90],
  );
});

test('buildMetricCategories preserves all QuantStats metrics including uncategorized items', () => {
  const parsed = parser.parseQuantStatsHtml(`
    <table>
      <thead><tr><th>Metric</th><th>Strategy</th></tr></thead>
      <tbody>
        <tr><td>Cumulative Return</td><td>12.5%</td></tr>
        <tr><td>Sharpe</td><td>1.85</td></tr>
        <tr><td>Custom Exotic Ratio</td><td>3.14</td></tr>
      </tbody>
    </table>
  `);
  const tradeStats = analytics.computeTradeAnalytics([], [], {});
  const cats = analytics.buildMetricCategories(parsed, { net_pnl: 1250 }, tradeStats, 'USDT');

  const allKeys = cats.flatMap((c) => c.items.map((i) => i.key));
  assert.ok(allKeys.includes('cumulative_return'));
  assert.ok(allKeys.includes('sharpe'));
  assert.ok(allKeys.includes('custom_exotic_ratio'));
  assert.ok(allKeys.includes('net_pnl'));
});
