const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {test} = require('node:test');

const source = fs.readFileSync(path.join(__dirname, '../api/admin/static/app.js'), 'utf8');
const escFn = source.slice(source.indexOf('const esc ='), source.indexOf('const paths ='));
const emptyFn = source.slice(source.indexOf('function empty('), source.indexOf('function errorState('));
const agentNameFn = source.slice(source.indexOf('const agentNames='), source.indexOf('function syncUnavailableModels('));
const unavailableSummaryFn = source.slice(source.indexOf('function unavailableModelSummary('), source.indexOf('function renderPlatformAlert('));
const modelAndUsageFns = source.slice(source.indexOf('function modelOptions('), source.indexOf('function renderUsageShell('));

function setup() {
  const context = vm.createContext({
    icon: name => `<svg data-icon="${name}"></svg>`,
  });
  vm.runInContext(`${escFn}\n${emptyFn}\n${agentNameFn}\n${unavailableSummaryFn}\n${modelAndUsageFns}`, context);
  return context;
}

test('modelOptions deduplicates openrouter_id and preserves current selection', () => {
  const context = setup();
  const options = context.modelOptions(
    [
      {openrouter_id: 'openai/gpt-4o', name: 'GPT-4o'},
      {openrouter_id: 'openai/gpt-4o', name: 'Duplicate'},
      {openrouter_id: 'google/gemini-2.5-pro', name: 'google/gemini-2.5-pro'},
    ],
    {openrouter_id: 'anthropic/claude-3.5-sonnet', name: 'Claude 3.5 Sonnet'},
  );
  assert.equal(options.length, 4); // placeholder + current + 2 unique models
  assert.equal(options[0].id, '');
  assert.equal(options[1].id, 'anthropic/claude-3.5-sonnet');
  assert.equal(options[2].id, 'openai/gpt-4o');
  assert.equal(options[3].name, 'google/gemini-2.5-pro');
});

test('modelOptions shows empty placeholder when no models match and no current model', () => {
  const context = setup();
  const options = context.modelOptions([]);
  assert.equal(options.length, 1);
  assert.equal(options[0].id, '');
  assert.match(options[0].name, /Nenhum modelo/);
});

test('renderDailyChartSvg renders bars for non-zero series and empty state for zero series', () => {
  const context = setup();
  const emptyHtml = context.renderDailyChartSvg([{date: '2026-12-20', cost: 0, interactions: 0, tokens: 0}]);
  assert.match(emptyHtml, /Sem consumo no período/);

  const chartHtml = context.renderDailyChartSvg([
    {date: '2026-12-20', cost: 0.12, interactions: 4, tokens: 1200},
    {date: '2026-12-21', cost: 0.45, interactions: 9, tokens: 3500},
  ]);
  assert.match(chartHtml, /<svg class="usage-svg"/);
  assert.match(chartHtml, /data-chart-info="20\/12\/2026/);
  assert.match(chartHtml, /data-chart-info="21\/12\/2026/);
});

test('renderGroupChartSvg escapes group names and distinguishes DM bars', () => {
  const context = setup();
  const html = context.renderGroupChartSvg([
    {group_id: 1, group_name: 'Grupo <script>alert(1)</script>', is_dm: false, cost: 1.5, interactions: 10, tokens: 5000, share: 75},
    {group_id: null, group_name: 'Conversas privadas (DM)', is_dm: true, cost: 0.5, interactions: 5, tokens: 1500, share: 25},
  ]);
  assert.doesNotMatch(html, /<script>/);
  assert.match(html, /&lt;script&gt;/);
  assert.match(html, /chart-bar-dm/);
});

test('renderModelChartSvg renders escaped model bars and empty state', () => {
  const context = setup();
  assert.match(context.renderModelChartSvg([]), /Sem consumo por modelo/);
  const html = context.renderModelChartSvg([
    {model_id: 1, model_name: 'GPT <4o>', openrouter_id: 'openai/gpt-4o', cost: 1.2, interactions: 8, tokens: 4000, share: 80},
  ]);
  assert.doesNotMatch(html, /<4o>/);
  assert.match(html, /openai\/gpt-4o/);
});

test('unavailable models are labeled in modelOptions and summarized for platform alerts', () => {
  const context = setup();
  const options = context.modelOptions(
    [{openrouter_id: 'openai/gpt-4o', name: 'GPT-4o'}],
    {openrouter_id: 'legacy/old-model', name: 'Old Model', unavailable: true},
  );
  assert.match(options[1].name, /indisponível no OpenRouter/);

  assert.equal(context.unavailableModelSummary({agents: [], overrides: []}), null);
  const summary = context.unavailableModelSummary({
    agents: [{id: 1, name: 'conversation-dm', openrouter_id: 'legacy/old-model'}],
    overrides: [{id: 2, agent_name: 'filter', group_name: 'Equipe', openrouter_id: 'legacy/filter-old'}],
  });
  assert.equal(summary.total, 2);
  assert.match(summary.parts, /1 agente e 1 exceção por conversa/);
  assert.match(summary.preview, /legacy\/old-model/);
  assert.match(summary.preview, /legacy\/filter-old/);
});
