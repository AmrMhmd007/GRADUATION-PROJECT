import { useMemo, useState } from "react";
import { EmptyState } from "./States";
import Icon from "./Icon";

// columns: [{ key, header, render?(row), sortValue?(row), align?, width?, sortable? }]
// Client-side sort + optional pagination. Wide tables scroll inside their own
// container, never the page.
export function DataTable({ columns, rows, rowKey, onRowClick, empty, pageSize, caption, dense, initialSort }) {
  const [sort, setSort] = useState(initialSort || null); // { key, dir }
  const [page, setPage] = useState(0);
  const sorted = useMemo(() => {
    if (!sort) return rows;
    const col = columns.find((c) => c.key === sort.key);
    if (!col) return rows;
    const val = (r) => (col.sortValue ? col.sortValue(r) : r[col.key]);
    return [...rows].sort((a, b) => {
      const x = val(a), y = val(b);
      if (x == null && y == null) return 0;
      if (x == null) return 1;           // missing values always last
      if (y == null) return -1;
      const c = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), undefined, { numeric: true });
      return sort.dir === "asc" ? c : -c;
    });
  }, [rows, sort, columns]);
  const pages = pageSize ? Math.max(1, Math.ceil(sorted.length / pageSize)) : 1;
  const cur = Math.min(page, pages - 1);
  const view = pageSize ? sorted.slice(cur * pageSize, cur * pageSize + pageSize) : sorted;

  function toggle(c) {
    if (c.sortable === false) return;
    setPage(0);
    setSort((s) => (s?.key === c.key ? (s.dir === "asc" ? { key: c.key, dir: "desc" } : null) : { key: c.key, dir: "asc" }));
  }
  if (!rows.length) return empty || <EmptyState title="No rows" />;
  return (
    <div className="ui-table-wrap">
      <div className="ui-table-scroll">
        <table className={`ui-table ${dense ? "is-dense" : ""}`}>
          {caption && <caption className="ui-sr">{caption}</caption>}
          <thead>
            <tr>
              {columns.map((c) => {
                const active = sort?.key === c.key;
                return (
                  <th key={c.key} scope="col" style={{ textAlign: c.align, width: c.width }}
                    aria-sort={active ? (sort.dir === "asc" ? "ascending" : "descending") : undefined}>
                    {c.sortable === false ? c.header : (
                      <button type="button" className="ui-th-btn" onClick={() => toggle(c)}>
                        {c.header}{active && <Icon name="chevronDown" size={11} className={sort.dir === "asc" ? "ui-flip" : undefined} />}
                      </button>
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {view.map((r, i) => (
              <tr key={rowKey ? rowKey(r) : i} className={onRowClick ? "is-clickable" : undefined}
                tabIndex={onRowClick ? 0 : undefined} onClick={onRowClick ? () => onRowClick(r) : undefined}
                onKeyDown={onRowClick ? (e) => { if (e.key === "Enter") onRowClick(r); } : undefined}>
                {columns.map((c) => <td key={c.key} style={{ textAlign: c.align }}>{c.render ? c.render(r) : (r[c.key] ?? <span className="ui-na">Unavailable</span>)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pageSize && pages > 1 && (
        <div className="ui-pager">
          <span>{cur * pageSize + 1}-{Math.min(sorted.length, cur * pageSize + pageSize)} of {sorted.length}</span>
          <button type="button" className="ui-btn ui-btn-secondary ui-btn-sm" disabled={cur === 0} onClick={() => setPage(cur - 1)}>Previous</button>
          <button type="button" className="ui-btn ui-btn-secondary ui-btn-sm" disabled={cur >= pages - 1} onClick={() => setPage(cur + 1)}>Next</button>
        </div>
      )}
    </div>
  );
}
