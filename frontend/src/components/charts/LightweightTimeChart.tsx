import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  AreaSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  LineStyle,
  PriceScaleMode,
  createChart,
  type AreaSeriesPartialOptions,
  type HistogramData,
  type IChartApi,
  type ISeriesApi,
  type LineData,
  type LineSeriesPartialOptions,
  type MouseEventParams,
  type SeriesType,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import { RotateCcw } from "lucide-react";
import { CHART_COLORS } from "@/components/backtests/ChartPrimitives";
import { cn } from "@/lib/utils";

/**
 * Parse an ISO string, "YYYY-MM-DD", "YYYY-MM-DD HH:MM:SS", or epoch ms/s
 * into a UTC Unix timestamp in seconds for Lightweight Charts.
 */
export function parseToUnixSeconds(
  input: string | number | null | undefined,
): number | null {
  if (typeof input === "number") {
    if (!Number.isFinite(input)) return null;
    return input > 1e11 ? Math.floor(input / 1000) : Math.floor(input);
  }
  if (typeof input !== "string") return null;
  const trimmed = input.trim();
  if (!trimmed) return null;

  let normalized = trimmed.replace(/\s+UTC$/i, "Z");
  if (/^\d{4}-\d{2}-\d{2}$/.test(normalized)) {
    normalized = `${normalized}T00:00:00Z`;
  } else if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(normalized)) {
    normalized = `${normalized.replace(" ", "T")}Z`;
  }

  const ms = Date.parse(normalized);
  if (!Number.isFinite(ms)) return null;
  return Math.floor(ms / 1000);
}

/**
 * Convert a color hex/rgb string to an rgba() string with the requested alpha.
 */
function withAlpha(color: string, alpha: number): string {
  const hex = color.trim();
  if (hex.startsWith("#")) {
    const raw = hex.slice(1);
    const full =
      raw.length === 3
        ? raw
            .split("")
            .map((c) => c + c)
            .join("")
        : raw;
    if (full.length === 6) {
      const r = parseInt(full.slice(0, 2), 16);
      const g = parseInt(full.slice(2, 4), 16);
      const b = parseInt(full.slice(4, 6), 16);
      if (Number.isFinite(r) && Number.isFinite(g) && Number.isFinite(b)) {
        return `rgba(${r}, ${g}, ${b}, ${alpha})`;
      }
    }
  }
  return color;
}

export interface ChartReferenceLine {
  value: number;
  color: string;
  dashed?: boolean;
  label?: string;
}

export interface ChartHighlightBand {
  id: string;
  startTime: number;
  endTime: number;
  color?: string;
}

export interface LightweightAreaSeriesSpec<T> {
  kind: "area";
  points: ReadonlyArray<T>;
  getTime: (pt: T) => number | null;
  getValue: (pt: T) => number | null;
  color: string;
  topColor?: string;
  bottomColor?: string;
  lineWidth?: 1 | 2 | 3 | 4;
  invertFilledArea?: boolean;
}

export interface LightweightLineSeriesSpec<T> {
  kind: "line";
  points: ReadonlyArray<T>;
  getTime: (pt: T) => number | null;
  getValue: (pt: T) => number | null;
  color: string;
  lineWidth?: 1 | 2 | 3 | 4;
  dashed?: boolean;
}

export interface LightweightHistogramSeriesSpec<T> {
  kind: "histogram";
  points: ReadonlyArray<T>;
  getTime: (pt: T) => number | null;
  getValue: (pt: T) => number | null;
  getColor?: (pt: T, value: number) => string;
  base?: number;
}

export type LightweightPrimarySeriesSpec<T> =
  | LightweightAreaSeriesSpec<T>
  | LightweightLineSeriesSpec<T>
  | LightweightHistogramSeriesSpec<T>;

export interface LightweightTimeChartProps<T> {
  height: number;
  primarySeries: LightweightPrimarySeriesSpec<T>;
  secondarySeries?: LightweightLineSeriesSpec<T> | null;
  referenceLines?: ReadonlyArray<ChartReferenceLine>;
  highlightBands?: ReadonlyArray<ChartHighlightBand>;
  priceScaleMode?: "linear" | "log";
  formatPrice?: (value: number) => string;
  showTimeOnAxis?: boolean;
  renderTooltip?: (point: T) => ReactNode;
  className?: string;
}

interface BandRect {
  id: string;
  left: number;
  width: number;
  color: string;
}

interface HoverState<T> {
  point: T;
  x: number;
  y: number;
}

/**
 * Deduplicates and sorts points by strictly ascending UTC seconds.
 * When multiple points land on the same second, the latest one wins.
 */
function normalizePoints<T>(
  points: ReadonlyArray<T>,
  getTime: (pt: T) => number | null,
  getValue: (pt: T) => number | null,
): {
  entries: Array<{ time: UTCTimestamp; value: number; raw: T }>;
  byTime: Map<number, T>;
} {
  const map = new Map<number, { time: UTCTimestamp; value: number; raw: T }>();
  for (let i = 0; i < points.length; i++) {
    const raw = points[i];
    const t = getTime(raw);
    const v = getValue(raw);
    if (t === null || !Number.isFinite(t) || v === null || !Number.isFinite(v)) {
      continue;
    }
    const sec = Math.floor(t) as UTCTimestamp;
    map.set(sec, { time: sec, value: v, raw });
  }
  const entries = Array.from(map.values()).sort((a, b) => a.time - b.time);
  const byTime = new Map<number, T>();
  for (const e of entries) {
    byTime.set(e.time, e.raw);
  }
  return { entries, byTime };
}

export function LightweightTimeChart<T>({
  height,
  primarySeries,
  secondarySeries = null,
  referenceLines,
  highlightBands,
  priceScaleMode = "linear",
  formatPrice,
  showTimeOnAxis = true,
  renderTooltip,
  className,
}: LightweightTimeChartProps<T>) {
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);

  const [hover, setHover] = useState<HoverState<T> | null>(null);
  const [isZoomed, setIsZoomed] = useState(false);
  const [bandRects, setBandRects] = useState<BandRect[]>([]);

  const renderTooltipRef = useRef(renderTooltip);
  renderTooltipRef.current = renderTooltip;

  const formatPriceRef = useRef(formatPrice);
  formatPriceRef.current = formatPrice;

  const normalizedPrimary = useMemo(
    () =>
      normalizePoints(
        primarySeries.points,
        primarySeries.getTime,
        primarySeries.getValue,
      ),
    [primarySeries],
  );

  const normalizedSecondary = useMemo(() => {
    if (!secondarySeries) return null;
    return normalizePoints(
      secondarySeries.points,
      secondarySeries.getTime,
      secondarySeries.getValue,
    );
  }, [secondarySeries]);

  const byTimeRef = useRef(normalizedPrimary.byTime);
  byTimeRef.current = normalizedPrimary.byTime;

  const highlightBandsRef = useRef(highlightBands);
  highlightBandsRef.current = highlightBands;

  const pointCountRef = useRef(normalizedPrimary.entries.length);
  pointCountRef.current = normalizedPrimary.entries.length;

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const chart = createChart(container, {
      width: container.clientWidth || 600,
      height,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: CHART_COLORS.axis,
        fontFamily: "JetBrains Mono, ui-monospace, monospace",
        fontSize: 11,
        attributionLogo: false,
      },
      grid: {
        vertLines: { visible: false },
        horzLines: {
          color: CHART_COLORS.grid,
          style: LineStyle.Dashed,
        },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: {
          color: "rgba(255, 255, 255, 0.24)",
          width: 1,
          style: LineStyle.Solid,
          labelBackgroundColor: "#0f172a",
        },
        horzLine: {
          color: "rgba(255, 255, 255, 0.16)",
          width: 1,
          style: LineStyle.Dashed,
          labelBackgroundColor: "#0f172a",
        },
      },
      rightPriceScale: {
        borderVisible: false,
        scaleMargins: { top: 0.08, bottom: 0.08 },
        mode:
          priceScaleMode === "log"
            ? PriceScaleMode.Logarithmic
            : PriceScaleMode.Normal,
      },
      timeScale: {
        borderColor: CHART_COLORS.grid,
        timeVisible: showTimeOnAxis,
        secondsVisible: false,
        rightOffset: 2,
        minBarSpacing: 0.25,
      },
      handleScroll: {
        mouseWheel: true,
        pressedMouseMove: true,
        horzTouchDrag: true,
        vertTouchDrag: false,
      },
      handleScale: {
        axisPressedMouseMove: true,
        mouseWheel: true,
        pinch: true,
      },
      localization: formatPriceRef.current
        ? {
            priceFormatter: (price: number) =>
              formatPriceRef.current ? formatPriceRef.current(price) : String(price),
          }
        : undefined,
    });

    chartRef.current = chart;

    // Add primary series
    let primaryApi: ISeriesApi<SeriesType, Time>;
    if (primarySeries.kind === "area") {
      const opts: AreaSeriesPartialOptions = {
        lineColor: primarySeries.color,
        topColor:
          primarySeries.topColor ??
          withAlpha(primarySeries.color, primarySeries.invertFilledArea ? 0.04 : 0.34),
        bottomColor:
          primarySeries.bottomColor ??
          withAlpha(primarySeries.color, primarySeries.invertFilledArea ? 0.38 : 0.02),
        lineWidth: primarySeries.lineWidth ?? 2,
        invertFilledArea: primarySeries.invertFilledArea ?? false,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: true,
        crosshairMarkerRadius: 4,
        crosshairMarkerBorderColor: "#020617",
        crosshairMarkerBackgroundColor: primarySeries.color,
      };
      const series = chart.addSeries(AreaSeries, opts);
      const data: LineData<Time>[] = normalizedPrimary.entries.map((e) => ({
        time: e.time,
        value: e.value,
      }));
      series.setData(data);
      primaryApi = series;
    } else if (primarySeries.kind === "line") {
      const opts: LineSeriesPartialOptions = {
        color: primarySeries.color,
        lineWidth: primarySeries.lineWidth ?? 2,
        lineStyle: primarySeries.dashed ? LineStyle.Dashed : LineStyle.Solid,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: true,
        crosshairMarkerRadius: 4,
      };
      const series = chart.addSeries(LineSeries, opts);
      const data: LineData<Time>[] = normalizedPrimary.entries.map((e) => ({
        time: e.time,
        value: e.value,
      }));
      series.setData(data);
      primaryApi = series;
    } else {
      const series = chart.addSeries(HistogramSeries, {
        base: primarySeries.base ?? 0,
        priceLineVisible: false,
        lastValueVisible: false,
      });
      const data: HistogramData<Time>[] = normalizedPrimary.entries.map((e) => ({
        time: e.time,
        value: e.value,
        color: primarySeries.getColor
          ? primarySeries.getColor(e.raw, e.value)
          : CHART_COLORS.emerald,
      }));
      series.setData(data);
      primaryApi = series;
    }

    // Add optional secondary line series (e.g. cash balance)
    if (secondarySeries && normalizedSecondary && normalizedSecondary.entries.length > 0) {
      const sec = chart.addSeries(LineSeries, {
        color: secondarySeries.color,
        lineWidth: secondarySeries.lineWidth ?? 1,
        lineStyle: secondarySeries.dashed ? LineStyle.Dashed : LineStyle.Solid,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
      });
      sec.setData(
        normalizedSecondary.entries.map((e) => ({
          time: e.time,
          value: e.value,
        })),
      );
    }

    // Add reference price lines
    if (referenceLines && referenceLines.length > 0) {
      for (const line of referenceLines) {
        if (!Number.isFinite(line.value)) continue;
        primaryApi.createPriceLine({
          price: line.value,
          color: line.color,
          lineWidth: 1,
          lineStyle: line.dashed ? LineStyle.Dashed : LineStyle.Solid,
          axisLabelVisible: false,
          title: line.label ?? "",
        });
      }
    }

    chart.timeScale().fitContent();
    setIsZoomed(false);

    const recomputeBands = () => {
      const bands = highlightBandsRef.current;
      if (!bands || bands.length === 0 || normalizedPrimary.entries.length === 0) {
        setBandRects((prev) => (prev.length === 0 ? prev : []));
        return;
      }
      const ts = chart.timeScale();
      const plotWidth = container.clientWidth;
      const entries = normalizedPrimary.entries;
      const firstT = entries[0].time;
      const lastT = entries[entries.length - 1].time;

      const rects: BandRect[] = [];
      for (const band of bands) {
        // Snap band endpoints to nearest actual data point times so timeToCoordinate succeeds
        const clampedStart = Math.max(firstT, Math.min(lastT, band.startTime));
        const clampedEnd = Math.max(firstT, Math.min(lastT, band.endTime));
        if (clampedEnd <= clampedStart) continue;

        let startPt = entries[0].time;
        for (let i = 0; i < entries.length; i++) {
          if (entries[i].time >= clampedStart) {
            startPt = entries[i].time;
            break;
          }
        }
        let endPt = entries[entries.length - 1].time;
        for (let i = entries.length - 1; i >= 0; i--) {
          if (entries[i].time <= clampedEnd) {
            endPt = entries[i].time;
            break;
          }
        }
        const x1 = ts.timeToCoordinate(startPt);
        const x2 = ts.timeToCoordinate(endPt);
        if (x1 === null && x2 === null) continue;
        const left = Math.max(0, x1 ?? 0);
        const right = Math.min(plotWidth, x2 ?? plotWidth);
        const width = right - left;
        if (width > 1) {
          rects.push({
            id: band.id,
            left,
            width,
            color: band.color ?? "rgba(239, 68, 68, 0.11)",
          });
        }
      }
      setBandRects(rects);
    };

    recomputeBands();

    const handleRangeChange = () => {
      recomputeBands();
      const range = chart.timeScale().getVisibleLogicalRange();
      const count = pointCountRef.current;
      if (!range || count < 3) {
        setIsZoomed(false);
        return;
      }
      const visibleSpan = range.to - range.from;
      const zoomed = visibleSpan < count * 0.96 || range.from > 1.5;
      setIsZoomed(zoomed);
    };

    chart.timeScale().subscribeVisibleLogicalRangeChange(handleRangeChange);

    const handleCrosshairMove = (param: MouseEventParams<Time>) => {
      if (
        !renderTooltipRef.current ||
        !param.time ||
        !param.point ||
        param.point.x < 0 ||
        param.point.y < 0 ||
        param.point.x > container.clientWidth ||
        param.point.y > container.clientHeight
      ) {
        setHover(null);
        return;
      }
      const sec = typeof param.time === "number" ? param.time : null;
      if (sec === null) {
        setHover(null);
        return;
      }
      const raw = byTimeRef.current.get(sec);
      if (!raw) {
        setHover(null);
        return;
      }
      setHover({ point: raw, x: param.point.x, y: param.point.y });
    };

    chart.subscribeCrosshairMove(handleCrosshairMove);

    const resizeObserver = new ResizeObserver((entries) => {
      const rect = entries[0]?.contentRect;
      if (!rect || rect.width <= 0) return;
      chart.applyOptions({ width: Math.floor(rect.width), height });
      recomputeBands();
    });
    resizeObserver.observe(container);

    return () => {
      resizeObserver.disconnect();
      chart.unsubscribeCrosshairMove(handleCrosshairMove);
      chart.timeScale().unsubscribeVisibleLogicalRangeChange(handleRangeChange);
      chart.remove();
      chartRef.current = null;
      setHover(null);
    };
  }, [
    height,
    normalizedPrimary,
    normalizedSecondary,
    primarySeries,
    secondarySeries,
    referenceLines,
    highlightBands,
    priceScaleMode,
    showTimeOnAxis,
  ]);

  const handleResetZoom = () => {
    chartRef.current?.timeScale().fitContent();
    chartRef.current?.priceScale("right").applyOptions({ autoScale: true });
    setIsZoomed(false);
  };

  // Position floating tooltip to avoid clipping right/bottom edges
  const containerWidth = wrapperRef.current?.clientWidth ?? 600;
  const tooltipLeft = hover
    ? hover.x + 220 > containerWidth
      ? Math.max(8, hover.x - 216)
      : hover.x + 14
    : 0;
  const tooltipTop = hover ? Math.max(8, Math.min(height - 140, hover.y - 16)) : 0;

  return (
    <div
      ref={wrapperRef}
      className={cn("relative min-w-0 w-full select-none", className)}
      style={{ height }}
      onDoubleClick={handleResetZoom}
    >
      {/* Optional shaded drawdown highlight bands */}
      {bandRects.length > 0 && (
        <div
          className="pointer-events-none absolute inset-0 overflow-hidden"
          aria-hidden="true"
        >
          {bandRects.map((rect) => (
            <div
              key={rect.id}
              className="absolute top-0 bottom-[26px]"
              style={{
                left: rect.left,
                width: rect.width,
                backgroundColor: rect.color,
              }}
            />
          ))}
        </div>
      )}

      {/* TradingView Lightweight Charts canvas mount */}
      <div ref={containerRef} className="h-full w-full" />

      {/* Reset zoom pill when user has zoomed/panned */}
      {isZoomed && (
        <button
          type="button"
          onClick={handleResetZoom}
          title="Reset zoom (or double-click chart)"
          className="absolute top-2 left-2 z-20 inline-flex items-center gap-1 rounded-md border border-white/15 bg-slate-950/85 px-2 py-1 text-[11px] font-medium text-foreground shadow-md backdrop-blur-md transition-colors hover:border-white/25 hover:bg-slate-900 cursor-pointer"
        >
          <RotateCcw className="h-3 w-3" aria-hidden="true" />
          Reset zoom
        </button>
      )}

      {/* Floating crosshair tooltip */}
      {hover && renderTooltip && (
        <div
          className="pointer-events-none absolute z-30"
          style={{ left: tooltipLeft, top: tooltipTop }}
        >
          {renderTooltip(hover.point)}
        </div>
      )}
    </div>
  );
}
