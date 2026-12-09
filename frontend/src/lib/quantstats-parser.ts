/**
 * Pure, DOM-free parser for QuantStats HTML tearsheets (`quantstats_html`).
 *
 * Strips large inline `<svg>`, `<style>`, and `<script>` blocks upfront so
 * multi-megabyte QuantStats reports parse in sub-millisecond time in both
 * browsers and `node --test`.
 */

export type QuantStatsMetricUnit =
  | "percent"
  | "ratio"
  | "days"
  | "count"
  | "date"
  | "text";

export interface QuantStatsMetricRow {
  key: string;
  label: string;
  rawValue: string;
  numericValue: number | null;
  unit: QuantStatsMetricUnit;
  isMissing: boolean;
  groupIndex: number;
}

export interface QuantStatsEoyRow {
  year: string;
  returnPct: number | null;
  cumulativePct: number | null;
}

export interface QuantStatsDrawdownRow {
  started: string;
  recovered: string;
  drawdownPct: number | null;
  days: number | null;
}

export interface ParsedQuantStatsSheet {
  title: string | null;
  dateRange: string | null;
  periodsPerYear: number | null;
  riskFreeRate: string | null;
  quantstatsVersion: string | null;
  metrics: QuantStatsMetricRow[];
  metricsByKey: Record<string, QuantStatsMetricRow>;
  eoyReturns: QuantStatsEoyRow[];
  worstDrawdowns: QuantStatsDrawdownRow[];
}

const MISSING_TOKENS = new Set([
  "",
  "-",
  "–",
  "—",
  "%",
  "nan",
  "nan%",
  "none",
  "null",
  "inf",
  "-inf",
  "+inf",
  "n/a",
]);

const NAMED_ENTITIES: Record<string, string> = {
  amp: "&",
  lt: "<",
  gt: ">",
  quot: '"',
  apos: "'",
  nbsp: " ",
  bull: "•",
  mdash: "—",
  ndash: "–",
  minus: "-",
  times: "×",
  divide: "÷",
  plusmn: "±",
  radic: "√",
  deg: "°",
  permil: "‰",
};

/** Decode HTML named and numeric character entities into plain Unicode text. */
export function decodeHtmlEntities(input: string): string {
  return input.replace(
    /&(#x[0-9a-fA-F]+|#[0-9]+|[a-zA-Z][a-zA-Z0-9]+);/g,
    (full, entity: string) => {
      if (entity.startsWith("#x") || entity.startsWith("#X")) {
        const code = Number.parseInt(entity.slice(2), 16);
        return Number.isFinite(code) ? String.fromCodePoint(code) : full;
      }
      if (entity.startsWith("#")) {
        const code = Number.parseInt(entity.slice(1), 10);
        return Number.isFinite(code) ? String.fromCodePoint(code) : full;
      }
      return NAMED_ENTITIES[entity.toLowerCase()] ?? full;
    },
  );
}

function stripTagsAndDecode(html: string): string {
  const withoutTags = html.replace(/<[^>]*>/g, " ");
  return decodeHtmlEntities(withoutTags).replace(/\s+/g, " ").trim();
}

/**
 * Normalize a QuantStats display metric label into a stable lookup key.
 *
 * Examples:
 * - `"CAGR﹪"` -> `"cagr"`
 * - `"Sortino/√2"` -> `"sortino_sqrt2"`
 * - `"Volatility (ann.)"` -> `"volatility_ann"`
 */
export function normalizeQuantStatsKey(label: string): string {
  return label
    .toLowerCase()
    .replace(/[\ufe6a%]/g, "")
    .replace(/√/g, "sqrt")
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
}

function cleanMetricLabel(rawLabel: string): string {
  return rawLabel.replace(/\ufe6a/g, "").replace(/\s+/g, " ").trim();
}

function parseNumericToken(raw: string): {
  numericValue: number | null;
  hasPercent: boolean;
  normalizedRaw: string;
} {
  const trimmed = raw.trim();
  const hasPercent = trimmed.endsWith("%");
  const stripped = (hasPercent ? trimmed.slice(0, -1) : trimmed)
    .replace(/,/g, "")
    .trim();

  if (!stripped || !/^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(stripped)) {
    return { numericValue: null, hasPercent, normalizedRaw: trimmed };
  }

  let parsed = Number(stripped);
  if (!Number.isFinite(parsed)) {
    return { numericValue: null, hasPercent, normalizedRaw: trimmed };
  }

  let normalizedRaw = trimmed;
  if (Object.is(parsed, -0) || parsed === 0) {
    parsed = 0;
    if (normalizedRaw.startsWith("-")) {
      normalizedRaw = normalizedRaw.slice(1);
    }
  }

  return { numericValue: parsed, hasPercent, normalizedRaw };
}

function parseMetricCell(
  label: string,
  rawCell: string,
  groupIndex: number,
): QuantStatsMetricRow {
  const cleanedLabel = cleanMetricLabel(label);
  const key = normalizeQuantStatsKey(cleanedLabel);
  const trimmed = rawCell.trim();

  if (MISSING_TOKENS.has(trimmed.toLowerCase())) {
    const fallbackUnit: QuantStatsMetricUnit = /days/i.test(cleanedLabel)
      ? "days"
      : /consecutive/i.test(cleanedLabel)
        ? "count"
        : /date|period/i.test(cleanedLabel)
          ? "date"
          : "text";
    return {
      key,
      label: cleanedLabel,
      rawValue: "—",
      numericValue: null,
      unit: fallbackUnit,
      isMissing: true,
      groupIndex,
    };
  }

  const { numericValue, hasPercent, normalizedRaw } = parseNumericToken(trimmed);
  let unit: QuantStatsMetricUnit;
  if (hasPercent) {
    unit = "percent";
  } else if (/^\d{4}-\d{2}-\d{2}$/.test(normalizedRaw)) {
    unit = "date";
  } else if (/days/i.test(cleanedLabel) && numericValue !== null) {
    unit = "days";
  } else if (/consecutive/i.test(cleanedLabel) && numericValue !== null) {
    unit = "count";
  } else if (numericValue !== null) {
    unit = "ratio";
  } else {
    unit = "text";
  }

  return {
    key,
    label: cleanedLabel,
    rawValue: normalizedRaw,
    numericValue,
    unit,
    isMissing: false,
    groupIndex,
  };
}

interface ParsedHtmlRow {
  cells: string[];
  hasHeaderCells: boolean;
  isDivider: boolean;
}

interface ParsedHtmlTable {
  headers: string[];
  rows: ParsedHtmlRow[];
}

function extractRowCells(trInner: string): ParsedHtmlRow {
  const isHr = /<hr\b/i.test(trInner);
  const cells: string[] = [];
  let hasHeaderCells = false;
  let hasColspan = false;

  const cellRegex = /<(th|td)\b([^>]*)>([\s\S]*?)<\/\1>/gi;
  let match: RegExpExecArray | null;
  while ((match = cellRegex.exec(trInner)) !== null) {
    if (match[1].toLowerCase() === "th") {
      hasHeaderCells = true;
    }
    if (/\bcolspan\s*=/i.test(match[2])) {
      hasColspan = true;
    }
    cells.push(stripTagsAndDecode(match[3]));
  }

  const allBlank = cells.every((c) => c === "");
  const isDivider = isHr || (hasColspan && allBlank);
  return { cells, hasHeaderCells, isDivider };
}

function extractRowsFromSection(sectionHtml: string): ParsedHtmlRow[] {
  const rows: ParsedHtmlRow[] = [];
  const trRegex = /<tr\b[^>]*>([\s\S]*?)<\/tr>/gi;
  let match: RegExpExecArray | null;
  while ((match = trRegex.exec(sectionHtml)) !== null) {
    rows.push(extractRowCells(match[1]));
  }
  return rows;
}

function parseTables(strippedHtml: string): ParsedHtmlTable[] {
  const tables: ParsedHtmlTable[] = [];
  const tableRegex = /<table\b[^>]*>([\s\S]*?)<\/table>/gi;
  let match: RegExpExecArray | null;

  while ((match = tableRegex.exec(strippedHtml)) !== null) {
    const tableInner = match[1];
    const theadMatch = /<thead\b[^>]*>([\s\S]*?)<\/thead>/i.exec(tableInner);
    const tbodyMatch = /<tbody\b[^>]*>([\s\S]*?)<\/tbody>/i.exec(tableInner);

    let headers: string[] = [];
    let bodyRows: ParsedHtmlRow[] = [];

    if (theadMatch) {
      const theadRows = extractRowsFromSection(theadMatch[1]);
      if (theadRows.length > 0) {
        headers = theadRows[0].cells;
      }
      if (tbodyMatch) {
        bodyRows = extractRowsFromSection(tbodyMatch[1]);
      } else {
        const rest = tableInner.replace(theadMatch[0], "");
        bodyRows = extractRowsFromSection(rest);
      }
    } else {
      const allRows = extractRowsFromSection(
        tbodyMatch ? tbodyMatch[1] : tableInner,
      );
      if (allRows.length > 0 && allRows[0].hasHeaderCells) {
        headers = allRows[0].cells;
        bodyRows = allRows.slice(1);
      } else {
        bodyRows = allRows;
      }
    }

    tables.push({ headers, rows: bodyRows });
  }

  return tables;
}

function extractHeaderMetadata(strippedHtml: string): {
  title: string | null;
  dateRange: string | null;
  periodsPerYear: number | null;
  riskFreeRate: string | null;
  quantstatsVersion: string | null;
} {
  let title: string | null = null;
  let dateRange: string | null = null;
  let periodsPerYear: number | null = null;
  let riskFreeRate: string | null = null;
  let quantstatsVersion: string | null = null;

  const h1Match = /<h1\b[^>]*>([\s\S]*?)<\/h1>/i.exec(strippedHtml);
  if (h1Match) {
    const h1Inner = h1Match[1];
    const dtMatch = /<dt\b[^>]*>([\s\S]*?)<\/dt>/i.exec(h1Inner);
    if (dtMatch) {
      const dtText = stripTagsAndDecode(dtMatch[1]);
      dateRange = dtText || null;
      const titleHtml = h1Inner.replace(dtMatch[0], "");
      const titleText = stripTagsAndDecode(titleHtml);
      title = titleText || null;
    } else {
      const titleText = stripTagsAndDecode(h1Inner);
      title = titleText || null;
    }
  }

  const h4Match = /<h4\b[^>]*>([\s\S]*?)<\/h4>/i.exec(strippedHtml);
  if (h4Match) {
    const h4Text = stripTagsAndDecode(h4Match[1]);
    const periodsMatch = /Periods\/Year:\s*([0-9,]+(?:\.[0-9]+)?)/i.exec(h4Text);
    if (periodsMatch) {
      const parsed = Number(periodsMatch[1].replace(/,/g, ""));
      if (Number.isFinite(parsed)) {
        periodsPerYear = parsed;
      }
    }
    const rfMatch = /\bRF:\s*([^|•\n\r]+)/i.exec(h4Text);
    if (rfMatch) {
      const rfText = rfMatch[1].trim();
      riskFreeRate = rfText || null;
    }
    const verMatch = /QuantStats\s*\(\s*v\.?\s*([^)]+)\)/i.exec(h4Text);
    if (verMatch) {
      const verText = verMatch[1].trim();
      quantstatsVersion = verText || null;
    }
  }

  return { title, dateRange, periodsPerYear, riskFreeRate, quantstatsVersion };
}

/**
 * Parse a sanitized QuantStats HTML report string into structured metrics,
 * end-of-year returns, and worst drawdown tables.
 */
export function parseQuantStatsHtml(
  html: string | null | undefined,
): ParsedQuantStatsSheet | null {
  if (!html || typeof html !== "string" || !html.trim()) {
    return null;
  }

  // Drop multi-MB SVGs, styles, scripts, and HTML comments before scanning.
  const stripped = html
    .replace(/<svg\b[\s\S]*?<\/svg>/gi, "")
    .replace(/<style\b[\s\S]*?<\/style>/gi, "")
    .replace(/<script\b[\s\S]*?<\/script>/gi, "")
    .replace(/<!--[\s\S]*?-->/g, "");

  const meta = extractHeaderMetadata(stripped);
  const tables = parseTables(stripped);

  const metrics: QuantStatsMetricRow[] = [];
  const metricsByKey: Record<string, QuantStatsMetricRow> = {};
  const eoyReturns: QuantStatsEoyRow[] = [];
  const worstDrawdowns: QuantStatsDrawdownRow[] = [];

  for (const table of tables) {
    const normalizedHeaders = table.headers.map((h) => h.trim().toLowerCase());
    const firstHeader = normalizedHeaders[0] ?? "";

    if (firstHeader === "metric") {
      const strategyIdx = normalizedHeaders.findIndex((h) =>
        h.includes("strategy"),
      );
      const valueIdx = strategyIdx >= 1 ? strategyIdx : 1;
      let groupIndex = 0;

      for (const row of table.rows) {
        if (row.isDivider) {
          if (metrics.length > 0) {
            groupIndex += 1;
          }
          continue;
        }
        if (row.cells.length < 2) continue;
        const rawLabel = row.cells[0] ?? "";
        if (!rawLabel.trim()) continue;
        const rawVal = row.cells[valueIdx] ?? "";
        const parsedRow = parseMetricCell(rawLabel, rawVal, groupIndex);
        if (!parsedRow.key) continue;

        metrics.push(parsedRow);
        if (!(parsedRow.key in metricsByKey)) {
          metricsByKey[parsedRow.key] = parsedRow;
        }
      }
      continue;
    }

    if (firstHeader === "year") {
      const yearIdx = Math.max(0, normalizedHeaders.indexOf("year"));
      const retIdx = normalizedHeaders.indexOf("return");
      const cumIdx = normalizedHeaders.indexOf("cumulative");
      const effectiveRetIdx = retIdx >= 0 ? retIdx : 1;
      const effectiveCumIdx = cumIdx >= 0 ? cumIdx : 2;

      for (const row of table.rows) {
        if (row.isDivider || row.cells.length < 2) continue;
        const year = (row.cells[yearIdx] ?? "").trim();
        if (!year) continue;
        const retToken = row.cells[effectiveRetIdx] ?? "";
        const cumToken = row.cells[effectiveCumIdx] ?? "";
        const retVal = MISSING_TOKENS.has(retToken.toLowerCase())
          ? null
          : parseNumericToken(retToken).numericValue;
        const cumVal = MISSING_TOKENS.has(cumToken.toLowerCase())
          ? null
          : parseNumericToken(cumToken).numericValue;
        eoyReturns.push({
          year,
          returnPct: retVal,
          cumulativePct: cumVal,
        });
      }
      continue;
    }

    if (firstHeader === "started") {
      const startedIdx = Math.max(0, normalizedHeaders.indexOf("started"));
      const recoveredIdx = normalizedHeaders.indexOf("recovered");
      const ddIdx = normalizedHeaders.indexOf("drawdown");
      const daysIdx = normalizedHeaders.indexOf("days");

      const effectiveRecoveredIdx = recoveredIdx >= 0 ? recoveredIdx : 1;
      const effectiveDdIdx = ddIdx >= 0 ? ddIdx : 2;
      const effectiveDaysIdx = daysIdx >= 0 ? daysIdx : 3;

      for (const row of table.rows) {
        if (row.isDivider || row.cells.length < 3) continue;
        const started = (row.cells[startedIdx] ?? "").trim();
        if (!started) continue;
        const recoveredRaw = (row.cells[effectiveRecoveredIdx] ?? "").trim();
        const ddToken = row.cells[effectiveDdIdx] ?? "";
        const daysToken = row.cells[effectiveDaysIdx] ?? "";
        const drawdownPct = MISSING_TOKENS.has(ddToken.toLowerCase())
          ? null
          : parseNumericToken(ddToken).numericValue;
        const days = MISSING_TOKENS.has(daysToken.toLowerCase())
          ? null
          : parseNumericToken(daysToken).numericValue;
        worstDrawdowns.push({
          started,
          recovered: recoveredRaw || "Ongoing",
          drawdownPct,
          days,
        });
      }
    }
  }

  const hasContent =
    metrics.length > 0 ||
    eoyReturns.length > 0 ||
    worstDrawdowns.length > 0 ||
    meta.title !== null ||
    meta.quantstatsVersion !== null;

  if (!hasContent) {
    return null;
  }

  return {
    ...meta,
    metrics,
    metricsByKey,
    eoyReturns,
    worstDrawdowns,
  };
}
