"use client";

import React, { useMemo, useState } from "react";

export interface Column<T> {
  key: keyof T | string;
  header: string;
  sortable?: boolean;
  render?: (row: T) => React.ReactNode;
}

interface DataTableProps<T> {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T, index: number) => string;
  emptyMessage?: string;
}

export default function DataTable<T extends Record<string, unknown>>({
  columns,
  rows,
  rowKey,
  emptyMessage = "No records found.",
}: DataTableProps<T>) {
  const [sortKey, setSortKey] = useState<string | null>(null);
  const [sortAsc, setSortAsc] = useState(true);

  const sortedRows = useMemo(() => {
    if (!sortKey) return rows;
    return [...rows].sort((a, b) => {
      const av = a[sortKey];
      const bv = b[sortKey];
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      const cmp =
        typeof av === "number" && typeof bv === "number"
          ? av - bv
          : String(av).localeCompare(String(bv));
      return sortAsc ? cmp : -cmp;
    });
  }, [rows, sortKey, sortAsc]);

  const toggleSort = (key: string) => {
    if (sortKey === key) {
      setSortAsc(!sortAsc);
    } else {
      setSortKey(key);
      setSortAsc(true);
    }
  };

  if (rows.length === 0) {
    return (
      <div style={{ padding: "24px 16px", color: "var(--color-muted)", fontSize: "var(--text-sm)" }}>
        {emptyMessage}
      </div>
    );
  }

  return (
    <div style={{ overflowX: "auto" }}>
      <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "var(--text-sm)" }}>
        <thead>
          <tr style={{ borderBottom: "1px solid var(--color-border)", textAlign: "left" }}>
            {columns.map((col) => {
              const keyStr = String(col.key);
              const isSorted = sortKey === keyStr;
              return (
                <th
                  key={keyStr}
                  onClick={col.sortable !== false ? () => toggleSort(keyStr) : undefined}
                  style={{
                    padding: "10px 12px",
                    color: "var(--color-muted)",
                    fontWeight: 600,
                    cursor: col.sortable !== false ? "pointer" : "default",
                    userSelect: "none",
                  }}
                >
                  {col.header}
                  {isSorted ? (sortAsc ? " ↑" : " ↓") : ""}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {sortedRows.map((row, idx) => (
            <tr key={rowKey(row, idx)} style={{ borderBottom: "1px solid var(--color-border)" }}>
              {columns.map((col) => (
                <td key={String(col.key)} style={{ padding: "10px 12px" }}>
                  {col.render ? col.render(row) : String(row[String(col.key)] ?? "—")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
