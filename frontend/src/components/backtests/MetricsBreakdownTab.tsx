import { useMemo, useState } from "react";
import { Info, Search, SlidersHorizontal, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type { MetricCategoryGroup } from "@/lib/backtest-analytics";
import { cn } from "@/lib/utils";

interface MetricsBreakdownTabProps {
  categories: MetricCategoryGroup[];
  jobConfig?: Record<string, unknown>;
  parsedMeta?: {
    periodsPerYear: number | null;
    riskFreeRate: string | null;
    quantstatsVersion: string | null;
  };
}

export function MetricsBreakdownTab({
  categories,
  jobConfig,
  parsedMeta,
}: MetricsBreakdownTabProps) {
  const [search, setSearch] = useState("");
  const [selectedCategory, setSelectedCategory] = useState<string>("all");

  const totalMetricCount = useMemo(
    () => categories.reduce((acc, g) => acc + g.items.length, 0),
    [categories],
  );

  const filteredCategories = useMemo(() => {
    const query = search.trim().toLowerCase();
    return categories
      .filter((g) => selectedCategory === "all" || g.id === selectedCategory)
      .map((group) => {
        if (!query) return group;
        const matched = group.items.filter(
          (item) =>
            item.label.toLowerCase().includes(query) ||
            item.key.toLowerCase().includes(query) ||
            item.value.toLowerCase().includes(query) ||
            (item.description?.toLowerCase().includes(query) ?? false),
        );
        return { ...group, items: matched };
      })
      .filter((group) => group.items.length > 0);
  }, [categories, search, selectedCategory]);

  const configEntries = useMemo(
    () => Object.entries(jobConfig ?? {}),
    [jobConfig],
  );

  return (
    <div className="space-y-5">
      <Card>
        <CardContent className="space-y-4 pt-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="relative min-w-[240px] flex-1 max-w-md">
              <Search
                className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
                aria-hidden="true"
              />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder={`Search ${totalMetricCount} metrics by name or keyword…`}
                aria-label="Search QuantStats metrics"
                className="pl-10 pr-9"
              />
              {search && (
                <button
                  type="button"
                  onClick={() => setSearch("")}
                  aria-label="Clear search"
                  className="absolute right-3 top-1/2 -translate-y-1/2 rounded p-0.5 text-muted-foreground hover:text-foreground cursor-pointer"
                >
                  <X className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              )}
            </div>

            {parsedMeta &&
              (parsedMeta.quantstatsVersion ||
                parsedMeta.periodsPerYear ||
                parsedMeta.riskFreeRate) && (
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  {parsedMeta.quantstatsVersion && (
                    <Badge variant="secondary">
                      QuantStats v{parsedMeta.quantstatsVersion}
                    </Badge>
                  )}
                  {parsedMeta.periodsPerYear != null && (
                    <Badge variant="secondary">
                      {parsedMeta.periodsPerYear.toLocaleString()} periods/yr
                    </Badge>
                  )}
                  {parsedMeta.riskFreeRate && (
                    <Badge variant="secondary">
                      RF: {parsedMeta.riskFreeRate}
                    </Badge>
                  )}
                </div>
              )}
          </div>

          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter metric category">
            <button
              type="button"
              onClick={() => setSelectedCategory("all")}
              aria-pressed={selectedCategory === "all"}
              className={cn(
                "rounded-full border px-3 py-1 text-xs font-medium transition-all cursor-pointer",
                selectedCategory === "all"
                  ? "border-accent/40 bg-accent/15 text-accent"
                  : "border-white/10 bg-white/[0.04] text-muted-foreground hover:text-foreground",
              )}
            >
              All ({totalMetricCount})
            </button>
            {categories.map((cat) => (
              <button
                key={cat.id}
                type="button"
                onClick={() => setSelectedCategory(cat.id)}
                aria-pressed={selectedCategory === cat.id}
                className={cn(
                  "rounded-full border px-3 py-1 text-xs font-medium transition-all cursor-pointer",
                  selectedCategory === cat.id
                    ? "border-accent/40 bg-accent/15 text-accent"
                    : "border-white/10 bg-white/[0.04] text-muted-foreground hover:text-foreground",
                )}
              >
                {cat.title} ({cat.items.length})
              </button>
            ))}
          </div>
        </CardContent>
      </Card>

      {filteredCategories.length === 0 ? (
        <Card>
          <CardContent className="py-12 text-center">
            <p className="text-sm font-medium text-foreground">
              No metrics match &ldquo;{search}&rdquo;
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              Try a broader term or reset the category filter.
            </p>
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {filteredCategories.map((group) => (
            <Card key={group.id}>
              <CardHeader className="pb-4">
                <div className="flex items-center justify-between gap-2">
                  <CardTitle className="text-base">{group.title}</CardTitle>
                  <Badge variant="secondary">{group.items.length}</Badge>
                </div>
                <CardDescription>{group.description}</CardDescription>
              </CardHeader>
              <CardContent className="pt-4">
                <div className="divide-y divide-white/[0.06]">
                  {group.items.map((item) => (
                    <div
                      key={item.key}
                      className="flex items-center justify-between gap-4 py-2.5 first:pt-0 last:pb-0"
                    >
                      <div className="flex min-w-0 items-center gap-1.5">
                        <span className="truncate text-sm text-muted-foreground">
                          {item.label}
                        </span>
                        {item.description && (
                          <span
                            title={item.description}
                            className="shrink-0 text-muted-foreground/50 hover:text-muted-foreground"
                          >
                            <Info className="h-3.5 w-3.5" aria-hidden="true" />
                          </span>
                        )}
                      </div>
                      <span
                        className={cn(
                          "shrink-0 font-mono text-sm font-semibold tabular-nums",
                          item.tone === "positive" && "text-success",
                          item.tone === "negative" && "text-destructive",
                          item.tone === "neutral" && "text-foreground",
                        )}
                      >
                        {item.value}
                      </span>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {configEntries.length > 0 && (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <SlidersHorizontal
                className="h-4 w-4 text-accent"
                aria-hidden="true"
              />
              <CardTitle className="text-base">Run Configuration</CardTitle>
            </div>
            <CardDescription>
              Strategy parameters passed to this historical simulation run.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {configEntries.map(([k, v]) => (
                <div
                  key={k}
                  className="rounded-lg border border-white/[0.08] bg-white/[0.03] px-3.5 py-2.5"
                >
                  <p className="field-label truncate" title={k}>
                    {k}
                  </p>
                  <p className="mt-1 truncate font-mono text-sm text-foreground">
                    {v == null
                      ? "null"
                      : typeof v === "object"
                        ? JSON.stringify(v)
                        : String(v)}
                  </p>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
